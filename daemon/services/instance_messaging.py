"""Instance messaging service for sending and processing messages."""

import asyncio
import inspect
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone

from daemon.services.timestamps import now_utc_iso, now_utc_naive
from daemon.services.event_registry import record as _event_registry_record
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from sqlmodel import Session, func, select

from ..cancellation import CancellationToken
from ..compaction import ContextCompactor, CompactionContext, get_model_context_limit
from ..constants import (
    INTERNAL_AGENT_TYPED_EXACT_SOURCES,
    INTERNAL_AGENT_TYPED_SOURCE_PREFIXES,
    INTERNAL_ERROR_REPORT_SOURCE_PREFIX,
    INTERNAL_REPORT_TYPED_SOURCE_PREFIXES,
    INTERNAL_STAMPED_SOURCE_PREFIXES as _CANONICAL_INTERNAL_STAMPED_SOURCE_PREFIXES,
    INTERNAL_SYSTEM_TYPED_SOURCE_PREFIXES,
    is_internal_stamped_source,
)
from ._checkpoint_utils import _is_terminal_checkpoint
from ..language_detection import _normalize_content
from ..loader import estimate_messages_tokens
from ..persistence import get_instance_messages
from ..repositories.event.models import Event, EventKind
from ..repositories.instance.models import Instance, InstanceStatus
from ..repositories.job_queue.models import AdmissionState, JobItem
from ..repositories.message_queue.models import MessageQueue, MessageStatus, MessageType
from ..repositories.task.models import SuspensionReason, Task, TaskStatus, TaskType
from ..utils import parse_think_tags, serialize_message
from ..write_pause_guard import WriteGuardSession
from .cancellation import CancellationService
from .main_loop_bridge import MainLoopBridge
from .skill_identity_dedupe import inject_skills_deduped
from .pool_orchestrator import safe_notify_all_pools
from .resource_monitor.charge import (
    note_message_append as _charge_note_message_append,
    note_message_replace as _charge_note_message_replace,
)
from .messaging_types import AsyncMessageResult, LinkageContractError
from .mission_record_service import (  # Proposal B PR1 — mission-record anchor
    MISSION_ID_KEY,
    _mode_is_off as _mission_records_mode_is_off,
    mint_revive_epoch_fail_open,
)
from .message_tap import (  # Phase 1 C2 — langgraph-checkpoint-perf
    MessageTapSlot,
    SOURCE_USER_MESSAGE_ENTRY,
    SOURCE_COMPACTION_MESSAGING,
    resolve_turn_mission_id,
)
from .project_normalizer import normalize_project_id
from .skill_meta_parser import extract_load_skill, parse_meta_tag
from .skill_metrics_service import (
    AUTO_LOAD_BLOCK_ACTIVE_KEY,
    INJECTED_SKILLS_METADATA_KEY,
    REPLACED_SKILLS_METADATA_KEY,
)

if TYPE_CHECKING:
    from ..config import Config
    from ..graph import CompiledStateGraph
    from ..repositories.instance.repository import SQLModelInstanceRepository
    from ..repositories.message_queue.repository import MessageQueueRepository
    from ..repositories.project.repository import SQLModelProjectRepository
    from .child_reports import ChildReportsService
    from .event_publisher import EventPublisherService
    from .error_reporting import ErrorReportingService


logger = logging.getLogger(__name__)


# ============================================================================
# kg1-estimate — the CONSERVATIVE token bound (never an under-estimate)
# ============================================================================
#
# WHY THIS EXISTS
# ---------------
# The context-usage path used to SWALLOW a failed token computation:
# ``except Exception ... logger.debug(...)`` then ``return None``. A ``None``
# usage snapshot DISABLED the consumer's gate — nothing downstream could act
# on a snapshot that does not exist — and the failure was visible only at
# DEBUG. A silent disable next to the peg is part of the peg.
#
# The replacement for a failed computation is a CONSERVATIVE value: an
# OVER-estimate of the token count, so the gate acts in the SAFE direction
# (fire early, never late).
#
# THE BOUND
# ---------
# ``daemon._token_encoder.conservative_token_bound`` is the UTF-8 BYTE
# LENGTH of a text: a cl100k token covers at least ONE byte, so
# ``tokens <= byte_length`` holds for EVERY input (ASCII, CJK, emoji). The
# bound therefore never under-counts.
#
# A bare byte count would NOT be enough: the estimator charges FIXED
# per-message costs on top of the text (role markers, tool-call formatting,
# the message name, the multi-modal block weights). The helper below mirrors
# the estimator's MODEL — ``daemon.loader.estimate_messages_tokens`` — with
# every EXACT count replaced by the byte bound and every fixed term charged
# at least what the estimator charges, so the result is >= the estimator's
# value for EVERY payload shape: an OVER-estimate, NEVER an under-estimate.
#
# The drift pin is ``tests/unit/test_precall_estimate_offloop.py``: it
# asserts the inequality against the REAL estimator, so a change in the
# estimator's model fails the pin instead of silently inverting the
# guarantee.

#: Per-message fixed overhead charged by the conservative bound. The
#: estimator charges 4 (the role markers / separators); the bound charges
#: DOUBLE, so a small drift in the estimator's model can never flip the
#: "never an under-estimate" inequality.
CONSERVATIVE_PER_MESSAGE_OVERHEAD: int = 8

#: Per-tool-call fixed overhead (the estimator charges 3 — the function-call
#: formatting overhead). Doubled, same reason as above.
CONSERVATIVE_PER_TOOL_CALL_OVERHEAD: int = 6

#: Per-named-message fixed overhead (the estimator charges 2). Doubled.
CONSERVATIVE_PER_NAME_OVERHEAD: int = 4

#: The keys a PURE text block may carry. A block carrying any OTHER key —
#: or a ``type`` that is not a text type — MAY be an image / file / audio
#: block, so the conservative bound charges it the block weight instead of
#: trusting the estimator's block classifier (which lives inside the
#: estimator and cannot be reused from here).
_PURE_TEXT_BLOCK_KEYS = frozenset({"text", "type"})
_PURE_TEXT_BLOCK_TYPES = frozenset({"", "text", "input_text", "output_text"})


def _conservative_block_charge() -> int:
    """The per-block charge of the conservative bound.

    The estimator charges a per-block-type weight for NON-TEXT blocks
    (``CompactionConfig.image_block_tokens`` / ``file_block_tokens`` /
    ``audio_block_tokens``). The conservative bound charges the MAXIMUM of
    the three for every block that is not a PURE text block: never less than
    the estimator's weight for that block type (so it can never
    under-charge), and never dependent on the estimator's block classifier
    (so it cannot drift with it). A PURE text block is charged nothing
    extra — the estimator charges only its text there.
    """
    try:
        from ..config import CompactionConfig

        cfg = CompactionConfig()
        weights = (
            int(getattr(cfg, "image_block_tokens", 170)),
            int(getattr(cfg, "file_block_tokens", 100)),
            int(getattr(cfg, "audio_block_tokens", 100)),
        )
    except Exception:  # noqa: BLE001 - the defaults are the safe direction
        weights = (170, 100, 100)
    return max(weights)


def _is_pure_text_block(block: dict) -> bool:
    """True when a content block is CERTAINLY a plain text block.

    "Certainly" is the operative word: a block carrying ANY key beyond
    ``text`` / ``type`` — or a ``type`` that is not a text type — MAY be an
    image / file / audio block, so the caller charges it the block weight.
    Over-charging a text block is safe; under-charging a non-text block is
    NOT.
    """
    if not set(block.keys()) <= _PURE_TEXT_BLOCK_KEYS:
        return False
    btype = block.get("type")
    if btype is None:
        return True
    return str(btype).strip().lower() in _PURE_TEXT_BLOCK_TYPES


def _conservative_history_token_bound(messages: list) -> int:
    """A PROVABLE over-estimate of ``estimate_messages_tokens(messages)``.

    Mirrors the estimator's model (``daemon.loader.estimate_messages_tokens``)
    but replaces every EXACT count with the cheap BYTE bound
    (:func:`daemon._token_encoder.conservative_token_bound` — at most one
    token per byte, so it never under-counts):

    * the content text (per block for a list-shaped content),
    * the per-message overhead (the estimator's role markers) — charged at
      DOUBLE the estimator's value here,
    * the per-tool-call overhead (+ the args / name it carries),
    * the named-message overhead (+ the name it carries),
    * the multi-modal block weights (image / file / audio) — charged at the
      MAXIMUM of the three for every non-pure-text block.

    Because every text piece is counted by a bound that is >= the
    estimator's exact count, and every fixed term is charged at least what
    the estimator charges, the result is >= the estimator's value for EVERY
    payload shape: an OVER-estimate, never an under-estimate.

    Cost: O(payload) CHEAP work (no encoder) — this is the value that runs
    when the exact count could not be produced.
    """
    from .._token_encoder import conservative_token_bound

    if not messages:
        return 0

    block_charge = _conservative_block_charge()
    total = 0

    for msg in messages:
        content = getattr(msg, "content", "") or ""
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    text = block.get("text", "") or ""
                    if text:
                        total += conservative_token_bound(str(text))
                    if not _is_pure_text_block(block):
                        total += block_charge
                else:
                    total += conservative_token_bound(str(block))
                    total += block_charge
        else:
            total += conservative_token_bound(str(content))
        total += CONSERVATIVE_PER_MESSAGE_OVERHEAD

        tool_calls = getattr(msg, "tool_calls", None)
        if tool_calls:
            for tc in tool_calls:
                if isinstance(tc, dict):
                    total += conservative_token_bound(str(tc.get("args", {})))
                    total += conservative_token_bound(str(tc.get("name", "")))
                else:
                    total += conservative_token_bound(
                        str(getattr(tc, "args", {}))
                    )
                    total += conservative_token_bound(
                        str(getattr(tc, "name", ""))
                    )
                total += CONSERVATIVE_PER_TOOL_CALL_OVERHEAD

        name = getattr(msg, "name", None)
        if name:
            total += conservative_token_bound(str(name))
            total += CONSERVATIVE_PER_NAME_OVERHEAD

        kwargs = getattr(msg, "additional_kwargs", None)
        if kwargs:
            for key, val in kwargs.items():
                if key in ("reasoning_content", "thinking"):
                    total += conservative_token_bound(str(val))

    return total


def _derive_task_flags_from_queue_type(
    queue_type: str | None,
    is_deferred: bool = False,
    is_background: bool = False,
) -> tuple[bool, bool]:
    """Derive ``is_deferred`` / ``is_background`` from a queue's ``queue_type``.

    The queue's ``queue_type`` is the source of truth for these flags — a
    task's flags MUST match the lane of the queue it is enqueued on:

      * ``"defer"`` queue → ``is_deferred=True`` (a defer-queue task must
        be defer-flagged so the idle-gate predicate
        ``TaskRepository.has_active_non_deferred_work`` does not count it
        as non-deferred work and wedge the defer queue).
      * ``"background"`` queue → ``is_background=True`` (mirror of the
        above for the background lane).
      * ``"fifo"`` / ``"parallel"`` / ``None`` → fall through with the
        caller's flags intact (normal lanes do not require a flag).

    Extracted into a module-level helper so the logic can be unit-tested
    directly without standing up the full ``enqueue_message_job`` stack
    (fix / unit test for the idle-gate deadlock, 2026-08-10).

    Args:
        queue_type: The queue's ``queue_type`` attribute (one of
            ``"fifo"``, ``"parallel"``, ``"defer"``, ``"background"``,
            or ``None`` when the queue could not be resolved). When
            ``None`` the caller's flags are returned unchanged.
        is_deferred: Caller-supplied ``is_deferred`` (default False).
        is_background: Caller-supplied ``is_background`` (default False).

    Returns:
        ``(is_deferred, is_background)`` — the caller's flags overridden
        by the queue type when applicable.

    Raises:
        ValueError: If ``queue_type`` is a non-``None`` value outside the
            recognized queue types.
    """
    if queue_type == "defer":
        return True, is_background
    if queue_type == "background":
        return is_deferred, True
    if queue_type in {"fifo", "parallel", None}:
        return is_deferred, is_background
    raise ValueError(
        f"Unknown queue_type {queue_type!r}; expected one of "
        "{'fifo', 'parallel', 'defer', 'background'} or None"
    )


def _build_message_content(message: str, images: list[str] | None) -> str | list:
    """Build multimodal content array for messages with optional images.

    Args:
        message: The text content of the message.
        images: Optional list of base64 image data URIs.

    Returns:
        String message if no images, otherwise list with text and image_url blocks.
    """
    if images:
        content = [{"type": "text", "text": message}]
        for img in images:
            content.append({"type": "image_url", "image_url": {"url": img}})
        return content
    return message


def _stringify_tool_message_content(m) -> tuple[str, str]:
    """Extract `(tool_call_id, content_str)` from a ToolMessage.

    Centralized so the bake-in path (into the next AIMessage's tool_calls)
    and the real-time tool_result SSE path cannot drift.

    Args:
        m: A LangChain ToolMessage.

    Returns:
        Tuple of `(tool_call_id, content_str)`. Either may be empty.
    """
    tc_id = getattr(m, "tool_call_id", "") or ""
    raw_content = getattr(m, "content", "") or ""
    content_str = raw_content if isinstance(raw_content, str) else str(raw_content)
    return tc_id, content_str


def _dedup_merge_skill_ids(
    instance_repository: Any,
    instance_id: str,
    new_ids: list[str],
) -> None:
    """Read-merge-write ``last_injected_skill_ids`` (DEDUP-MERGE) for one instance.

    Centralizes the read-modify-write of :data:`INJECTED_SKILLS_METADATA_KEY`
    so the BM25-skill persist and the auto-load-skill persist share one
    implementation. Order-preserving union via ``dict.fromkeys``: existing
    (explicit) IDs first, then ``new_ids`` appended, duplicates dropped.

    No filtering is applied here — REPLACE/REPLACED filtering is the
    caller's responsibility (auto-load: :func:`_fetch_auto_load_skills`;
    BM25: ``SkillInjectionService``). Keeping the merge filter-free means
    a future exclusion rule has exactly one site to update per producer.

    Args:
        instance_repository: Repository exposing ``get`` (returning an
            instance row whose ``instance_metadata`` is a dict) and
            ``set_metadata``.
        instance_id: Target instance.
        new_ids: Skill IDs to merge into the existing set.
    """
    inst = instance_repository.get(instance_id)
    existing: list[str] = []
    if inst is not None and inst.instance_metadata:
        raw = inst.instance_metadata.get(INJECTED_SKILLS_METADATA_KEY) or []
        if isinstance(raw, list):
            existing = [str(x) for x in raw if x]
    merged = list(dict.fromkeys(existing + [str(x) for x in new_ids if x]))
    instance_repository.set_metadata(
        instance_id,
        INJECTED_SKILLS_METADATA_KEY,
        merged,
    )


# ─────────────────────────────────────────────────────────────────────────────
# D1 entry-seam pairing tail-guard (wc-wake-report-integrity, T6)
# ─────────────────────────────────────────────────────────────────────────────
# Closes the pre-existing poisoned-tail → LangGraph 2013 exposure at the
# enqueue-seam boundary. The in-graph guard
# (``daemon.graph._ensure_tool_result_pairing`` at graph.py:271-384)
# runs at the ``agent_node`` drain sites AFTER ``astream`` is invoked
# — too late for the LLM call that the gateway is about to reject.
# The seam guard runs at the enqueue seam (after the three
# ``_build_graph_input`` sites converge, before ``graph.astream``),
# reads the checkpoint state via ``graph.aget_state``, and prepends
# synthesized ``ToolMessage`` placeholders (R1 deterministic ids) to
# ``graph_input['messages']`` so the LLM-bound list is structurally
# valid before the gateway sees it. LangGraph's ``add_messages``
# reducer then commits the healed tail to the checkpoint in the same
# superstep as the new turn.
#
# Flag-INDEPENDENT (always active, no gating) per the dispatch directive.
# Same O(1) happy-path tail check as the in-graph helper; cost is one
# ``aget_state`` read per enqueued turn + bounded walk — measured-cheap,
# optimization seam documented in case profiling flags it later.


async def _heal_poisoned_checkpoint_tail(
    graph: "CompiledStateGraph",
    config: dict,
    graph_input: dict | None,
    instance_short: str = "",
) -> list[ToolMessage]:
    """Prepend synthesized ``ToolMessage`` placeholders to
    ``graph_input['messages']`` when the checkpoint tail is poisoned.

    wc-wake-report-integrity (T6, D1): the helper reads the current
    checkpoint state via ``graph.aget_state(config)``, tail-checks it
    the same way ``daemon.graph._ensure_tool_result_pairing`` does
    (O(1) happy path, bounded backward walk), and prepends synthesized
    placeholders to ``graph_input['messages']`` so the LLM-bound list
    is structurally valid. ``add_messages`` then commits the healed
    tail to the checkpoint in the same superstep as the new turn —
    no separate ``aupdate_state`` round-trip.

    The synthesized placeholders carry the SAME R1 deterministic id
    format (``pairing-synth-{tc_id}``) as the in-graph helper, so a
    re-heal across the seam + in-graph dedup chain is idempotent
    (``add_messages`` dedups by id).

    Args:
        graph: The compiled LangGraph for this instance.
        config: LangGraph config dict (carries ``thread_id``).
        graph_input: The LLM-bound dict being prepared for
            ``graph.astream``. **MUTATED IN PLACE** — placeholders
            are prepended to ``graph_input['messages']``. Pass
            ``None`` to short-circuit (silent-resume branch).
        instance_short: Short instance id (``<first-segment-of-uuid>``)
            for the WARNING log. Empty string is accepted.

    Returns:
        The list of placeholder ``ToolMessage``s synthesized and
        prepended (in the order they appear in ``graph_input['messages']``).
        Empty on the happy path (no trailing unanswered ``tool_calls``)
        or on ``graph_input=None`` (silent-resume short-circuit).

    Note:
        The inspection core is intentionally NOT pulled from the
        in-graph helper directly (no cross-module import) — this
        helper is a state-aware checkpoint reader, not a
        list-mutator. The bounded walk's O(1) happy path and the
        deduplication rules mirror ``_ensure_tool_result_pairing``:
        if the tail is not an ``AIMessage`` carrying ``tool_calls``,
        return ``[]``. If it is, walk backward over trailing
        ``AIMessage(tc)`` blocks (bounded by the same 8-message
        window), dedupe against existing ``tool_call_id``s in the
        trailing window, and synthesize one ``ToolMessage`` per
        unanswered ``tool_call_id``.
    """
    if graph_input is None:
        # S5 / architect correction 2: the ``:3407`` silent-resume
        # branch sets ``graph_input = None`` (pure checkpoint resume
        # — silent mode or no content). The seam heal/prepend MUST
        # SKIP a None graph_input: that path injects no new
        # mid-turn HumanMessage at the seam.
        #
        # Coverage note (W5 / fix/tool-pairing-full-history-heal):
        # the silent-resume path is now covered by the W1 full-
        # history pairing guard wired at the LLM dispatch boundary
        # (:func:`daemon.graph._ensure_full_history_pairing` invoked
        # right before ``current_llm.invoke(full_messages)`` at the
        # W1 wire-up site in :func:`daemon.graph.create_agent_node`).
        # The in-graph guard reads
        # ``state['messages']`` directly — independent of
        # ``graph_input`` — so the silent-resume branch reaches it
        # just like any other branch. The pre-W1 claim that "the
        # in-graph pairing guard already covers it" was a doc
        # defect: the in-graph guard was O(1) tail-only and could
        # not catch mid-history violations. The W1 fix closes the
        # gap; this comment now matches the real coverage.
        return []

    # Read the checkpoint state. Pattern already used in this file
    # at :925 (``_maybe_compact_context``).
    state = await graph.aget_state(config)
    if state is None:
        return []

    # ``state.values`` is dict-like. Defensive fallback for the rare
    # mock / alternative state shape that returns None for ``values``
    # or lacks a ``messages`` key.
    messages: list | None = None
    values = getattr(state, "values", None)
    if isinstance(values, dict):
        messages = values.get("messages")
    if not messages:
        return []

    # O(1) happy path: only proceed when the tail itself is an
    # AIMessage carrying tool_calls. NO full-history scan — that
    # pattern was explicitly rejected in the in-graph helper as too
    # costly (mirrors ``daemon/graph.py:311-316``).
    tail = messages[-1]
    if not (isinstance(tail, AIMessage) and getattr(tail, "tool_calls", None)):
        return []

    # Walk backward over trailing AIMessage(tc) blocks; stop on the
    # first non-AIMessage(tc) message OR when we hit the safety
    # bound (mirrors ``daemon/graph.py:318-329``).
    ai_indices: list[int] = []
    end_bound = max(0, len(messages) - 8)  # _TOOL_PAIRING_MAX_TRAVERSAL=8
    i = len(messages) - 1
    while i >= end_bound:
        msg = messages[i]
        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            ai_indices.append(i)
            i -= 1
        else:
            break
    if not ai_indices:
        return []

    ai_indices.reverse()
    leftmost_idx = ai_indices[0]

    # Dedupe against existing ToolMessages in the trailing window.
    existing_tool_call_ids: set[str] = set()
    for m in messages[leftmost_idx:]:
        if isinstance(m, ToolMessage) and m.tool_call_id:
            existing_tool_call_ids.add(m.tool_call_id)

    synthesized: list[ToolMessage] = []
    for orig_idx in ai_indices:
        ai_msg = messages[orig_idx]
        tool_calls = ai_msg.tool_calls or []
        for tc in tool_calls:
            tc_id = tc.get("id") if isinstance(tc, dict) else None
            if not tc_id or tc_id in existing_tool_call_ids:
                continue
            tc_name = tc.get("name", "") if isinstance(tc, dict) else ""
            # R1 deterministic id (mirrors graph.py:364-368) — same
            # id format so a re-heal across the seam + in-graph
            # dedup chain is idempotent.
            tm = ToolMessage(
                content=(
                    "[Tool execution interrupted (daemon restart/crash) — "
                    "result unavailable. Re-issue the tool call if still "
                    "needed.]"
                ),
                tool_call_id=tc_id,
                name=tc_name,
                id=f"pairing-synth-{tc_id}",
            )
            existing_tool_call_ids.add(tc_id)
            synthesized.append(tm)

    if not synthesized:
        return []

    # Prepend to ``graph_input['messages']`` so the LLM-bound list is
    # structurally valid before ``graph.astream``. The D1 seam
    # places placeholders at the HEAD — the poisoned checkpoint
    # tail sits at the head of the persisted state, so the
    # placeholders must immediately follow it for the gateway to
    # accept the LLM call.
    existing_messages = list(graph_input.get("messages") or [])
    graph_input["messages"] = synthesized + existing_messages

    logger.warning(
        f"[ToolPairing] D1 entry-seam: synthesized {len(synthesized)} "
        f"placeholder tool result(s) for instance {instance_short} — "
        f"checkpoint tail had unanswered tool_calls before enqueue "
        f"turn build."
    )

    return synthesized


#: Source-prefix namespaces that mark an enqueue-lane delivery as
#: INTERNAL traffic (never user-authored). The set mirrors the
#: dispatch-side checks in
#: :meth:`InstanceMessagingService._process_message_with_tracking` and
#: the enqueue sites that mint them (``child_reports`` report rows,
#: waiting-children watchdog hang / wedge notices, agent-tool
#: ``send_message`` dispatches).
#:
#: D4(i) (completion-subsystem Phase 1) widened this set from 4 to 16
#: members and moved its canonical home to
#: :data:`daemon.constants.INTERNAL_STAMPED_SOURCE_PREFIXES` — the
#: attestation scanner imports the SAME tuple, so the writer (this
#: module) and the reader (the scanner's exclusion ladder, branch 4b)
#: can no longer drift apart.
#:
#: The widened members are daemon-minted lanes that land on the
#: LEADER'S OWN stream: while they stayed BARE, the scanner treated
#: them as real user messages, which MOVED the SOURCE U anchor and
#: erased the delegation window (``attestation_required`` collapsed to
#: False). The highest-traffic bare re-anchorer was ``agent:{caller}``
#: (the job_continue self-continuation lane).
#:
#: ``scheduler`` is deliberately NOT a member (product ruling — the
#: scheduler is the de-facto requestor of a scheduled mission and
#: anchors by design). Genuine user lanes (``api`` / chat sources /
#: ``api_resume_fallback``) are pinned OUT by
#: ``tests/unit/test_source_stamp_never_stamped_guards.py``.
_INTERNAL_STAMPED_SOURCE_PREFIXES = _CANONICAL_INTERNAL_STAMPED_SOURCE_PREFIXES


def _stamped_additional_kwargs(message_source: str | None) -> dict | None:
    """``additional_kwargs`` for an enqueue-lane HumanMessage, or ``None``.

    STAMPED-SHAPE CONTRACT (2026-09-07 review critical — the report
    masquerade hole): when ``message_source`` is one of the internal
    namespaces (the canonical set in
    :data:`daemon.constants.INTERNAL_STAMPED_SOURCE_PREFIXES` —
    ``internal_report:`` / ``internal_error_report:`` /
    ``internal_agent:`` / ``system:`` plus the D4(i) widening), the
    constructed HumanMessage carries
    ``additional_kwargs={"injected_message": True, "source":
    message_source}`` so the attestation scanner's exclusion ladder
    (``daemon/services/attestation_scanner.py``) can classify it as
    internal traffic. User / API / telegram sources stay BARE — no
    additional_kwargs — they genuinely are real user messages. Nothing
    else is stamped.

    Before this stamp, internal provenance rode ONLY the MessageQueue
    row / ProcessingContext (out-of-band), so the in-graph HumanMessage
    was indistinguishable from a real user message: a parked parent's
    report delivery reset the delegation window and allowed an
    un-attested delegated END.

    D4(i) (completion-subsystem Phase 1) widened the set from 4 to 16
    members. The match is delegated to
    :func:`daemon.constants.is_internal_stamped_source`, which mirrors
    :func:`daemon.constants.is_reserved_source`'s split semantics:
    colon-terminated members match by ``str.startswith``, non-colon
    members by EXACT equality. (The previous ``str.startswith(tuple)``
    form would have let a non-colon member such as ``auto-scan``
    swallow a hypothetical ``auto-scan-2``.)
    """
    if not message_source or not isinstance(message_source, str):
        return None
    if is_internal_stamped_source(message_source):
        return {"injected_message": True, "source": message_source}
    return None


def _derive_internal_message_type(source: str | None) -> str | None:
    """The persisted ``MessageQueue.type`` for an INTERNAL source.

    D4(i) (completion-subsystem Phase 1) — the enqueue lane's
    ``msg_type`` derivation, extracted from the inline branch chain in
    :meth:`InstanceMessagingService._prepare_enqueued_message` so the
    classification is one named, testable function.

    Returns the ``MessageType`` VALUE for the internal lanes, or
    ``None`` when ``source`` is NOT internal (the caller then falls
    back to ``MessageType.HUMAN`` — the genuine user lane).

    The groups come from ``daemon.constants`` (the canonical home,
    shared with the stamp set):

      * ``internal_report:``      → ``COMPLETION_REPORT``
      * ``internal_error_report:``→ ``ERROR_REPORT``
      * ``system:``               → ``SYSTEM``   (D4(i): was HUMAN —
        a system notice on a terminal instance used to fire the
        fresh-episode attestation-ledger reset)
      * ``instance_ops:`` /
        ``agent:`` / ``explore:`` / ``experience:`` /
        ``blueprint-sidecar:`` / ``internal_agent:`` / the exact
        non-colon daemon lanes → ``AGENT``   (D4(i): ``agent:{caller}``
        used to derive HUMAN while its anonymous fallback derived
        AGENT — the named≡anonymous inversion)

    Args:
        source: The enqueue-lane message source.

    Returns:
        The ``MessageType`` value string, or ``None`` for the
        non-internal (user) lane.
    """
    if not isinstance(source, str) or not source:
        return None
    if source.startswith(INTERNAL_REPORT_TYPED_SOURCE_PREFIXES):
        # The report families derive DIFFERENT msg types: the canonical
        # tuple (daemon/constants.py) gates the family and the member
        # disambiguates. The two prefixes are disjoint —
        # ``internal_error_report:`` never starts with
        # ``internal_report:``.
        if source.startswith(INTERNAL_ERROR_REPORT_SOURCE_PREFIX):
            return MessageType.ERROR_REPORT.value
        return MessageType.COMPLETION_REPORT.value
    if source.startswith(INTERNAL_SYSTEM_TYPED_SOURCE_PREFIXES):
        return MessageType.SYSTEM.value
    if source.startswith(INTERNAL_AGENT_TYPED_SOURCE_PREFIXES):
        return MessageType.AGENT.value
    if source in INTERNAL_AGENT_TYPED_EXACT_SOURCES:
        return MessageType.AGENT.value
    return None


def _image_refs_kwarg(image_refs: list[str] | None) -> dict:
    """``image_refs``-only additive merge fragment, or ``{}``.

    Phase 2 / clipboard-image-chat (round-2 amendment #28): the
    display channel's ``image_refs`` kwarg merges into the
    ``HumanMessage.additional_kwargs`` ONLY when non-empty. Returns
    ``{}`` (NOT ``None``) when absent so the calling code can use the
    fragment in a ``{**stamped_kwargs, **_image_refs_kwarg(...)}``
    spread without branching on emptiness — ``**{}`` is a no-op.

    Per ruling #46 (probed 2026-09-19): NO JSON-string fallback — the
    list value round-trips through the checkpoint verbatim. A1/A3
    end-to-end assertions are the proof.
    """
    if image_refs:
        return {"image_refs": list(image_refs)}
    return {}


def _build_graph_input(
    content: str | list,
    message_id: str,
    persistent_context_msgs: list[HumanMessage] | None = None,
    prepended_msgs: list[HumanMessage] | None = None,
    message_source: str | None = None,
    image_refs: list[str] | None = None,
    fresh_episode_attestation_reset: bool = False,
    mission_id: str | None = None,
) -> dict[str, list[HumanMessage]]:
    """Build the LangGraph ``graph_input`` dict, prepending the persistent context block.

    Phase 3 helper used by all three ``graph_input = ...`` construction
    sites in :meth:`InstanceMessagingService._process_message_with_tracking`.
    Centralizing the construction ensures the prepend order is identical
    across the retry-with-checkpoint, retry-without-checkpoint, and
    first-attempt branches — a divergence there would silently double-
    inject (or skip-inject) on retries.

    Hybrid Context Injection (2026-07-29): the
    ``persistent_context_msgs`` arg carries the project + shared-
    context **+ skills** HumanMessages built by the messaging path.
    When provided (non-empty), they are prepended to ``graph_input``
    so LangGraph's ``add_messages`` reducer checkpoints them BEFORE
    the user message — the persistent block then lives in
    ``state['messages']`` for every subsequent turn without any
    per-turn rebuild. The user message keeps its ``message_id`` for
    reducer dedup, and the persistent messages keep their own uuids
    (generated by ``_make_context_message``) so they survive
    checkpoint serialisation as stable, identifiable rows.

    2026-07-29 refactor: skills were moved from the ephemeral
    (``agent_node``-side rebuild every turn) into this persistent
    block. A skill injected on turn 1 is now a checkpointed
    ``HumanMessage`` that survives every subsequent turn via
    ``state['messages']``. A new skill triggered on turn 2 is
    APPENDED to the persistent half (LangGraph ``add_messages``
    reducer semantics) and prepended to ``graph_input`` for that
    turn — no double-injection because ``agent_node`` no longer
    re-injects skills into ``full_messages``.

    wc-wake-report-integrity (T5): ``prepended_msgs`` is the seam
    parameter the D2 FIFO-leftover drain flows through. The drain
    site in ``_process_message_with_tracking`` builds a list of
    ``HumanMessage`` instances from the parked FIFO (preserving the
    ``injected_message: True`` marker + optional ``source`` per
    ``graph.py:2950-2961`` so leftovers ARE injections — the marker
    is kept so C3 compaction preservation and D12 subtree filtering
    continue to recognise them as injected traffic). The drain's
    exact input order: ``[pairing_placeholders?] + persistent_block +
    leftover_fifo_msgs (oldest-first) + [user_message]`` — see
    ``test_instance_messaging_seam_drain`` for the positional pin
    across all four slots. The pairing-placeholders are prepended at
    position 0 by the D1 entry-seam guard AFTER ``_build_graph_input``
    returns — so the helper places ``prepended_msgs`` (the FIFO
    leftovers) BETWEEN the persistent block and the user message,
    not at the head. ``prepended_msgs`` defaults to ``None`` so the
    three existing call sites (``:3402/:3411/:3420``) remain
    byte-identical; only the new seam-drain call site passes
    non-``None``.

    Args:
        content: The user message content (string or multimodal
            content-block list from ``_build_message_content``).
        message_id: The queue message ID; becomes the user
            ``HumanMessage.id`` for ``add_messages`` dedup.
        message_source: The queue-row source token for THIS delivery
            (e.g. ``"api"``, ``"telegram:..."``, ``"internal_report:..."``,
            ``"system:watchdog"``). When it starts with an internal
            namespace (``_INTERNAL_STAMPED_SOURCE_PREFIXES``) the user
            message is stamped ``{"injected_message": True, "source":
            message_source}`` (the 2026-09-07 review-critical fix —
            internal enqueue-lane deliveries must not masquerade as real
            user messages in the attestation delegation window); any
            other source leaves the message BARE. ``None`` (retry paths
            without a source) also stays bare.
        persistent_context_msgs: Optional list of
            :class:`HumanMessage` carrying the persistent block
            (project + shared-context + skills). Prepended BEFORE
            the user message so the LangGraph ``add_messages``
            reducer checkpoints them with the user message.
            ``None`` (default) and ``[]`` both mean "no persistent
            block this turn" — every turn after the first, or any
            turn when persistent context is empty.
        prepended_msgs: Optional list of :class:`HumanMessage` to
            inject BETWEEN the persistent block and the user
            message. Used by the D2 seam-drain to thread parked
            FIFO leftovers into the LLM-bound list for THIS turn
            (oldest-first, single turn when both leftovers + new
            message exist). The pairing-placeholder ``ToolMessage``s
            synthesized by the D1 entry-seam guard (T6) ride a
            different seam — they are prepended at position 0 by
            :func:`_heal_poisoned_checkpoint_tail` AFTER
            ``_build_graph_input`` returns, so they precede the
            persistent block in the final list. ``None`` (default)
            and ``[]`` both mean "no prepended messages this
            turn" — preserves byte-identical behavior for the
            three existing call sites.

    Returns:
        ``{"messages": [...]}`` dict ready for
        ``graph.astream(graph_input, ...)``. With a non-empty
        ``persistent_context_msgs``, the list is
        ``[persistent_1, ..., persistent_n, prepended_1, ...,
        user_message]`` — the persistent block first, then the
        FIFO leftovers (``prepended_msgs``), then the user
        message. With a non-empty ``prepended_msgs`` and no
        persistent block, it is ``[prepended_1, ..., user_message]``.
        With neither, just ``[user_message]``. The pairing
        placeholders (T6) sit at the head — prepended by the D1
        guard AFTER ``_build_graph_input`` returns, so the final
        end-to-end order is
        ``[pairing_placeholders?] + persistent_block? +
        leftover_fifo_msgs (oldest-first) + [user_message]``
        per the LOCKED C1-D2 spec.
    """
    # Provenance stamp (see :func:`_stamped_additional_kwargs`): internal
    # enqueue-lane deliveries carry the stamped shape
    # ``{"injected_message": True, "source": message_source}``; user /
    # API deliveries stay bare (no additional_kwargs).
    #
    # Phase 2 / clipboard-image-chat (round-2 amendment #28):
    # ``image_refs`` (display channel) is ADDITIVE — merged into
    # ``additional_kwargs`` ONLY when non-empty. Same byte-identical-
    # when-absent contract as the existing stamp; preserves the
    # pre-feature wire shape for every legacy caller. NO JSON-string
    # fallback per round-2 ruling #46 — list-typed values round-trip
    # through the checkpoint (A1/A3 end-to-end are the proof; the
    # legacy block list surface is preserved by the serializer union
    # in ``daemon/utils.py:113-137``+``:252+``).
    #
    # 7d4a3bd9 reviewer-flagged A1 (2026-09-26, stale-flag leak):
    # ``fresh_episode_attestation_reset=True`` stamps a sentinel on
    # the user message's ``additional_kwargs`` so the
    # ``attestation_gate_node`` clears the SessionState channels
    # (substantive + progress) BEFORE the next bound exhaustion can
    # read a stale True. The DB columns (attestation_denied_count,
    # completion_gate_escalated) are cleared in
    # ``_prepare_enqueued_message`` (same identity) but the channels
    # are checkpointed — without this sentinel a prior episode's
    # stamped True would leak into the new episode and wrongly
    # terminalize the FIRST bound exhaustion under v3.
    stamped_kwargs = _stamped_additional_kwargs(message_source)
    refs_fragment = _image_refs_kwarg(image_refs)
    extra_kwargs: dict[str, Any] = {}
    if fresh_episode_attestation_reset:
        extra_kwargs["fresh_episode_attestation_reset"] = True
    # Proposal B PR1: the mission carrier rides the user message's
    # ``additional_kwargs`` (the fresh-episode-sentinel shape) so the
    # delivery-time mission stamp is visible to anything holding the
    # HumanMessage. ADDITIVE and absent when ``mission_id`` is None —
    # byte-identical wire shape for every pre-PR1 caller.
    if mission_id:
        extra_kwargs["mission_id"] = mission_id
    if stamped_kwargs is not None:
        user_message = HumanMessage(
            content=content,
            id=message_id,
            additional_kwargs={
                **stamped_kwargs,
                **refs_fragment,
                **extra_kwargs,
            },
        )
    elif refs_fragment or extra_kwargs:
        # Refs-only path — user/API delivery carrying the display
        # channel + / or the fresh-episode sentinel. ``HumanMessage``
        # requires additional_kwargs to be a non-None dict, so we
        # conditionally attach (byte-identical entry when
        # image_refs is None AND no reset sentinel — pre-feature
        # shape).
        user_message = HumanMessage(
            content=content,
            id=message_id,
            additional_kwargs={**refs_fragment, **extra_kwargs},
        )
    else:
        # Byte-identical to the pre-feature shape: no additional_kwargs
        # at all on this branch. Legacy ``HumanMessage(content=...,
        # id=...)`` callers see no kwargs change.
        user_message = HumanMessage(content=content, id=message_id)
    # Hybrid split — prepend the persistent context block BEFORE the
    # user message so LangGraph's ``add_messages`` reducer checkpoints
    # it with the user message. Empty / None ``persistent_context_msgs``
    # produces the steady-state second-turn layout ``[user_message]``.
    # Per the 2026-07-29 refactor this block also carries skills.
    persistent = list(persistent_context_msgs or [])
    # T5 (wc-wake): ``prepended_msgs`` flows FIFO leftovers into the
    # LLM-bound list between the persistent block and the user message
    # — the LOCKED C1-D2 S4 spec order
    # ``[pairing_placeholders?] + persistent + leftovers (oldest-first) +
    # [user_message]``. The pairing-placeholder ``ToolMessage``s
    # synthesized by the D1 entry-seam guard (T6) ride a DIFFERENT seam
    # — they are prepended at position 0 by
    # :func:`_heal_poisoned_checkpoint_tail` AFTER this helper returns,
    # so they precede the persistent block in the final list. Empty /
    # None ``prepended_msgs`` produces byte-identical pre-T5 output for
    # the three call sites that do not pass it.
    prepended = list(prepended_msgs or [])
    return {"messages": persistent + prepended + [user_message]}


