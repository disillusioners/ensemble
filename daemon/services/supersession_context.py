"""The successor's opening-context block (chat-bound instance lifecycle P4a).

Plan §2.8: the `/new` confirmation returns WITHOUT queueing a turn, so
the successor's opening-context line (naming the predecessor, its former
status, the detached/released arms and the binding key) is injected as a
NEW typed ``[SYSTEM CONTEXT: …]`` block in the turn-1 branch of
``assemble_context_messages`` — the POK seam model
(``daemon/services/pok_context.py``):

* the once-flag lives in S's ``instances.metadata`` and is READ FRESH at
  every assembly (a turn-1 flag-write failure delivers on the next turn);
* the block is BUILT here and ONLY here — the CONSUMER
  (``instance_messaging.py``, after the persistent half is confirmed to
  carry the block) writes the flag (the AM-22 discipline — a
  builder-written flag would consume the flag on a graph-discarded half);
* the stable id ``supersession_note:{instance_id}`` means a re-delivery
  SUPERSEDES the prior block in place (never accumulates);
* ZERO LLM calls (D9 holds) — a plain ``HumanMessage`` prepended to
  ``graph_input``.

The payload's single source of truth is S's metadata key
:data:`daemon.services.supersession.SUPERSESSION_OPENING_CONTEXT_KEY`,
stamped by the Phase-4a choreography inside the S5a transaction (the
release branch) or at the skip (the §2.7 standing-duty skip branch).

Degradation: NEVER raises — a metadata read failure yields ``None`` +
a WARNING (no block, no flag write; the next turn retries). This module
is a SEAM MODULE, not a fork: it is re-exported from
``daemon.services.context_messages`` (the historical import surface).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage

from .context_block import _make_context_message, _stable_id_for
from .supersession import SUPERSESSION_OPENING_CONTEXT_KEY

logger = logging.getLogger(__name__)

#: The block kind (the stable message id is ``supersession_note:{id}``).
CONTEXT_KIND_SUPERSESSION_NOTE = "supersession_note"

#: The block title (the ``[SYSTEM CONTEXT: <title>]`` envelope).
SUPERSESSION_NOTE_BLOCK_TITLE = "Superseded Predecessor"

#: The once-flag (written by the CONSUMER, never by this builder).
SUPERSESSION_NOTE_FLAG = "supersession_note_injected"

__all__ = [
    "CONTEXT_KIND_SUPERSESSION_NOTE",
    "SUPERSESSION_NOTE_BLOCK_TITLE",
    "SUPERSESSION_NOTE_FLAG",
    "build_supersession_note_message",
    "supersession_note_block_present",
    "_maybe_supersession_note_message",
]


def build_supersession_note_message(payload: dict[str, Any], *, instance_id: str) -> HumanMessage | None:
    """Render the ``[SYSTEM CONTEXT: Superseded Predecessor]`` block.

    BUILDS ONLY — never writes the once-per-instance flag (the AM-22
    discipline). Returns ``None`` on an empty/absent payload (no empty
    host noise — the shared_meta_kv precedent).
    """
    if not isinstance(payload, dict) or not payload:
        return None
    predecessor = str(payload.get("predecessor_instance_id") or "")
    former_status = str(payload.get("predecessor_former_status") or "unknown")
    binding_key = str(payload.get("binding_key") or "unknown")
    arms_detached = payload.get("arms_detached") or []
    arms_released = payload.get("arms_released") or []
    skipped = bool(payload.get("skip"))

    lines: list[str] = [
        "This instance is the successor of a superseded session "
        f"(`/new` replaced the previous chat instance).",
        f"- Predecessor instance: {predecessor or 'unknown'}",
        f"- Predecessor former status: {former_status}",
        f"- Binding key: {binding_key}",
        f"- Disposition: {'SKIPPED (standing duty)' if skipped else 'released'}",
    ]
    if arms_detached:
        lines.append(
            "- Detached arms (the predecessor stays ALIVE and ARMED; it "
            "keeps running and firing): "
            + ", ".join(
                str(a.get("source_id", a)) if isinstance(a, dict) else str(a)
                for a in arms_detached
            )
        )
    if arms_released:
        lines.append(
            "- Released arms (cancelled, never inherited — D7): "
            + ", ".join(str(a) for a in arms_released)
        )
    lines.append(
        "This session does NOT inherit the predecessor's arms, watches "
        "or schedules; the predecessor's in-flight turn, if any, was "
        "stopped at supersession time."
    )
    return _make_context_message(
        kind=CONTEXT_KIND_SUPERSESSION_NOTE,
        title=SUPERSESSION_NOTE_BLOCK_TITLE,
        content="\n".join(lines),
        id_=_stable_id_for(
            CONTEXT_KIND_SUPERSESSION_NOTE, instance_id=instance_id
        ),
    )


def supersession_note_block_present(messages: Any) -> bool:
    """True iff the persistent half carries the supersession-note block."""
    try:
        for message in messages or []:
            kwargs = getattr(message, "additional_kwargs", None) or {}
            if (
                kwargs.get("context_kind") == CONTEXT_KIND_SUPERSESSION_NOTE
                or str(getattr(message, "id", "") or "").startswith(
                    f"{CONTEXT_KIND_SUPERSESSION_NOTE}:"
                )
            ):
                return True
    except Exception:  # noqa: BLE001 — a probe must never break the consumer
        return False
    return False


async def _maybe_supersession_note_message(
    instance_id: str,
    manager: Any,
    instance_repository: Any,
) -> HumanMessage | None:
    """The §2.8 seam: fresh payload read → once-flag gate → builder.

    Runs on EVERY assembly (turn-1 AND the refresh branch) — the
    successor's first turn may be triggered by an EVENT, so whichever
    turn comes first carries the line (the POK model, plan §2.8's
    robustness note). The payload is stamped by the Phase-4a
    choreography; an instance with no stamp returns ``None`` with ZERO
    side effects (the hot path for every non-superseded instance).
    """
    repo = (
        instance_repository
        if instance_repository is not None
        else getattr(manager, "_instance_repository", None)
    )
    if repo is None:
        return None

    def _read_sync() -> tuple[Any, Any]:
        row = repo.get(instance_id)
        if row is None:
            return None, None
        meta = getattr(row, "instance_metadata", None) or {}
        return meta.get(SUPERSESSION_OPENING_CONTEXT_KEY), meta.get(
            SUPERSESSION_NOTE_FLAG
        )

    try:
        payload, flag = await asyncio.to_thread(_read_sync)
    except Exception as exc:  # noqa: BLE001 — degraded read delivers nothing
        logger.warning(
            "[ContextMessages] supersession-note metadata read failed for "
            f"{instance_id[:8]}...: {exc} — no block this turn"
        )
        return None
    if flag:
        return None
    if not payload:
        return None
    try:
        return build_supersession_note_message(
            payload, instance_id=instance_id
        )
    except Exception as exc:  # noqa: BLE001 — a build failure never breaks the turn
        logger.warning(
            "[ContextMessages] supersession-note build failed for "
            f"{instance_id[:8]}...: {exc} — no block, no flag write"
        )
        return None