def _get_message_event_type(msg: dict) -> str:
    """Determine event type based on message content.

    Args:
        msg: Serialized message dict

    Returns:
        Event type string: "user_message" | "assistant_message" | "thinking"
            | "tool_call" | "tool_result"
    """
    if msg.get("role") == "user":
        return "user_message"
    if msg.get("role") == "tool":
        return "tool_result"
    if msg.get("tool_calls"):
        return "tool_call"
    if msg.get("thinking") or msg.get("thinking_extracted"):
        return "thinking"
    return "assistant_message"


def _compute_message_content_hash(msg: dict) -> str:
    """Compute a hash of the key content fields for deduplication.

    Args:
        msg: Serialized message dict

    Returns:
        A string hash representing the message content
    """
    import hashlib

    # Key fields that matter for content comparison
    content_parts = {
        "content": msg.get("content"),
        "tool_calls": msg.get("tool_calls"),
        "role": msg.get("role"),
    }
    # Normalize: sort keys and remove None values for consistent hashing
    content_str = json.dumps(content_parts, sort_keys=True, default=str)
    return hashlib.md5(content_str.encode()).hexdigest()[:16]


def _ensure_work_id_fail_closed(
    work_id: str | None,
    work_id_required: bool,
) -> str:
    """Fail-closed ``work_id`` guard (Fix A, constitution Phase 0).

    Pure decision extracted from ``_prepare_enqueued_message`` so the
    contract is directly unit-testable without a DB session
    (``tests/unit/services/test_linkage_contract_fail_closed.py``).

    Behaviour (exactly the pre-extraction semantics):

    * ``work_id`` provided → returned unchanged (the caller-supplied
      linkage wins, job-driven or not).
    * ``work_id_required=True`` and ``work_id is None`` → raise
      :class:`LinkageContractError` instead of auto-minting — a fresh
      UUID on the job-driven path would re-key the Task and break
      Pattern-f1 ``get_by_work_id`` recovery lookups (the 2026-08-31
      f1-misfire incident).
    * ``work_id_required=False`` and ``work_id is None`` → return a
      freshly minted UUID (the internal self-mint path: agent-to-agent
      ``send_message``, cascade-resume, child reports — no JobItem).
    """
    if work_id is not None:
        return work_id
    if work_id_required:
        # This fail-closed ``work_id`` guard fires BEFORE any DB write:
        # no row (and no Task) exists yet, so there is nothing to roll
        # back. A result-mismatch raise is necessarily post-enqueue and
        # post-commit.
        raise LinkageContractError(
            source="_prepare_enqueued_message",
            expected_job_id="",
            actual_job_id="",
            omission=True,
        )
    return str(uuid.uuid4())


class _PreparedEnqueueContext(NamedTuple):
    """Result of `_prepare_enqueued_message` shared prelude.

    Carries the values callers need to perform their path-specific dispatch
    (after D13: unified — WorkerPool Task row + notify, no JobQueue branch).
    """
    message_id: str
    msg_type: str
    status_changed_to_running: bool
    is_idle_to_running: bool
    instance_agent_id: str | None
    previous_status: str | None
    # D13: The Task row is always created in the same transaction as the
    # MessageQueue row. ``task_id`` is its primary key (int | None) — None
    # only if the task insert failed for an unrecoverable reason (callers
    # treat None as "no resolvable work_id available"). The HTTP route
    # discards ``job_id``; the ``job_continue`` tool uses it as
    # ``new_job_id`` (the resolution path goes through
    # ``work_resolver.resolve_work`` against ``task`` and
    # ``job_queue_items`` — see ``enqueue_message``).
    task_id: int | None
    # Virtual Job Management Surface (Phase 1, Batch 3,
    # 2026-06-27). The stable cross-system ``work_id`` (UUID4 string)
    # minted at Task row creation. This is the truthful handle for the
    # virtual job resolver — callers pass it back to ``GET /work/{id}``
    # and ``work_resolver.resolve_work`` looks it up uniformly across
    # ``task`` and ``job_queue_items``. Supersedes ``task_id`` as the
    # ``AsyncMessageResult.job_id`` payload (see
    # ``enqueue_message``); ``task_id`` is retained for callers that
    # still want the int PK (currently nobody does, but it stays in the
    # NamedTuple for the existing test surface). ``None`` only when
    # the Task insert itself failed (mirrors ``task_id``).
    work_id: str | None
    # Defer Queue marker (Phase 3 Part B1, 2026-06-27,
    # feature/virtual-job-management-surface). Mirrors
    # ``Task.is_deferred`` at row-creation time. The orchestrator
    # passes ``is_deferred`` into ``enqueue_message`` /
    # ``_prepare_enqueued_message``; the value is stamped onto the new
    # Task row and surfaced here so callers (and the eventual defer
    # queue gate) can read it without re-querying the DB. Always False
    # for the default (non-defer) path — every existing caller that
    # does not pass ``is_deferred`` is unaffected.
    is_deferred: bool
    # 7d4a3bd9 reviewer-flagged A1 (2026-09-26, stale-flag leak): True
    # when this enqueue is a fresh-episode revival (priority==1 +
    # HUMAN + prior terminal status). The caller threads this into
    # ``_build_graph_input`` so the new user message carries the
    # ``fresh_episode_attestation_reset`` sentinel and the
    # ``attestation_gate_node`` clears the SessionState channels on
    # the FIRST post-revival turn. Without this sentinel the channels
    # would leak from the prior episode via checkpoint and the v3
    # exhaustion composition gate would wrongly terminalize a
    # never-spoke arc on the new episode's first bound exhaustion.
    # NamedTuple requires defaults on trailing fields — kept here so
    # the fresh-episode flag rides at the tail.
    is_fresh_episode_user_message: bool = False
    # W1 (2026-10-24) — WHY no dispatch Task was confirmed (``None``
    # when the Task row WAS created). The two cases are distinct:
    # ``"deferred_pause_marker"`` (the Task was skipped — the target
    # was NOT woken) vs ``"task_id_refresh_failed"`` (the Task row
    # EXISTS but its id could not be read back — the target WILL be
    # woken). Threaded onto ``AsyncMessageResult.not_queued_reason``.
    not_queued_reason: str | None = None
    # Proposal B PR1 (mission-record anchor): the mission carrier —
    # keyword-only ``mission_id`` threaded from the commissioning lane
    # through the facade into this prelude (the Carrier-Threading
    # producer site). Carried here AND persisted on the MessageQueue
    # row's ``message_metadata`` JSONB under the reserved
    # ``__ens_mission_id__`` key (the CLAIM path re-reads it into
    # ``ProcessingContext.mission_id``; the entry tap stamps
    # ``message_metadata.mission_id`` at delivery). ``None`` = every
    # pre-PR1 caller (byte-identical).
    mission_id: str | None = None


class ActivityCallbackHandler(BaseCallbackHandler):
    """Callback to update message activity during LLM/graph execution.
    
    This ensures long-running tasks are not incorrectly marked as "stuck"
    by the worker pool health checks, as long as there's recent activity.
    """
    
    def __init__(self, queue_repository, message_id: str, update_interval_seconds: float = 5.0):
        """Initialize with message queue repository.
        
        Args:
            queue_repository: The message queue repository for activity updates.
            message_id: The message ID to update activity for.
            update_interval_seconds: Minimum seconds between activity updates.
        """
        self.queue_repository = queue_repository
        self.message_id = message_id
        self.update_interval = update_interval_seconds
        self._last_update = time.monotonic()
    
    def _maybe_update(self) -> None:
        """Throttled activity update to avoid excessive DB writes."""
        now = time.monotonic()
        if now - self._last_update >= self.update_interval:
            try:
                self.queue_repository.update_activity(self.message_id)
            except Exception as e:
                logger.warning(f"Failed to update activity for {self.message_id}: {e}")
            self._last_update = now
    
    def on_llm_start(self, serialized, prompts, **kwargs) -> None:
        self._maybe_update()
    
    def on_llm_new_token(self, token: str, **kwargs) -> None:
        self._maybe_update()
    
    def on_llm_end(self, response: Any, **kwargs) -> None:
        self._maybe_update()
    
    def on_tool_start(self, serialized, input_str, **kwargs) -> None:
        self._maybe_update()
    
    def on_tool_end(self, output: Any, **kwargs) -> None:
        self._maybe_update()
    
    def on_chain_start(self, serialized, inputs: Any, **kwargs) -> None:
        self._maybe_update()
    
    def on_chain_end(self, outputs: Any, **kwargs) -> None:
        self._maybe_update()


class CancellationCallbackHandler(BaseCallbackHandler):
    """Callback that checks for cancellation at key points during LLM execution."""
    
    def __init__(
        self, 
        cancellation_token: CancellationToken,
        check_interval_tokens: int = 10
    ):
        self._token = cancellation_token
        self._check_interval = check_interval_tokens
        self._token_count = 0
    
    def _check_cancellation(self) -> None:
        """Check for cancellation and raise if cancelled."""
        self._token.check()
    
    def on_llm_start(self, serialized, prompts: Any, **kwargs) -> None:
        """Check cancellation before LLM call."""
        self._check_cancellation()
    
    def on_llm_new_token(self, token: str, **kwargs) -> None:
        """Check cancellation periodically during streaming."""
        self._token_count += 1
        if self._token_count % self._check_interval == 0:
            self._check_cancellation()
    
    def on_tool_start(self, serialized, input_str: Any, **kwargs) -> None:
        """Check cancellation before tool execution."""
        self._check_cancellation()
    
    def on_chain_start(self, serialized, inputs: Any, **kwargs) -> None:
        """Check cancellation before chain step."""
        self._check_cancellation()


# ── TIER-A DE-DUP (row2-2a) — usage-path change detection ─────────────
#
# The context-usage snapshot counts the WHOLE history through tiktoken
# (``estimate_messages_tokens``) on every emit. The count may only be
# SKIPPED when it is PROVABLY unchanged, so the skip decision needs a
# cheap comparison of the estimator's INPUTS.
#
# ``estimate_messages_tokens`` (daemon/loader.py) reads exactly four
# fields per message — ``content``, ``tool_calls``, ``name`` and
# ``additional_kwargs`` — plus a fixed per-message overhead. Two message
# lists whose fingerprints are equal therefore cost the SAME number of
# tokens, so the recomputation can be skipped without changing the
# emitted value.
#
# The fingerprint snapshots mutable containers (lists / dicts) into
# immutable tuples: storing a live reference would hide an in-place
# mutation and let a stale count survive.


def _usage_fingerprint_value(value: Any, _depth: int = 0) -> Any:
    """Snapshot one estimator input into an immutable, comparable form."""
    if _depth > 6:
        return repr(value)
    if isinstance(value, dict):
        return (
            "d",
            tuple(
                (k, _usage_fingerprint_value(v, _depth + 1))
                for k, v in value.items()
            ),
        )
    if isinstance(value, (list, tuple)):
        return (
            "l",
            tuple(_usage_fingerprint_value(v, _depth + 1) for v in value),
        )
    if isinstance(value, (str, bytes, int, float, bool, type(None))):
        return value
    return repr(value)


def _usage_message_fingerprint(msg: Any) -> tuple:
    """Fingerprint of every field the token estimator reads for ``msg``."""
    return (
        _usage_fingerprint_value(getattr(msg, "content", "")),
        _usage_fingerprint_value(getattr(msg, "tool_calls", None)),
        getattr(msg, "name", None),
        _usage_fingerprint_value(getattr(msg, "additional_kwargs", None)),
    )


def _usage_messages_fingerprint(messages: list) -> tuple | None:
    """Fingerprint a whole message list (``None`` when it cannot be built)."""
    try:
        return tuple(_usage_message_fingerprint(m) for m in messages)
    except Exception:
        return None


#: The generation suffix every DEFERRED idempotency key carries
#: (``scheduler:{sid}:deferred[:{run_at}]:v{gen}``).  It is the
#: discriminator that separates the deferred twin from a direct slot
#: key — the direct slot's trailing segment is the run_at instant, never
#: a ``v{gen}`` token.  Used by ``is_scheduler_direct_slot_key`` so a
#: source_id slug that itself carries a ``slot`` segment cannot make a
#: deferred key look direct.
_DEFERRED_GENERATION_SUFFIX_RE = re.compile(r"^v\d+$")


def is_scheduler_direct_slot_key(key: str | None) -> bool:
    """R1/R3 (fix/post-outage-recovery b2): is this a DIRECT slot key?

    The direct fire's idempotency key is SLOT-STABLE and namespaced:
    ``scheduler:{source_id}:slot:{run_at_iso}``.  The DEFERRED twin is
    ``scheduler:{source_id}:deferred[:{run_at}]:v{gen}`` (DEC-18).

    The classification is SEGMENT-WISE — the key is split on ``:`` and the
    namespace markers are matched as whole SEGMENTS.  A substring test
    (``":slot:" in key``) is NOT safe: the ``source_id`` slug is opaque,
    so a slug that itself contains a ``slot`` segment would make a
    DEFERRED key look direct — and compensating a deferred delivery
    would break DEC-18's no-loss guarantee (the deferred path's
    terminal-bypass re-delivery is a DELIBERATE feature).

    The DEFERRED twin is therefore excluded FIRST: it is identified by
    its ``deferred`` namespace segment TOGETHER WITH the generation
    suffix (``v{gen}``) that every deferred key carries.  The exclusion
    wins even when the slug itself carries a ``slot`` segment.

    Returns ``False`` for anything that is not a scheduler direct-slot
    key (including non-scheduler callers, which keep their intentional
    terminal-fallback re-submit semantics).
    """
    if not isinstance(key, str):
        return False
    parts = key.split(":")
    if len(parts) < 4 or parts[0] != "scheduler":
        return False
    # The deferred twin is excluded FIRST — the generation suffix is the
    # discriminator (the direct slot's trailing segment is the run_at
    # instant, never a ``v{gen}`` token).
    if "deferred" in parts[1:] and _DEFERRED_GENERATION_SUFFIX_RE.match(parts[-1]):
        return False
    # A direct slot key carries a whole ``slot`` segment with the run_at
    # instant AFTER it (``parts[1:-1]`` — the trailing segment is the
    # instant itself).
    return "slot" in parts[1:-1]


def classify_dedup_outcome(
    *,
    supplied_key: str | None,
    returned_job: Any,
    local_job_id: str,
) -> tuple[bool, bool]:
    """F1(b) (fix/post-outage-recovery b2): classify the substrate's answer.

    Returns ``(genuine_dedup, fallback_masquerade)``.

    * ``genuine_dedup`` — the atomic claim returned the PRE-EXISTING
      winner (its ``job_id`` differs from the locally-minted UUID). The
      prelude pair (Task-B + MQ-B) is a phantom; the D4 compensation
      reconciles it. This is the pre-existing arm, unchanged.
    * ``fallback_masquerade`` — the caller supplied a key, the substrate
      LOGGED a key match, but the returned row carries the caller's own
      minted ``job_id`` with a REWRITTEN ``idempotency_key`` (the
      terminal/TTL fallback re-inserted under a synthetic suffix). THE
      ADJUDICATED ROOT CAUSE (wedge 6105e198): the pre-fix predicate
      (``returned.job_id != mint``) evaluated False on exactly this
      shape, so a logged dedup hit skipped the compensation and the
      phantom prelude wedged. The masquerade means "the key was already
      claimed by another row" — the caller must decide what that means
      (for the scheduler: at-most-once ⇒ compensate; for other callers
      the terminal-fallback re-submit is intentional and untouched).

    No key supplied ⇒ ``(False, False)`` — there is no dedup to detect
    (mocks with hardcoded job_ids must not trip the phantom branch).
    """
    if not supplied_key or returned_job is None:
        return (False, False)
    returned_job_id = getattr(returned_job, "job_id", None)
    if returned_job_id is not None and returned_job_id != local_job_id:
        return (True, False)
    returned_key = getattr(returned_job, "idempotency_key", None)
    if returned_key is not None and returned_key != supplied_key:
        return (False, True)
    return (False, False)


async def compensate_dedup_hit(
    *,
    task_repo: Any,
    queue_repository: Any,
    phantom_task_id: int | None,
    phantom_message_id: str | None,
    real_job_id: str,
    local_job_id: str,
    cancel_job_fn: Any = None,
    masquerade: bool = False,
) -> dict[str, Any]:
    """F1(b): reconcile the phantom prelude pair on a dedup-class hit.

    Extracted verbatim from ``enqueue_message_job``'s inline D4 block so
    BOTH arms (genuine dedup AND the terminal-fallback masquerade) route
    through ONE reconcile path (F4: the compensation kills phantom rows —
    it never claims, drives, or fabricates a turn).

    Arms:
      * ``masquerade=False`` (genuine): cancel the phantom Task-B via the
        D8 wrapper and delete the phantom MQ-B row; rebind the caller's
        ``job_id`` onto the REAL JobItem-A.
      * ``masquerade=True``: the substrate re-inserted a fresh fallback
        JobItem bound to the caller's mint. The phantom prelude is
        reconciled the same way, AND the orphan fallback JobItem is
        cancelled via ``cancel_job_fn`` (scheduler-scoped — see the call
        site: non-scheduler callers keep their intentional
        terminal-fallback re-submit semantics).

    Returns ``{"task_cancelled", "mq_deleted", "job_cancelled", "job_id"}``
    where ``job_id`` is the id the caller should treat as authoritative
    downstream (JobItem-A on the genuine arm, the cancelled fallback row's
    id on the masquerade arm — dead, loud, never silently re-used).
    """
    outcome: dict[str, Any] = {
        "task_cancelled": False,
        "mq_deleted": False,
        "job_cancelled": False,
        "job_id": real_job_id if not masquerade else local_job_id,
    }
    if masquerade:
        logger.warning(
            "enqueue_message_job: IDEMPOTENCY-KEY MASQUERADE — the substrate "
            "logged a key match but its terminal/TTL fallback re-inserted a "
            "fresh row carrying this call's mint (key rewritten). Treating "
            "the hit as a dedup: the phantom prelude is reconciled below and "
            "the orphan fallback JobItem is cancelled (scheduler-scoped "
            "at-most-once). mint=%s fallback_job=%s",
            str(local_job_id)[:8],
            str(real_job_id)[:8],
        )
    else:
        logger.info(
            "enqueue_message_job: idempotency-key dedup hit — "
            "phantom UUID-B=%s (Task-B=%s, MQ-B=%s) reconciled onto "
            "real JobItem-A=%s; compensating via cancel_task + "
            "MessageQueue.delete",
            str(local_job_id)[:8],
            phantom_task_id,
            str(phantom_message_id)[:8] if phantom_message_id else None,
            str(real_job_id)[:8],
        )

    # Cancel the phantom Task-B through the D8 wrapper — cancel_task is
    # safe on PENDING (zero-cost atomic flip), RUNNING (AbortTurn +
    # mirror reconciliation) and terminal rows (no-op).
    if task_repo is not None and phantom_task_id is not None:
        try:
            await asyncio.to_thread(
                task_repo.cancel_task,
                phantom_task_id,
                "dedup_compensation: enqueue_message_job "
                "idempotency-key collision; the prior execution's JobItem "
                "is the authoritative work.",
            )
            outcome["task_cancelled"] = True
        except Exception as cancel_err:
            logger.warning(
                f"enqueue_message_job: cancel_task failed for "
                f"phantom Task-B={phantom_task_id} on dedup hit "
                f"(will continue — MQ-B cleanup still proceeds): "
                f"{type(cancel_err).__name__}: {cancel_err}"
            )
    elif task_repo is None:
        logger.warning(
            "enqueue_message_job: manager._task_repo unavailable; "
            "skipping phantom Task-B cancel on dedup hit "
            f"(Task-B={phantom_task_id}). The prior JobItem remains "
            "authoritative — but WITHOUT this cancel, Task-B "
            "could still be claimed by the worker pool. Restoring "
            "the cancel path is the fix for the unavailable repo."
        )

    # Delete the phantom MessageQueue-B audit row.
    if queue_repository is not None and phantom_message_id:
        try:
            await asyncio.to_thread(
                queue_repository.delete,
                phantom_message_id,
            )
            outcome["mq_deleted"] = True
        except Exception as mq_delete_err:
            logger.warning(
                f"enqueue_message_job: orphan MQ-B delete failed on "
                f"dedup hit (continuing — stamping + return still "
                f"proceeds): {type(mq_delete_err).__name__}: "
                f"{mq_delete_err}"
            )

    # Masquerade arm only: dispose the orphan fallback JobItem (a fresh
    # row the substrate re-inserted that now has no driving Task). The
    # genuine arm has no phantom JobItem at all — its caller's INSERT
    # lost the claim, so there is nothing to cancel.
    if masquerade and cancel_job_fn is not None:
        try:
            # sched-fire-watch F1 (leader adjudication 2026-12-01 @
            # 06ea33c33): the fallback row's cancellation is NOT an
            # outcome — it is the disposal of a phantom re-insert that
            # carries OUR mint. Notifying its "cancelled" terminal event
            # would claim the creator's watch row (keyed on that SAME id
            # — the masquerade re-insert binds the caller's mint) and
            # revive the creator for a fire that never happened. Suppress
            # the notify on THIS arm only; the kwarg is passed ONLY when
            # the callable's signature accepts it, so existing test
            # doubles (and any other cancel callable) keep working.
            cancel_kwargs: dict[str, Any] = {}
            try:
                if (
                    "notify_watchers"
                    in inspect.signature(cancel_job_fn).parameters
                ):
                    cancel_kwargs["notify_watchers"] = False
            except (TypeError, ValueError):
                # A signature-unreadable callable — keep the callee's
                # default (True) rather than guessing.
                cancel_kwargs = {}
            cancelled = await cancel_job_fn(real_job_id, **cancel_kwargs)
            outcome["job_cancelled"] = bool(cancelled)
            if not cancelled:
                logger.warning(
                    "enqueue_message_job: masquerade fallback JobItem %s "
                    "could not be cancelled (non-cancellable state?) — "
                    "it remains QUEUED with no driving Task; the "
                    "taskless-enqueue guard / reconciler owns it",
                    str(real_job_id)[:8],
                )
        except Exception as job_cancel_err:
            logger.warning(
                "enqueue_message_job: masquerade fallback JobItem cancel "
                "failed for %s (continuing): %s: %s",
                str(real_job_id)[:8],
                type(job_cancel_err).__name__,
                job_cancel_err,
            )
    return outcome


class InstanceMessagingService:
    """Service for sending and processing messages to/from instances.
    
    Handles:
    - Direct message sending (send_message)
    - Message queuing (enqueue_message)
    - Message processing with tracking (_process_message_with_tracking)
    - Message history retrieval (get_messages)
    - Queue statistics (get_queue_stats)
    """

    def __init__(
        self,
        manager: "InstanceManager",
        cancellation_service: "CancellationService",
        child_reports_service: "ChildReportsService | None" = None,
        events_service: "EventPublisherService | None" = None,
    ):
        """Initialize the messaging service.
        
        Args:
            manager: The InstanceManager facade.
            cancellation_service: Service for cancellation handling.
            child_reports_service: Service for child completion reports.
            events_service: Service for lifecycle event publishing.
        """
        self._manager = manager
        self._cancellation_service = cancellation_service
        self._child_reports_service = child_reports_service
        self._events_service = events_service

        # ── COMPACTION NEVER-BLOCKED (Verdict A) — per-instance skip counter ──
        # The proactive trigger increments ``_consecutive_proactive_skips[iid]``
        # on each skip (status-reject OR non-quiescent) and resets it on a
        # successful engine invocation. When the counter reaches
        # ``config.compaction.proactive_escalate_after`` AND the message
        # count kept growing across the streak, an escalation metadata
        # entry is written to the instance row so the 95% pre-call hook
        # can lower its trigger from 0.95 -> 0.80 for this instance. The
        # counter is a RAM cache (cheap, O(1) per skip); the durable
        # artifact is the ``compaction_escalation_until`` field on the
        # instance row (read by ``_maybe_precall_compact_95``).
        #
        # Note: the counter is intentionally on the SERVICE instance,
        # not on the compactor — the proactive trigger is the
        # observable source of "N skips", and the compactor does not
        # know about proactive skip events. A daemon restart clears the
        # counter (acceptable; the durable escalation metadata is the
        # ground truth that survives restarts).
        self._consecutive_proactive_skips: dict[str, int] = {}
        # Track the LAST SEEN message count for the "context keeps
        # growing" check. RAM cache; reset on successful compaction.
        self._last_seen_message_count: dict[str, int] = {}
        # ── TIER-A DE-DUP (row2-2a) — usage-path history-token cache ──
        # ``instance_id -> (message_count, fingerprint, history_tokens)``.
        # The fingerprint covers every field the token estimator reads,
        # so an EQUAL fingerprint proves the history token count is
        # unchanged and the (expensive) whole-history count can be
        # skipped. The emitted value is unchanged — only the
        # recomputation of an unchanged value is skipped. RAM cache,
        # one entry per instance (mirrors the manager's
        # ``_last_context_usage`` lifetime).
        self._usage_history_cache: dict[str, tuple[int, tuple, int]] = {}

    @property
    def _config(self) -> "Config":
        """Access config through manager for test mockability."""
        return self._manager.config

    @property
    def _queue_repository(self) -> "MessageQueueRepository":
        """Access queue repository through manager for test mockability."""
        return self._manager._queue_repository

    @property
    def _project_repository(self) -> "SQLModelProjectRepository":
        """Access project repository through manager for test mockability."""
        return self._manager._project_repository

    @property
    def _prompt_cache(self) -> Any:
        """Access prompt cache through manager for test mockability."""
        return self._manager.prompt_cache

    @property
    def _llm_semaphore(self) -> asyncio.Semaphore:
        """Access LLM semaphore through manager for test mockability."""
        return self._manager._llm_semaphore

    @property
    def _compactor(self) -> "ContextCompactor | None":
        """Access compactor through manager for test mockability."""
        return self._manager._compactor

    @property
    def _checkpointer(self) -> "Any | None":
        """Access the underlying LangGraph checkpointer (saver) through manager.

        Phase 2 migration: the manager now stores a ``CheckpointerAdapter``;
        services that need the raw saver (``aget`` / ``alist``) reach it via
        ``raw_saver``. ``maintenance.py`` uses the adapter interface directly.

        Returns ``None`` if the checkpointer has not been initialized yet.
        """
        adapter = self._manager._checkpointer
        return adapter.raw_saver if adapter is not None else None

    def _resolve_agent_meta_from_row(self, instance_row: Any) -> Any | None:
        """Resolve the agent metadata for an instance row (best-effort).

        The canonical versioned-resolution path (``get_version`` →
        ``get_resolved`` fallback) shared by every messaging site that
        needs the agent's metadata — both the per-instance recursion
        limit (:meth:`_effective_recursion_limit`) and the streaming
        path's ``_messaging_agent_meta`` (context injection) resolve
        through here so the fallback logic lives in one place. Returns
        ``None`` on any failure (missing row, unknown agent_id,
        registry error) so callers fall back to safe defaults.

        ``get_registry`` is imported locally so tests that patch
        ``daemon.registry.get_registry`` (or the module-level binding)
        remain effective.

        Args:
            instance_row: An instance ORM row exposing ``agent_id`` and
                (optionally) ``agent_tag``. ``None`` → ``None``.

        Returns:
            The :class:`~daemon.registry.AgentMetadata`, or ``None``.
        """
        if instance_row is None:
            return None
        agent_id = getattr(instance_row, "agent_id", None)
        if not agent_id:
            return None
        try:
            from ..registry import get_registry
            registry = get_registry()
            return (
                registry.get_version(
                    agent_id, getattr(instance_row, "agent_tag", None)
                )
                or registry.get_resolved(agent_id)
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug(
                f"[Messaging] Failed to resolve agent_meta for "
                f"agent_id={agent_id!r}: {exc}"
            )
            return None

    def _resolve_recursion_limit_for_meta(self, agent_meta: Any | None) -> int:
        """Compute the effective LangGraph ``recursion_limit`` from agent metadata.

        Thin wrapper over :func:`daemon.registry.resolve_recursion_limit`
        so the ``resolve_recursion_limit`` import lives in exactly one
        messaging site (kept local for test-mockability parity with
        :meth:`_resolve_agent_meta_from_row`). Applies the agent's
        ``recursion_limit`` / ``recursion_limit_multiplier`` (declared in
        ``meta.json``) on top of the global
        ``limits.graph_recursion_limit`` so long-running working agents
        (e.g. worker, coder) get a larger step quota.

        Args:
            agent_meta: Pre-resolved agent metadata (may be ``None``).

        Returns:
            The effective recursion limit as a positive ``int``.
        """
        from ..registry import resolve_recursion_limit
        return resolve_recursion_limit(
            self._config.limits.graph_recursion_limit, agent_meta
        )

    def _resolve_turn_step_budget_for_meta(
        self,
        agent_meta: Any | None,
        *,
        ceiling: int,
        agent_class: str | None = None,
    ) -> int:
        """Compute the effective per-turn graph-step budget from agent metadata.

        Thin wrapper over :func:`daemon.registry.resolve_turn_step_budget`
        so the ``resolve_turn_step_budget`` import lives in exactly one
        messaging site (kept local for test-mockability parity with
        :meth:`_resolve_agent_meta_from_row`). Applies the agent's
        ``turn_step_budget`` / ``turn_step_budget_multiplier`` and the
        operator's per-class table
        (``limits.turn_step_budget_by_agent``) on top of the global
        ``limits.turn_step_budget`` base, clamped below ``ceiling``.

        Args:
            agent_meta: Pre-resolved agent metadata (may be ``None``).
            ceiling: The effective recursion limit for this run.
            agent_class: Optional agent-class label (registry composite
                key) used for the class table and the clamp WARN.

        Returns:
            The effective per-turn step budget as a non-negative ``int``.
        """
        from ..registry import resolve_turn_step_budget

        return resolve_turn_step_budget(
            self._config.limits.turn_step_budget,
            agent_meta,
            ceiling=ceiling,
            class_budgets=self._config.limits.turn_step_budget_by_agent,
            agent_class=agent_class,
        )

    def _effective_recursion_limit(self, instance_row: Any) -> int:
        """Compute the per-instance LangGraph ``recursion_limit``.

        Convenience composition: resolve the agent metadata from the
        instance row, then apply the per-agent override / multiplier.
        Use :meth:`_resolve_recursion_limit_for_meta` directly when the
        metadata is already resolved (e.g. the streaming path's
        ``_messaging_agent_meta``) to avoid re-resolution.

        Args:
            instance_row: The instance ORM row used to resolve the
                agent metadata (may be ``None``).

        Returns:
            The effective recursion limit as a positive ``int``.
        """
        return self._resolve_recursion_limit_for_meta(
            self._resolve_agent_meta_from_row(instance_row)
        )

    async def _get_system_prompt_tokens(self, instance_id: str) -> int:
        """Get the cached system prompt token count for an instance's agent.

        Async because the underlying ``_instance_repository.get`` is a sync
        SQLAlchemy call that, under SQLite WAL write contention, can block
        the event loop. We offload it to a worker thread via
        ``asyncio.to_thread`` (see deadlock analysis in experience docs).

        kg1-estimate — the failure is no longer SILENT. It used to be a
        bare ``except Exception: return 0`` with no log line at all; the
        0 it returns under-counts the engine's threshold numerator (the
        80 % gate), so a silent 0 could make that gate fire LATE. The
        failure is now a WARNING (first detection per instance, so a
        sustained DB hiccup cannot flood the log).

        The VALUE stays 0 — a NAMED EXCLUSION: a conservative bound is NOT
        derivable here. What the lookup resolves IS the prompt text; with
        no text there is nothing to bound (and the system prompt is a
        per-agent CONSTANT, not the unbounded growth term — the history is
        what the conservative bound covers). The conservative fallback for
        this site needs a last-known-value cache: NAMED for a follow-up
        lane, not closed here.
        """
        try:
            meta = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
            if not meta:
                return 0
            # Get cached token count from prompt cache using agent_id + mcp_tool_names.
            # Phase A T7: thread ``meta.agent_tag`` as version_tag so the
            # per-tag key (``developer[v2]``) is read — today's drop is a
            # known bug; the fix closes it (F9 / decisions.md R10). The
            # cache.get signature accepts ``None`` for backward compat
            # with D15 callers that haven't been migrated yet.
            mcp_tool_names = meta.instance_metadata.get("mcp_tool_names")
            version_tag = getattr(meta, "agent_tag", None)
            cached = self._prompt_cache.get(meta.agent_id, mcp_tool_names, version_tag=version_tag)
            if cached is not None:
                _, token_count = cached
                return token_count
            return 0
        except Exception as exc:
            # LOUD (kg1-estimate): first detection per instance.
            failures = getattr(self, "_prompt_token_lookup_failures", None)
            if failures is None:
                failures = set()
                self._prompt_token_lookup_failures = failures
            if instance_id not in failures:
                failures.add(instance_id)
                logger.warning(
                    "[context-usage] system-prompt token lookup FAILED for "
                    "%s...: %s — serving 0 system-prompt tokens (the prompt "
                    "text is unavailable; the engine's threshold numerator "
                    "under-counts on this path)",
                    instance_id[:8],
                    type(exc).__name__,
                )
            return 0

    async def _compute_context_usage(
        self,
        instance_id: str,
        messages: list,
        history_tokens: int | None = None,
    ) -> tuple[int, int, str] | None:
        """Compute the current context usage snapshot for an instance.

        Returns (tokens, context_window, model_name). The token count is
        history tokens + cached system prompt tokens so it matches what
        ``_maybe_compact_context`` measures internally.

        A PAYLOAD-SIDE FAILURE NEVER returns ``None`` (kg1-estimate): it
        returns a CONSERVATIVE snapshot (an OVER-estimate of the token
        count) and logs a WARNING. ``None`` used to mean "no snapshot at
        all" — which SILENTLY DISABLED the consumer's gate (nothing could
        act on a snapshot that does not exist) while the failure was
        visible only at DEBUG. The ``| None`` in the signature is kept so
        the callers that check for it stay correct — it now means only
        "the model/window could not be resolved", and that failure is
        LOUD too (there is no denominator, so no snapshot can exist).

        Async because it calls the async ``_get_system_prompt_tokens`` which
        offloads the sync SQLAlchemy ``_instance_repository.get`` to a worker
        thread (see deadlock analysis in experience docs).

        Args:
            instance_id: The instance to compute usage for.
            messages: The current message list (LangChain BaseMessage objects
                or dicts). Empty/None is fine — we still return a snapshot.
            history_tokens: Pre-computed history token count. When
                provided, the (expensive) whole-history count is SKIPPED —
                the caller guarantees the value is the count of
                ``messages`` (TIER-A de-dup cache). ``None`` (the
                default) ⇒ the count is computed here.
        """
        try:
            model_name = self._config.llm.model or ""
            context_window = get_model_context_limit(model_name, self._config.compaction)
        except Exception as e:
            # The MODEL/WINDOW could not be resolved. There is no
            # denominator, so NO gate can act on a usage snapshot (a 0 %
            # snapshot would be a lie) — the emit is skipped. The failure
            # is still LOUD: kg1-estimate closed the DEBUG-only swallow
            # (a silent skip of the whole usage path).
            logger.warning(
                "[context-usage] model/window resolution FAILED for %s...: %s "
                "— no usage snapshot (there is no window to measure "
                "against); the emit is skipped",
                instance_id[:8],
                type(e).__name__,
            )
            return None
        try:
            if history_tokens is None:
                from .loop_offload import offload_call, offload_enabled

                if not offload_enabled():
                    history_tokens = estimate_messages_tokens(messages or [])
                else:
                    outcome = await offload_call(
                        lambda: estimate_messages_tokens(messages or [])
                    )
                    if not outcome.ok:
                        logger.warning(
                            "[context-usage] usage computation FAILED for %s...: %s — "
                            "serving a CONSERVATIVE snapshot (an OVER-estimate) so "
                            "the gate can act",
                            instance_id[:8],
                            outcome.reason,
                        )
                        return self._conservative_context_usage(
                            messages, None, model_name, context_window
                        )
                    history_tokens = int(outcome.value)
            system_prompt_tokens = await self._get_system_prompt_tokens(instance_id)
            return history_tokens + system_prompt_tokens, context_window, model_name
        except Exception as e:
            # kg1-estimate — the SWALLOW is CLOSED. This used to log at
            # DEBUG and return ``None``: a failed usage computation
            # produced NO snapshot, so the consumer's gate had NOTHING to
            # act on (a silently disabled gate), and the failure was
            # visible only at DEBUG. The failure is now LOUD (WARNING) and
            # the value served is CONSERVATIVE (an OVER-estimate), so the
            # gate can act in the safe direction — fire early, never late.
            logger.warning(
                "[context-usage] usage computation FAILED for %s...: %s — "
                "serving a CONSERVATIVE snapshot (an OVER-estimate) so the "
                "gate can act",
                instance_id[:8],
                type(e).__name__,
            )
            return self._conservative_context_usage(
                messages, history_tokens, model_name, context_window
            )

    def _conservative_context_usage(
        self,
        messages: list,
        history_tokens: int | None = None,
        model_name: str = "",
        context_window: int = 0,
    ) -> tuple[int, int, str]:
        """A CONSERVATIVE context-usage snapshot (never a silent ``None``).

        The fallback for a failed usage computation. The token count is an
        OVER-estimate — never an under-estimate — so every consumer that
        acts on the usage (the percent meter, the threshold gates) acts in
        the SAFE direction: it fires EARLY, never late, and never
        "not at all".

        * ``history_tokens`` — when the caller already produced a history
          count, that count is used as-is (it is the EXACT value). When it
          is ``None`` (the count itself failed), the conservative byte
          bound of the message list takes its place.
        * ``model_name`` / ``context_window`` — the RESOLVED model window
          (the window is a MODEL property: it does not depend on the
          payload, so it survives a payload-side failure). The caller
          resolves them first and passes them in — a window that could not
          be resolved at all is handled by the caller (no denominator ⇒
          no snapshot ⇒ the emit is skipped, loudly).

        The SYSTEM-PROMPT contribution is deliberately NOT inflated here:
        the system prompt is a per-agent CONSTANT (the same text every
        turn), while the HISTORY is the unbounded term — so bounding the
        history is what keeps the gate honest.
        """
        if history_tokens is None:
            history_tokens = _conservative_history_token_bound(messages or [])
        return history_tokens, context_window, model_name



    async def _usage_history_tokens(self, instance_id: str, messages: list) -> int:
        """History token count, with a cheap "did anything change?" gate.

        TIER-A DE-DUP (row2-2a) — the whole-history count is the
        expensive part of the usage path, and it is recomputed on EVERY
        emit (every node update of a turn, and every SSE connect). It may
        only be skipped when it is PROVABLY unchanged, so the skip
        decision uses a cheap comparison of the estimator's inputs:

        1. the MESSAGE COUNT (the same cheap proxy the pre-call
           estimator-refresh gate uses) — a differing count means the
           history changed, so the count is taken;
        2. the FINGERPRINT of every field the estimator reads — an equal
           fingerprint proves the inputs are equal, hence the count is
           equal, hence the emitted value is unchanged.

        CLOSED SWALLOW (kg1-estimate) — a failed count is NOT silent. It
        used to return ``None``, which meant ``usage=None``: no snapshot
        reached the consumer at all, so the 80 % / 95 % gates could NEVER
        fire (the failure was invisible exactly when the history was too
        big). The failure is now LOUD (a WARNING) and the value served is
        the CONSERVATIVE byte bound (an OVER-estimate, never an
        under-estimate), so the gate can act — early, never late, never
        not at all. This method therefore NEVER returns ``None``.

        F3 FINGERPRINT RULE (row2-fix2a) — the fingerprint is taken
        BEFORE the count on every path, and re-read AFTER the count. The
        pre-count fingerprint and the count describe DIFFERENT states
        when the history mutates inside the count window — pairing a NEW
        fingerprint with an OLD count (or the reverse) would let a later
        equal-fingerprint skip serve a count that does not belong to that
        fingerprint. On a mismatch the cache WRITE is DISCARDED (the next
        cycle recomputes); the EMITTED value is unchanged.

        OFF-LOAD SNAPSHOT (kg1-fix2) — on the off-load path the count
        runs in a WORKER THREAD, and the message list is one the
        event-loop thread may mutate. The count therefore runs over a
        SHALLOW SNAPSHOT of the list taken ON THE EVENT-LOOP THREAD, and
        the pre-count fingerprint is computed over that SAME snapshot, so
        the fingerprint and the count describe the SAME content. A list
        mutated inside the count window can no longer yield a count that
        belongs to no fingerprint — the TORN count is gone. The post-count
        re-read still runs against the LIVE list (a history that moved
        under the count discards the cache write) and against the snapshot
        (counted content that moved under the counter discards it too).
        The NON-off-load path counts the LIVE list: it is synchronous on
        the loop thread, so it cannot be torn.
        """
        # Normalize to a list. The hot path hands over the very same list
        # object every time, so NO copy is made HERE — the copy that
        # matters is taken on the OFF-LOAD path below, where the count
        # runs in a WORKER THREAD: the worker must not observe a list the
        # event-loop thread may mutate, so there the list is copied. That
        # copy is SHALLOW — the list MEMBERSHIP is frozen, the message
        # objects themselves are shared.
        msgs = messages if isinstance(messages, list) else list(messages or [])
        count = len(msgs)
        cache = getattr(self, "_usage_history_cache", None)
        if cache is None:
            cache = {}
            self._usage_history_cache = cache
        cached = cache.get(instance_id)
        fingerprint = _usage_messages_fingerprint(msgs)
        if cached is not None and cached[0] == count:
            if fingerprint is not None and fingerprint == cached[1]:
                return cached[2]
        from .loop_offload import offload_call, offload_enabled
        if not offload_enabled():
            # NO off-load: the count runs SYNCHRONOUSLY on the loop
            # thread, so it cannot be torn — it reads the LIVE list.
            try:
                tokens = estimate_messages_tokens(msgs)
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "[context-usage] history token count FAILED for %s...: %s — "
                    "serving the conservative byte bound (an OVER-estimate)",
                    instance_id[:8],
                    type(e).__name__,
                )
                return _conservative_history_token_bound(msgs)
            if fingerprint is not None:
                if _usage_messages_fingerprint(msgs) == fingerprint:
                    cache[instance_id] = (count, fingerprint, tokens)
            return tokens
        # OFF-LOAD PATH — the count runs in a WORKER THREAD, which must
        # not read a list the event-loop thread may mutate. Take a
        # SHALLOW SNAPSHOT of the list HERE (on the event-loop thread)
        # and count the SNAPSHOT, so the count always describes ONE
        # definite content — the snapshot's — and never a half-mutated
        # list. The pre-count fingerprint is computed over that SAME
        # snapshot, so the fingerprint and the count describe the SAME
        # content.
        snapshot = list(msgs)
        snapshot_fingerprint = _usage_messages_fingerprint(snapshot)
        outcome = await offload_call(lambda: estimate_messages_tokens(snapshot))
        if not outcome.ok:
            logger.warning(
                "[context-usage] history token count FAILED for %s...: %s — "
                "serving the conservative byte bound (an OVER-estimate)",
                instance_id[:8],
                outcome.reason,
            )
            return _conservative_history_token_bound(msgs)
        tokens = int(outcome.value)
        # F3 MIRROR — re-read the fingerprint AFTER the count. The
        # pre-count fingerprint and the count describe DIFFERENT states
        # when the history mutates inside the count window — caching that
        # pair would let a later equal-fingerprint skip serve a count that
        # does not belong to that fingerprint. Two re-reads, because two
        # things can move under the count: the LIVE list (the history
        # changed) and the SNAPSHOT (the counted content changed). On any
        # mismatch the write is DISCARDED (the next cycle recomputes); the
        # EMITTED value is unchanged.
        if snapshot_fingerprint is not None:
            if (
                _usage_messages_fingerprint(msgs) == snapshot_fingerprint
                and _usage_messages_fingerprint(snapshot) == snapshot_fingerprint
            ):
                cache[instance_id] = (len(snapshot), snapshot_fingerprint, tokens)
        return tokens

    async def _emit_context_usage(
        self,
        instance_id: str,
        messages: list,
        force: bool = False,
    ) -> None:
        """Compute and broadcast a context_usage event, suppressing duplicates.

        Compares against the last snapshot broadcast for this instance; if
        the token count is unchanged, the call is a no-op so the SSE
        stream isn't polluted with redundant updates. The check is per-
        process; an instance with N active SSE connections pays the cost
        once per call regardless of N.

        Pass ``force=True`` to skip the dedup check — used by the SSE
        connect handler so the first event for a freshly connected
        client always gets through, even if the instance was recently
        snapshotted for another client.

        Args:
            instance_id: The instance to snapshot.
            messages: The current message list.
            force: If True, skip the dedup check and always broadcast.
        """
        # TIER-A DE-DUP (row2-2a) — the cheap "did the history change?"
        # comparison runs BEFORE the whole-history token count, so an
        # unchanged history skips the count entirely (both the per-node
        # emit and the force=True SSE-connect path). The EMITTED value
        # is unchanged — only the recomputation of an unchanged value is
        # skipped.
        history_tokens = await self._usage_history_tokens(instance_id, messages)
        if history_tokens is None:
            return
        snapshot = await self._compute_context_usage(
            instance_id,
            messages,
            history_tokens=history_tokens,
        )
        if snapshot is None:
            return
        tokens, context_window, model_name = snapshot

        if not force:
            last = self._manager._last_context_usage.get(instance_id)
            # Suppress if the token count hasn't moved (typical while a long
            # assistant response is streaming one token at a time — only the
            # final value changes). 1-token jitter is ignored.
            if last is not None and abs(last - tokens) < 1 and tokens > 0:
                return
        self._manager._last_context_usage[instance_id] = tokens

        try:
            await self._manager._live_hub.stream_context_usage(
                instance_id=instance_id,
                tokens=tokens,
                context_window=context_window,
                model_name=model_name,
            )
        except Exception as e:
            logger.debug(f"Failed to broadcast context usage for {instance_id[:8]}...: {e}")

    async def emit_context_usage_for_instance(self, instance_id: str) -> None:
        """Public wrapper: load current state messages and emit context usage.

        Used by the SSE connect handler to populate the FE indicator
        immediately on connect, before any user interaction. Any failure
        is logged at debug level and swallowed so a transient checkpointer
        hiccup never breaks the SSE connection.

        Reads raw LangGraph state messages directly from the checkpoint,
        matching the SSE path (``all_state_messages`` in the astream loop).
        Going through ``get_messages`` would route messages through
        ``serialize_message`` and ``get_instance_messages``, which (a) skip
        ``ToolMessage`` entries entirely, (b) strip thinking content, and
        (c) rewrite tool-call arg keys from ``args`` to ``arguments``,
        producing an inflated-by-omission or otherwise incorrect token
        count on initial page load. Passing raw ``BaseMessage`` objects
        straight to ``estimate_messages_tokens`` keeps the snapshot in sync
        with what the SSE update path computes.
        """
        # Verify instance exists first so a missing instance returns
        # silently without poking the checkpointer.
        try:
            await self._manager.get_instance(instance_id)
        except Exception as e:
            logger.debug(
                f"emit_context_usage_for_instance: instance lookup failed for "
                f"{instance_id[:8]}...: {e}"
            )
            return

        # The service-level ``_checkpointer`` property already unwraps a
        # ``CheckpointerAdapter`` to its raw saver (see the property below)
        # so SQLite and PostgreSQL backends are both supported without any
        # extra plumbing here.
        saver = self._checkpointer
        if saver is None:
            return

        try:
            config = {"configurable": {"thread_id": instance_id}}
            state = await saver.aget(config)
            if state is None:
                await self._emit_context_usage(instance_id, [], force=True)
                return
            channel_values = state.get("channel_values", {}) or {}
            messages = channel_values.get("messages", []) or []
        except Exception as e:
            logger.debug(
                f"emit_context_usage_for_instance: raw checkpoint read failed for "
                f"{instance_id[:8]}...: {e}"
            )
            return

        await self._emit_context_usage(instance_id, messages, force=True)

    async def _maybe_compact_context(
        self,
        instance_id: str,
        graph: "CompiledStateGraph",
        config: dict[str, Any],
    ) -> None:
        """Conditionally compact instance context if threshold is exceeded.

        Phase 1 (proactive-compaction-fix): unified with ``/compact``
        at the lower layer (status gate + shared Variant-A persist
        seam). The function flow is now:

        1. **Kill-switch** — ``compaction.proactive_enabled`` (env
           ``ENSEMBLE_PROACTIVE_COMPACTION``, default ON). OFF =
           byte-identical behavior to the pre-Phase-1 path: skip
           the whole gate, return.
        2. **STATUS gate** — skip at INFO if instance status ∈
           ``COMPACT_REJECT_STATUSES`` (terminated/error/failed),
           imported from :mod:`daemon.services.command_dispatcher`.
           ONE frozenset, THREE importers (T6 anti-drift). The
           canonical ``TERMINAL_INSTANCE_STATUSES`` stays untouched
           (sibling-frozenset convention).
        3. **SHAPE gate (inverted polarity)** — skip at INFO if the
           checkpoint is NOT quiescent (``state.next != ()``). The
           pre-dispatch checkpoint is quiescent-shaped by
           construction; at pre-dispatch the quiescent shape is the
           REQUIRED precondition for compaction, NOT a rejection.
           The OLD code skipped on the inverted polarity — every
           quiescent checkpoint was rejected, so the gate never
           fired. Pinning the inversion at the call site.
        4. **Engine invocation** — ``compactor.compact_state(context,
           force=False)``; proactive respects the dedup + recency
           floors, unlike the command's ``force=True``. Anti-refire
           stamp-only results (empty ``replacement_messages``) flow
           through the shared seam and persist ONLY ``compacted_at``.
        5. **Persist via shared seam** —
           :func:`daemon.services._compaction_persist_seam.persist_compaction_result`
           with ``mid_turn=False`` (Variant A — two
           ``aupdate_state`` calls WITHOUT ``as_node``) and
           ``abort_policy="fail_open"`` (proactive never raises).
        6. **Message tap** — the proactive-only
           ``MessageTapSlot`` (``SOURCE_COMPACTION_MESSAGING``) fires
           AFTER the seam returns so the tap coverage is complete
           across both entry points (messaging + reactive).

        P2 (proactive-compaction-fix): the call site in
        ``_process_message_with_tracking`` is UNCONDITIONAL — the
        pre-P2 ``if not is_retry:`` blanket skip (WARN-5) is removed,
        so resume-mode dispatches (cascade-resume ``waiting_children``
        wake via the manager resume lane, pause-resume,
        revive-on-send) also reach this gate. This gate chain is the
        SOLE arbiter of skip/proceed on every lane. The watchover
        graph-restart fallback lane (``watchover_service`` /
        ``task_processor`` enqueue without ``resume_mode``) arrives
        ``is_retry=False`` and is unchanged.
        """
        # 0. Kill-switch — flag default ON; OFF = no-op (skip the
        # whole gate, return silently). Pre-Phase-1 there was no gate
        # at all, so OFF is outcome-equivalent to that pre-Phase-1
        # state — the gate is simply never evaluated.
        if not getattr(self._config.compaction, "proactive_enabled", True):
            # Escalation-counters do NOT count kill-switch skips as
            # "N consecutive skips" — the operator disabled the
            # trigger, the growth pattern is irrelevant.
            return

        if self._compactor is None:
            return

        # 0b. STATUS gate — share the canonical frozenset with
        # ``/compact`` so the two gates can never drift apart. The
        # proactive site reads the live status (best-effort, never
        # raises — a transient DB hiccup falls through to the
        # shape gate below).
        try:
            instance = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
        except Exception as e:
            logger.debug(
                f"[Compaction] instance status lookup failed for "
                f"{instance_id[:8]}...: {e} — falling through to "
                f"shape gate"
            )
            instance = None
        if instance is not None:
            instance_status = (
                getattr(instance, "status", None) or ""
            ).strip().lower()
            from .command_dispatcher import COMPACT_REJECT_STATUSES
            if instance_status in COMPACT_REJECT_STATUSES:
                logger.info(
                    "[Compaction] skipping proactive on terminal-"
                    "status instance=%s (status=%s)",
                    instance_id[:8], instance_status,
                )
                # COMPACTION NEVER-BLOCKED (Verdict A) — escalation
                # counter increment on status-reject skip (one of the
                # three counted skip reasons). No message count is
                # passed (status-reject is a pre-state check); the
                # counter persists across skips but the threshold
                # alone gates escalation (growth is unknown here).
                self._record_proactive_skip(instance_id)
                return

        try:
            # Get current state
            state = await graph.aget_state(config)
            if not state:
                # Treat as a skip (no state to compact against).
                self._record_proactive_skip(instance_id)
                return

            # 1. SHAPE gate (inverted polarity) — quiescent
            # checkpoint is the required precondition. The OLD
            # polarity skipped on the quiescent shape and
            # therefore never fired (L1 root cause).
            #
            # Cycle 2 (review suggestion 2) — local alias
            # ``_is_quiescent_shape`` for the shared helper. The
            # helper's name (``_is_terminal_checkpoint``) describes
            # the executor's use case (post-turn quiescent ==
            # completed terminal). At THIS call site the
            # semantics are inverted: the function returns True
            # on a quiescent shape (the proceed condition), NOT
            # on a terminal state. The alias expresses intent at
            # the read site so a future maintainer reading
            # ``if not _is_quiescent_shape(state): return`` sees
            # "skip if NOT quiescent" rather than parsing the
            # helper's name + the negative. The shared helper is
            # unchanged — its other consumers
            # (``compact_executor`` and the executor's
            # ``_is_terminal_checkpoint`` import) keep the
            # original name.
            _is_quiescent_shape = _is_terminal_checkpoint
            if not _is_quiescent_shape(state):
                logger.info(
                    "[Compaction] skipping proactive on non-quiescent "
                    "checkpoint for instance=%s (next=%s)",
                    instance_id[:8], getattr(state, "next", None),
                )
                # COMPACTION NEVER-BLOCKED (Verdict A) — escalation
                # counter increment on non-quiescent shape skip.
                # F2 FIX: pass the current message count so the
                # growth check can compare against the baseline.
                # Non-growing streaks reset the counter rather
                # than escalate (matches the docstring promise).
                _skip_messages = state.values.get("messages", []) or []
                self._record_proactive_skip(
                    instance_id,
                    current_message_count=len(_skip_messages),
                )
                return

            messages = state.values.get('messages', [])
            system_prompt_tokens = await self._get_system_prompt_tokens(instance_id)
            last_compacted_at = state.values.get('compacted_at')

            # COMPACTION NEVER-BLOCKED (Verdict A) — record the
            # baseline message count for the growth check on the
            # next streak. A "successful" engine call resets the
            # counter (see ``_clear_proactive_escalation`` call after
            # the engine invocation below); this baseline is what
            # the next streak's growth check compares against.
            self._last_seen_message_count[instance_id] = len(messages)
            
            # Build compaction context
            # F1 fix (2026-09-01) — pre-stamp the first-appearance
            # ``{msg_id: iso_ts}`` map so the SECTION DETAIL
            # conversation-time clause renders in the doc (architect
            # §4). F2 fix (2026-09-01) — pass ``instance_id`` so the
            # doc id is ``compaction-global-{iid}-{seq}`` (not
            # ``compaction-global--{seq}``) and seq is per-instance.
            from ..compaction import _extract_msg_timestamps
            context = CompactionContext(
                messages=messages,
                system_prompt_tokens=system_prompt_tokens,
                model_name=self._config.llm.model,
                config=self._config.compaction,
                llm_config={
                    "base_url": self._config.llm.base_url,
                    "api_key": self._config.llm.api_key,
                    "model": self._config.llm.model,
                    "model_vision": self._config.llm.model_vision,
                    "temperature": self._config.llm.temperature,
                    "request_timeout": self._config.llm.request_timeout,
                    # Proxy-buffering header opt-out — consumed by the
                    # compactor's ``default_headers`` site and stripped
                    # again by ``clean_llm_config`` (same pattern as
                    # ``base_url_backup``).
                    "buffer_response_header": self._config.llm.buffer_response_header,
                },
                last_compacted_at=last_compacted_at,
                instance_id=instance_id,
                msg_timestamps=_extract_msg_timestamps(messages),
            )

            # Compact state
            result = await self._compactor.compact_state(context)

            if result is None:
                return

            messages_before = len(messages)
            messages_after = len(result.replacement_messages)
            tokens_before = result.tokens_before
            tokens_saved = result.tokens_saved

            # Observability — rate-limited WARN at ≥90% of threshold
            # (proactive-only) when the engine stamped a real
            # compaction (not an anti-refire no-op). The injected-
            # dominate / min_messages skip paths log their own INFO
            # from inside the engine; the proactive site does not
            # double-log.
            try:
                context_window_for_warn = self._compactor._trigger_window(context)
                threshold_for_warn = int(
                    context_window_for_warn * context.config.threshold
                )
                if (
                    threshold_for_warn > 0
                    and result.replacement_messages
                    and tokens_before >= 0.90 * threshold_for_warn
                ):
                    logger.warning(
                        "[Compaction] proactive gate fired near "
                        "ceiling: tokens=%d >= 90%% of threshold=%d "
                        "for instance=%s (compaction_type=%s)",
                        tokens_before,
                        threshold_for_warn,
                        instance_id[:8],
                        result.compaction_type,
                    )
            except Exception:  # pragma: no cover — defensive
                pass

            # Persist via the shared seam (Phase 1 unification —
            # executor + proactive consume ONE implementation).
            # mid_turn=False (Variant A — no as_node), abort_policy=
            # "fail_open" (proactive never raises — the OLD inline
            # behavior at lines 1299-1306 / 1355-1363 stays).
            from ._compaction_persist_seam import (
                persist_compaction_result as _persist_seam,
            )
            await _persist_seam(
                self._manager,
                instance_id=instance_id,
                result=result,
                mid_turn=False,
                abort_policy="fail_open",
            )
            # DEFER (round-2, Lane 5 — conditional deferred):
            # wire ``_ensure_tool_result_pairing`` from graph.py:318
            # here on the proactive path (and the executor floor
            # path) so a stripped-engine rebuild with a trailing
            # ``AIMessage(tool_calls)`` gets placeholder
            # ``ToolMessage``s inserted BEFORE the seam's
            # pre-write guard validates compacted_ids.
            # Rationale for deferral:
            #   * the helper is in ``daemon.graph``; importing from
            #     here creates a graph↔services-conditional
            #     coupling (graph already imports services);
            #   * the seam's pre-write guard verifies
            #     ``engine_compacted_ids <= site_compacted_ids``;
            #     injecting pair-synthesized ``ToolMessage``s
            #     BENEATH the guard's verification would change
            #     ``replacement_messages`` after the guard runs
            #     (race-condition risk), and injecting them
            #     BEFORE requires wiring the helper into the
            #     ``persist_compaction_result`` seam itself (broader
            #     scope than the brief's "include only if trivial,
            #     say so either way");
            #   * the engine's A4 pairing snap (compaction.py:2405) and
            #     Lane 2 halving pairing re-snap
            #     (:func:`_snap_orphan_tool_messages_at_cut` re-run
            #     on every halving iteration) handle the
            #     pairing-safety invariant for the
            #     ``tail_truncation_last_effort`` floor path on
            #     the count-based half-tail AND on every
            #     token-aware halving iteration. The cross-phase
            #     pairing-safety invariant is preserved through
            #     the engine; this auxiliary guard at the seam
            #     boundary only catches edge cases where the
            #     channel payload diverges from the engine's
            #     snap assumption (e.g., a stripped-engine
            #     rebuild the floor did not see). Pin note added
            #     for H5 transparency: the prior rationale
            #     claimed the engine's snap was sufficient for
            #     BOTH the count-based AND the halving path —
            #     that cover was INCORRECT (adversarial round-2
            #     #1, the halving path never re-snapped before
            #     this fix). The current mitigation is honest:
            #     halving now re-snaps on every iteration;
            #     stripping that re-snap is what produced the
            #     brick this rationale previously denied.
            # Pin note added: when the binding ``ToolMessage``
            # failure does manifest (a tail-leading
            # ``AIMessage(tool_calls)`` after the engine's
            # rebuild that is NOT covered by the engine's snap),
            # the fail-open "proactive never raises" semantic at
            #   :1495-1496 catches the failure as a logged
            # WARN. A round-3 commission can wire the helper
            # once a pairing-loss incident is reproduced.

            # C2 (Phase 1 — langgraph-checkpoint-perf): fire the
            # ``compaction_aupdate_messaging`` message_metadata tap
            # on the compaction's ``replacement_messages`` after the
            # seam's ``aupdate_state`` writes resolve. The tap is
            # proactive-ONLY (the reactive in-graph site has its own
            # tap with ``SOURCE_COMPACTION_REACTIVE``); it stays at
            # this call site, NOT inside the shared seam (the seam
            # is generic across executor + proactive). Idempotent
            # RE-TAP under ``ON CONFLICT DO NOTHING`` (decisions.md D3).
            # Skip the tap when the seam took the stamp-only
            # anti-refire path (no replacement_messages) — the tap
            # is keyed on message ids and a no-op compaction has no
            # new ids to record.
            if (
                self._manager.message_metadata_repo is not None
                and result.replacement_messages
            ):
                _compaction_tap = MessageTapSlot(
                    self._manager.message_metadata_repo,
                    SOURCE_COMPACTION_MESSAGING,
                )
                await _compaction_tap.tap_node_return(
                    result.replacement_messages,
                    instance_id,
                    # Proposal B PR2 — the mission stamp rides the CARRIED
                    # value (the producer stamped it on the delivered
                    # user message's kwargs; the tap READS it — never
                    # re-derives it from message shapes).
                    mission_id=resolve_turn_mission_id(messages),
                )

            # Log compaction result (only when there was an actual
            # compaction — anti-refire no-ops log at INFO inside the
            # engine).
            if result.replacement_messages:
                log_parts = [
                    f"[Compaction] instance={instance_id[:8]}...",
                    f"compaction_type={result.compaction_type}",
                    f"messages_before={messages_before}",
                    f"messages_after={messages_after}",
                    f"tokens_before={tokens_before}",
                    f"tokens_after={result.tokens_after}",
                    f"tokens_saved={tokens_saved}",
                ]
                if result.summarization_error:
                    log_parts.append(
                        f"WARNING: summarization_error={result.summarization_error}"
                    )

                # Log-hygiene (step 5): demoted INFO→DEBUG — per-turn
                # compaction telemetry is not operator-signal; the
                # file handler still captures it at DEBUG.
                logger.debug(" ".join(log_parts))

            # COMPACTION NEVER-BLOCKED (Verdict A) — successful
            # compaction (real OR floor) clears the per-instance
            # skip counter AND any escalation metadata. The escalation
            # is sticky-until-shrink, so a successful shrink is the
            # termination condition.
            self._clear_proactive_escalation(instance_id)
        except Exception as e:
            logger.warning(f"[Compaction] Failed to compact context for {instance_id[:8]}...: {e}")

    # ── COMPACTION NEVER-BLOCKED (Verdict A) — escalation helpers ──────
    def _record_proactive_skip(
        self, instance_id: str, *, current_message_count: int | None = None
    ) -> None:
        """Increment the per-instance consecutive-skip counter, and
        escalate (write the 95%->80% sticky metadata) when the
        threshold is reached AND the message count GREW across the
        streak (F2 REVIEWER iteration-3 fix).

        Cheap: O(1) RAM writes + one best-effort metadata write. The
        metadata write is wrapped in try/except so a DB hiccup never
        crashes the proactive trigger; the RAM counter still records
        the skip for the next attempt.

        Growth-baseline semantics (F2 FIX, REVIEWER iteration 3):

        * The very FIRST skip for an instance is BENIGN: there is no
          prior message-count baseline (the instance was never
          observed by the proactive trigger), so ``_last_seen_message_count.get``
          returns ``None`` and the method returns immediately. The
          skip is still recorded in the counter (so a subsequent
          attempt with a baseline can compare), but no escalation
          fires.
        * Once a baseline exists (the operator's first success set
          ``prev``), escalation fires ONLY when:
          (a) ``new_count >= threshold`` (the streak is long enough), AND
          (b) ``current_message_count > prev_message_count`` (the
              context is actually growing — the brief's
              "while context keeps growing" clause).
        * If ``current_message_count`` is provided and the count
          did NOT grow (``current <= prev``), the streak is
          non-growing → the counter RESETS to 0 and the method
          returns WITHOUT escalating. This is the implementation
          of the docstring's promise: "non-growing streak does NOT
          escalate". The prior iteration's code only checked
          baseline existence, so a stable non-quiescent instance
          would escalate after 3 skips. That bug is fixed here.
        * If ``current_message_count`` is ``None`` (status-reject
          skip, where no state read is available) OR the
          ``current_message_count`` is provided but ``prev`` is
          still ``None`` (the first non-quiescent skip after a
          successful compaction, before the next success
          re-records the baseline), the growth check is
          INCONCLUSIVE — the counter PERSISTS (does not reset)
          and the threshold alone gates escalation. The status-
          reject path doesn't have access to the message count;
          we accept the loss of the growth signal on that path
          in exchange for keeping the counter monotonic across
          non-quiescent + status-reject skips. This is the
          corrected iteration-3 semantics (the prior docstring
          claimed the counter resets on ``current_message_count
          is None``; the code never did that).
        * A growing streak that reaches N escalates regardless of
          the exact current-vs-previous delta (the growth check is
          binary; the brief said "while context keeps growing").
        """
        # Threshold 0 disables escalation entirely (operator
        # preference; see CompactionConfig.proactive_escalate_after).
        try:
            threshold = int(
                getattr(
                    self._config.compaction,
                    "proactive_escalate_after",
                    3,
                )
            )
        except (TypeError, ValueError):
            threshold = 3
        if threshold <= 0:
            return

        # Read the baseline (LAST seen message count from a
        # previous successful engine reach). The skip is BENIGN if
        # no baseline exists yet — the operator's first success
        # sets the baseline; the second-and-onward skips compare
        # against it.
        prev = self._last_seen_message_count.get(instance_id)

        # F2 FIX (REVIEWER iteration 3): growth check. If
        # ``current_message_count`` is provided and the count
        # did NOT grow, the streak is non-growing → reset the
        # counter and return WITHOUT escalating. The prior
        # iteration's code only checked baseline existence, so a
        # stable non-quiescent instance would escalate after 3
        # skips — the docstring promised the opposite. The reset
        # is the implementation of that promise.
        if current_message_count is not None and prev is not None:
            if current_message_count <= prev:
                # Non-growing streak → reset.
                self._consecutive_proactive_skips[instance_id] = 0
                logger.debug(
                    "[Compaction][escalation] instance=%s non-growing "
                    "streak (current=%d <= prev=%d); counter reset, no "
                    "escalation",
                    instance_id[:8], current_message_count, prev,
                )
                return

        new_count = self._consecutive_proactive_skips.get(instance_id, 0) + 1

        # F2 FIX: also reset the counter when the new count
        # would not be ≥ threshold AND the streak is not growing
        # (or growth is unknown, i.e. ``current_message_count`` is
        # ``None`` for the status-reject path). For the
        # status-reject path the instance is in a terminal status;
        # active growth is impossible. The "counter resets on
        # non-growth" rule applies only when ``current_message_count``
        # is ``None`` AND the counter would otherwise persist a
        # non-growing streak — but we don't have visibility into
        # growth on the status-reject path, so we keep the
        # counter (the brief's N skips is over wall-clock time,
        # not over growth events).
        self._consecutive_proactive_skips[instance_id] = new_count

        if new_count < threshold:
            return

        # We've hit the threshold. Growth check (F2): if a current
        # count was provided, we already verified it's > prev
        # above. If ``current_message_count`` is ``None``
        # (status-reject path), the threshold alone is the gate.
        # The docstring on this method makes the GROWTH gate
        # explicit; the implementation matches.
        self._set_proactive_escalation(
            instance_id, threshold,
            prev if prev is not None else current_message_count or 0,
            new_count,
        )

    def _clear_proactive_escalation(
        self, instance_id: str, current_message_count: int | None = None
    ) -> None:
        """Reset the per-instance skip counter AND clear the
        escalation metadata after a successful compaction (or any
        engine invocation that reached the compactor).

        ``current_message_count`` (optional) is recorded into the
        ``_last_seen_message_count`` cache so the next streak has a
        baseline for the growth check.
        """
        self._consecutive_proactive_skips.pop(instance_id, None)
        if current_message_count is not None:
            self._last_seen_message_count[instance_id] = (
                current_message_count
            )
        # Best-effort clear of the escalation metadata; never raise
        # into the calling site (the proactive trigger must complete
        # even on a DB hiccup).
        try:
            if self._manager is not None and hasattr(
                self._manager, "_instance_repository"
            ):
                # Use a tiny atomic clear: set the metadata field
                # to an empty dict if the row has the key, else no-op.
                from ._escalation_metadata import clear_proactive_escalation_metadata
                clear_proactive_escalation_metadata(
                    self._manager._instance_repository, instance_id
                )
        except Exception as e:  # pragma: no cover — defensive
            logger.debug(
                "[Compaction][escalation] failed to clear escalation "
                "metadata for instance=%s: %s",
                instance_id[:8], e,
            )

    def _set_proactive_escalation(
        self,
        instance_id: str,
        threshold: int,
        prev_message_count: int,
        new_skip_count: int,
    ) -> None:
        """Write the sticky 95%->80% escalation metadata to the
        instance row. The 95% pre-call hook reads
        ``compaction_escalation_until`` (ISO timestamp) and lowers
        its trigger ratio when the timestamp is in the future.

        The window is set to a short sticky value (1 hour) — the
        hook will clear it on the next successful compaction. The
        short window prevents a stuck escalation from permanently
        widening the gate.

        C2 fix (REVIEWER iteration-3): the writer routes through
        the repository's dedicated atomic helpers
        (``set_metadata_many`` / ``set_metadata``) — the legacy
        ``update(instance_id, instance_metadata=payload)`` call is
        REJECTED by the repository's write-guard at
        ``repository.py:1272-1299``. The atomic helpers write
        the JSONB column directly (dialect-aware ``jsonb_set`` /
        ``json_set``) and are concurrent-safe.
        """
        try:
            from datetime import datetime as _dt, timedelta as _td, timezone as _tz
            until = (
                _dt.now(_tz.utc) + _td(hours=1)
            ).isoformat()
            from ._escalation_metadata import set_proactive_escalation_metadata
            # DB round-trip is sync; per the codebase convention
            # (see ``asyncio.to_thread`` at graph.py:1771 / 1820
            # for the LLM and prompt-cache paths) keep it off the
            # event loop. The wrapper is no-op on the test-fixture
            # _FakeRepo path (the in-memory MagicMock is sync and
            # asyncio.to_thread would still serialize the call,
            # but tests don't await this — the method is sync).
            # The proactive-trigger call site is in an async
            # function; if the test exercises it via direct
            # sync invocation, asyncio.to_thread is a no-op
            # (returns a Future immediately) and the test can
            # ``.result()`` it. The sync write is the documented
            # best-effort path (the brief's \"sync DB call is
            # best-effort\" — the failure mode is a logged
            # DEBUG, not a crash). The C2 fix routes the write
            # through ``set_metadata_many`` on the production
            # ``InstanceRepository`` (atomic, dialect-aware).
            #
            # Escape-Hatch Hardening round 2 (Lane 5 — comment
            # drift fix) — this CALL is plain sync, NOT
            # ``asyncio.to_thread``-wrapped. The pre-Lane-5
            # comment block was correct about the *intent*
            # (offload the sync DB write), but the *code*
            # below does NOT wrap with ``asyncio.to_thread``
            # (the wrapping was deemed unnecessary because the
            # call site schedules through ``run_async_no_wait``
            # at the proactive trigger upstream of this method —
            # see ``_maybe_compact_context`` at :1266 for the
            # ``asyncio.to_thread`` pattern used elsewhere).
            # The on-call sync write DOES block the event loop
            # for the duration of the PostgreSQL round-trip;
            # accepted as a known cost (the brief said "sync
            # DB call is best-effort"; the documented failure
            # mode is a logged DEBUG). Tests use a MagicMock
            # that returns synchronously and exercises the
            # path without blocking.
            set_proactive_escalation_metadata(
                self._manager._instance_repository,
                instance_id,
                until=until,
                threshold=threshold,
                prev_message_count=prev_message_count,
                skip_count=new_skip_count,
            )
            logger.warning(
                "[Compaction][escalation] instance=%s reached N=%d "
                "consecutive proactive skips (prev_messages=%d); "
                "95%% pre-call hook lowered to 80%% until=%s",
                instance_id[:8],
                new_skip_count,
                prev_message_count,
                until,
            )
        except Exception as e:  # pragma: no cover — defensive
            logger.debug(
                "[Compaction][escalation] failed to write metadata "
                "for instance=%s: %s",
                instance_id[:8], e,
            )

    async def _has_checkpoint(self, instance_id: str) -> bool:
        """Check if a checkpoint exists for this instance.

        Track-1 item 2 (retry path): the existence check used to run a
        FULL saver read (``self._checkpointer.aget(config)``) — taking
        the saver's single ``asyncio.Lock`` and deserializing the whole
        checkpoint — to answer one boolean. It now uses the checkpoint
        adapter's EXISTS probe (``has_checkpoint``), which on
        PostgreSQL runs on the adapter's separate asyncpg pool and never
        touches the saver lock. Boolean semantics and the fail-soft
        contract are unchanged.

        The probe lives on the ADAPTER, so it is reached through the
        manager's PUBLIC ``checkpointer`` property (the adapter
        instance) — the service's own ``_checkpointer`` property
        returns the RAW SAVER, which has no ``has_checkpoint``.
        """
        try:
            adapter = self._manager.checkpointer
            result = await adapter.has_checkpoint(instance_id)
            logger.info(f"[RESUME] instance={instance_id[:8]} has_checkpoint={result}")
            return result
        except Exception as e:
            logger.info(f"[RESUME] instance={instance_id[:8]} has_checkpoint=False, exception={type(e).__name__}")
            return False

    def _maybe_trigger_title_generation(self, instance_id: str, message: str, should_trigger: bool) -> None:
        """Fire-and-forget title generation and initiative-message capture if conditions are met."""
        if should_trigger:
            MainLoopBridge.run_async_no_wait(
                self._manager._generate_and_broadcast_title(instance_id, message)
            )
            MainLoopBridge.run_async_no_wait(
                self._maybe_store_initiative_message(instance_id, message)
            )
            logger.debug(f"Title generation triggered for first message to instance {instance_id[:8]}...")

    async def _maybe_store_initiative_message(self, instance_id: str, message: str) -> None:
        """Persist the first real user message as ``initiative_message``.

        Captured on the IDLE -> RUNNING transition (the same hook used for
        title generation). First message wins: subsequent transitions are
        no-ops because ``initiative_message`` is already present. Stores a
        truncated (1000-char) copy via the atomic
        :meth:`SQLModelInstanceRepository.set_metadata` so concurrent writes
        against different metadata keys compose correctly.
        """
        # Read the instance off-loop to avoid sync DB writes on the event loop.
        instance = await asyncio.to_thread(
            self._manager._instance_repository.get, instance_id
        )
        if instance is None:
            return
        # Idempotent guard: first message wins.
        if instance.instance_metadata and "initiative_message" in instance.instance_metadata:
            logger.debug(
                f"Initiative message already set for instance {instance_id[:8]}..., skipping"
            )
            return
        if not message or not message.strip():
            return
        truncated_message = message[:1000]
        await asyncio.to_thread(
            self._manager._instance_repository.set_metadata,
            instance_id,
            "initiative_message",
            truncated_message,
        )
        logger.debug(f"Initiative message stored for instance {instance_id[:8]}...")

    async def _drain_deferred_watchover_terminate(self, instance_id: str) -> None:
        """Drain the deferred watchover termination marker set by the graph task.

        Consolidates the C2-safe deferred-termination cascade that used to be
        duplicated at the ``send_message`` and ``_process_message_with_tracking``
        ``finally`` blocks. The ``watchover_terminate_node`` graph node ran
        INSIDE the graph task and set a marker via
        ``slot.set_deferred_terminate(instance_id)`` rather than calling
        ``terminate_instance`` directly (to avoid the self-cancel / torn-state
        bug). The cascade runs from this post-graph completion path AFTER
        ``_graph_tasks`` is popped — at that point there is no graph task to
        self-cancel, so the DB write proceeds cleanly.

        ``terminal_reason="watchover_terminated"`` threads through
        ``terminate_instance`` to the JobItem ``terminal_reason`` column
        (TD-3/TD-4) so the work API surfaces the watchover reason via
        ``canonicalize_status`` rather than the generic ``"aborted"``.

        SHIELDED against double-cancel: a second ``task.cancel()`` arriving
        during the ``await`` would raise ``CancelledError`` (a
        ``BaseException`` in 3.8+, NOT caught by ``except Exception``).
        ``asyncio.shield`` protects the DB write so a transient cancel during
        the termination cascade does not corrupt instance state.

        H2 retry-on-failure: the marker is ONLY cleared on a successful
        termination. If ``terminate_instance`` raises, the marker is
        preserved so the next post-graph completion (next message) will
        retry the cascade. The persistent DB marker
        ``instance_metadata.watchover_pending_termination`` also remains
        set for crash recovery. Re-terminating an already-TERMINATED
        instance is a no-op (the re-entrancy guard at the top of
        ``terminate_instance`` filters terminal rows), so a residual RAM
        marker on top of an external termination is harmless.

        Args:
            instance_id: Owning instance identifier.
        """
        if not self._manager.is_watchover_terminate_requested(instance_id):
            return
        _term_ok = False
        try:
            await asyncio.shield(
                self._manager.terminate_instance(
                    instance_id,
                    terminal_reason="watchover_terminated",
                )
            )
            _term_ok = True
        except Exception as term_err:
            logger.warning(
                f"[watchover_drain] deferred watchover termination "
                f"failed for {instance_id[:8]}...: "
                f"{type(term_err).__name__}: {term_err} — "
                f"marker preserved for retry on next post-graph completion"
            )
            # Marker is NOT cleared (H2): the next post-graph completion
            # will retry the termination. The persistent DB marker
            # (instance_metadata.watchover_pending_termination) also
            # remains set for crash-recovery.
        finally:
            if _term_ok:
                self._manager.clear_watchover_terminate_requested(instance_id)

    async def _drain_pending_system_executions(self, instance_id: str) -> None:
        """Drain the deferred system-execution marker (P2.2 Dispatch B, D-FA1.4).

        Mirrors the C2-safe deferred pattern of
        ``_drain_deferred_watchover_terminate`` above: the actor tools
        (``system_restart`` / ``system_upgrade``) set an in-memory marker at
        arm time (the DURABLE state is the journal ``pending_op``); this
        post-graph completion path — running OUTSIDE the task identity
        guard, AFTER ``_graph_tasks`` was popped — pops the marker and fires
        the daemonized executor at EXACT turn-end. ``asyncio.shield``'d so a
        transient cancel during the spawn cannot corrupt anything; never
        raises (a failed drain leaves the journal pending_op as the
        durable fallback — bounded waiter / boot sweep).
        """
        marker = getattr(self._manager, "_pending_system_executions", None)
        drain = getattr(self._manager, "drain_pending_system_execution", None)
        if not isinstance(marker, dict) or instance_id not in marker:
            return
        try:
            await asyncio.shield(drain(instance_id))
        except Exception as exc:
            logger.warning(
                f"[send_message] deferred system-execution drain "
                f"failed for {instance_id[:8]}...: {type(exc).__name__}: {exc}"
            )


    # wc-wake-report-integrity (T6b, D7 LOCKED 2026-08-30): the legacy
    # ``InstanceMessagingService.send_message`` method — the
    # ``graph.ainvoke`` bypass — was DELETED (it never shipped in
    # production); keeping it would have re-opened the poisoned-tail →
    # LangGraph 2013 exposure that the D1 enqueue-seam guard (T6)
    # closes. There is NO replacement bypass: production callers must
    # use ``enqueue_message`` (durable wake) or the FIFO
    # ``set_injection`` API (mid-turn injections on RUNNING targets).

    def _prepare_enqueued_message(
        self,
        instance_id: str,
        message: str,
        source: str,
        priority: int,
        images: list[str] | None,
        metadata: dict[str, Any] | None,
        *,
        path_label: str = "",
        is_deferred: bool = False,
        is_background: bool = False,
        work_id: str | None = None,
        work_id_required: bool = False,
        image_refs: list[str] | None = None,
        mission_id: str | None = None,
        audit_sink: "Callable[[Any], None] | None" = None,
    ) -> _PreparedEnqueueContext:
        """Shared prelude for ``enqueue_message``.

        Writes the atomic MessageQueue + Task + Event trio that every
        message enqueue needs:

        - Reject messages during shutdown.
        - Resolve ``msg_type`` from the ``source`` prefix and mint a UUID.
        - Insert the ``MessageQueue`` row **unconditionally** (always
          preserved as a durable audit / record).
        - Insert the ``Task`` row **conditionally** — gated by the
          deferred-pause marker guard. When the marker is set (the
          instance is mid-deferred-pause and the cascade's DB commit is
          still in flight), the ``Task`` row is **skipped** to prevent
          ``WorkerPool.claim_pending_task`` from claiming a spurious
          graph turn during the cascade window. The ``MessageQueue``
          row is intentionally preserved as a durable audit record in
          that case (the marker branch always commits the message but
          no Task — see Phase 2 below).
        - Auto-resume ``IDLE`` / ``WAITING_CHILDREN`` / ``COMPLETED`` instances
          to ``RUNNING`` and bump ``last_activity_at`` / ``version``.
        - Append a ``MESSAGE_RECEIVED`` event for event-sourced features.
        - Commit the session.

        **Phase 2 asymmetry** (C2 torn-state / deferred-pause race
        guard, 2026-07): the ``MessageQueue`` row is always created;
        the ``Task`` row is gated by the deferred-pause marker guard
        (skipped when the marker is set). This is intentionally
        asymmetric with the Phase 1 ``child_reports`` guard, which
        checks marker OR ``DB=PAUSED`` — the Phase 2 guard is
        marker-only because ``MessageQueue`` rows have no resume drain
        (``cleanup`` excludes READY rows, so a DB=PAUSED skip would
        orphan an otherwise deliverable message). When the marker
        branch fires:

          * ``ctx.task_id`` is set to ``None`` (callers detect this and
            skip the downstream JobItem creation in
            ``enqueue_message_job`` — see W7 fix).
          * The message in the narrow race window may be lost
            (a known limitation; the durable follow-up is to
            materialize the marker in the DB as
            ``instances.pause_pending`` so Task creation and SQL
            claiming can coexist).

        Args:
            path_label: Optional identifier appended to the "Reactivating
                completed instance" log message. Empty string omits the
                suffix.
            is_deferred: Phase 3 Part B1 (2026-06-27) defer-queue marker.
                When True, the created Task row is stamped
                ``is_deferred=True`` and the worker pool's idle gate
                will hold the task until every non-defer queue is
                empty. Default False preserves the prior behaviour for
                every caller that does not explicitly opt in.
            is_background: Background-queue lane marker. When True, the
                created Task row is stamped ``is_background=True`` so the
                dispatcher routes the work onto the background queue
                instead of the foreground message lane. Default False
                preserves the prior behaviour for every caller that does
                not explicitly opt in (HTTP route, telegram, scheduler,
                internal reports). Independent of ``is_deferred`` — a
                task may be either, both, or neither.

        Returns:
            ``_PreparedEnqueueContext`` carrying the values callers need to
            proceed with dispatch (SSE emit, title generation, WorkerPool
            notify). ``ctx.task_id`` is ``None`` when the marker branch
            fired; ``ctx.message_id`` is always populated.
        """
        # Reject new messages during shutdown
        if self._cancellation_service.is_shutting_down:
            raise RuntimeError("Manager is shutting down, cannot accept new messages")

        # Determine message type based on source.
        #
        # D4(i) (completion-subsystem Phase 1): the classification moved
        # into :func:`_derive_internal_message_type`, which carries the
        # canonical source groups from ``daemon.constants``. Before this
        # move only three families existed (``internal_report:`` /
        # ``internal_error_report:`` / ``internal_agent:``) and EVERY
        # other daemon-minted lane fell into the HUMAN default —
        # including ``system:`` (whose HUMAN derivation made a system
        # notice on a terminal instance fire the fresh-episode
        # attestation reset) and ``agent:{caller}`` (the named≡anonymous
        # inversion against the ``internal_agent:unknown`` fallback).
        #
        # Every branch mints a random message id (no branch has ever
        # used a user-shaped id), so the id mint stays below the
        # classification.
        msg_type = _derive_internal_message_type(source) or MessageType.HUMAN.value
        # User messages use UUID IDs
        message_id = str(uuid.uuid4())

        # Log image count if images are provided
        if images:
            logger.info(f"Processing message with {len(images)} image(s)")

        status_changed_to_running = False
        is_idle_to_running = False
        # 7d4a3bd9 reviewer-flagged A1 (2026-09-26, stale-flag leak):
        # bound to False by default; set to True in the
        # is_terminal_revival block when a fresh-episode revival is
        # detected. Defined at the top of the function so the final
        # ``_PreparedEnqueueContext`` construction reads it
        # unconditionally (the variable was originally inside an
        # ``if is_terminal_revival:`` branch and shadowed on the
        # IDLE / WAITING_CHILDREN path).
        is_fresh_episode_user_message = False
        instance_agent_id: str | None = None
        previous_status: str | None = None
        # A deferred-pause race guard may intentionally omit the Task while
        # preserving the MessageQueue audit row. ``task_id`` is otherwise the
        # Task primary key (int | None); callers already treat None as "no
        # resolvable task id available".
        task_id: int | None = None
        # W1 (2026-10-24) — WHY no dispatch Task was confirmed. ``None``
        # when the Task row was created. The two failure modes are
        # DISTINCT: the marker guard SKIPPED the Task (the target was
        # NOT woken) vs a refresh failure left the Task row in place
        # but unreadable (the target WILL be woken).
        not_queued_reason: str | None = None
        # Virtual Job Management Surface (Phase 1, Batch 3,
        # 2026-06-27): capture ``Task.work_id`` alongside ``task.id``.
        # The Task model's ``work_id`` column has a ``default_factory``
        # that mints a UUID4 at construction, so the value is available
        # immediately after ``session.add(task)`` — no DB round-trip
        # needed to read it (unlike ``task.id``, which requires the
        # post-commit ``refresh()``).
        #
        # Linkage contract (POC ``enqueue_message_job`` path):
        # ``JobItem.job_id`` MUST equal ``Task.work_id``. The caller
        # (``enqueue_message_job``) mints a single UUID and passes it
        # here as ``work_id``; we forward it to the Task row so the
        # two rows share one handle. Legacy callers (``enqueue_message``)
        # pass ``work_id=None``; we mint a UUID here so the Task row
        # has a non-null ``work_id`` regardless of path. Place the
        # auto-generation ONCE, early, and do NOT re-bind ``work_id``
        # later — a bare ``work_id: str | None = None`` re-declaration
        # elsewhere in the method would shadow the parameter, dropping
        # the caller's value on the floor and breaking the linkage.
        #
        # Fix A (constitution Phase 0, approach-comparison.md row A):
        # when ``work_id_required=True`` (job-driven path), a ``None``
        # work_id is no longer allowed — auto-minting a fresh UUID on
        # the job-driven path would re-key the Task and break Pattern-f1
        # ``get_by_work_id`` recovery lookups (the 2026-08-31 incident).
        # Raise loudly instead. Internal paths (agent-to-agent
        # send_message, cascade-resume, child reports — no JobItem)
        # legitimately self-mint and call with the default
        # ``work_id_required=False``. The decision lives in the
        # module-level pure helper ``_ensure_work_id_fail_closed`` —
        # directly unit-testable without a DB session.
        work_id = _ensure_work_id_fail_closed(work_id, work_id_required)

        # Proposal B PR1 — the mission carrier is COMPUTED ONCE at this
        # producer (the lane resolved-or-minted before calling the
        # facade) and persisted under the RESERVED metadata key so the
        # claim path can carry it to delivery (the F11 dispatch_chain
        # reserved-key precedent). The caller's metadata dict is NEVER
        # mutated — a copy carries the key.
        if mission_id:
            if metadata:
                metadata = {**metadata, MISSION_ID_KEY: mission_id}
            else:
                metadata = {MISSION_ID_KEY: mission_id}

        with WriteGuardSession(Session(self._manager.engine), self._manager.write_guard) as session:
            # ── D4(ii/iii) READ-BACK GUARD (2026-10-24, Phase 0) ───────────
            # The target instance MUST exist BEFORE any row is written.
            #
            # Before this guard the existence check lived AFTER
            # ``session.add(db_message)`` and only LOGGED a warning: the
            # enqueue proceeded and left an ORPHAN MessageQueue row (plus
            # its Task row) for an instance that does not exist, and the
            # SENDER never learned about it (D4(iii) masking). The
            # mis-address was invisible at the tool boundary.
            #
            # The check is hoisted ABOVE the insert so a missing target
            # aborts CLEANLY: the ValueError propagates out of this
            # transaction (nothing was committed — the session is closed
            # without a commit), ZERO MessageQueue rows are written, and
            # there is nothing to compensate. The raise surfaces as
            # ToolMessage prose at the tool boundary (the established
            # ``_resolve_instance_id`` error pattern), so the SENDER SEES
            # the mis-address.
            #
            # Guard legs: fail-CLOSED (a raise, never a fail-open
            # continue). The check-vs-commit race backstop further down
            # (the WARNING branch) is KEPT — it covers the narrow window
            # where the instance row is deleted between this check and
            # the commit.
            target_instance = session.get(Instance, instance_id)
            if target_instance is None:
                raise ValueError(
                    f"ERROR: instance '{instance_id}' not found. "
                    f"Message not enqueued — no MessageQueue row was written."
                )

            # ── PHASE 3 — G1: the supersession fence (plan §3.2/§3.4) ──
            # A SEPARATE predicate evaluated BEFORE the
            # IDLE/WAITING_CHILDREN/terminal→RUNNING flip (the
            # ``is_terminal_revival`` branch further down): it reads the
            # DEDICATED ``instance_supersessions`` record by ROW EXISTENCE,
            # NEVER a terminal-set membership (§3.1.1). The raise aborts
            # this WriteGuardSession with NO commit — the clean-abort
            # precedent of the ``target_instance is None`` guard above —
            # so a refused message produces ZERO MessageQueue/Task rows,
            # no status flip and no version/last_activity bump. Internal
            # fan-out: NO audit row; the log is P-LOG-BOUND-coalesced.
            from daemon.services.supersession import refuse_if_superseded

            refuse_if_superseded(
                instance_id=instance_id,
                site="G1:_prepare_enqueued_message",
                surface="G1",
                engine=getattr(self._manager, "engine", None),
                source=source,
                settings_service=getattr(
                    self._manager, "_settings_service", None
                ),
                label="message enqueue",
            )

            # 1. Insert the message
            # S3 — agent-secrets P2 defense-in-depth body scrub
            # (design §2.1 site 2 / §2.2, p2-architecture-
            # recommendation): the PERSISTED queue-row body is
            # scrubbed before the INSERT (exact-match against stored
            # plaintext values; replacement token = the marker).
            # Covers the body string only (human-prompt text +
            # tool-args-adjacent paste echoes; tool args do NOT pass
            # here per §2.1; ``metadata`` is structured caller data,
            # out of scope). Sync by contract — this prelude already
            # runs inside ``asyncio.to_thread`` (the caller's
            # sync-write lane). Identity before any SecretService
            # exists; the helper swallows + logs internally (the
            # enqueue must never fail because of the scrub).
            from daemon.services.secret_persistence_scrub import (
                scrub_enqueued_body,
            )

            message = scrub_enqueued_body(message, actor=instance_id)
            db_message = MessageQueue(
                message_id=message_id,
                instance_id=instance_id,
                content=message,
                source=source,
                type=msg_type,
                status=MessageStatus.READY.value,
                priority=priority,
                # Phase 2 / clipboard-image-chat (council NEEDS-FIXES,
                # 2026-09-19, council Option A — RESTORES the architect
                # round-2 signature-separation ruling): the ``images``
                # column carries LEGACY data-URI entries exclusively;
                # clipboard ``/api/tmp_images/<32hex>`` refs NEVER
                # persist here. Refs land on the dedicated ``image_refs``
                # JSONB column below. This closes the durable-leg A1
                # violation where the round-2 schema overloaded both
                # channels onto ``images`` and the worker-claim chain
                # (``_build_message_content`` →
                # ``has_images`` → ``use_vision_model``) constructed
                # ``image_url`` blocks from relative ``/api/tmp_images/<32hex>``
                # strings, firing the vision gate on POST to
                # IDLE/terminal instances and erroring at the provider.
                images=images,
                image_refs=image_refs,
                message_metadata=metadata or {},
                # Naive-UTC digits (DC-A fix) — naive column bind.
                enqueued_at=now_utc_naive(),
            )
            session.add(db_message)

            # C2 TORN-STATE / DEFERRED-PAUSE RACE GUARD (Phase 2).
            # Pausing inside the active graph task can self-cancel the cascade
            # mid-transaction, so set_deferred_question_pause first records the
            # in-memory marker and lets question_pause_node reach graph END.
            # _pause_cascade_db_sync commits status=PAUSED only afterward, leaving
            # a narrow window where the marker is set while the DB still says RUNNING.
            # Creating PROCESS_MESSAGE in that window lets WorkerPool claim a
            # spurious graph turn before the pause commit, reproducing the C2 race.
            # This guard is intentionally MARKER-ONLY, not marker-or-DB-status.
            # READY MessageQueue rows have no resume drain: cleanup excludes READY,
            # so skipping on DB=PAUSED would orphan an otherwise deliverable message.
            # With marker empty and DB=PAUSED we still create the PENDING Task and
            # rely on claim_pending_task's SQL pause gate to hold it until resume.
            # The verified root-resume path bypasses enqueue_message and passes the
            # answer as a fresh message parameter at manager.py:5155; child resume
            # calls enqueue_message with a fresh UUID. Neither consumes this READY row.
            # Thus an in-window skipped row is retained only as a stale audit record;
            # the narrow-window message may be lost, which is a known limitation.
            # The durable follow-up is to materialize this marker in the DB as
            # instances.pause_pending so Task creation and SQL claiming can coexist.
            # Compare Phase 1 in child_reports.py:_process_child_completion_db_sync:
            # that guard deliberately checks marker OR DB=PAUSED because its
            # ReportInjection fallback is drained on every LLM call. Phase 2 is
            # explicitly asymmetric because MessageQueue has no equivalent drain.
            #
            # **Marker lifetime (C1 fix, 2026-07)**: the marker is set in
            # ``question_pause_node``, **peeked** in the post-graph completion
            # path via ``has_deferred_question_pause`` BEFORE awaiting
            # ``pause_instance_cascade``, and **popped** in the inner
            # ``finally`` block AFTER the cascade's DB commit completes. This
            # guard depends on that ordering: if the marker were popped
            # BEFORE the cascade, the guard would see ``marker=False,
            # db=RUNNING`` during the cascade's DB-commit window and CREATE a
            # spurious PROCESS_MESSAGE Task.
            instance_for_pause_guard = session.get(Instance, instance_id)
            deferred_pause_marker_set = (
                instance_id in self._manager._deferred_question_pause
            )
            task: Task | None = None

            # ── Batch A — A1 revival carve-out (2026-09-11) ──────────
            # A just-revived terminal instance (COMPLETED / TERMINATED /
            # ERROR / FAILED) has NO in-flight turn to defer past. When
            # the resolved queue is a defer queue (orchestrator opted in
            # via ``enqueue_message(is_deferred=True)``), the
            # Task.is_deferred=True stamp would land the revival carrier
            # behind every non-defer work in the project; the defer gate's
            # WS1 self-witness carve-out alone does not always resolve
            # the wedge (the P1 incident: born-deferred → flip → no claim
            # → orphan wedge). Forcing ``is_deferred=False`` on revival
            # is structural: the freshly-revived instance is the only
            # candidate, no defer semantics apply to a first turn. The
            # derived flag below stays correct for ALL other callers
            # (idle/running/waiting_children/paused instances retain
            # the resolved queue's ``is_deferred`` value).
            previous_instance_status = (
                getattr(instance_for_pause_guard, "status", None)
            )
            is_terminal_revival = previous_instance_status in (
                InstanceStatus.COMPLETED.value,
                InstanceStatus.TERMINATED.value,
                InstanceStatus.ERROR.value,
                InstanceStatus.FAILED.value,
            )
            is_deferred_for_task = bool(is_deferred) and not is_terminal_revival
            if is_terminal_revival and is_deferred:
                logger.info(
                    f"instance_messaging: revival carve-out — forcing "
                    f"is_deferred=False on the PROCESS_MESSAGE Task for "
                    f"instance {instance_id[:8]}... (previous_status="
                    f"{previous_instance_status!r}); the freshly-revived "
                    f"terminal instance has no in-flight turn to defer "
                    f"past, so defer semantics do not apply"
                )

            # 2. Insert the Task row in the same transaction as the
            #    MessageQueue row unless the in-window marker guard fires.
            #    The structural D13 fix makes Task the dispatch primitive;
            #    preserving MessageQueue while skipping Task prevents the
            #    about-to-be-paused instance from being claimed.
            #
            #    ``is_deferred`` (Phase 3 Part B1, 2026-06-27) is
            #    stamped at creation time so the defer-queue idle gate
            #    can recognise the row without a follow-up UPDATE.
            #    Default False matches every pre-existing caller; the
            #    orchestrator opts in via ``enqueue_message``. The
            #    ``is_deferred_for_task`` local carries the A1 revival
            #    carve-out override above so the revival carrier is
            #    NEVER born deferred.
            if deferred_pause_marker_set:
                # W1 — the dispatch Task was SKIPPED: the target was
                # NOT woken by this message.
                not_queued_reason = "deferred_pause_marker"
                logger.warning(
                    f"instance_messaging: SKIPPING PROCESS_MESSAGE Task creation "
                    f"for instance {instance_id[:8]}... — reason=marker "
                    f"(in-window race); MessageQueue row preserved as audit/record; "
                    f"KNOWN LIMITATION: message in narrow race window may not be "
                    f"delivered on resume. Follow-up: materialize "
                    f"_deferred_question_pause to DB (instances.pause_pending)."
                )
            else:
                task = Task(
                    task_type=TaskType.PROCESS_MESSAGE.value,
                    instance_id=instance_id,
                    message_id=message_id,
                    status=TaskStatus.PENDING.value,
                    # Naive-UTC digits for the naive created_at column
                    # (DC-A fix). This is the dispatch-mint stamp the
                    # job-view started_at derives from (D1).
                    created_at=now_utc_naive(),
                    is_deferred=is_deferred_for_task,
                    is_background=is_background,
                    # ``work_id`` is the linkage handle for the
                    # JobItem/Task pair (POC path) or a fresh UUID minted
                    # earlier in this method (legacy path). Always non-None
                    # at this point — see the early auto-generation
                    # immediately above this block. Passing it explicitly
                    # ensures ``task.work_id`` matches the value the caller
                    # intended (``enqueue_message_job``'s shared UUID); if
                    # we relied on ``default_factory`` alone the Task row
                    # would mint an unrelated UUID and the linkage contract
                    # (JobItem.job_id == Task.work_id) would be silently
                    # broken.
                    work_id=work_id,
                )
                session.add(task)
                if (
                    instance_for_pause_guard is not None
                    and instance_for_pause_guard.status
                    == InstanceStatus.PAUSED.value
                ):
                    logger.info(
                        f"instance_messaging: PROCESS_MESSAGE Task created for "
                        f"instance {instance_id[:8]}... with DB=PAUSED; relying "
                        f"on claim_pending_task SQL gate to defer until resume"
                    )
            # ``task.work_id`` was either inherited from the caller
            # (``enqueue_message_job``'s shared UUID, satisfying the
            # linkage contract with JobItem.job_id) or minted above.
            # No re-capture is needed; the local ``work_id`` already holds
            # the correct value even when the marker intentionally skips Task.

            # 3. Update instance status to RUNNING for any state that is
            #    NOT already RUNNING and NOT PAUSED. A terminal instance
            #    (COMPLETED / TERMINATED / ERROR / FAILED) is reactivated on
            #    a new message — "terminal" only records WHY the last run
            #    stopped; the checkpoint, message history, and LangGraph
            #    thread all persist in the DB and reload on the next
            #    graph.astream, so reviving a terminated instance is the
            #    same machinery as reviving a completed one (revive-fix,
            #    2026-07-01). PAUSED is intentionally excluded here — the
            #    messages endpoint routes pause through the explicit resume
            #    path; enqueue itself must not flip PAUSED so the
            #    cooperative pause gate (claim_pending_task excludes paused
            #    instances) and the resume cascade stay in control.
            # D4(ii/iii) race backstop — a FRESH read, not the identity
            # map. The hoisted pre-insert check already loaded this row
            # into the session, so a plain ``session.get`` would hand
            # back the CACHED object and the WARNING branch below could
            # never fire. ``populate_existing=True`` re-reads the row,
            # so an instance row deleted between the check and the
            # commit is still detected here (check-vs-commit race
            # backstop).
            instance = session.get(
                Instance, instance_id, populate_existing=True
            )
            if instance:
                instance_agent_id = instance.agent_id
                previous_status = instance.status
                is_terminal_revival = previous_status in (
                    InstanceStatus.COMPLETED.value,
                    InstanceStatus.TERMINATED.value,
                    InstanceStatus.ERROR.value,
                    InstanceStatus.FAILED.value,
                )
                if instance.status in (
                    InstanceStatus.IDLE.value,
                    InstanceStatus.WAITING_CHILDREN.value,
                ) or is_terminal_revival:
                    instance.status = InstanceStatus.RUNNING.value
                    status_changed_to_running = True
                    is_idle_to_running = previous_status == InstanceStatus.IDLE.value
                    if is_terminal_revival:
                        suffix = f" ({path_label})" if path_label else ""
                        logger.info(
                            f"Reactivating terminal instance {instance_id[:8]}... "
                            f"(was {previous_status}) for new message{suffix}"
                        )
                        # ─── Phase 3 — leader completion attestation,
                        # reset trigger (3): revive-from-COMPLETED via a
                        # NEW top-level user/mission message (fresh
                        # episode). The SAME single reset op clears
                        # ``attestation_denied_count`` AND
                        # ``completion_gate_escalated`` (leader ruling 2
                        # — both columns share the per-mission
                        # lifecycle). Discriminator: a user-driven fresh
                        # episode has BOTH ``priority == 1`` (default
                        # user — 0 is preempt) AND ``msg_type ==
                        # MessageType.HUMAN.value``. Internal reports
                        # (``internal_report:`` → COMPLETION_REPORT),
                        # error reports (``internal_error_report:`` →
                        # ERROR_REPORT), and agent-to-agent messages
                        # (``internal_agent:`` → AGENT) carry a different
                        # msg_type — those are NOT new missions and must
                        # NOT reset the counter (the counter SURVIVES
                        # internal revive — only the next user-driven
                        # fresh episode resets it).
                        #
                        # Same-transaction write: rides along with the
                        # status=RUNNING update above so the reset is
                        # atomic with the revive (no torn-write race
                        # window). The dispatch's "default else-branch
                        # stamps HUMAN" defect is acknowledged but NOT
                        # fixed here — the conjunction of priority==1
                        # AND msg_type==HUMAN guards against it (an
                        # internal caller stamping HUMAN with priority=0
                        # fails the priority check; an internal caller
                        # stamping HUMAN with priority=1 still passes,
                        # which is acceptable since the dispatch
                        # classifies that as a known bounded risk).
                        is_fresh_episode_user_message = (
                            priority == 1
                            and msg_type == MessageType.HUMAN.value
                        )
                        if is_fresh_episode_user_message:
                            instance.attestation_denied_count = 0
                            instance.completion_gate_escalated = False
                            # ─── D5(i) (completion-subsystem Phase 1):
                            # clear the O4 deny-epoch ledger too, in the
                            # SAME transaction as the column clears (this
                            # site is the transaction's status=RUNNING
                            # write — the reset rides along with it).
                            #
                            # ``instance_metadata`` is a plain
                            # ``JSONBType`` column WITHOUT mutable
                            # tracking, so the dict must be REASSIGNED
                            # (never mutated in place) or the write is
                            # silently dropped — the same caveat the
                            # append path documents
                            # (``repositories/instance/repository.py``
                            # ``increment_attestation_denied_count``).
                            #
                            # WHY: the epochs array is the O4 dedup key
                            # set. Left uncleared it grows without bound
                            # across episodes (KG-3) and a deny replayed
                            # under a PRE-reset epoch key would be
                            # silently swallowed instead of re-counting
                            # toward the bound. The failure direction of
                            # a bounded re-count is LOUD escalation,
                            # never a silent allow.
                            fresh_episode_metadata = dict(
                                instance.instance_metadata or {}
                            )
                            fresh_episode_metadata[
                                "attestation:denial_epochs"
                            ] = []
                            instance.instance_metadata = fresh_episode_metadata
                            # 7d4a3bd9 reviewer-flagged A1 (2026-09-26,
                            # stale-flag leak): the SessionState
                            # channels (substantive + progress) are
                            # checkpointed per-instance and survive
                            # the DB-column clears above. Without an
                            # explicit reset on the fresh-episode
                            # boundary, a prior episode that
                            # stamped ``attestation_any_substantive_
                            # deny=True`` would leak into the new
                            # episode and wrongly terminalize the
                            # FIRST bound exhaustion under v3 (the
                            # exhaustion composition gate reads the
                            # channel and would see substantive
                            # carried over from the prior episode —
                            # the never-spoke case would wrongly
                            # terminalize). The channels are reset
                            # HERE — same identity as the DB-column
                            # reset — so the new episode starts with
                            # both DB and SessionState clean.
                            logger.info(
                                f"Attestation ledger reset on fresh-episode "
                                f"revive: instance={instance_id[:8]}... "
                                f"(was {previous_status}) cleared "
                                f"attestation_denied_count, "
                                f"completion_gate_escalated and the "
                                f"attestation:denial_epochs ledger"
                            )
                            # ─── Proposal B PR1 (mission-record anchor):
                            # the revive epoch MINT — the existing clears
                            # above become the RECORDED CONSEQUENCE of
                            # this mint (lane 13: "the existing
                            # fresh-episode counter clear becomes the
                            # recorded consequence of this mint, not an
                            # accident of message shape"). RECORD-SIDE
                            # ONLY: this writes mission_records (new
                            # epoch, parent chain, founding_source=
                            # 'revive', founding_message_id=<this
                            # message>) and touches NOTHING else — no
                            # additional counter/flag/ledger write, no
                            # new terminal-status writer (the §2.4
                            # "generalize the clear to every boundary"
                            # policy is PR2+; the legacy clears above
                            # keep their exact current behavior).
                            #
                            # SAME-TRANSACTION: rides THIS
                            # WriteGuardSession so the epoch boundary is
                            # atomic with the revive (the mint's
                            # begin_nested savepoint keeps a mint failure
                            # from poisoning the enqueue's transaction —
                            # the wrapper then degrades to no-record and
                            # the enqueue proceeds unchanged).
                            mint_revive_epoch_fail_open(
                                getattr(
                                    self._manager, "mission_record_service", None
                                ),
                                instance_id,
                                session=session,
                                context_label="enqueue_fresh_episode_revive",
                                founding_message_id=message_id,
                            )
                # Naive-UTC digits (DC-A fix): last_activity_at is a
                # tz-naive column on PostgreSQL.
                instance.last_activity_at = now_utc_naive()
                instance.version = (instance.version or 1) + 1
            else:
                logger.warning(
                    f"Instance {instance_id} not found in database during message "
                    f"enqueue. This may indicate the instance was not properly persisted."
                )

            # 4. Create MESSAGE_RECEIVED event for event-sourced features
            role = "system" if msg_type == MessageType.SYSTEM.value else "user"
            message_data = {
                "message_id": message_id,
                "role": role,
                "content": message,
                "source": source,
                "created_at": now_utc_iso(),
            }
            event = Event(
                instance_id=instance_id,
                message_id=message_id,
                kind=EventKind.MESSAGE_RECEIVED.value,
                data=json.dumps(message_data),
                # Naive-UTC digits (DC-A fix) — naive column bind.
                created_at=now_utc_naive(),
            )
            session.add(event)

            # husk-recovery lane: optional in-transaction act-row sink.
            # Called INSIDE this WriteGuardSession, before commit, so the
            # lane's ledger act row + idempotency-key claim commit WITH
            # the enqueue (a duplicate key raises IntegrityError ⇒ rollback).
            if audit_sink is not None:
                audit_sink(session)

            session.commit()
            # Phase 5 event registry — class-2 bridge (T5.4/L-10): observe
            # the durable MESSAGE_RECEIVED row AFTER the commit.
            _event_registry_record("event_bus:message_received",
                                   instance_id=instance_id,
                                   message_id=message_id)
            # Capture the Task PK after commit + refresh so the caller
            # can surface it as ``AsyncMessageResult.job_id``. The marker
            # branch intentionally has no Task and leaves task_id=None.
            if task is not None:
                # ``task.id`` is populated by the autoincrement; refresh()
                # re-reads the row from the DB to pick it up.
                try:
                    session.refresh(task)
                    task_id = task.id
                except Exception as e:
                    # Should not happen — the insert succeeded (we're past
                    # commit). Log and continue with None so callers degrade
                    # gracefully (HTTP route doesn't read task_id).
                    logger.warning(
                        f"Failed to refresh Task row for message {message_id}: {e}"
                    )
                    task_id = None
                    # W1 — the Task row EXISTS (the commit succeeded);
                    # only the id read-back failed. The target WILL be
                    # woken — this is NOT the marker-guard case.
                    not_queued_reason = "task_id_refresh_failed"

        return _PreparedEnqueueContext(
            message_id=message_id,
            msg_type=msg_type,
            status_changed_to_running=status_changed_to_running,
            is_idle_to_running=is_idle_to_running,
            instance_agent_id=instance_agent_id,
            previous_status=previous_status,
            task_id=task_id,
            work_id=work_id,
            is_deferred=is_deferred,
            # 7d4a3bd9 reviewer-flagged A1 (2026-09-26, stale-flag
            # leak): thread the fresh-episode flag through the
            # prepared context so the user-message sentinel can be
            # stamped at ``_build_graph_input`` time (see the helper's
            # ``fresh_episode_attestation_reset`` parameter).
            is_fresh_episode_user_message=is_fresh_episode_user_message,
            # W1 — the not-queued reason travels with the context.
            not_queued_reason=not_queued_reason,
            # Proposal B PR1 — the mission carrier travels with the
            # context (the producer computed it; the claim path
            # re-reads it off the persisted MessageQueue row).
            mission_id=mission_id,
        )

    async def enqueue_message(
        self,
        instance_id: str,
        message: str,
        source: str = "api",
        priority: int = 1,
        images: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        is_deferred: bool = False,
        is_background: bool = False,
        work_id: str | None = None,
        work_id_required: bool = False,
        image_refs: list[str] | None = None,
        mission_id: str | None = None,
    ) -> "AsyncMessageResult":
        """Enqueue a message via the unified dispatcher.

        All messages flow through the same single dispatcher:

          1. ``_prepare_enqueued_message`` writes ``MessageQueue`` + ``Task``
             rows in a single transaction.
          2. ``worker_pool.notify_work()`` wakes a worker to claim the Task.

        No ``JobItem`` (job_queue_items) row is ever created for a message.
        This eliminates the dual-record coupling that caused the
        06f500af-class bugs.

        ``AsyncMessageResult.job_id`` is set to ``task.work_id`` (the
        stable cross-system UUID4 handle introduced in Phase 1, Batch
        3 of ``feature/virtual-job-management-surface``). The HTTP
        route discards ``job_id``; the ``job_continue`` tool returns it
        as ``new_job_id``. This supersedes the prior ``str(task_id)``
        adapter — the int PK was a stop-gap until ``work_id`` was
        added; the resolver now resolves ``work_id`` uniformly across
        ``task`` and ``job_queue_items``.

        ``is_deferred`` (Phase 3 Part B1, 2026-06-27): keyword-only
        marker that stamps the created Task row with
        ``Task.is_deferred=True``. The worker pool's idle gate holds
        the task until every non-defer queue is empty. Default False
        preserves the prior behaviour for every caller that does not
        opt in (HTTP route, telegram, scheduler, internal reports).
        Keyword-only on purpose — it is a forward-looking orchestrator
        affordance and threading it positionally would silently
        re-route existing traffic if a caller miscounted args.

        New-message-during-pause behaviour:

            When this method is called for a PAUSED instance, the
            ``_prepare_enqueued_message`` helper writes a fresh ``Task``
            row in PENDING status. The pause-gate in
            ``TaskRepository.claim_pending_task`` excludes PAUSED instances
            from worker claim. INTENDED BEHAVIOUR: messages queue in
            PENDING and are claimed the moment the instance resumes.
        """
        # Wrap the sync DB prelude in asyncio.to_thread so the session.commit()
        # inside `_prepare_enqueued_message` cannot block the event loop. Under
        # SQLite WAL write contention (busy_timeout=30s) a sync commit on the
        # event loop thread would wedge the loop completely — Ctrl+C ignored,
        # all APIs frozen. See the deadlock analysis in the experience docs.
        ctx = await asyncio.to_thread(
            self._prepare_enqueued_message,
            instance_id=instance_id,
            message=message,
            source=source,
            priority=priority,
            images=images,
            metadata=metadata,
            is_deferred=is_deferred,
            is_background=is_background,
            work_id=work_id,
            work_id_required=work_id_required,
            image_refs=image_refs,
            mission_id=mission_id,
        )

        # Phase 5 (Option B): when this message is being delivered via
        # the JobProcessor's message branch, ``ctx.work_id`` is the
        # shared UUID linking the Task ↔ JobItem. Stamp the
        # ``message_id`` onto the JobItem mirror so the cross-system
        # guard in ``claim_pending_task`` can correlate active MESSAGE
        # JobItems with their ``message_queue`` row. Failure is
        # non-fatal (same pattern as JobProcessor L1059-1069).
        if ctx.work_id:
            try:
                await asyncio.to_thread(
                    self._manager._job_queue_service._repository.stamp_message_id,
                    ctx.work_id,
                    ctx.message_id,
                )
            except Exception:
                logger.debug(
                    f"enqueue_message: stamp_message_id failed for "
                    f"work_id={ctx.work_id[:8]}...",
                    exc_info=True,
                )

        # Emit status_change event if status was changed to running
        if ctx.status_changed_to_running:
            await self._manager._live_hub.stream_status_change(
                instance_id, InstanceStatus.RUNNING.value, agent_id=ctx.instance_agent_id
            )

        # Trigger title generation for first message (fire-and-forget)
        # This fires when instance transitions from IDLE -> RUNNING with any message type
        self._maybe_trigger_title_generation(
            instance_id, message, ctx.is_idle_to_running
        )

        # Unified dispatch: notify the WorkerPool (Task row was already
        # written in the prelude, in the same transaction as the
        # MessageQueue row). No path-specific branch — the legacy
        # ``_job_queue_service.enqueue()`` call was eliminated in D13.
        #
        # Phase 2 / chat-source-worker-lane (D5 CRITICAL site #12):
        # route through the manager helper — both default + chat
        # pools receive the wake so a chat-prefixed row enqueued by
        # a registry mint (``registry.py:857 → enqueue_message_job →
        # instance_messaging.py``) is picked up by the chat pool even
        # when the default pool is saturated. Without this fan-out,
        # the feature's headline guarantee rides the 3s poll
        # fallback on the primary chat ingress path — EVERY chat
        # row traverses this seam. Consolidated via
        # :func:`safe_notify_all_pools` (Phase B) — the per-site
        # Mock-compat ``__dict__``-probe + try/except +
        # legacy-fixture fallback blocks (12+ lines) collapse to
        # one helper call.
        safe_notify_all_pools(
            self._manager,
            site_label="instance_messaging",
        )

        # ``job_id`` payload: ``task.work_id`` (UUID4) is the stable
        # cross-system handle minted by the Task model's
        # ``default_factory``. The HTTP ``send_message`` route discards
        # ``job_id`` entirely; the ``job_continue`` tool surfaces it as
        # ``new_job_id`` to the calling agent — both work because the
        # UUID4 is universally unique and the resolver
        # (``daemon.services.work_resolver``) accepts it on both the
        # ``task`` and ``job_queue_items`` sides of the union.
        # ``work_id`` is always populated by the Task model's
        # ``default_factory`` (NOT NULL on the column), so no fallback
        # is needed.
        job_id = ctx.work_id

        logger.debug(
            f"Enqueued message {ctx.message_id} for instance {instance_id} "
            f"task_id={job_id}"
        )

        return AsyncMessageResult(
            message_id=ctx.message_id,
            instance_id=instance_id,
            status="queued",
            job_id=job_id,
            # D4(iv) — the ``queued`` flag now MIRRORS whether the
            # PROCESS_MESSAGE Task row was actually created (the
            # deferred-pause marker guard is the only branch that skips
            # it; ``ctx.task_id`` is None exactly then). Before this the
            # field fell through to the dataclass default (``False``)
            # on EVERY plain enqueue, so a ``result.queued is False``
            # check could not discriminate and mis-fired on every
            # successful send. The ``status`` vocabulary is unchanged
            # (``"queued"`` on every build site) — no new value is
            # invented here.
            queued=ctx.task_id is not None,
            # W1 — WHY ``queued`` is False (marker-skip vs refresh-fail).
            # The tool prose must not claim "the target was NOT woken"
            # for the refresh-fail case — the Task row exists there.
            not_queued_reason=ctx.not_queued_reason,
        )

    @property
    def _job_repository(self) -> Any:
        """Access JobRepository through the manager's JobQueueService.

        Resolves to ``manager._job_queue_service._repository``. Returns
        ``None`` when the JobQueueService has not been wired yet (test
        fixtures that build ``InstanceManager`` directly without
        ``api.py`` lifespan). Callers MUST handle ``None`` gracefully —
        the POC ``enqueue_message_job`` skips JobItem creation when the
        repo is unavailable so the legacy ``enqueue_message`` path
        remains the fallback.
        """
        try:
            service = self._manager._job_queue_service
        except AttributeError:
            return None
        if service is None:
            return None
        return getattr(service, "_repository", None)

    async def enqueue_message_job(
        self,
        instance_id: str,
        message: str,
        source: str = "api",
        priority: int = 1,
        images: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        is_deferred: bool = False,
        is_background: bool = False,
        queue_id: str | None = None,
        image_refs: list[str] | None = None,
        idempotency_key: str | None = None,
        dispatch_chain: dict[str, Any] | None = None,
        mission_id: str | None = None,
        audit_sink: "Callable[[Any], None] | None" = None,
        work_id: str | None = None,
    ) -> "AsyncMessageResult":
        """Submit a message to the queue as a JobItem (Option B).

        Option B (synchronous Task contract): the ``MessageQueue`` and
        ``Task`` rows are created synchronously (via
        :meth:`_prepare_enqueued_message`) BEFORE the JobItem is
        enqueued, so the HTTP response can carry a real ``message_id``
        immediately. The ``JobProcessor._process_next_job`` message
        branch is then reduced to a wake-only step — it just calls
        ``worker_pool.notify_work()`` to surface the already-existing
        Task to a worker thread (the Task is created in PENDING by
        ``_prepare_enqueued_message`` and the worker pool's claim path
        picks it up).

        Architecture:
            1. Resolve the target instance's project_id + queue_id
               (cross-project guard, default ``system_parallel_queue``).
            2. Mint one UUID and call
               ``_prepare_enqueued_message(work_id=job_id, ...)`` to write
               the ``MessageQueue`` + ``Task`` rows in one transaction.
            3. Restore the synchronous RUNNING SSE and first-message title
               side effects after the transaction commits.
            4. Call ``JobQueueService.enqueue(job_type='message',
               instance_id=instance_id, job_id=job_id, ...)``. This creates
               the JobItem with the exact shared UUID and only then emits
               ``dispatch_bus.notify_new_job()`` to wake the
               ``JobProcessor``.
            5. Stamp the authoritative ``message_id`` onto the JobItem and
               return ``AsyncMessageResult`` with the real message ID,
               ``status='queued'``, and ``job_id == Task.work_id``.

        Concurrency: ``concurrency_limit`` on the resolved queue is
        NOW ENFORCED for messages. With a FIFO queue at
        ``concurrency_limit=1``, two messages to the same/different
        instances run strictly serially.

        Failure handling:
            * Any exception while resolving the queue or creating the Task
              propagates before a JobItem is visible to the dispatch bus.
            * If JobItem creation fails after the Task transaction commits,
              the Task remains the authoritative work item and the caller
              receives the enqueue error for normal recovery handling.

        Args:
            instance_id: Target instance ID (the existing instance that
                will receive the message).
            message: User content.
            source: Source tag (e.g. ``"api"``, ``"telegram:user:1"``).
            priority: 0=system, 1=user.
            images: Optional base64 images for vision messages.
            metadata: Optional metadata dict.
            is_deferred: Stamps ``Task.is_deferred=True`` on the
                created Task row so the worker pool's idle gate holds
                the task until every non-defer queue is empty.
            is_background: Stamps ``Task.is_background=True`` on the
                created Task row for background-queue routing.
            queue_id: Optional queue override. Validated against the
                target project; falls back to ``system_parallel_queue``
                on mismatch.
            idempotency_key: Optional deterministic key for at-most-once
                JobItem creation. When non-None, the underlying
                ``JobQueueService.enqueue`` consults the partial UNIQUE
                index on ``job_items.idempotency_key`` and returns the
                existing JobItem on collision. Phase 1 D4 — only the
                scheduler adapter passes a real key (gated to one-time
                schedules); other callers pass ``None``. Additive kwarg
                placed AFTER ``metadata`` per ADR-011; existing positional
                callers are unaffected.
            work_id: Optional caller-pre-generated linkage UUID. When
                non-None it is used VERBATIM as the shared id — it
                lands on BOTH ``Task.work_id`` (via
                ``_prepare_enqueued_message(work_id=...)``) and the
                JobItem's ``job_id`` (via
                ``JobQueueService.enqueue(job_id=...)``) — so a caller
                may arm a ``job_watchers`` row against it BEFORE this
                call makes the job dispatchable (the dispatch-bus
                notification fires inside ``enqueue``, so pre-arming
                here is the only race-free point; the
                ``job_watchers.job_id`` FK was deliberately removed to
                make that ordering legal). Contract: the supplied id
                MUST be a fresh uuid4 and MUST NOT be reused across
                jobs — this method does not validate or re-mint it.
                When None (the default) the linkage UUID is minted
                here exactly as before; behaviour is byte-identical.

        Returns:
            ``AsyncMessageResult`` with the real ``message_id`` (Task
            row's column), ``instance_id=instance_id``,
            ``status='queued'`` (waiting for slot), and ``job_id``
            populated as the JobItem's UUID4 (== ``Task.work_id``).
        """
        # --- Step 1: Resolve queue_id (reuse existing logic) ---
        # We need the instance's project_id (authoritative
        # ``instances.project_id`` column — NOT the LLM-controllable
        # ``instance_metadata.project_id``) and the resolved queue_id
        # (cross-project guard, default ``system_parallel_queue``).

        # 1a. Resolve project_id from the instance row.
        project_id_for_job: str | None = None
        instance_meta = None
        raw_project_was_none = True
        try:
            instance_meta = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
            if instance_meta is not None:
                raw_project_id = instance_meta.project_id
                if raw_project_id is not None:
                    raw_project_was_none = False
                project_id_for_job = normalize_project_id(raw_project_id)
        except Exception as project_err:
            logger.debug(
                f"enqueue_message_job: failed to resolve project_id "
                f"for instance {instance_id[:8]}...: "
                f"{type(project_err).__name__}: {project_err}"
            )

        if project_id_for_job is None:
            logger.warning(
                "Instance %s has no project_id; queue routing will use default",
                instance_id,
            )

        # 1b. Resolve agent_id from the instance (for JobItem row).
        agent_id_for_job = (
            instance_meta.agent_id if instance_meta is not None else None
        ) or "default"

        # 1b'. Resolve agent_tag from the instance when available.
        # Older Instance rows may not have ``agent_tag`` set — use
        # ``getattr`` with a default of None so the registry falls
        # back to the base metadata in that case.
        agent_tag_for_job = (
            getattr(instance_meta, "agent_tag", None)
            if instance_meta is not None
            else None
        )

        # 1c. Resolve queue_id (cross-project guard).
        queue_id_for_job: str | None = None
        # FIX 1 (idle-gate deadlock, 2026-08-10): track the resolved
        # queue's ``queue_type`` so we can derive ``is_deferred`` /
        # ``is_background`` from the queue's lane AFTER resolution.
        # Without this, the flags flow straight from the caller into
        # the Task row, and a defer/background queue's task carries
        # the wrong flag — the idle-gate predicate then counts it as
        # non-deferred/non-background work and the queue deadlocks.
        resolved_queue_type: str | None = None
        queue_repo = getattr(
            getattr(self._manager, "_job_queue_service", None),
            "_queue_repo",
            None,
        )
        queue_id_supplied = bool(queue_id and queue_id.strip())
        if project_id_for_job is not None:
            if queue_repo is not None:
                try:
                    if queue_id_supplied:
                        try:
                            requested = await asyncio.to_thread(
                                queue_repo.get, queue_id
                            )
                        except Exception as get_err:
                            logger.warning(
                                "enqueue_message_job: queue_repo.get "
                                f"failed for queue_id={queue_id!r} "
                                f"on project {project_id_for_job}: "
                                f"{type(get_err).__name__}: {get_err}; "
                                "falling back to default "
                                "system_parallel_queue"
                            )
                            requested = None
                        if (
                            requested is not None
                            and getattr(requested, "project_id", None)
                            == project_id_for_job
                        ):
                            queue_id_for_job = requested.queue_id
                            # Capture the queue_type for the flag override
                            # below — see FIX 1 comment above.
                            resolved_queue_type = getattr(
                                requested, "queue_type", None
                            )
                        else:
                            mismatch_reason = (
                                "not_found_or_repo_error"
                                if requested is None
                                else "wrong_project"
                            )
                            logger.warning(
                                "enqueue_message_job: caller-supplied "
                                f"queue_id={queue_id!r} is invalid "
                                f"({mismatch_reason}) for project "
                                f"{project_id_for_job}; falling back "
                                "to default system_parallel_queue"
                            )
                    if queue_id_for_job is None:
                        try:
                            queue = await asyncio.to_thread(
                                queue_repo.get_by_name,
                                project_id_for_job,
                                "system_parallel_queue",
                            )
                        except Exception as by_name_err:
                            logger.warning(
                                "enqueue_message_job: queue_repo."
                                "get_by_name failed for project "
                                f"{project_id_for_job}: "
                                f"{type(by_name_err).__name__}: "
                                f"{by_name_err}; leaving queue_id "
                                "unset on the JobItem"
                            )
                            queue = None
                        if queue is not None:
                            queue_id_for_job = queue.queue_id
                            # Capture the queue_type for the flag override
                            # below — see FIX 1 comment above.
                            resolved_queue_type = getattr(
                                queue, "queue_type", None
                            )
                except Exception as queue_lookup_err:
                    logger.debug(
                        f"enqueue_message_job: unexpected error "
                        f"resolving queue_id for project "
                        f"{project_id_for_job}: "
                        f"{type(queue_lookup_err).__name__}: "
                        f"{queue_lookup_err}"
                    )

        # --- Step 2: Mint the shared linkage ID and create the Task +
        # MessageQueue rows FIRST. The JobItem must not be visible to the
        # dispatch bus until its authoritative Task already exists.
        job_id = work_id or str(uuid.uuid4())

        # FIX 1 (idle-gate deadlock, 2026-08-10): override
        # ``is_deferred`` / ``is_background`` from the resolved queue's
        # ``queue_type``. Queue type is the source of truth for the
        # task flags — without this override, a defer/background queue's
        # task carries the caller-supplied (often False) flag,
        # ``TaskRepository.has_active_non_deferred_work`` /
        # ``has_active_non_background_work`` counts it as conflicting
        # work, and the defer/background idle-gate in
        # ``JobProcessor._process_next_job`` skips the queue — the
        # queue's JobItems never get activated and the Task stays
        # PENDING forever (deadlock). Helper kept module-level so the
        # rule is unit-testable without a full manager stack.
        is_deferred, is_background = _derive_task_flags_from_queue_type(
            resolved_queue_type,
            is_deferred=is_deferred,
            is_background=is_background,
        )

        # ── Linkage contract (structurally-safe site) ──
        # ``enqueue_message_job`` mints the shared linkage UUID itself
        # (``job_id`` above) and binds it as ``work_id`` here, so the
        # Task is born linked to its JobItem; the
        # ``AsyncMessageResult.job_id`` handed back below is built from
        # the SAME local. There is no re-mint seam to trip over, so —
        # unlike the observer / JobProcessor dispatch sites (which
        # delegate the mint to ``_prepare_enqueued_message`` and carry
        # the shared ``_assert_linkage_contract`` tripwire) — no
        # post-hoc tripwire is possible or needed on this path.
        #
        # Fix A (constitution Phase 0, approach-comparison.md row A):
        # set ``work_id_required=True`` to formally close the auto-mint
        # fail-open handle (D4) on the job-driven path. The
        # ``work_id=job_id`` argument above is unconditionally
        # populated from the local UUID minted at the top of this
        # method, so the flag is a structural guarantee rather than a
        # behavioural change — it ensures a future maintainer cannot
        # accidentally remove the ``work_id=job_id`` binding without
        # tripping the fail-closed ``work_id`` guard.
        ctx = await asyncio.to_thread(
            self._prepare_enqueued_message,
            instance_id=instance_id,
            message=message,
            source=source,
            priority=priority,
            images=images,
            metadata=metadata,
            is_deferred=is_deferred,
            is_background=is_background,
            work_id=job_id,
            work_id_required=True,
            # Proposal B PR1: the mission carrier rides through to the
            # MessageQueue row (reserved metadata key) exactly as on the
            # plain-enqueue path.
            mission_id=mission_id,
            # Phase 2 / clipboard-image-chat (round-2 amendment #27,
            # #28): forward image_refs to the prelude so the row
            # audit column carries refs and the checkpoint kwargs
            # stamp survives via ``_build_graph_input`` later.
            image_refs=image_refs,
            # husk-recovery lane: in-transaction act-row sink (default None
            # = byte-identical for every existing caller).
            audit_sink=audit_sink,
        )

        # Preserve the historical synchronous side effects from the
        # enqueue path: publish the RUNNING transition and start title
        # generation only after the message transaction has committed.
        if ctx.status_changed_to_running:
            await self._manager._live_hub.stream_status_change(
                instance_id, InstanceStatus.RUNNING.value, agent_id=ctx.instance_agent_id
            )
        self._maybe_trigger_title_generation(
            instance_id, message, ctx.is_idle_to_running
        )

        # --- W7 FIX (orphaned JobItem guard, 2026-07) ---
        # When the Phase 2 marker guard in ``_prepare_enqueued_message``
        # fires, the ``MessageQueue`` row is created (durable audit
        # record) but the ``Task`` row is SKIPPED to prevent
        # ``WorkerPool.claim_pending_task`` from claiming a spurious graph
        # turn during the cascade's DB-commit window. ``ctx.task_id`` is
        # ``None`` in that branch. Without this guard, the JobItem
        # creation below would enqueue an item that has NO Task to
        # claim — the JobProcessor would wake the dispatch bus, try to
        # surface a Task that doesn't exist, and the work would be
        # silently lost.
        #
        # We log a WARNING (the same level used elsewhere in this path
        # for skip events) and skip both the JobItem creation and the
        # downstream ``queued`` snapshot / message_id stamp. The
        # ``MessageQueue`` row remains in READY state for later
        # inspection; the narrow-window message may be lost (a known
        # limitation tracked under the C2 follow-up).
        if ctx.task_id is None:
            logger.warning(
                f"enqueue_message_job: SKIPPING JobItem creation for "
                f"instance {instance_id[:8]}... — reason=marker_guard "
                f"(Phase 2 deferred-pause race guard skipped the Task "
                f"row in _prepare_enqueued_message; MessageQueue "
                f"{ctx.message_id[:8]}... preserved as audit record)"
            )
            return AsyncMessageResult(
                message_id=ctx.message_id,
                instance_id=instance_id,
                status="queued",
                job_id=job_id,
                queued=False,
                # W1 (job-lane half) — carry WHY the JobItem was NOT
                # created. This branch covers BOTH not-queued cases: the
                # deferred-pause marker guard (``deferred_pause_marker`` —
                # the Task was SKIPPED, so the target was NOT woken) and
                # the post-commit id read-back failure
                # (``task_id_refresh_failed`` — the Task row EXISTS, so
                # the target WILL be woken). Both leave ``ctx.task_id``
                # None, so this is the single job-lane site where the
                # reason can be non-None.
                #
                # Before this the job lane returned ``queued=False`` with
                # ``not_queued_reason=None`` — the public HTTP lane
                # (``daemon/routers/messages.py``) surfaces ``queued`` to
                # the caller, so a reason-less result forced every
                # consumer to GUESS which of the two cases it was.
                not_queued_reason=ctx.not_queued_reason,
            )

        # --- Step 3: Enqueue the JobItem using the exact same UUID. ---
        # JobQueueService.enqueue emits the dispatch-bus notification only
        # after this call returns, so the JobProcessor can never observe a
        # message JobItem before its Task + MessageQueue rows exist.
        #
        # D4 FIX (close dedup-compensation gap, 2026-10-02):
        # ``enqueue`` is the at-most-once row claim, but ``enqueue_message_job``
        # is at-least-once for the prelude (Task + MessageQueue are written
        # BEFORE the JobItem claim, so the response can carry a real
        # ``message_id`` immediately). On a dedup HIT the substrate returns
        # the existing JobItem-A (job_id == JobItem-A.job_id, NOT the
        # locally-minted UUID-B); the phantom JobItem-A + Task-B + MQ-B
        # survive and the worker pool's claim path would execute the
        # scheduler trigger TWICE.
        #
        # Code-evidence verdict that DELETE (not re-target) is the only
        # correct compensation:
        #   * On the FIRST ``enqueue_message_job`` call, ``_prepare_enqueued_message``
        #     unconditionally writes Task-A (work_id=UUID-A) + MQ-A before
        #     the substrate claim (``enqueue_message_job``:2554-2571); the
        #     substrate then creates JobItem-A (job_id=UUID-A).
        #   * On the SECOND call with the same idempotency_key, the same
        #     prelude writes Task-B (work_id=UUID-B) + MQ-B; the substrate
        #     hits the partial UNIQUE index ``idx_job_idempotency`` and
        #     returns JobItem-A — its job_id is UUID-A, not UUID-B.
        # So Task-A + MQ-A ALWAYS exist on a dedup hit; the phantom rows
        # Task-B + MQ-B are pure duplicates. Re-targeting Task-B →
        # JobItem-A would create TWO live Tasks on ONE JobItem
        # (double execution); DELETE-only is the sole correct strategy.
        # See ADR-004 (at-most-once DISPATCH, not just at-most-once-row).
        enqueue_returned_job = await self._manager._job_queue_service.enqueue(
            agent_id=agent_id_for_job,
            message=message,
            source=source,
            project_id=project_id_for_job,
            priority=priority,
            metadata={
                **(metadata or {}),
                "images": images or [],
                "is_deferred": is_deferred,
                "is_background": is_background,
            },
            queue_id=queue_id_for_job,
            job_type="message",
            instance_id=instance_id,
            agent_tag=agent_tag_for_job,
            job_id=job_id,
            idempotency_key=idempotency_key,
            # F11: the delegation chain rides a KEYWORD, NEVER via
            # ``metadata`` — the service seam pops the reserved key out
            # of any caller-supplied metadata map, so a metadata-borne
            # chain would be erased before it reached the job row. This
            # is the channel that makes ``job_continue``'s chain
            # reachable at all (arch §7.3's hole).
            dispatch_chain=dispatch_chain,
        )

        # D4 compensation — F1(b) (fix/post-outage-recovery b2): classify
        # the substrate's answer on BOTH dedup arms. The pre-fix predicate
        # (returned job_id != mint) was BLIND on the terminal-fallback
        # MASQUERADE: the substrate logs a key match, re-inserts a fresh
        # row under a synthetic-suffix key carrying the CALLER's minted
        # job_id, and the compensation never ran — the phantom prelude
        # (Task-B + MQ-B) wedged (adjudicated 6105e198, 11m19s).
        # ``classify_dedup_outcome`` returns (genuine, masquerade); BOTH
        # arms route through ``compensate_dedup_hit`` — one reconcile
        # path, no bypass (F4). The masquerade arm is SCHEDULER-SCOPED:
        # for every other caller the terminal-fallback re-submit is
        # INTENTIONAL JobItem semantics (re-enqueue after done must keep
        # working), so they get the truthful warning log only — their
        # idempotency semantics are unchanged.
        genuine_dedup, fallback_masquerade = classify_dedup_outcome(
            supplied_key=idempotency_key,
            returned_job=enqueue_returned_job,
            local_job_id=job_id,
        )
        # Masquerade compensation is scoped to DIRECT slot fires only:
        # their SLOT-STABLE key (``scheduler:{sid}:slot:{run_at}``) must
        # never re-deliver — the slot is already claimed (at-most-once
        # per slot; the 6105e198 wedge).
        # The DEFERRED path uses generation-scoped keys
        # (``scheduler:{sid}:deferred:*``) and its terminal-bypass is a
        # DELIBERATE feature (re-attempt a delivery whose JobItem went
        # terminal — the deferred marker-miss fallback depends on the
        # substrate returning a fresh row). Compensating the deferred
        # path would break DEC-18's no-loss guarantee. Non-scheduler
        # callers keep their intentional terminal-fallback re-submit.
        # R3: the classification is SEGMENT-WISE (see
        # ``is_scheduler_direct_slot_key``) — a source_id slug that
        # itself carries a ``slot`` segment must not make a DEFERRED key
        # look direct (that would compensate a deferred delivery).
        _is_direct_slot_key = is_scheduler_direct_slot_key(idempotency_key)
        if fallback_masquerade and not _is_direct_slot_key:
            if source == "scheduler":
                logger.info(
                    "enqueue_message_job: deferred-path terminal fallback "
                    "observed (key %r → %r) — at-most-once is NOT enforced "
                    "here; the terminal-bypass re-delivers as designed "
                    "(DEC-18 marker-miss latch). No compensation.",
                    str(idempotency_key)[:24],
                    str(getattr(enqueue_returned_job, "idempotency_key", None))[:24],
                )
            else:
                logger.warning(
                    "enqueue_message_job: idempotency-key masquerade observed "
                    "for NON-scheduler source=%r (substrate terminal/TTL "
                    "fallback rewrote key %r → %r). Intentional re-submit "
                    "semantics preserved — NO compensation for this caller.",
                    source,
                    str(idempotency_key)[:16],
                    str(getattr(enqueue_returned_job, "idempotency_key", None))[:16],
                )
            fallback_masquerade = False
        dedup_hit: bool = genuine_dedup or fallback_masquerade
        # sched-fire-watch F1 defaults: NO compensation ran ⇒ no arm to
        # report (the constructor defaults on AsyncMessageResult).
        result_dedup_arm: str | None = None
        result_dedup_job_cancelled: bool = False
        if dedup_hit:
            _comp = await compensate_dedup_hit(
                task_repo=getattr(self._manager, "_task_repo", None),
                queue_repository=self._queue_repository,
                phantom_task_id=ctx.task_id,
                phantom_message_id=ctx.message_id,
                real_job_id=getattr(enqueue_returned_job, "job_id", None)
                or job_id,
                local_job_id=job_id,
                cancel_job_fn=(
                    getattr(
                        getattr(self._manager, "_job_queue_service", None),
                        "cancel_job",
                        None,
                    )
                ),
                masquerade=fallback_masquerade,
            )
            # Rebind local ``job_id`` so the downstream snapshot /
            # stamp_message_id / AsyncMessageResult operate on the
            # authoritative row: JobItem-A on the genuine arm; on the
            # masquerade arm the fallback row (now cancelled — dead,
            # loud, never silently re-used; the scheduler's
            # durable-evidence / taskless guards observe the cancelled
            # Task and fail the fire non-consumingly).
            job_id = _comp["job_id"]
            # sched-fire-watch F1 (leader adjudication 2026-12-01 @
            # 06ea33c33): REPORT the arm on the result so the scheduler's
            # watch-settle can DROP the creator's watch on a masquerade
            # (the fallback row is a phantom that was just cancelled — a
            # watch left keyed on it revives the creator for a fire that
            # never happened). Computed AFTER the deferred-path reset
            # above: the deferred lane's deliberate terminal-bypass
            # (DEC-18) resets ``fallback_masquerade`` to False and never
            # compensates ⇒ ``dedup_arm`` stays None ⇒ the caller KEEPS
            # its row (the fresh row IS the live delivery).
            result_dedup_arm = (
                "masquerade" if fallback_masquerade else "genuine"
            )
            result_dedup_job_cancelled = bool(
                _comp.get("job_cancelled", False)
            )

        # Snapshot queue capacity synchronously after the JobItem exists. The
        # newly-created item is still in the ``queued`` admission bucket, so it
        # is deliberately excluded from ``active_count``. This avoids relying
        # on the JobProcessor's later queued -> active claim timing.
        queued = False
        if queue_repo is None or queue_id_for_job is None:
            logger.warning(
                "enqueue_message_job: unable to snapshot queue capacity for "
                "job %s (queue repository or queue_id unavailable); "
                "defaulting queued=False",
                job_id[:8],
            )
        else:
            try:
                queue = await asyncio.to_thread(queue_repo.get, queue_id_for_job)
                concurrency_limit = (
                    getattr(queue, "concurrency_limit", None)
                    if queue is not None
                    else None
                )
                if concurrency_limit is None:
                    logger.warning(
                        "enqueue_message_job: queue %s missing or has no "
                        "concurrency_limit; defaulting queued=False for job %s",
                        queue_id_for_job,
                        job_id[:8],
                    )
                else:
                    admission_counts = await asyncio.to_thread(
                        queue_repo.count_jobs_by_admission,
                        queue_id_for_job,
                    )
                    active_count = int(admission_counts.get("active", 0))
                    queued = active_count >= int(concurrency_limit)
            except Exception as capacity_err:
                logger.warning(
                    "enqueue_message_job: failed to snapshot queue capacity "
                    "for queue %s and job %s: %s: %s; defaulting queued=False",
                    queue_id_for_job,
                    job_id[:8],
                    type(capacity_err).__name__,
                    capacity_err,
                )
                queued = False

        # Stamp the message_id onto the JobItem for cross-system correlation.
        # This remains best-effort for compatibility with the historical path:
        # Task + MessageQueue creation and queue admission have already succeeded.
        #
        # D4 dedup path: SKIP the stamp. The FIRST ``enqueue_message_job``
        # call already stamped ``JobItem-A.metadata.message_id`` with
        # ``message_id-A``. Overwriting with the SECOND call's
        # ``ctx.message_id`` (a DIFFERENT UUID4) would break the
        # cross-system correlation — ``MessageQueue.message_id`` row
        # ``MQ-A`` (preserved by the FIRST call) would no longer match
        # ``JobItem-A.metadata.message_id``. We return the ORIGINAL
        # stamped message_id below.
        if not dedup_hit:
            try:
                await asyncio.to_thread(
                    self._manager._job_queue_service._repository.stamp_message_id,
                    job_id,
                    ctx.message_id,
                )
            except Exception:
                logger.debug(
                    f"enqueue_message_job: stamp_message_id failed for job "
                    f"{job_id[:8]}...",
                    exc_info=True,
                )

        # Resolve the message_id we hand back to the caller. On a
        # dedup hit the FIRST call's stamp is the source of truth for
        # cross-system correlation (``JobItem-A.metadata.message_id``
        # ↔ ``MessageQueue-A.message_id``); the SECOND call's UUID
        # ``ctx.message_id`` would point at the deleted ``MQ-B`` row
        # after compensation.
        if dedup_hit:
            original_message_id: str | None = None
            try:
                original_metadata = getattr(
                    enqueue_returned_job, "job_metadata", None
                ) or {}
                original_message_id = original_metadata.get("message_id")
            except Exception:
                original_message_id = None
            if not original_message_id:
                # Belt-and-suspenders: the FIRST call's stamp could
                # have failed (best-effort path); fall back to the
                # current stamp so the caller still gets a usable id.
                logger.warning(
                    f"enqueue_message_job: dedup hit but JobItem-A "
                    f"{job_id[:8]}... has no stamped message_id "
                    "(first call's stamp_message_id may have failed); "
                    "stamping now with the second call's message_id "
                    "and returning it as a best-effort fallback"
                )
                try:
                    await asyncio.to_thread(
                        self._manager._job_queue_service._repository.stamp_message_id,
                        job_id,
                        ctx.message_id,
                    )
                except Exception:
                    logger.debug(
                        "enqueue_message_job: best-effort stamp on "
                        "dedup hit failed; returning ctx.message_id "
                        "without cross-system correlation",
                        exc_info=True,
                    )
                original_message_id = ctx.message_id
            returned_message_id: str = original_message_id
        else:
            returned_message_id = ctx.message_id

        # Do not notify the WorkerPool here. The JobProcessor's message
        # branch is the wake-only handoff after queue slot admission;
        # waking here would bypass that gate.
        # W2 fix — project-less fallback. When the authoritative instance project
        # was None, JobQueueService.enqueue already called notify_new_job with
        # the normalized system project (which works today), but this belt-and-suspenders
        # fallback calls notify_all() to guarantee the wakeup reaches every known
        # project + the global event. Safe getattr keeps it inert when the bus
        # isn't wired (e.g. unit tests with a bare MagicMock manager).
        if raw_project_was_none:
            bus = getattr(
                getattr(self._manager, "_job_queue_service", None),
                "_dispatch_bus",
                None,
            )
            if bus is not None and hasattr(bus, "notify_all"):
                try:
                    bus.notify_all()
                except Exception as bus_err:
                    logger.debug(
                        f"enqueue_message_job: notify_all fallback failed "
                        f"for project-less instance {instance_id[:8]}...: "
                        f"{type(bus_err).__name__}: {bus_err}"
                    )
        return AsyncMessageResult(
            message_id=returned_message_id,
            instance_id=instance_id,
            status="queued",
            job_id=job_id,
            queued=queued,
            # W1 (job-lane half) — thread the reason here too, so the job
            # lane NEVER returns a result without the reason attached. On
            # this (normal) path the Task row WAS created, so the reason
            # is None — but the kwarg is passed UNCONDITIONALLY so the
            # result object's shape is identical on every job-lane exit.
            # (``queued`` on this path reflects QUEUE CAPACITY, a
            # different axis from the not-queued REASON; the two are
            # independent and must not be conflated.)
            not_queued_reason=ctx.not_queued_reason,
            # sched-fire-watch F1 — the dedup arm this call's compensation
            # took (None when none ran: no key, no hit, or the DEFERRED
            # lane's deliberate terminal-bypass). NEVER a ``queued``
            # derivative — the two axes are independent.
            dedup_arm=result_dedup_arm,
            dedup_job_cancelled=result_dedup_job_cancelled,
        )

    async def _amend_mission_anchor_at_delivery(
        self,
        *,
        instance_id: str,
        message_id: str,
        is_p1_human: bool,
        mission_id: str | None,
    ) -> None:
        """Re-found the mission anchor at DELIVERY (Proposal B PR2, ruling ③).

        The re-founding amendment seam (proposal-b §2.2): "a new p1-HUMAN
        user-lane message landing on an instance whose epoch is open
        updates ``founding_message_id``". The amendment fires AT
        DELIVERY — the message tap site — not at enqueue time and not
        when the delegation window is scanned. That is what kills the
        ~14-minute mid-turn correction lag seam: the anchor is a DURABLE
        row, visible to the gate at would-be END, even while the
        window's content is still being drained.

        PRECONDITIONS (all must hold):
        * the delivered message is p1-HUMAN (the ledger's
          ``priority == 1 AND type == HUMAN`` — the carried
          ``is_fresh_episode_user_message`` flag, computed ONCE at the
          producer and threaded here; never re-derived here);
        * a mission epoch is OPEN for this instance.

        THE ANCHOR-INSTANCE GUARD (the targeting guard): the
        amendment may only re-found the epoch whose ANCHOR is the
        DELIVERING instance. The carrier names the mission the delivery
        belongs to; if it names a FOREIGN mission (another instance's
        epoch — e.g. a commissioner epoch carried onto a worker's
        delivery), the amendment is REFUSED and the delivery DEGRADES TO
        THE LEGACY LADDER (the gate keeps deriving the anchor from the
        message ladder — today's behavior, exactly). Without the guard,
        a worker's delivery would re-found the COMMISSIONER's epoch
        (moving the commissioner's anchor to a worker's message id).

        The guard is F2-bounded: the amend write itself is guarded on
        the epoch being OPEN (``UPDATE ... WHERE status='open'``), so a
        closed epoch is never rewritten and a stale carrier is a safe
        no-op.

        MODE ``off`` SHORT-CIRCUIT: the whole subsystem is off (no
        mints, no records) — the amendment would be a no-op anyway, so
        the guard short-circuits BEFORE the two DB reads and pays no
        per-delivery read cost. The mode is read through the CACHED
        resolver (the house switch pattern — restart-read, no env
        re-read per call).

        FAIL-OPEN: the amendment is a RECORD write — it must never break
        the delivery. Any failure is logged at WARNING and swallowed.
        """
        if not is_p1_human or not message_id or not instance_id:
            return
        if _mission_records_mode_is_off():
            # The subsystem is off — nothing to amend (and no reads to
            # pay for). The cached resolver never raises.
            return
        try:
            service = getattr(self._manager, "mission_record_service", None)
            if service is None:
                return
            target_mission_id = mission_id
            if not target_mission_id:
                # No carrier (the lane did not resolve a mission — e.g.
                # the record was off when the message was enqueued).
                # Resolve the OPEN epoch of THIS instance through the
                # manager's public facade (no private-attribute reach).
                target_mission_id = await asyncio.to_thread(
                    self._manager.get_open_mission_id,
                    instance_id,
                )
                if not target_mission_id:
                    return
            # ── The anchor-instance guard (see the docstring) ─────────
            anchor_instance_id = await asyncio.to_thread(
                self._manager.get_mission_anchor_instance_id,
                target_mission_id,
            )
            if anchor_instance_id is None:
                # READ FAULT (or a vanished row) — NOT a foreign
                # mission. The causes are DIFFERENT and must not be
                # reported as one: a missing anchor is an UNKNOWN
                # (fail-open → refuse the amendment; the legacy ladder
                # stays in charge), while a foreign anchor is a
                # DECISION (the carrier names another instance's epoch).
                logger.info(
                    "mission_records: amend-at-delivery skipped for %s… — "
                    "the anchor of the target mission (%s…) is unknown "
                    "(read fault or a vanished row) — the anchor stays "
                    "as-is (legacy ladder)",
                    instance_id[:8],
                    target_mission_id[:8],
                )
                return
            if anchor_instance_id != instance_id:
                # FOREIGN mission — refuse the amendment and degrade to
                # the legacy ladder. Logged at INFO: the degradation is
                # expected and benign (the carrier names another
                # instance's epoch), but it must not be SILENT.
                logger.info(
                    "mission_records: amend-at-delivery refused for %s… — "
                    "the carrier names a foreign mission (%s…, anchor=%s…) "
                    "— the anchor stays as-is (legacy ladder)",
                    instance_id[:8],
                    target_mission_id[:8],
                    anchor_instance_id[:8],
                )
                return
            from .mission_record_service import amend_anchor_fail_open

            await asyncio.to_thread(
                amend_anchor_fail_open,
                service,
                target_mission_id,
                message_id,
            )
        except Exception as amend_exc:  # noqa: BLE001 — never break delivery
            logger.warning(
                "mission_records: amend-at-delivery failed for %s…: %s: %s "
                "— the delivery continues without the amendment",
                instance_id[:8],
                type(amend_exc).__name__,
                amend_exc,
            )

    async def _process_message_with_tracking(
        self,
        instance_id: str,
        message: str,
        message_id: str,
        cancellation_token: CancellationToken | None = None,
        is_retry: bool = False,
        retry_count: int = 0,
        message_source: str | None = None,
        images: list[str] | None = None,
        silent: bool = False,
        task_context: str | None = None,
        image_refs: list[str] | None = None,
        *,
        is_fresh_episode_user_message: bool = False,
        mission_id: str | None = None,
    ) -> "MessageResult":
        """Process message with activity tracking and cancellation support.

        On retry, resumes from checkpoint instead of re-sending message
        to prevent duplicate execution.

        Args:
            instance_id: The instance ID.
            message: The message content.
            message_id: The queue message ID.
            cancellation_token: Optional token to check for cancellation.
            is_retry: If True, attempt to resume from checkpoint.
            message_source: Source of the message (e.g., "agent:xxx", "api", "telegram:xxx").
            images: Optional list of base64-encoded images for multimodal content.
            silent: If True, resume from checkpoint without injecting any message.
            task_context: Optional pre-formatted ``[SYSTEM CONTEXT: Task Context]``
                markdown block passed by the parent's ``send_message(context=...)``
                tool call. Threaded through ``message_metadata`` →
                ``ProcessingContext.task_context`` → this kwarg. Injected as a
                persistent HumanMessage BEFORE the task message on first attempt
                (skipped on retry because the message is checkpointed on turn 1).
            is_fresh_episode_user_message: P0 hotfix (review-2) — True when
                this message is a user-driven fresh episode (priority==1 AND
                msg_type==HUMAN per the ledger at
                ``_prepare_enqueued_message``:2009-2013). Threaded via
                ``ProcessingContext`` from ``task_processor._process`` (the
                canonical carrier across the enqueue→process boundary);
                ``False`` is the safe default for the cascade-resume
                direct-dispatch site (which bypasses enqueue) and any other
                non-enqueued dispatch.
            mission_id: Proposal B PR1 — the mission carrier. Threaded
                from the persisted MessageQueue row's reserved
                ``__ens_mission_id__`` metadata key via
                ``ProcessingContext.mission_id`` (``task_processor._process``
                reads it at claim). Consumed ONLY by the
                ``user_message_entry`` tap (stamps
                ``message_metadata.mission_id`` at delivery) and the
                HumanMessage ``mission_id`` kwargs stamp — record-side
                writes; NO gate/census/anchor read consumes it in PR1.
                ``None`` (default) is byte-identical pre-PR1 behavior.

        Returns:
            MessageResult with response data.

        Raises:
            OperationCancelledError: If cancellation is requested.
        """
        from ..manager import MessageResult

        # ── PHASE 3 — G2: the turn-start supersession fence ──────────
        # BEFORE the terminal-row reactivation (``_revive_terminal_instance``)
        # and therefore before the ONLY production ``graph.astream``: a
        # superseded target aborts the turn here. Separate predicate —
        # the DEDICATED record by ROW EXISTENCE, never a terminal-set
        # membership (§3.1.1). DEFAULT read-error posture is fail_open
        # (NEUTRAL — today's behaviour); only the operator's audited
        # ``fail_closed`` OPT-IN refuses an unreadable record, with the
        # DISTINCT ``supersession-read-failed`` token. Internal fan-out:
        # NO audit row; a P-LOG-BOUND-coalesced log line.
        from daemon.services.supersession import arefuse_if_superseded

        await arefuse_if_superseded(
            instance_id=instance_id,
            site="G2:_process_message_with_tracking",
            surface="G2",
            engine=getattr(self._manager, "engine", None),
            source=message_source,
            settings_service=getattr(self._manager, "_settings_service", None),
            label="turn start",
        )

        # ── Terminal-row reactivation (turn-start chokepoint,
        # 2026-10-31 — 9f0ed4f5 incident family) ────────────────────
        # A root whose row reads terminal (COMPLETED / TERMINATED /
        # ERROR / FAILED) while its child tree is LIVE must not run
        # turns with zero status writes. The enqueue-time flip in
        # ``_prepare_enqueued_message`` (below, ~:2569) covers the
        # enqueue leg only; lanes that bypass enqueue — the
        # child-completion PROCESS_REPORT delivery Task (minted in the
        # child's completion txn; the claim gate excludes only
        # PAUSED/TERMINATED so a COMPLETED root's report Task IS
        # claimable and its delivery turn previously ran with NO
        # status write at all), cascade-resume, and
        # resume_processing_job — all converge on this funnel. At
        # turn start a terminal row is flipped to RUNNING via the
        # ``_revive_terminal_instance`` pattern (manager.py):
        # PAUSED-exempt by construction (PAUSED is not in the
        # terminal set), guarded row write with an explicit commit,
        # version bump + ``last_activity_at`` refresh. This is a ROW
        # WRITE, not a revive decision: no revive budget is consumed
        # and F7 revivable-terminal semantics are untouched.
        # Best-effort fail-open: a failed flip never blocks the turn.
        _reactivate = getattr(
            self._manager, "_revive_terminal_instance", None
        )
        if _reactivate is not None:
            try:
                await _reactivate(instance_id)
            except Exception as _reactivate_exc:  # noqa: BLE001 — fail-open
                logger.warning(
                    "turn-start terminal-row reactivation failed for "
                    "%s... (non-fatal, delivery proceeds): %s: %s",
                    instance_id[:8],
                    type(_reactivate_exc).__name__,
                    _reactivate_exc,
                )

        # ── <meta> tag parsing (parent-dispatch only) ────────────
        # Strip ``<meta>...</meta>`` control blocks ONLY when the
        # message came from a parent agent dispatching to this child
        # worker — i.e. ``message_source`` starts with
        # ``internal_agent:`` and is NOT a job-event ping
        # (``internal_agent:job_event:``). User / API / telegram /
        # ``internal_report:`` / ``internal_error_report:`` / None
        # all pass through untouched: stripping their tags would
        # leak control-plane syntax into the user-visible message
        # and create a hijack surface where a child LLM's stray
        # ``<meta>`` could mutate the parent's skill set.
        #
        # The carve-out mirrors the inverse of the C3
        # ``is_completion_report`` carve-out below — same prefixes,
        # opposite selection (parent dispatch vs. internal pings).
        # ``_meta_skill`` stays ``None`` for non-parent sources and
        # is consumed by the C3 block further down.
        _meta_skill: str | None = None
        _is_parent_dispatch = (
            message_source is not None
            and message_source.startswith("internal_agent:")
            and not message_source.startswith("internal_agent:job_event:")
        )
        if _is_parent_dispatch and message and isinstance(message, str):
            message, _meta = parse_meta_tag(message)
            _meta_skill = extract_load_skill(_meta)
            if _meta_skill is not None:
                logger.info(
                    f"[MetaTag] Extracted load_skill='{_meta_skill}' "
                    f"for instance {instance_id[:8]}..."
                )

        # Get instance graph (will lazy-load from DB if needed)
        # Note: get_instance() now handles MCP preload internally
        graph = await self._manager.get_instance(instance_id)
        
        # Create activity callback for this message - use repository for activity updates
        activity_callback = ActivityCallbackHandler(
            self._queue_repository, 
            message_id,
            update_interval_seconds=5.0
        )
        
        # Build callbacks list
        callbacks: list[BaseCallbackHandler] = [activity_callback]
        
        # Add cancellation callback if token provided
        if cancellation_token:
            # Check cancellation before starting
            cancellation_token.check()
            cancellation_callback = CancellationCallbackHandler(
                cancellation_token=cancellation_token
            )
            callbacks.append(cancellation_callback)
        
        config = {
            "configurable": {"thread_id": instance_id},
            "callbacks": callbacks,
            # Base recursion limit; overridden below once the agent
            # metadata is resolved so per-agent multipliers apply.
            "recursion_limit": self._config.limits.graph_recursion_limit,
        }
        
        # Variables for checkpoint-based streaming
        final_content = ""
        last_ai_message = None
        
        # Determine the effective source for progressive dispatch
        dispatch_source: str | None = None
        if message_source:
            # C1 fix: Only treat internal_report:* and internal_error_report:* as completion reports.
            # internal_agent:* is agent-to-agent communication, NOT a completion report,
            # so it must NOT trigger original_source lookup/replacement.
            is_internal_report = (
                message_source.startswith("internal_report:") or
                message_source.startswith("internal_error_report:")
            )
            # System-origin infrastructure messages (``system:*``,
            # e.g. the waiting-children watchdog's
            # ``system:watchdog`` hang notice) resolve their dispatch
            # source the SAME way internal reports do — look up the
            # instance's original external source — instead of
            # stamping themselves into ``original_source``. Without
            # this guard a watchdog notice to a parent that never had
            # an external message would (a) pollute
            # ``instances.instance_metadata.original_source`` with
            # ``system:watchdog`` and (b) send every progressive AI
            # chunk of the woken turn to the source dispatcher under
            # a bogus ``system:watchdog`` target (harmless no-op, but
            # log noise + wrong semantics). With it, a
            # telegram-originated parent still dispatches to telegram
            # after a watchdog wake, and an api-originated parent
            # simply has no external dispatch (``source`` without a
            # real adapter).
            is_system_origin = message_source.startswith("system:")
            if is_internal_report or is_system_origin:
                # This is an internal message (completion report, error report, etc.)
                # Retrieve the original external source from instance metadata.
                # Wrap the sync DB read in ``asyncio.to_thread`` to keep the
                # event loop responsive (see deadlock analysis in experience docs).
                instance_meta = await asyncio.to_thread(
                    self._manager._instance_repository.get, instance_id
                )
                if instance_meta is not None and instance_meta.instance_metadata is not None:
                    dispatch_source = instance_meta.instance_metadata.get("original_source")
                if not dispatch_source and is_internal_report:
                    # Missing original_source is only noteworthy for a
                    # genuine internal report (something external
                    # SHOULD have preceded it). A system-origin notice
                    # (``system:*``) to an instance with no external
                    # history simply has no external dispatch target —
                    # expected, not a warning.
                    logger.warning(
                        f"No original_source found for instance {instance_id[:8]}... "
                        f"(message_source={message_source})"
                    )
            else:
                # This is an external message - store as original source for future internal reports
                dispatch_source = message_source
                # Wrap the sync DB read in ``asyncio.to_thread`` for the same
                # event-loop responsiveness reason as above.
                instance_meta = await asyncio.to_thread(
                    self._manager._instance_repository.get, instance_id
                )
                if instance_meta is not None and instance_meta.instance_metadata is not None:
                    current = instance_meta.instance_metadata.get("original_source")
                    if not current and not message_source.startswith("internal_"):
                        logger.debug(f"[DISPATCH] storing original_source: instance={instance_id}, source={message_source}, current={current}")
                        # Sync DB write — wrap in ``asyncio.to_thread``.
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id, "original_source", message_source,
                        )
                    else:
                        logger.debug(f"[DISPATCH] original_source already set: instance={instance_id}, current={current}, skipping source={message_source}")
                else:
                    # Instance metadata doesn't exist yet, set it directly
                    if not message_source.startswith("internal_"):
                        logger.debug(f"[DISPATCH] storing original_source: instance={instance_id}, source={message_source}, current=None")
                        # Sync DB write — wrap in ``asyncio.to_thread``.
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id, "original_source", message_source,
                        )

        # Compute ``is_completion_report`` once at the top of the method.
        # It's consumed in two places:
        #   1. The project-context gate below (skip injection when an
        #      internal completion/error/agent report is the source).
        #   2. The meta-tag REPLACE gate further down (Fix 1+2) — must
        #      be in scope on both retry and non-retry paths because
        #      the REPLACE block runs unconditionally.
        is_completion_report = (
            message_source is not None and (
                message_source.startswith("internal_report:") or
                message_source.startswith("internal_error_report:") or
                message_source.startswith("internal_agent:job_event:")
            )
        )

        # Resolve the agent metadata ONCE at the top of the messaging
        # path so the ``assemble_context_messages()`` orchestrator call
        # further down has the versioned (vs base) agent metadata in
        # hand. The orchestrator consults it for the agent's skill
        # injection flags / team membership / tools allowlist — keeping
        # a single resolve here avoids re-resolving inside
        # ``agent_node`` and guarantees the versioned meta is honoured
        # for v2 / tagged agents.
        #
        # Cheap lookup — the registry is in-memory; only the registry
        # cache miss case hits disk. ``None`` is treated as the
        # default for any caller that doesn't have a resolvable
        # agent_id.
        #
        # Resolution reuses :meth:`_resolve_agent_meta_from_row` so the
        # versioned (``get_version`` → ``get_resolved``) fallback lives
        # in one place (S2 fix preserved by the helper).
        _instance_row_for_meta: Any | None = None
        _messaging_agent_meta: Any | None = None
        try:
            _instance_row_for_meta = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
            _messaging_agent_meta = self._resolve_agent_meta_from_row(
                _instance_row_for_meta
            )
        except Exception as _meta_exc:  # pragma: no cover - defensive
            logger.debug(
                f"[Messaging] Failed to resolve agent_meta for "
                f"{instance_id[:8]}...: {_meta_exc}"
            )
            _messaging_agent_meta = None

        # Apply the per-agent recursion-limit override / multiplier now
        # that the agent metadata is resolved. ``config`` is not
        # consumed until the astream call below, so updating it here is
        # safe and lets long-running working agents (e.g. worker, coder)
        # exceed the global step quota. Reuses the already-resolved
        # ``_messaging_agent_meta`` (no second registry lookup).
        config["recursion_limit"] = self._resolve_recursion_limit_for_meta(
            _messaging_agent_meta
        )

        # Per-agent turn-step budget (live at the dispatch site). Mirrors
        # the recursion-limit override above: resolve from the already-
        # resolved agent metadata and the operator's per-class table, then
        # clamp below the effective recursion ceiling. ``config`` is not
        # consumed until the astream call below, so updating
        # ``config["configurable"]`` here is safe.
        _turn_step_budget_agent_class: str | None = None
        try:
            from ..registry import compose_agent_space_key

            # Two label sources, IN ORDER: the instance row first
            # (authoritative ``agent_id``/``agent_tag``), then the
            # resolved meta (``id``/``version_tag``). First non-empty
            # label wins — ``compose_agent_space_key`` returns ``None``
            # for a missing base id, so ``None``/``""`` means "try the
            # next source".
            for _base_id, _tag in (
                (
                    getattr(_instance_row_for_meta, "agent_id", None),
                    getattr(_instance_row_for_meta, "agent_tag", None),
                ),
                (
                    getattr(_messaging_agent_meta, "id", None),
                    getattr(_messaging_agent_meta, "version_tag", None),
                ),
            ):
                _label = compose_agent_space_key(_base_id, _tag)
                if _label:
                    _turn_step_budget_agent_class = _label
                    break
        except ImportError as _label_exc:  # pragma: no cover - defensive
            # A failing ``from ..registry import compose_agent_space_key``
            # raises ``ImportError`` (incl. ``ModuleNotFoundError``), so
            # that — not ``NameError`` — is what this guard catches.
            # ``_instance_row_for_meta`` is initialised above, so no
            # ``NameError`` can arise here. Degrade to no label (the guard
            # then falls back to the instance id for its lane); the
            # DEBUG names the cause so the degrade path is observable.
            logger.debug(
                f"[Messaging] Failed to derive turn-step-budget agent class "
                f"for {instance_id[:8]}...: {_label_exc}"
            )
            _turn_step_budget_agent_class = None

        config["configurable"]["turn_step_budget"] = (
            self._resolve_turn_step_budget_for_meta(
                _messaging_agent_meta,
                ceiling=config["recursion_limit"],
                agent_class=_turn_step_budget_agent_class,
            )
        )
        if _turn_step_budget_agent_class:
            config["configurable"]["agent_id"] = _turn_step_budget_agent_class

        # ── Hybrid Context Injection (2026-07-29) ─────────────────────────
        # Capture the once-per-instance ``project_injected`` flag from
        # the DB BEFORE any of the project / shared-context injection
        # writes below flip it. The captured value drives
        # :func:`daemon.services.context_messages.assemble_context_messages`
        # later in this function: ``False`` ⇒ build the persistent
        # project + shared-context block and prepend it to
        # ``graph_input``; ``True`` ⇒ skip the persistent builders
        # (the orchestrator emits only ephemeral skills) because the
        # persistent block was already checkpointed on the first
        # turn.
        #
        # Read the DB once at the top — works for first attempt
        # (captures pre-injection state) and retry (captures the
        # post-first-attempt state, which is ``True`` on the happy
        # path). ``try/except`` guards against transient DB errors
        # so a failed lookup falls through to ``False`` — the safe
        # "build persistent" default. This single read is the only
        # extra DB call we add to the messaging path on the
        # steady-state hot path (every turn after the first the
        # orchestrator short-circuits, so the extra read is the cost
        # of correctness).
        project_already_injected = False
        # Whether a ``[SYSTEM CONTEXT: Auto-Load Skills]`` block is
        # currently checkpointed for this instance — gating the
        # ``<meta>`` REPLACE sweep (RemoveMessage) so it only targets an
        # id that actually exists (langgraph raises on an absent-id
        # RemoveMessage). Captured from the SAME instance-row read as
        # ``project_already_injected`` — no extra DB round-trip.
        auto_load_block_active = False
        try:
            _flag_row = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
            if _flag_row is not None and _flag_row.instance_metadata:
                project_already_injected = bool(
                    _flag_row.instance_metadata.get("project_injected")
                )
                auto_load_block_active = bool(
                    _flag_row.instance_metadata.get(AUTO_LOAD_BLOCK_ACTIVE_KEY)
                )
        except Exception as _flag_exc:  # pragma: no cover - defensive
            logger.debug(
                f"[Messaging] project_injected capture failed for "
                f"{instance_id[:8]}...: {_flag_exc}"
            )
            project_already_injected = False
            auto_load_block_active = False

        # Project context injection for first message only
        if not is_retry:
            if is_completion_report:
                # Skip project/shared-context injection for completion/error reports
                pass
            else:
                # ── Single read of the instance row (reused for both gates below) ──
                # Wrap the sync DB read in ``asyncio.to_thread`` (see deadlock
                # analysis in experience docs). Both the project-context and
                # shared-context gates read the same row, so one fetch covers
                # both — avoids the double round-trip a previous revision paid.
                instance_meta = await asyncio.to_thread(
                    self._manager._instance_repository.get, instance_id
                )
                # Snapshot for repeated gate checks (``instance_meta`` may be
                # detached after the next ``to_thread`` round-trip that writes
                # back to it via ``set_metadata``).
                instance_metadata = (
                    instance_meta.instance_metadata
                    if instance_meta is not None and instance_meta.instance_metadata
                    else None
                )

                # ── Project context injection (existing logic) ─────────────────
                # Context Injection Restructure: per-turn project + KV +
                # notes + history content is rebuilt inside ``agent_node``
                # by :func:`daemon.services.context_messages.assemble_context_messages`
                # → :func:`build_project_context_message`. The legacy
                # project-context body builder is no longer prepended
                # to the user message here — the per-turn orchestrator
                # owns the only delivery path.

                if not project_already_injected:
                    # First injection → attempt project injection
                    existing_project_id = None
                    if instance_metadata:
                        existing_project_id = instance_metadata.get("project_id")

                    injection_succeeded = False

                    if existing_project_id:
                        # project_id exists (inherited from parent) → record
                        # the linkage so ``assemble_context_messages`` can pick
                        # the project up per-turn. The actual project-context
                        # content is rebuilt inside ``agent_node`` by
                        # :func:`daemon.services.context_messages.assemble_context_messages`
                        # → :func:`build_project_context_message`.
                        matched_project = await asyncio.to_thread(
                            self._project_repository.get, existing_project_id
                        )
                        if matched_project:
                            injection_succeeded = True
                            logger.info(f"Project context injection: using stored project_id '{existing_project_id}' for instance {instance_id[:8]}...")
                    else:
                        # No project_id yet → extract keywords and try to match.
                        # ``extract_project_keywords`` and the
                        # ``match_by_keywords`` repository call are still
                        # required: they may stamp a project_id onto the
                        # instance metadata that the per-turn
                        # ``assemble_context_messages`` builder needs.
                        from ..manager import extract_project_keywords
                        keywords = extract_project_keywords(message)

                        if keywords:
                            # Wrap the sync ``match_by_keywords`` DB read in
                            # ``asyncio.to_thread``.
                            matched_project = await asyncio.to_thread(
                                self._project_repository.match_by_keywords, keywords
                            )

                            if matched_project:
                                # Log the match
                                logger.info(
                                    f"Project context injection: matched '{matched_project.name}' "
                                    f"from keywords: {keywords[:5]}..."
                                )

                                injection_succeeded = True

                                # Update instance metadata with project_id.
                                # Sync DB write — wrap in ``asyncio.to_thread``.
                                # Stamped on the instance metadata so
                                # ``assemble_context_messages`` can pick the
                                # project up per-turn. The project_id is
                                # the same gate the legacy prepend used —
                                # preserving it here keeps the matching
                                # behavior consistent.
                                await asyncio.to_thread(
                                    self._manager._instance_repository.set_metadata,
                                    instance_id, "project_id", matched_project.project_id,
                                )

                                logger.debug(f"Injected project context for instance {instance_id[:8]}...")
                    
                    # Mark as injected to prevent re-injection on subsequent messages.
                    # Sync DB write — wrap in ``asyncio.to_thread``.
                    if injection_succeeded:
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id, "project_injected", True,
                        )

                # ── Shared context metadata injection (Option C) ──────
                # The shared-context KV block is now its own
                # ``[SYSTEM CONTEXT: Shared Meta KV]`` HumanMessage
                # built per-turn inside ``agent_node`` by
                # :func:`daemon.services.context_messages.assemble_context_messages`
                # → :func:`build_shared_meta_kv_message` (decisions.md
                # D4 / D7 — RATIFIED, extended to all projects). The
                # block lives next to the ``[SYSTEM CONTEXT: Related
                # Project]`` host under a stable ``kv:{context_key}``
                # id so LangGraph's ``add_messages`` reducer supersedes
                # it in place each turn (per-turn refresh, C3).
                #
                # The once-per-instance ``shared_context_injected``
                # flag (set by the legacy path) is now redundant — the
                # orchestrator reads ``project_injected`` instead and
                # the per-turn builder runs every turn. We leave the
                # metadata key in the schema for backward compatibility
                # with pre-existing rows but never write or read it
                # here.

            # ── Skill Injection (Phase 3: dynamic skill evolution) ──
            # Runs only on first attempt (``if not is_retry:`` above).
            # Skipped for completion reports — those are internal pings,
            # not real user messages, and the resolver doesn't need skill
            # context for them. Gated on ``agent_meta.skill_injection``
            # so opt-in agents control the cost of the search.
            #
            # The injection service is looked up via ``getattr(..., None)``
            # so a manager built without ``skill_evolution`` config (or
            # before Phase 3 wired it in) degrades to a no-op rather than
            # raising ``AttributeError``. The whole block is wrapped in
            # ``try/except`` so a transient DB / search error leaves the
            # user message path intact — the graph still runs with just
            # the bare ``content`` field.
            if not is_completion_report:
                try:
                    # Re-fetch instance metadata — by now the project
                    # injection block above may have stamped a new
                    # ``project_id`` onto it.
                    skill_instance_meta = await asyncio.to_thread(
                        self._manager._instance_repository.get, instance_id
                    )
                    if skill_instance_meta is not None:
                        from ..registry import get_registry
                        registry = get_registry()
                        # C1 fix: thread the instance's bound ``agent_tag``
                        # so the versioned (not base) meta's
                        # ``skill_injection`` flag wins for v2/etc.
                        # callers. Same ``get_version() or
                        # get_resolved()`` fallback pattern used by
                        # ``_apply_tool_filter`` and
                        # ``_check_team_membership``. ``getattr`` with
                        # ``None`` default keeps tests using
                        # ``SimpleNamespace``-style instance_meta
                        # compatible.
                        agent_meta = (
                            registry.get_version(
                                skill_instance_meta.agent_id,
                                getattr(
                                    skill_instance_meta, "agent_tag", None
                                ),
                            )
                            or registry.get_resolved(
                                skill_instance_meta.agent_id
                            )
                        )

                        if agent_meta and getattr(
                            agent_meta, "skill_injection", False
                        ):
                            # ── skill_search_interval gate ─────────────────
                            # Skip the expensive 3-stage search (BM25 →
                            # embedding → LLM, ~200-2000ms) when a cached
                            # result from a recent search still applies.
                            # ``interval == 1`` (default) = search every
                            # message (current behavior); ``N > 1`` =
                            # search every Nth message, reuse cached
                            # result in between. The first message ALWAYS
                            # searches (no cache yet → falls to ``else``).
                            #
                            # S1 perf: ``interval > 1`` is checked FIRST
                            # so ``get_context_skill_result`` and
                            # ``was_explicit_skill_loaded`` are skipped on
                            # the hot path (all default agents).
                            interval = int(
                                getattr(
                                    agent_meta, "skill_search_interval", 1
                                )
                                or 1
                            )
                            # Counter MUST be incremented unconditionally
                            # — even when ``interval == 1`` we want a
                            # consistent per-message tick for observability
                            # and for any future per-message hooks.
                            msg_count = (
                                self._manager
                                .get_and_increment_skill_search_count(
                                    instance_id
                                )
                            )
                            # Resolve ``skill_project_id`` ONCE above the
                            # gate — the same value feeds both the
                            # ``interval > 1`` else branch and the
                            # ``interval == 1`` hot path (no re-read of
                            # instance metadata).
                            skill_project_id: str | None = None
                            if skill_instance_meta.instance_metadata:
                                skill_project_id = (
                                    skill_instance_meta.instance_metadata.get(
                                        "project_id"
                                    )
                                )

                            async def _run_search_and_cache() -> None:
                                """Run the skill search and refresh caches.

                                Shared body of both gate branches
                                (``interval > 1`` miss + ``interval == 1``
                                hot path). Performs:

                                1. Clone-on-miss (Phase 4)
                                2. ``inject_skills`` via the
                                   ``_skill_injection_service``
                                3. ``set_context_skill_result`` (B2/B3)
                                4. ``track_injection`` + dedup-persist
                                5. ``reset_skill_search_count``
                                6. ``clear_explicit_skill_loaded`` (W1)

                                Idempotent reset calls are safe on every
                                invocation — the counter goes back to 0
                                and the explicit-load marker is cleared so
                                the next ordinary message can re-evaluate
                                the gate from a clean slate.
                                """
                                # ── Clone-on-miss (Phase 4) ──────────────
                                clone_service = getattr(
                                    self._manager,
                                    "_skill_clone_service",
                                    None,
                                )
                                if (
                                    clone_service is not None
                                    and skill_project_id is not None
                                ):
                                    try:
                                        await clone_service.ensure_all_skills_async(
                                            agent_id=skill_instance_meta.agent_id,
                                            project_id=skill_project_id,
                                        )
                                    except Exception as clone_exc:
                                        logger.warning(
                                            f"Clone-on-miss failed for "
                                            f"{instance_id[:8]}...: {clone_exc}"
                                        )

                                injection_service = getattr(
                                    self._manager,
                                    "_skill_injection_service",
                                    None,
                                )
                                if injection_service is not None:
                                    (
                                        injection_text,
                                        injected_skill_ids,
                                    ) = await inject_skills_deduped(
                                        injection_service,
                                        message,
                                        project_id=skill_project_id,
                                        instance_id=instance_id,
                                        message_id=message_id,
                                        agent_id=skill_instance_meta.agent_id,
                                    )
                                    if injection_text:
                                        # the metrics service queries this
                                        # to attribute future feedback to
                                        # the skills that were offered.
                                        injection_service.track_injection(
                                            instance_id,
                                            message_id,
                                            injected_skill_ids,
                                        )
                                        # Context Injection Restructure —
                                        # Phase 3 / B2 fix: store the
                                        # skill-search result on the manager
                                        # so ``ContextSlot.assemble()``
                                        # (running inside ``agent_node``)
                                        # can reuse it on retry without
                                        # re-running the search (B3 fix).
                                        # Stored unconditionally — context is
                                        # always built per-turn, so the cost
                                        # is one extra dict entry per message.
                                        setter = getattr(
                                            self._manager,
                                            "set_context_skill_result",
                                            None,
                                        )
                                        if setter is not None:
                                            setter(
                                                instance_id,
                                                (injection_text, injected_skill_ids),
                                            )
                                    else:
                                        # Search ran but yielded nothing.
                                        # Still store the empty result so a
                                        # retry of the same message does NOT
                                        # re-run the search (per B3). ``None``
                                        # here means "no injection text", not
                                        # "not searched" — the latter is the
                                        # absent-key case, which
                                        # ``assemble_context_messages`` treats
                                        # as "search again".
                                        setter = getattr(
                                            self._manager,
                                            "set_context_skill_result",
                                            None,
                                        )
                                        if setter is not None:
                                            setter(
                                                instance_id,
                                                (None, list(injected_skill_ids)),
                                            )
                                        # Persist injected skill IDs to instance
                                        # metadata so SkillMetricsService can
                                        # read them at task-completion time.
                                        if injected_skill_ids:
                                            try:
                                                await asyncio.to_thread(
                                                    _dedup_merge_skill_ids,
                                                    self._manager._instance_repository,
                                                    instance_id,
                                                    injected_skill_ids,
                                                )
                                            except Exception as e:
                                                logger.warning(
                                                    f"Failed to persist "
                                                    f"{INJECTED_SKILLS_METADATA_KEY} "
                                                    f"for {instance_id[:8]}...: {e}"
                                                )
                                # Reset the counter so the next
                                # ``interval`` messages can reuse the
                                # freshly-cached result. Called UNCONDITIONALLY
                                # at the end of the search branch — when the
                                # search throws, the message path's outer
                                # ``try/except`` still catches it, so the next
                                # message's gate will fall through to ``else``
                                # again (cached is None because the search
                                # didn't reach the ``set_context_skill_result``
                                # line).
                                self._manager.reset_skill_search_count(
                                    instance_id
                                )
                                # W1 fix: clear the explicit-load marker
                                # — this was a fresh AUTO-search, so the
                                # interval cache is valid again. A stale
                                # marker would force the next ordinary
                                # message to skip its own cache hit.
                                _clear_marker = getattr(
                                    self._manager,
                                    "clear_explicit_skill_loaded",
                                    None,
                                )
                                if _clear_marker is not None:
                                    _clear_marker(instance_id)

                            if interval > 1:
                                # Cached lookup + explicit-load check are
                                # only worth running when there's an actual
                                # interval to gate against.
                                cached = self._manager.get_context_skill_result(
                                    instance_id
                                )
                                if (
                                    cached is not None
                                    and msg_count < interval - 1
                                    and not self._manager.was_explicit_skill_loaded(
                                        instance_id
                                    )
                                ):
                                    # Reuse cached result — skip search.
                                    # The cached value stays in
                                    # ``_context_skill_results`` and is picked up
                                    # by ``assemble_context_messages`` at the
                                    # cache-read site (so the existing
                                    # ``skill_injection_result is not None``
                                    # reuse branch handles it automatically).
                                    #
                                    # W1 guard: ``was_explicit_skill_loaded``
                                    # forces a fresh search after an explicit
                                    # ``<meta>``-tag load, even when the
                                    # cache has a recent result.
                                    logger.debug(
                                        f"[SkillSearch] Reusing cached "
                                        f"result for {instance_id[:8]}... "
                                        f"(msg {msg_count + 1}, "
                                        f"interval={interval})"
                                    )
                                else:
                                    await _run_search_and_cache()
                            else:
                                # ``interval == 1`` (default for all agents
                                # without an explicit ``skill_search_interval``
                                # key in ``meta.json``). This is the hot path —
                                # always run a fresh search, no cache reuse,
                                # no explicit-load guard needed.
                                await _run_search_and_cache()
                except Exception as e:
                    logger.warning(
                        f"Skill injection failed for {instance_id[:8]}...: {e}"
                    )

        # ── C3 INVARIANT: Explicit <meta> injection runs FIRST (REPLACE
        # ── semantics). Auto_load DEDUP-MERGE runs SECOND (additive onto
        # ── the explicit set). This block is the explicit path — the
        # ── the auto_load side lives in ``instance_lifecycle.py`` and
        # ── honors the REPLACE by skipping any ``explicitly_replaced_ids``.
        #
        # Fix 1+2 gate: the REPLACE logic (skill injection + finalize
        # + metadata persist) is skipped when:
        #   * ``is_completion_report`` is True — a child agent's
        #     completion report that happens to contain a ``<meta>``
        #     tag must NOT hijack the parent instance's skill state.
        #   * ``is_retry`` is True — on retry the original message
        #     is re-processed with the same ``<meta>`` directive,
        #     which would create duplicate SUPERSEDED records.
        # The ``parse_meta_tag`` at the top of the method already
        # stripped ``<meta>...</meta>`` from ``message`` for parent
        # dispatches (``internal_agent:``-prefixed, non-job-event
        # sources). For other sources the message passes through
        # verbatim — including any literal ``<meta>...</meta>`` the
        # user typed — so ``_meta_skill`` stays ``None`` and this
        # entire C3 block is skipped naturally. Only the
        # authoritative REPLACE side-effects are gated.
        #
        # Key difference from the first-attempt block above: REPLACE
        # ``last_injected_skill_ids`` instead of dedup-merge. ``<meta>``
        # is the authoritative skill directive for this message and any
        # previously-injected skills that are NOT in the new set get a
        # ``SUPERSEDED`` usage record via ``finalize_superseded_skills``
        # so they stop skewing the completion-rate aggregation.
        # Declared here (before the meta block) so the REPLACE closure
        # can write via ``nonlocal`` and the persistent-context section
        # below can read it unconditionally — most messages have no
        # ``<meta>`` tag, so the variable must always be bound.
        _auto_load_sweep_agent_id: str | None = None
        if _meta_skill is not None:
            if is_completion_report or is_retry:
                logger.debug(
                    "Skipping <meta> tag REPLACE (completion_report=%s, "
                    "retry=%s) for instance %s",
                    is_completion_report, is_retry, instance_id[:8],
                )
            else:
                try:
                    # Resolve the instance row once for both project_id and
                    # agent_id below. Sync DB read — wrap in ``asyncio.to_thread``
                    # (same deadlock-avoidance pattern used elsewhere in
                    # this method).
                    _meta_instance = await asyncio.to_thread(
                        self._manager._instance_repository.get, instance_id
                    )
                    _meta_project_id: str | None = None
                    _meta_agent_id: str = (
                        getattr(_meta_instance, "agent_id", "") or ""
                        if _meta_instance is not None
                        else ""
                    )
                    if _meta_instance is not None and _meta_instance.instance_metadata:
                        _meta_project_id = (
                            _meta_instance.instance_metadata.get("project_id")
                        )

                    injection_service = getattr(
                        self._manager, "_skill_injection_service", None
                    )
                    # Pre-declare so the persist block below can read
                    # ``_meta_skill_ids`` even when the injection service
                    # isn't wired (older manager / pre-Phase 4 test
                    # fixtures).
                    _meta_skill_ids: list[str] = []
                    _meta_injection_text: str | None = None
                    # ``_auto_load_sweep_agent_id`` is declared above the
                    # meta block; the REPLACE closure sets it (nonlocal)
                    # when dropped skills invalidate the auto-load block.
                    if injection_service is not None:
                        (
                            _meta_injection_text,
                            _meta_skill_ids,
                        ) = await injection_service.inject_explicit_skill(
                            skill_name=_meta_skill,
                            project_id=_meta_project_id,
                            instance_id=instance_id,
                            message_id=message_id,
                            agent_id=_meta_agent_id,
                        )
                        # Context Injection Restructure — Phase 3 / Task 13:
                        # store the <meta>-tag skill result on the manager
                        # so ``ContextSlot.assemble()`` can rebuild the
                        # block with the unified ``[SYSTEM CONTEXT: Skills]``
                        # prefix in ``human_messages`` mode. Same pattern
                        # as the auto-search block above. Also store on
                        # the empty-text path so a retry of the same
                        # message does NOT re-run the explicit-skill
                        # resolver — mirrors the B3 short-circuit.
                        _meta_setter = getattr(
                            self._manager,
                            "set_context_skill_result",
                            None,
                        )
                        if _meta_setter is not None:
                            _meta_setter(
                                instance_id,
                                (
                                    _meta_injection_text,
                                    list(_meta_skill_ids),
                                ),
                            )
                        # W1 fix: mark this cache write as EXPLICIT
                        # (``<meta>``-tag ``load_skill``) so the
                        # ``skill_search_interval`` gate does NOT treat
                        # it as an auto-search result on the next
                        # ordinary message. Without this marker, an
                        # explicit load would feed the interval cache
                        # and the next ordinary message would silently
                        # reuse the explicit result.
                        _marker = getattr(
                            self._manager,
                            "mark_explicit_skill_loaded",
                            None,
                        )
                        if _marker is not None:
                            _marker(instance_id)
                        # Phase 4 metrics attribution. Same API the
                        # first-attempt block uses.
                        injection_service.track_injection(
                            instance_id, message_id, _meta_skill_ids
                        )

                    # C2 FIX — Finalize-on-Replace. If we have new IDs to
                    # stamp, compute the dropped set (anything previously
                    # tracked that isn't in the new set), then REPLACE
                    # ``last_injected_skill_ids`` (not merge). Skipping
                    # metadata persistence when the new set is empty keeps
                    # the existing checkpoint untouched — a ``<meta>`` tag
                    # that failed to resolve (skill not found) shouldn't
                    # erase the previously-injected set.
                    #
                    # Fix 4: the writes inside ``_finalize_and_replace``
                    # are reordered — metadata FIRST (atomic-ish, no
                    # orphan side effects if it fails), SUPERSEDED LAST
                    # (the only step with external side effects; the
                    # orphan-sweep task picks up partials).
                    if _meta_skill_ids:
                        def _finalize_and_replace(
                            _iid: str = instance_id,
                            _new_ids: list[str] = list(_meta_skill_ids),
                            _pid: str | None = _meta_project_id,
                            _aid: str = _meta_agent_id,
                        ) -> None:
                            nonlocal _auto_load_sweep_agent_id
                            inst = self._manager._instance_repository.get(_iid)
                            existing: list[str] = []
                            if inst is not None and inst.instance_metadata:
                                raw = inst.instance_metadata.get(
                                    INJECTED_SKILLS_METADATA_KEY
                                ) or []
                                if isinstance(raw, list):
                                    existing = [str(x) for x in raw if x]
                            new_set = {_new_id for _new_id in _new_ids if _new_id}
                            dropped = [
                                s for s in existing if s not in new_set
                            ]
                            # ── Fix 4: METADATA FIRST ─────────────────────
                            # REPLACE ``last_injected_skill_ids`` before any
                            # SUPERSEDED writes. If this fails, we abort
                            # cleanly — ``existing`` is still the source of
                            # truth and no orphan was created.
                            self._manager._instance_repository.set_metadata(
                                _iid,
                                INJECTED_SKILLS_METADATA_KEY,
                                list(new_set),
                            )
                            # Persist dropped IDs as
                            # ``explicitly_replaced_ids`` so the
                            # auto_load dedup-merge in
                            # ``instance_lifecycle.py`` skips them across
                            # checkpoint restores (Issue 2).
                            if dropped:
                                self._manager._instance_repository.set_metadata(
                                    _iid,
                                    REPLACED_SKILLS_METADATA_KEY,
                                    dropped,
                                )
                                # Flag the auto-load REMOVE sweep: the
                                # turn-1 checkpointed
                                # ``[SYSTEM CONTEXT: Auto-Load Skills]``
                                # block may carry a now-replaced skill. The
                                # once-per-instance gate suppresses a rebuild,
                                # so emit a ``RemoveMessage`` (graph_input)
                                # to drop the stale block this turn. A fresh
                                # filtered block re-materializes on the next
                                # first turn of a new instance.
                                _auto_load_sweep_agent_id = _aid or None
                            # ── Fix 4: SUPERSEDED LAST ─────────────────────
                            # Only after metadata is consistent do we stamp
                            # SUPERSEDED usage rows for the dropped IDs.
                            # If this raises, the orphan-sweep task picks
                            # the row up later — metadata is already
                            # correct so no double-stamp on retry.
                            if dropped:
                                metrics_service = getattr(
                                    self._manager, "_skill_metrics_service", None
                                )
                                if metrics_service is not None:
                                    try:
                                        metrics_service.finalize_superseded_skills(
                                            instance_id=_iid,
                                            agent_id=_aid,
                                            project_id=_pid or "",
                                            dropped_skill_ids=dropped,
                                        )
                                    except Exception as final_exc:
                                        logger.warning(
                                            f"Failed to finalize superseded "
                                            f"skills for {_iid[:8]}...: "
                                            f"{final_exc}"
                                        )
                            logger.info(
                                f"[MetaTag] REPLACE skill set for "
                                f"{_iid[:8]}...: old={len(existing)}, "
                                f"new={len(new_set)}, dropped={len(dropped)}"
                            )

                        await asyncio.to_thread(_finalize_and_replace)
                except Exception as e:
                    # Soft-fail — never block message processing on a
                    # meta-tag parse / lookup / persist error. The cleaned
                    # ``message`` text the top-of-function parse produced
                    # still flows through normally.
                    logger.warning(
                        f"Meta-tag skill loading failed for "
                        f"{instance_id[:8]}...: {e}"
                    )

        # ── Hybrid Context Injection (2026-07-29) — assemble persistent ──
        # Build the persistent context block ONCE per instance (on the
        # first turn) and prepend it to ``graph_input`` so LangGraph's
        # ``add_messages`` reducer checkpoints it with the user
        # message. From the next turn onward the persistent block
        # lives in ``state['messages']`` for free — no per-turn DB /
        # RAG rebuild.
        #
        # Skills (2026-07-29 refactor): moved from ephemeral to
        # PERSISTENT alongside project + shared-context. The skill
        # ``HumanMessage`` is now part of the persistent block too,
        # so it survives every turn via ``state['messages']`` and
        # is visible in the message history for debugging. The
        # pre-refactor comment that framed skills as "ephemeral and
        # continue to flow through the per-turn ContextSlot path" is
        # intentionally no longer accurate — the per-turn ContextSlot
        # path now serves only to BUILD the persistent skill message
        # on turns 2+ when a new skill triggers. ``agent_node`` no
        # longer re-injects skills into ``full_messages`` because
        # they enter via ``list(messages)`` from the checkpoint.
        #
        # ``project_already_injected`` (captured at the top of this
        # method) drives the orchestrator:
        #   * False (first turn) → orchestrator builds the full
        #     project + shared-context + skills triple; we use the
        #     persistent half here. Ephemeral is now always ``[]``
        #     (the orchestrator returns ``([...], [])``), so nothing
        #     needs to be cached on the manager for ``ContextSlot``.
        #   * True  (subsequent turns) → orchestrator skips the
        #     persistent project + shared-context builders (no DB /
        #     RAG I/O) but STILL runs the skills search; the freshly
        #     matched skill message lands in the persistent half and
        #     is prepended to ``graph_input`` for THIS turn so the
        #     reducer appends it to the checkpoint.
        #
        # Soft-fail: any ``assemble_context_messages`` exception is
        # logged + swallowed, falling back to the legacy layout
        # (no persistent block) so a transient DB / RAG error never
        # blocks message delivery.
        persistent_context_msgs: list[HumanMessage] = []
        if not is_retry:
            try:
                from .context_messages import assemble_context_messages

                # Read the cached skill result the skill-search
                # block just stored (B2 / B3 fix — reuse, do not
                # re-search). ``None`` falls through to the
                # orchestrator's internal ``_run_skill_search``
                # fallback for the rare case where the cache
                # was cleared between the search and this call.
                _cached_skill: tuple[str | None, list[str]] | None = None
                _skill_getter = getattr(
                    self._manager, "get_context_skill_result", None
                )
                if _skill_getter is not None:
                    _cached_skill = _skill_getter(instance_id)

                # Resolve ``project_id`` AND ``parent_id`` from the
                # permanent ``instances`` row in one fetch — these are
                # the two columns ``assemble_context_messages`` needs
                # to build the first-turn persistent block correctly.
                #
                # ``parent_id`` is the FIX for the documented
                # mispartition defect (architect c5ae6d95,
                # worktree-aware-prompts/architecture-recommendation.md
                # §6(2); implicated in governor council_manifest
                # restore). For a freshly-spawned child (e.g. the
                # explorer agent) the row carries parent_id=caller, so
                # the orchestrator's ``_resolve_tree_root_id`` walks
                # the true ancestor chain and reads from the caller's
                # tree-root partition instead of the child's empty
                # own-partition. Root instances still pass None here
                # (parent_id column is None → returns own id; unchanged).
                _persistent_project_id: str | None = None
                _persistent_parent_id: str | None = None
                # The memoir once-flag write (memoir P5, D5.4) needs the
                # agent id for the stable-id match — taken from THIS row
                # read (already required for project_id/parent_id; no
                # new read). ``None`` when the read failed — the kind
                # match below still works without it.
                _memoir_agent_id: str | None = None
                try:
                    _proj_row = await asyncio.to_thread(
                        self._manager._instance_repository.get, instance_id
                    )
                    if _proj_row is not None:
                        _persistent_parent_id = (
                            getattr(_proj_row, "parent_id", None) or None
                        )
                        _memoir_agent_id = (
                            getattr(_proj_row, "agent_id", None) or None
                        )
                        if _proj_row.instance_metadata:
                            _persistent_project_id = (
                                _proj_row.instance_metadata.get("project_id")
                            )
                except Exception:  # pragma: no cover - defensive
                    _persistent_project_id = None
                    _persistent_parent_id = None
                    _memoir_agent_id = None

                _persistent_msgs, _ephemeral_msgs = await assemble_context_messages(
                    instance_id=instance_id,
                    user_query=message,
                    project_id=_persistent_project_id,
                    agent_meta=_messaging_agent_meta,
                    manager=self._manager,
                    instance_repository=self._manager._instance_repository,
                    parent_id=_persistent_parent_id,
                    skill_injection_result=_cached_skill,
                    project_already_injected=project_already_injected,
                    # A ``<meta>`` REPLACE recorded dropped skills →
                    # the checkpointed auto-load block may carry a
                    # now-replaced skill. Force a filtered rebuild
                    # (under the stable id) so only the surviving
                    # auto-load skills remain, instead of dropping
                    # them all (bare RemoveMessage) or leaking the
                    # replaced content.
                    auto_load_invalidated=bool(_auto_load_sweep_agent_id),
                    # Memoir phase 6 (V2-Q1 amendment): the CURRENT
                    # dispatch's source, threaded so the wake-refresh seam
                    # can gate on ``wake_source == "scheduler"``. The
                    # signal does not exist at the assembly seam
                    # natively; ``message_source`` is exactly it.
                    wake_source=message_source,
                )
                # 2026-07-29 refactor: ``_ephemeral_msgs`` is now
                # always ``[]`` in ``human_messages`` mode (skills
                # moved to the persistent half). The variable is
                # still unpacked for backward-compat with the call
                # signature — the orchestrator may return a populated
                # ephemeral half in some configurations, but only the
                # persistent half flows forward into
                # ``_build_graph_input``.

                if _persistent_msgs:
                    persistent_context_msgs = list(_persistent_msgs)
                    logger.info(
                        f"[Hybrid] Prepended {len(persistent_context_msgs)} "
                        f"persistent context message(s) (incl. skills "
                        f"since 2026-07-29 refactor) to graph_input for "
                        f"{instance_id[:8]}... (project_injected={project_already_injected})"
                    )

                # ── Memoir briefing once-flag (memoir P5 — D5.4/AM-22) ──
                # THE WRITE SITE IS THE CONSUMER. ``assemble_context_messages``
                # BUILDS ONLY: the graph path (``daemon/graph.py``) discards
                # this persistent half, so a builder-written flag would
                # consume the flag on a thrown-away block and permanently,
                # silently lose the briefing for this instance. The flag is
                # written HERE — inside ``if not is_retry:`` AFTER the
                # assemble call — and ONLY after the returned persistent
                # half is CONFIRMED to carry the memoir block (stable-id
                # ``memoir:{agent_id}`` or ``context_kind == "memoir"``
                # match). Write shape mirrors the ``project_injected`` write
                # (:4239-4242's ``asyncio.to_thread(set_metadata, …)`` — the
                # sync DB write off the loop). A failed write is swallowed:
                # the stable id means a re-delivered briefing SUPERSEDES in
                # place next turn, so the failure self-heals.
                try:
                    from .memoir_briefing import (
                        MEMOIR_BRIEFING_FLAG,
                        memoir_block_present,
                    )

                    if memoir_block_present(_persistent_msgs, _memoir_agent_id):
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id,
                            MEMOIR_BRIEFING_FLAG,
                            True,
                        )
                        logger.info(
                            f"[Memoir] wake briefing delivered for "
                            f"{instance_id[:8]}... — once-flag "
                            f"({MEMOIR_BRIEFING_FLAG}) written"
                        )
                except Exception as exc:
                    logger.warning(
                        f"[Memoir] once-flag write failed for "
                        f"{instance_id[:8]}...: {exc} — the briefing may "
                        f"re-deliver next turn (the stable id supersedes "
                        f"in place)"
                    )

                # ── POK once-flag (POK Phase 1, T6 — the AM-22 discipline) ──
                # THE WRITE SITE IS THE CONSUMER. ``assemble_context_messages``
                # BUILDS ONLY: the graph path discards the persistent half,
                # so a builder-written flag would consume the flag on a
                # thrown-away block. The flag is written HERE — inside
                # ``if not is_retry:`` AFTER the assemble call — and ONLY
                # after the returned persistent half is CONFIRMED to carry
                # the POK block (``context_kind == "pok"`` or stable id
                # ``pok:{project_id}``). Write shape mirrors the memoir
                # once-flag above (``asyncio.to_thread(set_metadata, …)``).
                # A failed write is swallowed: the seam reads the flag
                # fresh each assembly and the stable id supersedes in
                # place, so the failure self-heals next turn.
                try:
                    from .context_messages import (  # noqa: PLC0415
                        POK_INJECTION_FLAG,
                    )
                    from .pok_injection import (  # noqa: PLC0415
                        pok_block_present,
                    )

                    if pok_block_present(_persistent_msgs):
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id,
                            POK_INJECTION_FLAG,
                            True,
                        )
                        logger.info(
                            f"[POK] operating-knowledge block delivered for "
                            f"{instance_id[:8]}... — once-flag "
                            f"({POK_INJECTION_FLAG}) written"
                        )
                except Exception as exc:
                    logger.warning(
                        f"[POK] once-flag write failed for "
                        f"{instance_id[:8]}...: {exc} — the block may "
                        f"re-deliver next turn (the stable id supersedes "
                        f"in place)"
                    )

                # ── Empress_Love delivery-state marker (Part 2, AM-22) ──
                # THE WRITE SITE IS THE CONSUMER. ``assemble_context_messages``
                # BUILDS ONLY: the graph path discards the persistent half,
                # so a builder-written marker would consume it on a
                # thrown-away block. The marker is written HERE — inside
                # ``if not is_retry:`` AFTER the assemble call — and ONLY
                # after the returned persistent half is CONFIRMED to carry
                # the Empress_Love block (ON or OFF supersede). Detection
                # is content-deterministic: the OFF body is the fixed
                # ``render_off_text()`` string; both share the stable id.
                # A failed write is swallowed: the seam reads the marker
                # fresh each assembly and the stable id supersedes in
                # place, so the failure self-heals next turn.
                # NOTE: this marker is a DELIVERY state ("an ON block was
                # delivered"), NEVER an authorization input — it can never
                # arm the flag.
                try:
                    from .empress_lovely_care_context import (  # noqa: PLC0415
                        empress_lovely_care_block_state_in,
                    )

                    _empress_state = empress_lovely_care_block_state_in(_persistent_msgs)
                    if _empress_state in ("on", "off"):
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id,
                            "empress_lovely_care_block_state",
                            _empress_state,
                        )
                        logger.info(
                            f"[Empress_Lovely_Care] block delivered for "
                            f"{instance_id[:8]}... — delivery-state marker "
                            f"(empress_lovely_care_block_state={_empress_state}) "
                            f"written"
                        )
                except Exception as exc:
                    logger.warning(
                        f"[Empress_Lovely_Care] delivery-state marker write failed "
                        f"for {instance_id[:8]}...: {exc} — the block may "
                        f"re-deliver next turn (the stable id supersedes "
                        f"in place)"
                    )

                # ── SUPERSESSION opening-context once-flag (P4a, §2.8) ──
                # The assembler BUILDS ONLY; the WRITE is here, after
                # the returned persistent half is CONFIRMED to carry the
                # block (the AM-22 discipline — a builder-written flag
                # would consume the flag on a graph-discarded half).
                # Stable id ``supersession_note:{instance_id}`` means a
                # failed write self-heals (the block supersedes in place).
                try:
                    from .supersession_context import (  # noqa: PLC0415
                        SUPERSESSION_NOTE_FLAG,
                        supersession_note_block_present,
                    )

                    if supersession_note_block_present(_persistent_msgs):
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id,
                            SUPERSESSION_NOTE_FLAG,
                            True,
                        )
                except Exception as exc:
                    logger.warning(
                        "[ContextMessages] supersession-note once-flag "
                        f"write failed for {instance_id[:8]}...: {exc} — "
                        "the block may re-deliver next turn"
                    )

                # ── Auto-load REPLACE sweep (C3 leak fix) ────────────────
                # A ``<meta>`` REPLACE that dropped skills may have
                # invalidated the turn-1 checkpointed
                # ``[SYSTEM CONTEXT: Auto-Load Skills]`` block (the
                # once-per-instance gate suppresses a filtered rebuild).
                # Emit a ``RemoveMessage`` sentinel targeting the
                # stable block id so LangGraph's ``add_messages``
                # reducer drops the stale block from
                # ``state['messages']`` this turn — paired with the
                # filtered rebuild (``auto_load_invalidated``) so a
                # surviving set re-materializes under the same id.
                #
                # GATED on ``auto_load_block_active``: langgraph's
                # ``add_messages`` raises ``ValueError`` when a
                # ``RemoveMessage`` targets an id ABSENT from the
                # checkpoint. Agents without auto_load skills / no
                # project / no skill stack never build a block, so a
                # REPLACE of their BM25 skills there must NOT emit
                # the sweep (it would crash the message turn). On the
                # rebuild path a fresh same-id HumanMessage
                # supersedes the stale one regardless.
                _sweep_emitted = bool(
                    _auto_load_sweep_agent_id and auto_load_block_active
                )
                if _sweep_emitted:
                    from .context_messages import auto_load_skills_message_id
                    persistent_context_msgs.insert(
                        0,
                        RemoveMessage(
                            id=auto_load_skills_message_id(
                                instance_id, _auto_load_sweep_agent_id
                            )
                        ),
                    )
                    logger.info(
                        f"[Hybrid] Auto-load REPLACE sweep queued for "
                        f"{instance_id[:8]}... (agent="
                        f"{_auto_load_sweep_agent_id})"
                    )

                # ── Auto-load skills metadata tracking (dedup-merge) ───
                # Extract the auto-load skill IDs carried by the
                # ``[SYSTEM CONTEXT: Auto-Load Skills]`` HumanMessage
                # and dedup-merge them into ``last_injected_skill_ids``
                # via the shared ``_dedup_merge_skill_ids`` helper
                # (same path the BM25 block uses). This keeps the
                # orchestrator itself free of DB writes (read-path
                # safe) while still letting ``SkillMetricsService``
                # attribute usage records at task completion.
                #
                # Only on the first turn — the once-per-instance
                # contract means auto-load is already checkpointed
                # on subsequent turns, so this block is naturally
                # gated by ``not project_already_injected`` via the
                # outer ``if not is_retry`` boundary plus the
                # fact that ``_persistent_msgs`` only carries the
                # auto-load message on the first turn.
                _al_ids: list[str] = []
                _has_auto_load_block = False
                for _pm in persistent_context_msgs:
                    _ak = getattr(_pm, "additional_kwargs", None) or {}
                    if _ak.get("context_kind") != "auto_load_skills":
                        continue
                    _has_auto_load_block = True
                    # ``auto_load_skill_ids`` is always a list by
                    # construction (build_auto_load_skills_message),
                    # so no ``isinstance`` guard needed here.
                    _al_ids.extend(
                        str(x) for x in (_ak.get("auto_load_skill_ids") or [])
                        if x
                    )
                if _al_ids:
                    try:
                        await asyncio.to_thread(
                            _dedup_merge_skill_ids,
                            self._manager._instance_repository,
                            instance_id,
                            _al_ids,
                        )
                    except Exception as _al_exc:
                        logger.warning(
                            f"[Hybrid] Failed to persist auto-load "
                            f"skill IDs for {instance_id[:8]}...: "
                            f"{_al_exc}"
                        )
                # Maintain the ``auto_load_block_active`` flag so the
                # sweep on a future REPLACE turn knows whether a block
                # is checkpointed (gates the safe-to-emit RemoveMessage).
                # The flag mirrors ``state['messages']`` presence, NOT
                # ``persistent_context_msgs`` (which on a steady turn-2+
                # carry nothing because the block already lives in the
                # checkpoint). So only TRANSITION when this turn actually
                # changed block state:
                #   * fresh block built this turn → True (supersedes
                #     any swept stale one via the stable id).
                #   * sweep emitted with NO fresh rebuild (all skills
                #     replaced → empty) →False (stale removed, nothing
                #     replaces it).
                #   * neither → leave the flag untouched.
                if _has_auto_load_block:
                    _new_active = True
                elif _sweep_emitted:
                    _new_active = False
                else:
                    _new_active = auto_load_block_active  # unchanged
                if _new_active != auto_load_block_active:
                    try:
                        await asyncio.to_thread(
                            self._manager._instance_repository.set_metadata,
                            instance_id,
                            AUTO_LOAD_BLOCK_ACTIVE_KEY,
                            _new_active,
                        )
                    except Exception as _flag_set_exc:
                        logger.debug(
                            f"[Hybrid] Failed to update {AUTO_LOAD_BLOCK_ACTIVE_KEY} "
                            f"for {instance_id[:8]}...: {_flag_set_exc}"
                        )
            except Exception as _persist_exc:  # pragma: no cover - defensive
                logger.warning(
                    f"[Hybrid] Persistent context assembly failed for "
                    f"{instance_id[:8]}...: {type(_persist_exc).__name__}: "
                    f"{_persist_exc} — continuing without persistent prepending"
                )
                persistent_context_msgs = []

        # ── Task context injection (send_message `context` param) ──
        # When a parent agent passes structured context via
        # send_message(context={...}), it arrives here as
        # ``task_context`` (already formatted into a
        # ``[SYSTEM CONTEXT: Task Context]`` markdown block by the
        # tool). The stable context blocks (project / shared-context /
        # skills) MUST stay at the top of ``persistent_context_msgs``
        # for prompt-cache efficiency — they are identical across runs,
        # so keeping them at the front maximises cache hit rate. Task
        # context is dynamic (varies per message), so it goes at the
        # END of the persistent block, just before the task message.
        # ``append`` (not ``insert(0, ...)``) keeps the task context
        # after the stable blocks but before the user message.
        # Only on first attempt (not retry) to avoid double-injection —
        # the message is checkpointed on turn 1.
        if task_context and not is_retry:
            _task_ctx_msg = HumanMessage(
                content=task_context,
                id=f"task-context-{message_id}",
                additional_kwargs={
                    "injected_message": True,
                    "context_kind": "task_context",
                },
            )
            persistent_context_msgs.append(_task_ctx_msg)

        # ── D2 seam drain (wc-wake-report-integrity, T5) — pre-build phase ──
        # m1 fix: the FIFO snapshot + leftover HumanMessage list are built
        # BEFORE the three ``_build_graph_input`` call sites below. The
        # leftovers then ride the ``prepended_msgs`` seam parameter
        # (``_build_graph_input`` keeps the existing positional contract
        # for the three legacy call sites — they default ``None`` and
        # stay byte-identical when the FIFO is empty; only the WC-wake
        # wake-turn path threads non-empty leftovers through). The
        # ``clear_injection`` step is hoisted to AFTER the build so the
        # get → build → clear race window stays small. The requeue
        # safeguard (M1 object-identity) closes the get/clear race the
        # same way it did before.
        #
        # This subsumes the in-graph site 1
        # (``daemon/graph.py:2937-3005``) for the wake turn (it
        # finds an empty FIFO on the wake turn → no double-add).
        # Crash-window parity with site 1 is accepted: a crash
        # between the clear and ``graph.astream`` loses the leftovers
        # — same exposure, no new risk.
        #
        # The drain is constant-driven: ``INJECTION_ELIGIBLE_STATUSES``
        # shrunk to ``{"running"}`` (T2) — only RUNNING-target sends
        # land in the FIFO; WC targets route through durable enqueue
        # (B1 fix). The drain picks up the FIFO on the wake turn.
        pending_snapshot = self._manager.get_injection(instance_id)
        leftover_fifo_msgs: list[HumanMessage] = []
        for entry in pending_snapshot or []:
            # Mirror graph.py:2950-2961 — preserve the
            # ``injected_message: True`` marker + optional
            # ``source`` so leftovers ARE injections (C3
            # compaction preservation + D12 subtree filter keep
            # working). The marker is honestly applied because
            # these are pre-existing injections, not first-class
            # turn messages.
            kwargs: dict[str, Any] = {
                "injected_message": True,
            }
            _src = entry.get("source")
            if _src:
                kwargs["source"] = _src
            leftover_fifo_msgs.append(
                HumanMessage(
                    content=entry.get("content", ""),
                    # FIFO entries are persisted by the D2 seam drain. Give
                    # them their identity before the entry tap runs so the
                    # side-table row is recorded on this first checkpoint
                    # entry (rather than falling back to state.ts).
                    id=entry.get("echo_id") or str(uuid.uuid4()),
                    additional_kwargs=kwargs,
                )
            )

        # ── Proactive compaction trigger (P2, proactive-compaction-fix) ──
        # Fires on EVERY dispatch lane — first-attempt AND
        # resume/retry. The pre-P2 blanket ``if not is_retry:`` skip
        # (WARN-5) excluded the flagship waiting-children orchestrator
        # class, whose turns dispatch on the cascade-resume lane
        # (``is_retry=True``, ``manager._resume_processing_background``).
        # Its rationale (don't compact a mid-flight resume) is moot at
        # pre-dispatch: the checkpoint here is quiescent-shaped by
        # construction, and where it is NOT (pause-cancelled mid-node →
        # ``next=('agent',)``) the inverted SHAPE gate inside
        # ``_maybe_compact_context`` INFO-skips unharmed; terminal
        # statuses still reject via the STATUS gate. The P1 gate chain
        # inside ``_maybe_compact_context`` (flag → status → shape →
        # engine) is the SOLE arbiter of skip/proceed on all lanes.
        await self._maybe_compact_context(instance_id, graph, config)

        # Build input — on retry with checkpoint, resume from it; on
        # first attempt, build a fresh graph_input (persistent block +
        # user message).
        if is_retry:
            has_ckpt = await self._has_checkpoint(instance_id)
            if has_ckpt:
                # Pass resume message as graph_input instead of aupdate_state.
                # aupdate_state(as_node="agent") clears checkpoint's next=() causing
                # astream(None) to return instantly without running the graph.
                # LangGraph's add_messages reducer appends the HumanMessage to existing
                # checkpoint messages, so the agent sees full history + new message.
                content = _build_message_content(message, images)
                if content and not silent:
                    # Resume on the existing checkpoint — no persistent
                    # prepending (the persistent block already lives
                    # in the checkpoint, and re-prepending would double-
                    # inject on the resume). m1: thread leftover FIFO
                    # via the seam parameter (default-None when FIFO is
                    # empty, byte-identical pre-m1 behavior). The
                    # provenance stamp threads the queue-row source so a
                    # retried INTERNAL delivery keeps its stamped shape.
                    # Phase 2 / clipboard-image-chat (round-2 amend #28):
                    # thread image_refs through the kwargs stamp so the
                    # display channel persists on the checkpointed
                    # HumanMessage.
                    graph_input = _build_graph_input(
                        content, message_id,
                        prepended_msgs=leftover_fifo_msgs or None,
                        message_source=message_source,
                        image_refs=image_refs,
                        # 7d4a3bd9 reviewer-flagged A1 (2026-09-26,
                        # stale-flag leak): the fresh-episode revival
                        # flag is a property of the ENQUEUE (priority
                        # + msg_type + previous_status), not the
                        # graph-input shape — propagate it identically
                        # on every retry-with-checkpoint call site so
                        # the user message always carries the
                        # sentinel when this is a fresh episode.
                        fresh_episode_attestation_reset=is_fresh_episode_user_message,
                        # Proposal B PR1: the founding/amendment carrier
                        # rides to the HumanMessage kwargs stamp (record
                        # side; the entry tap stamps message_metadata).
                        mission_id=mission_id,
                    )
                else:
                    # Pure checkpoint resume (silent mode or no content)
                    graph_input = None
            else:
                logger.warning(f"Retry for instance {instance_id[:8]}... but no checkpoint found, re-adding message")
                content = _build_message_content(message, images)
                graph_input = _build_graph_input(
                    content, message_id,
                    prepended_msgs=leftover_fifo_msgs or None,
                    message_source=message_source,
                    image_refs=image_refs,
                    fresh_episode_attestation_reset=is_fresh_episode_user_message,
                    mission_id=mission_id,
                )
        else:
            # First attempt - add message to conversation, with the
            # persistent context block (project + shared-context +
            # skills) prepended so LangGraph's ``add_messages`` reducer
            # checkpoints it once for all subsequent turns. m1: thread
            # leftover FIFO via the seam parameter; the helper places
            # ``prepended_msgs`` (FIFO leftovers) BETWEEN the persistent
            # block and the user message — positional order
            # ``[persistent...] + [leftovers...] + [user]`` per the
            # LOCKED C1-D2 S4 spec. The D1 entry-seam guard then
            # prepends pairing placeholders at position 0 to produce
            # the final end-to-end order
            # ``[placeholders?] + persistent + leftovers + user``.
            #
            # 7d4a3bd9 reviewer-flagged A1 (2026-09-26, stale-flag
            # leak): the fresh-episode sentinel rides the user message
            # so the gate node clears the SessionState channels on the
            # FIRST post-revival turn (see the ``fresh_episode_
            # attestation_reset`` parameter on ``_build_graph_input``).
            content = _build_message_content(message, images)
            graph_input = _build_graph_input(
                content, message_id,
                persistent_context_msgs=persistent_context_msgs or None,
                prepended_msgs=leftover_fifo_msgs or None,
                message_source=message_source,
                image_refs=image_refs,
                fresh_episode_attestation_reset=is_fresh_episode_user_message,
                mission_id=mission_id,
            )

        # ── D2 seam drain — post-build phase ─────────────────────────────
        # ``clear_injection`` AFTER the build so the get → build → clear
        # race window stays small. The requeue safeguard (M1 object-
        # identity) closes the remaining get/clear window: entries
        # present in ``cleared`` but not in ``pending_snapshot`` were
        # appended mid-drain by a concurrent ``set_injection`` call;
        # re-append them at the FRONT so the original FIFO order is
        # preserved.
        #
        # Only clear when we actually built a graph_input (silent-resume
        # path leaves the FIFO intact for the next turn — same gating
        # as the pre-m1 drain).
        #
        # M1 fix: dedupe by OBJECT IDENTITY (``id(e)``), not by content
        # string. A concurrent ``set_injection`` call appends a NEW dict
        # object to the FIFO — same content string or not, it has a
        # distinct id. The previous content-keyed check silently dropped
        # a racy entry whose content string collided with a snapshot
        # entry (silent data-loss race).
        if graph_input is not None:
            cleared = self._manager.clear_injection(instance_id)
            if cleared is not None:
                snapshot_ids = {id(e) for e in pending_snapshot or []}
                raced = [e for e in cleared if id(e) not in snapshot_ids]
                if raced:
                    self._manager.requeue_injections(instance_id, raced)
            if leftover_fifo_msgs:
                logger.info(
                    f"[Injection] D2 seam-drain: {len(leftover_fifo_msgs)} "
                    f"parked FIFO entries flowed into graph_input for "
                    f"instance {instance_id[:8]}... (oldest-first)."
                )
        # ── end D2 seam drain ─────────────────────────────────────────────

        # C2 (Phase 1 — langgraph-checkpoint-perf, F1 fix): fire the
        # entry-path message_metadata tap on the ``graph_input_messages``
        # list the graph START receives. This is the PRIMARY call site
        # for the user's turn-start ``HumanMessage`` — without it,
        # ``astream``-invoked user messages would silently fall to the
        # ``state.ts`` fallback (``persistence.py:414-416``) and never
        # receive a ``message_metadata`` row. Idempotent RE-TAP under
        # ``ON CONFLICT DO NOTHING`` (decisions.md D3): a re-tap on a
        # resume / retry collapses to a no-op at the constraint level,
        # preserving first-appearance semantics (decisions.md D17,
        # ``test_message_metadata_revive_stability``). The slot's
        # ``try/except`` makes a failed upsert non-load-bearing
        # (Critical 4). Tap covers the ``astream`` invocation path
        # (``graph.astream(graph_input, ...)`` at line ~3501). The
        # direct ``ainvoke`` invocation at line ~1055 is
        # accepted-degradation OOS per decisions.md D19 + B1 — it
        # constructs ``{"messages": [message]}`` INLINE and bypasses
        # ``_build_graph_input``; zero production callers; id-less
        # inline dict; ``state.ts`` fallback applies; mirrors the
        # watchover handling (LD-D2). See ``daemon/services/message_tap.py``
        # docstring for the full OOS list.
        if graph_input is not None and self._manager.message_metadata_repo is not None:
            _entry_tap = MessageTapSlot(
                self._manager.message_metadata_repo,
                SOURCE_USER_MESSAGE_ENTRY,
            )
            await _entry_tap.tap_node_return(
                graph_input.get("messages", []),
                instance_id,
                # Proposal B PR1: the delivery-time mission stamp — the
                # carrier threaded claim → ProcessingContext → here.
                # Record-side only (the tap is non-load-bearing; the
                # stamp is consumed by PR2 reads, never PR1).
                mission_id=mission_id,
            )

        # ── Proposal B PR2 — the RE-FOUNDING AMENDMENT (ruling ③) ──
        # The amendment fires AT DELIVERY (here, at the delivery site) —
        # NOT at enqueue time and NOT when the window is scanned.
        # A delivered p1-HUMAN user-lane message during an OPEN epoch
        # re-anchors the epoch: the mission's ``founding_message_id``
        # becomes the delivered correction, so the delegation window
        # re-bounds on the correction and the anchor is visible to the
        # gate at would-be END even though the window's CONTENT is still
        # being drained (the ~14-minute mid-turn lag seam).
        #
        # The amendment is RECORD-ONLY: in ``dry`` mode it moves the
        # anchor row while every read site stays legacy (zero behavior
        # change). The guarded amend path touches only an OPEN epoch
        # (F2), so a stale carrier is a safe no-op.
        #
        # DECOUPLED FROM THE TAP (review finding): the amendment does
        # NOT depend on the ``message_metadata`` side table — it needs
        # the mission service + the carried mission id, nothing else.
        # It therefore fires on EVERY delivery, even when the metadata
        # repo is absent (or ``graph_input`` is None on a checkpoint
        # resume) — nesting it under the tap's guard would silently
        # disable the anchor amendment for those deliveries.
        await self._amend_mission_anchor_at_delivery(
            instance_id=instance_id,
            message_id=message_id,
            is_p1_human=is_fresh_episode_user_message,
            mission_id=mission_id,
        )

        # Persistent context HumanMessages are graph inputs rather than normal
        # user turns, so they are not seen by the streaming loop's HumanMessage
        # skip below. Echo each newly prepended context message explicitly using
        # the same envelope as the regular user-message pre-emit. Stable
        # ids/content hashes make this safe when a message is encountered
        # again during retries or a repeated assembly path.
        context_messages_to_emit = list(persistent_context_msgs)
        if context_messages_to_emit:
            emitted_context_content = getattr(
                self._manager, "_emitted_message_content", None
            )
            if not isinstance(emitted_context_content, dict):
                emitted_context_content = {}
                self._manager._emitted_message_content = emitted_context_content
            for context_msg in context_messages_to_emit:
                context_serialized = serialize_message(context_msg)
                context_serialized["instance_id"] = instance_id
                context_id = context_serialized.get("message_id")
                context_hash = _compute_message_content_hash(context_serialized)
                # Include the content hash in the key as a fallback for legacy
                # skill messages whose generated id can differ on retry.
                context_key = (
                    f"{instance_id}:context:{context_id or context_hash}"
                )
                if (
                    emitted_context_content.get(context_key) == context_hash
                    or any(
                        key.startswith(f"{instance_id}:context:")
                        and value == context_hash
                        for key, value in emitted_context_content.items()
                    )
                ):
                    continue
                try:
                    await self._manager._live_hub.stream_message(
                        instance_id=instance_id,
                        message=context_serialized,
                        event_type="user_message",
                        checkpoint_id="user",
                    )
                except Exception as _context_emit_exc:  # pragma: no cover - defensive
                    logger.warning(
                        f"[Hybrid] Persistent context user_message SSE emit failed for "
                        f"{instance_id[:8]}...: {type(_context_emit_exc).__name__}: "
                        f"{_context_emit_exc}"
                    )
                else:
                    emitted_context_content[context_key] = context_hash

        # Build user message for pre-emit - use multimodal content if images present
        user_msg = HumanMessage(content=_build_message_content(message, images), id=message_id)
        
        user_serialized = serialize_message(user_msg)
        user_serialized["instance_id"] = instance_id
        await self._manager._live_hub.stream_message(
            instance_id=instance_id,
            message=user_serialized,
            event_type="user_message",
            checkpoint_id="user",
        )

        # Reset state for this processing call to prevent unbounded growth
        all_state_messages: list = []
        tool_outputs: dict = {}
        event_index = 0  # Sequence counter for checkpoint_id
        _dispatched_msg_ids: set[str] = set()  # Track dispatched message IDs for dedup
        # Per-invocation dedup of emitted tool_result events. Scoped here so the
        # set is reclaimed when this processing call returns — avoids the
        # per-process _original_timestamps map growing without bound.
        _emitted_tool_result_ids: set[str] = set()

        # C1 FIX (Phase 2 — User Language Preference): When language_check is
        # active, the agent node's final AIMessage would otherwise be dispatched
        # to the source BEFORE language_check runs and rewrites it, causing users
        # to see a wrong-language response followed by a corrected one. Defer
        # the final-message dispatch until the astream loop completes normally.
        # Retries naturally overwrite this buffer, so only the corrected (final)
        # message is ever sent to the external source.
        # W4 FIX: Read the flag from the compiled graph object (captures the
        # build-time config snapshot) rather than live config, which could be
        # mutated between graph build and message processing.
        language_check_active = bool(getattr(graph, 'language_check_active', False))
        _deferred_final_message: Any = None
        # C2 FIX: Track IDs of messages buffered for post-loop SSE re-emission.
        # The SSE emission loop iterates ``all_state_messages`` unconditionally
        # and would otherwise deliver the wrong-language AIMessage to the
        # frontend before language_check has had a chance to rewrite it. Using
        # the set keyed by msg.id lets us skip the *exact* buffered message
        # during the streaming loop and re-emit only the final (corrected)
        # version after ``astream`` completes.
        _deferred_msg_ids: set[str] = set()

        # ── D1 entry-seam pairing tail-guard (T6, S5) ────────────────────
        # Read the checkpoint state via ``graph.aget_state(config)`` and
        # prepend synthesized ``ToolMessage`` placeholders to
        # ``graph_input['messages']`` when the checkpoint tail is
        # poisoned. ``add_messages`` then commits the healed tail to the
        # checkpoint in the same superstep as the new turn — no separate
        # ``aupdate_state`` round-trip. Cost: one ``aget_state`` read per
        # enqueued turn + O(1) tail check.
        #
        # The helper short-circuits on ``graph_input is None`` (the
        # silent-resume branch :3407 injects no new mid-turn HumanMessage
        # at the seam; the in-graph pairing guard already covers it).
        # Flag-INDEPENDENT — always active (B1: WC now routes through
        # durable enqueue_message; the legacy ``set_injection`` path
        # is removed, no kill-switch exists).
        if graph_input is not None:
            await _heal_poisoned_checkpoint_tail(
                graph, config, graph_input, instance_id[:8],
            )

        # Stream through graph execution
        # Register task for cancellation tracking INSIDE try block to prevent leaks
        # if CancelledError is raised during _maybe_compact_context
        current_task = asyncio.current_task()
        task_registered = False
        try:
            # Register current task for cancellation tracking
            if current_task:
                self._manager._graph_tasks[instance_id] = current_task
                task_registered = True
                logger.debug(f"Registered graph task for instance {instance_id[:8]}...")

            async with self._llm_semaphore:
                async for event in graph.astream(graph_input, config, stream_mode=["updates"]):
                    # Unpack tuple: (mode, data)
                    if isinstance(event, tuple):
                        mode, data = event
                    else:
                        mode = "updates"
                        data = event
                    
                    if mode == "updates":
                        # Progressive delivery: dispatch AI messages from "agent" node immediately
                        if dispatch_source and self._manager.source_dispatcher:
                            for node_name, node_data in data.items():
                                if node_name == "agent":
                                    # LangGraph emits ``{node: None}`` for a node
                                    # with no state update (a node returning
                                    # ``{}`` — e.g. ``question_pause_node`` at
                                    # the ask_questions pause instant). A None
                                    # update carries no messages; skip it
                                    # instead of raising
                                    # ``'NoneType' object has no attribute
                                    # 'get'`` and aborting the stream loop.
                                    if not isinstance(node_data, dict):
                                        continue
                                    node_messages = node_data.get("messages", [])
                                    for msg in node_messages:
                                        # Check if it's an AI message
                                        if not (hasattr(msg, 'type') and msg.type == 'ai'):
                                            continue

                                        # W3: Deduplicate by message ID
                                        msg_id = getattr(msg, 'id', None)
                                        if msg_id and msg_id in _dispatched_msg_ids:
                                            continue
                                        if msg_id:
                                            _dispatched_msg_ids.add(msg_id)

                                        # W2: Normalize multimodal content to a string via the
                                        # shared helper so list/None/str handling stays in
                                        # lockstep with the language check node
                                        # (daemon.language_detection._normalize_content).
                                        content = _normalize_content(getattr(msg, 'content', None))

                                        if content and content.strip():
                                            # C1 FIX (Phase 2): If language_check is active AND this
                                            # is a final response (no tool_calls → will route through
                                            # language_check next), buffer it instead of dispatching
                                            # immediately. Retries overwrite the buffer so only the
                                            # corrected final message is sent. The msg_id is already
                                            # in _dispatched_msg_ids above, so state accumulation won't
                                            # re-trigger anything; the deferred dispatch after the
                                            # astream loop is the only external send.
                                            has_tool_calls = bool(getattr(msg, 'tool_calls', None))
                                            if language_check_active and not has_tool_calls:
                                                _deferred_final_message = msg
                                                # C2 FIX: Track the buffered message's id so
                                                # the SSE emission loop can skip the same
                                                # message — it will be re-emitted after the
                                                # astream loop completes (post language_check).
                                                if msg_id:
                                                    _deferred_msg_ids.add(msg_id)
                                                continue
                                            try:
                                                await self._manager.source_dispatcher.dispatch_message(
                                                    source=dispatch_source,
                                                    content=content
                                                )
                                            except Exception as e:
                                                logger.warning(
                                                    f"Progressive dispatch failed for message {message_id[:8]}...: {e}"
                                                )
                        
                        # Accumulate messages from ALL nodes
                        any_new = False
                        for node_name, node_data in data.items():
                            # LangGraph emits ``{node: None}`` for a node
                            # with no state update (a node returning ``{}``
                            # — e.g. ``question_pause_node`` at the
                            # ask_questions pause instant; also
                            # ``watchover_terminate_node``). A None update
                            # carries no messages — skip it instead of
                            # raising ``'NoneType' object has no attribute
                            # 'get'`` (logged as "Streaming failed for
                            # message ..." at the pause instant).
                            if not isinstance(node_data, dict):
                                continue
                            node_messages = node_data.get("messages", [])
                            if node_messages:
                                any_new = True
                                # Key by msg.id to handle modifications
                                msg_index = {m.id: i for i, m in enumerate(all_state_messages) if hasattr(m, 'id')}
                                for m in node_messages:
                                    if hasattr(m, 'id') and m.id in msg_index:
                                        # P2 T2 charge seam (resource-cost-control):
                                        # replace ⇒ DELTA only (D2), before the
                                        # list slot is overwritten. Identity no-op
                                        # while the monitor is disabled.
                                        _charge_note_message_replace(instance_id, m, all_state_messages[msg_index[m.id]])
                                        all_state_messages[msg_index[m.id]] = m  # Replace existing
                                    else:
                                        # P2 T2 charge seam: append ⇒ deep-size of
                                        # the message itself (D2).
                                        _charge_note_message_append(instance_id, m)
                                        all_state_messages.append(m)
                        
                        if not any_new:
                            continue

                        # Broadcast context usage against the latest accumulated
                        # state. _emit_context_usage dedupes so this is cheap
                        # when the token count is unchanged (e.g. during a long
                        # single-response stream).
                        await self._emit_context_usage(instance_id, all_state_messages)

                        # Build tool_outputs from ALL messages (including ToolMessages)
                        tool_outputs = {}
                        for m in all_state_messages:
                            if isinstance(m, ToolMessage):
                                tc_id, content_str = _stringify_tool_message_content(m)
                                if tc_id:
                                    tool_outputs[tc_id] = content_str
                        
                        # Build sequence ID for checkpoint_id
                        sequence_id = f"seq_{event_index}"
                        event_index += 1
                        
                        # Emit individual messages, preserving original created_at
                        for m in all_state_messages:
                            # Emit ToolMessage as a real-time tool_result event
                            # (also still baked into the next AIMessage's tool_calls
                            # for clients that don't yet handle tool_result).
                            if isinstance(m, ToolMessage):
                                tc_id, content_str = _stringify_tool_message_content(m)
                                if not tc_id:
                                    continue
                                # Dedup via a stable per-invocation key. ToolMessages
                                # lacking an `id` fall back to (tool_call_id, content)
                                # so the same tool call is never emitted twice across
                                # updates iterations of cumulative state.
                                original_id = getattr(m, "id", None)
                                if original_id:
                                    dedup_key = f"id:{original_id}"
                                else:
                                    dedup_key = f"tc:{tc_id}:{content_str}"
                                if dedup_key in _emitted_tool_result_ids:
                                    continue
                                _emitted_tool_result_ids.add(dedup_key)
                                await self._manager._live_hub.stream_tool_result(
                                    instance_id=instance_id,
                                    tool_call_id=tc_id,
                                    content=content_str,
                                    message_id=original_id or dedup_key,
                                )
                                continue
                            # Skip HumanMessages — already emitted before graph started
                            if hasattr(m, 'type') and m.type == 'human':
                                continue
                            
                            msg_id = getattr(m, 'id', None)
                            # C2 FIX: Skip messages buffered for deferred SSE emission.
                            # When language_check is active, the buffered AI message
                            # may be rewritten/retried during the astream loop. The
                            # post-loop block re-emits the *final* version via SSE,
                            # so emitting here would deliver a wrong-language message
                            # to the frontend first. Fall back to ``message_id`` for
                            # consistency with the dispatcher's id resolution.
                            msg_id_check = msg_id or getattr(m, 'message_id', None)
                            if msg_id_check and msg_id_check in _deferred_msg_ids:
                                continue
                            msg_serialized = serialize_message(m, tool_outputs)
                            msg_serialized["instance_id"] = instance_id
                            
                            # Preserve original created_at from first emission
                            ts_key = f"{instance_id}:{msg_id}" if msg_id else None
                            if ts_key and ts_key in self._manager._original_timestamps:
                                msg_serialized["created_at"] = self._manager._original_timestamps[ts_key]
                            elif ts_key:
                                self._manager._original_timestamps[ts_key] = msg_serialized["created_at"]
                            
                            # Store content hash for deduplication (skip if content unchanged)
                            if ts_key:
                                content_hash = _compute_message_content_hash(msg_serialized)
                                self._manager._emitted_message_content[ts_key] = content_hash
                            
                            # Emit individually
                            event_type = _get_message_event_type(msg_serialized)
                            await self._manager._live_hub.stream_message(
                                instance_id=instance_id,
                                message=msg_serialized,
                                event_type=event_type,
                                checkpoint_id=sequence_id,
                            )
                        
                        # Track final content and last AI message from streaming
                        for msg in reversed(all_state_messages):
                            if hasattr(msg, 'type') and msg.type == 'ai':
                                if hasattr(msg, 'content'):
                                    # Normalize multimodal content (str | list | None) via
                                    # the shared _normalize_content helper for parity with
                                    # the language check node and the progressive
                                    # dispatch loop above.
                                    final_content = _normalize_content(msg.content)
                                last_ai_message = msg
                                break

        except asyncio.CancelledError:
            # Graph was cancelled by pause_instance_cascade
            # Re-raise so caller (MessageJobHandler/ProcessMessageProcessor) can
            # distinguish pause-cancel from normal completion and leave job PROCESSING
            logger.info(f"Graph execution cancelled for instance {instance_id[:8]}... (message_id={message_id[:8]}...)")
            raise

        except Exception as e:
            logger.error(f"Streaming failed for message {message_id}: {e}")
            await self._manager._live_hub.stream_error(
                instance_id=instance_id,
                error={"error": str(e), "stage": "streaming", "message_id": message_id},
            )
            raise

        finally:
            # C2 fix — deferred question pause (Solution A), second pass.
            #
            # ``question_pause_node`` ran inside this graph task and set a
            # marker rather than calling ``pause_instance_cascade`` directly
            # (to avoid self-cancel of this very task). The graph task is now
            # popped from ``_graph_tasks`` so we are safely OUTSIDE the
            # graph-task context — calling the cascade here will not
            # self-cancel; the DB transaction completes normally.
            #
            # HOISTED out of the ``if existing is current_task`` guard below:
            # if an external ``pause_instance_cascade`` already pre-popped
            # ``_graph_tasks[instance_id]`` (e.g. user-click-stop racing the
            # graph completion), the identity check fails and the marker
            # would otherwise leak — causing a spurious pause on the next
            # message. ``pop_deferred_question_pause`` is idempotent
            # (``set.discard``), so it's safe to call unconditionally.
            #
            # C1 FIX (marker lifetime): the marker is PEEKED with
            # ``has_deferred_question_pause`` BEFORE the cascade and POPPED
            # with ``pop_deferred_question_pause`` in the inner ``finally``
            # block AFTER ``pause_instance_cascade`` completes. The old
            # "pop-before-cascade" ordering left the marker empty during
            # the cascade's DB-commit window (DB still RUNNING) so
            # source-side Task guards saw ``marker=False, db=RUNNING`` and
            # CREATED a spurious Task. Extending the marker lifetime past
            # the cascade's DB commit closes that race. Safe because:
            #   * the marker is in-memory only (no DB write) — moving the
            #     pop cannot introduce a DB torn state;
            #   * the cascade is wrapped in ``asyncio.shield`` so the DB
            #     write completes regardless of outer cancellation;
            #   * ``pause_instance_cascade`` does NOT touch
            #     ``_deferred_question_pause`` (confirmed by grep — no
            #     reference in ``instance_lifecycle.py``);
            #   * ``pop_deferred_question_pause`` is idempotent.
            #
            # SHIELDED against double-cancel: a second ``task.cancel()``
            # arriving during the ``await`` would raise ``CancelledError``
            # (a ``BaseException`` in 3.8+, NOT caught by ``except Exception``).
            # ``asyncio.shield`` protects the DB write so a transient cancel
            # during the pause cascade does not corrupt instance state.
            #
            # This runs on every exit path (normal completion,
            # CancelledError, exception) because the cascade peek/pop is
            # unconditional — a no-op when no marker was set.
            #
            # Wrapped in try/except so a transient cascade failure does not
            # crash the message-processing call. The question pack SSE has
            # already fired from the tool, so the user can still answer; the
            # instance will just remain in whatever status the graph
            # completed in. Re-pausing an already-PAUSED instance is a
            # no-op (``pause_instance_cascade`` filters out PAUSED nodes
            # at line 1966), so a residual marker on top of an external
            # pause is harmless.
            if self._manager.has_deferred_question_pause(instance_id):
                try:
                    await asyncio.shield(
                        self._manager.pause_instance_cascade(
                            instance_id,
                            suspension_reason=SuspensionReason.AWAITING_ANSWER.value,
                        )
                    )
                except Exception as pause_err:
                    logger.warning(
                        f"[process_message] deferred question pause "
                        f"failed for {instance_id[:8]}...: "
                        f"{type(pause_err).__name__}: {pause_err}"
                    )
                finally:
                    # Pop AFTER the cascade completes so the marker
                    # covers the full cascade-execution window (DB
                    # commit to PAUSED). Closes C1.
                    self._manager.pop_deferred_question_pause(instance_id)

            # Watchover deferred termination (T2.9).
            #
            # Consumed here by ``_drain_deferred_watchover_terminate`` — the
            # C2-safe deferred cascade runs from this post-graph completion
            # path AFTER ``_graph_tasks`` is popped (mirrors the
            # question_pause pattern). See the helper docstring for the full
            # contract (C2 torn-state + H2 retry-on-failure semantics).
            await self._drain_deferred_watchover_terminate(instance_id)

            # P2.2 Dispatch B: deferred system-execution drain (D-FA1.4).
            # The marker set by the actor tools fires the daemonized
            # executor at exact turn-end (additive consumer of this
            # post-graph path; shielded inside the helper; never raises).
            await self._drain_pending_system_executions(instance_id)

            # Always unregister the task, but only if we're still the registered task
            # (handles race condition where new execution starts before our finally runs)
            if task_registered and current_task:
                existing = self._manager._graph_tasks.get(instance_id)
                if existing is current_task:
                    self._manager._graph_tasks.pop(instance_id, None)
                    self._manager.release_context_usage_cache(instance_id)
                    logger.debug(f"Unregistered graph task for instance {instance_id[:8]}...")

        # C1 FIX (Phase 2): Dispatch the deferred final message AFTER the astream
        # loop completes normally. This code only runs on successful completion —
        # asyncio.CancelledError is re-raised above and skips this block, so a
        # cancelled response is never sent to the external source.
        if _deferred_final_message is not None:
            # Normalize multimodal content (str | list | None) via the shared
            # _normalize_content helper for parity with the language check
            # node and the progressive dispatch loop above.
            deferred_content = _normalize_content(getattr(_deferred_final_message, 'content', ''))
            if (
                deferred_content
                and deferred_content.strip()
                and dispatch_source
                and self._manager.source_dispatcher
            ):
                try:
                    await self._manager.source_dispatcher.dispatch_message(
                        source=dispatch_source,
                        content=deferred_content,
                    )
                except Exception as e:
                    logger.warning(
                        f"Deferred dispatch failed for message {message_id[:8]}...: {e}"
                    )

            # C2 FIX: Also re-emit the deferred message via SSE so the frontend
            # sees the *final* (post-language_check) version. The in-loop SSE
            # emission skipped this message via ``_deferred_msg_ids``; we now
            # flush it here using the same serialization pattern as the loop.
            try:
                # Reconstruct tool_outputs from the final accumulated state,
                # mirroring the in-loop logic so any inline tool_call output
                # matches what the frontend would have seen inline.
                deferred_tool_outputs: dict[str, str] = {}
                for mm in all_state_messages:
                    if isinstance(mm, ToolMessage):
                        tc_id, content_str = _stringify_tool_message_content(mm)
                        if tc_id:
                            deferred_tool_outputs[tc_id] = content_str

                deferred_serialized = serialize_message(
                    _deferred_final_message,
                    deferred_tool_outputs,
                )
                deferred_serialized["instance_id"] = instance_id

                # Preserve original created_at from first emission, same as loop.
                deferred_msg_id = getattr(_deferred_final_message, 'id', None)
                deferred_ts_key = (
                    f"{instance_id}:{deferred_msg_id}" if deferred_msg_id else None
                )
                if deferred_ts_key and deferred_ts_key in self._manager._original_timestamps:
                    deferred_serialized["created_at"] = (
                        self._manager._original_timestamps[deferred_ts_key]
                    )
                elif deferred_ts_key:
                    self._manager._original_timestamps[deferred_ts_key] = (
                        deferred_serialized["created_at"]
                    )

                deferred_event_type = _get_message_event_type(deferred_serialized)
                await self._manager._live_hub.stream_message(
                    instance_id=instance_id,
                    message=deferred_serialized,
                    event_type=deferred_event_type,
                    checkpoint_id=f"seq_{event_index}",
                )
            except Exception as e:
                logger.warning(
                    f"Deferred SSE dispatch failed for message {message_id[:8]}...: {e}"
                )

        # Parse <think/> tags from final content
        content, thinking_extracted = parse_think_tags(final_content)
        
        # Extract thinking from last AI message
        thinking = None
        if last_ai_message:
            if hasattr(last_ai_message, 'thinking') and last_ai_message.thinking:
                thinking = last_ai_message.thinking
            elif hasattr(last_ai_message, 'additional_kwargs'):
                kwargs = last_ai_message.additional_kwargs or {}
                thinking = kwargs.get("reasoning_content") or kwargs.get("thinking")
        
        # Build tool_calls from final state
        tool_calls = None
        if last_ai_message and hasattr(last_ai_message, 'tool_calls') and last_ai_message.tool_calls:
            tool_calls = []
            outputs_map = tool_outputs
            for tc in last_ai_message.tool_calls:
                tc_id = tc.get("id", "") if isinstance(tc, dict) else getattr(tc, "id", "")
                tc_name = tc.get("name", "") if isinstance(tc, dict) else getattr(tc, "name", "")
                tc_args = tc.get("args", {}) if isinstance(tc, dict) else getattr(tc, "args", {})
                tool_calls.append({
                    "id": tc_id,
                    "name": tc_name,
                    "arguments": tc_args,
                    "output": outputs_map.get(tc_id),
                })
        
        return MessageResult(
            content=content,
            thinking=thinking,
            thinking_extracted=thinking_extracted,
            tool_calls=tool_calls,
        )

    async def get_messages(self, instance_id: str) -> list[dict]:
        """Get message history for an instance.

        Args:
            instance_id: The ID of the instance.

        Returns:
            List of message dictionaries from LangGraph checkpoints.

        Raises:
            KeyError: If instance is not found.
        """
        # Verify instance exists
        await self._manager.get_instance(instance_id)  # raises KeyError if not found
        
        if self._checkpointer:
            # Pass the manager so get_instance_messages can inject the
            # synthetic system prompt (which is NOT persisted to the
            # checkpoint but is needed by the frontend's
            # "View system message" toggle).
            return await get_instance_messages(
                self._checkpointer, instance_id, manager=self._manager
            )
        return []

    # ------------------------------------------------------------------
    # Attestation gate R2 input — queued-or-expected wakeups (Phase 2,
    # leader-completion-attestation task 2.3 / CR-1)
    # ------------------------------------------------------------------

    def get_queued_or_expected_wakeups(self, instance_id: str) -> int:
        """Count wakeups that will (or may) re-activate this instance.

        SYNC method (plain repo reads; the attestation gate bridges the
        whole evaluation via ``asyncio.to_thread`` at its node call
        site — the same thread→loop pattern as the message-queue stats
        path). Returns the SUM of five counts — the three
        ``next_retry_at``-scheduled (held, not-yet-due) wakeup families
        PLUS two expected-not-scheduled held wakeup counts (defer-held
        and pause-held):

          1. ``task`` — PENDING rows with ``next_retry_at > now``
             (retry children minted by ``TaskRepository.schedule_retry``
             whose due-gate at ``claim_pending_task`` has not yet
             opened). String ISO comparison mirrors the exact
             ``strftime("%Y-%m-%dT%H:%M:%S.%f") + "%z"`` format the
             retry writer stamps.
          2. ``message_queue`` — ``pending``/``retrying`` rows with
             ``next_retry_at > now`` (scheduled message retries not yet
             due; the due-gates live at the dequeue / retry-claim
             queries of ``message_queue/repository.py``).
          3. ``job_queue_items`` — ``queued`` rows with
             ``next_retry_at > now`` (JobRetryEngine's retry window;
             mirrors ``find_retryable_jobs``' ``isoformat()``
             comparison and its ``deleted_at IS NULL`` liveness guard).
          4. ``task`` — PENDING rows held WITHOUT a schedule because
             they are deferred (``is_deferred=True``; idle-gate holds
             until non-defer queues empty).
          5. ``task`` — PENDING rows held WITHOUT a schedule because
             the owning instance is PAUSED (pause-gate holds until
             resume — the new-message-during-pause behaviour of
             ``enqueue_message``).

          Counts (4) and (5) are independent SELECTs — an INNER JOIN
          here would silently drop deferred tasks whose instance row is
          absent (e.g. mid-cascade), and the deferred condition needs
          no instance row at all.

        Deliberately NOT counted: currently-claimable rows
        (``next_retry_at IS NULL`` and not pause/defer-held). Those are
        the worker pipeline's normal in-flight fuel — they are claimed
        the moment the instance's current graph task releases — and the
        R2 input is about EXPECTED (held/scheduled) wakeups, per the
        phase plan's five-count enumeration.

        Gate semantics (R2): ``0`` means NO expected wakeup exists —
        one of the three simultaneous conditions required for the
        attestation gate to DENY. Any non-zero allows the would-be END
        without attestation (nudge-flood kill).

        TOCTOU note (CR-2 read sequence): the gate calls this AFTER the
        scanner and AFTER ``count_pending_children`` — the ordering is
        documented in ``daemon/services/attestation_gate.evaluate``.

        Args:
            instance_id: The instance whose wakeups to count.

        Returns:
            Non-negative int — the sum of the five counts. Never raises
            on empty/unknown instance (count of zero rows is 0).
        """
        # The PUBLIC engine accessor (``InstanceManager.engine``) — not a
        # private ``_engine`` reach-through (the house accessor rule:
        # the private attribute is the manager's own business).
        engine = self._manager.engine
        now = datetime.now(timezone.utc)
        # Task.next_retry_at is a str column stamped by schedule_retry /
        # requeue_task_with_backoff as
        # strftime("%Y-%m-%dT%H:%M:%S.%f") + strftime("%z") — compare
        # with the exact same rendering (mirrors claim_pending_task's
        # now_str binding at task/repository.py:1301).
        now_str_task = now.strftime("%Y-%m-%dT%H:%M:%S.%f") + now.strftime("%z")
        # JobItem.next_retry_at is a str column compared via
        # datetime.isoformat() in find_retryable_jobs — same here.
        now_str_job = now.isoformat()

        with Session(engine) as session:
            # (1) Task — scheduled retry children, not yet due.
            scheduled_tasks = session.scalar(
                select(func.count())
                .select_from(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status == TaskStatus.PENDING.value)
                .where(Task.next_retry_at.is_not(None))
                .where(Task.next_retry_at > now_str_task)
            )

            # (2) message_queue — scheduled retries not yet due.
            scheduled_messages = session.scalar(
                select(func.count())
                .select_from(MessageQueue)
                .where(MessageQueue.instance_id == instance_id)
                .where(
                    MessageQueue.status.in_(
                        [MessageStatus.PENDING.value, MessageStatus.RETRYING.value]
                    )
                )
                .where(MessageQueue.next_retry_at.is_not(None))
                .where(MessageQueue.next_retry_at > now)
            )

            # (3) job_queue_items — retried jobs waiting for their
            # retry window (live rows only).
            scheduled_jobs = session.scalar(
                select(func.count())
                .select_from(JobItem)
                .where(JobItem.instance_id == instance_id)
                .where(JobItem.admission_state == AdmissionState.QUEUED.value)
                .where(JobItem.next_retry_at.is_not(None))
                .where(JobItem.next_retry_at > now_str_job)
                .where(JobItem.deleted_at.is_(None))
            )

            # (4) Task — held WITHOUT a schedule: deferred (idle-gate)
            # or pause-held (instance PAUSED until resume). Two
            # independent counts — an INNER JOIN here would silently
            # drop deferred tasks whose instance row is absent
            # (e.g. mid-cascade), and the deferred condition needs no
            # instance row at all.
            deferred_held = session.scalar(
                select(func.count())
                .select_from(Task)
                .where(Task.instance_id == instance_id)
                .where(Task.status == TaskStatus.PENDING.value)
                .where(Task.is_deferred.is_(True))
            )
            paused_held = session.scalar(
                select(func.count())
                .select_from(Task)
                .join(Instance, Task.instance_id == Instance.instance_id)
                .where(Task.instance_id == instance_id)
                .where(Task.status == TaskStatus.PENDING.value)
                .where(Instance.status == InstanceStatus.PAUSED.value)
            )

        total = int(
            (scheduled_tasks or 0)
            + (scheduled_messages or 0)
            + (scheduled_jobs or 0)
            + (deferred_held or 0)
            + (paused_held or 0)
        )
        logger.debug(
            "get_queued_or_expected_wakeups: instance=%s total=%d "
            "(scheduled_tasks=%s scheduled_messages=%s scheduled_jobs=%s "
            "deferred_held=%s paused_held=%s)",
            instance_id,
            total,
            scheduled_tasks,
            scheduled_messages,
            scheduled_jobs,
            deferred_held,
            paused_held,
        )
        return total

    async def get_queue_stats(self, instance_id: str) -> dict:
        """Get queue statistics for an instance.

        Returns a dict with pending_count, processing_count,
        and oldest_message_age_seconds attributes.

        Quick-Wins #2 — Item 1 (send-gate terminal-instance filter):
        the in-progress gate in ``daemon/tools/instance.py`` consumes
        these counts; a stranded carrier on a TERMINATED instance (the
        2026-08-29 wedged-tester 77ab8ab2 incident) must NOT count
        toward the gate — otherwise ``send_message``/revive blocks
        forever ("Pending: 1, Processing: 0"). When the queried
        instance is in a canonical terminal status, the counts are
        reported as 0 so the gate passes through to the enqueue path.
        Uses ``TERMINAL_INSTANCE_STATUSES`` from ``daemon.constants``
        (the canonical set — completed/terminated/error/failed) so
        the filter cannot drift from the rest of the codebase.
        """
        # Terminal-instance short-circuit: a stranded carrier on a
        # dead instance is not "in progress". Cheap SELECT (PK lookup);
        # the existing ``get_stats`` query is reserved for live queues.
        # The missing-instance branch (row absent) also returns zeros —
        # the gate's first call after a cascade may query an already-
        # deleted instance and must remain non-blocking.
        try:
            from ..constants import TERMINAL_INSTANCE_STATUSES

            _instance_meta = await asyncio.to_thread(
                self._manager._instance_repository.get, instance_id
            )
            if (
                _instance_meta is not None
                and _instance_meta.status in TERMINAL_INSTANCE_STATUSES
            ):
                logger.debug(
                    f"get_queue_stats: instance {instance_id[:8]}... is "
                    f"terminal ({_instance_meta.status}); returning zeros "
                    f"to keep the send-gate non-blocking "
                    f"(stranded-carrier quick-win #2)"
                )
                return {
                    "pending_count": 0,
                    "processing_count": 0,
                    "oldest_message_age_seconds": None,
                }
        except Exception as filter_exc:
            # FAIL-OPEN: a transient lookup failure must not block
            # sends. The unfiltered counts are returned, matching the
            # pre-fix behaviour under lookup error. Elevated from DEBUG
            # to WARNING on council W1 (2026-08-29): a silent miscount
            # here silently re-wedges the carrier with zero prod
            # visibility; the warn level is the only externally-visible
            # signal that fail-open masked a degraded lookup.
            logger.warning(
                "get_queue_stats: terminal-status lookup failed "
                "(non-fatal, returning unfiltered counts) "
                "instance_id=%s error=%s: %s",
                instance_id,
                type(filter_exc).__name__,
                filter_exc,
            )

        stats = await asyncio.to_thread(self._queue_repository.get_stats, instance_id)
        return {
            "pending_count": stats["pending_count"],
            "processing_count": stats["processing_count"],
            "oldest_message_age_seconds": stats["oldest_message_age_seconds"]
        }

