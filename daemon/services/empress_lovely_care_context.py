"""The daemon-injected ``## Empress_Lovely_Care`` prompt block for ari (Part 2).

Part 1 landed the flag (``daemon/services/empress_lovely_care.py``); this
module turns it into a ``[SYSTEM CONTEXT: Empress_Lovely_Care]`` block that is
built on demand and delivered to ari, exactly like the POK block today
(AM-22 discipline: the builder BUILDS ONLY, the consumer writes the
delivery-state marker after the persistent half lands).

The block's text is NOT authored here — it comes from
``empress_lovely_care.render_on_text()`` / ``render_off_text()`` /
``render_unreadable_text()`` (the single source of truth for the
policy prose).

Public surface:
* ``CONTEXT_KIND_EMPRESS_LOVELY_CARE``, ``EMPRESS_LOVELY_CARE_TITLE``,
  ``EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES`` — constants (2048-byte wrapped cap).
* ``build_empress_lovely_care_context_message(state, instance_id)`` — factory.
* ``_maybe_empress_lovely_care_context_message(...)`` — the seam (gates +
  flag read + OFF-supersede rule, never-raise).
* ``empress_lovely_care_block_state_in(messages)`` — consumer detection helper.

THE BYTE CAP IS ENFORCED (``EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES``): the
WRAPPED block is measured, and an over-cap block drops whole trailing
AUTHORIZED bullets (the ``This never authorizes me`` fences are never
touched, a line is never cut in half) until it fits. ONE warning is
emitted per over-cap build — including the residual case where nothing
was droppable (the block is then returned as measured: never silently
truncated, never an exception).

THE SUPERSEDE WORDING IS DISTINCT: an OFF state (the operator disarmed
it) and an UNREADABLE state (the switch could not be read) carry
DIFFERENT bodies, and BOTH are delivered SUPERSEDEs — the consumer's
detection helper maps either of them to ``"off"``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage

from .context_block import _make_context_message, _stable_id_for
from . import empress_lovely_care

logger = logging.getLogger(__name__)

CONTEXT_KIND_EMPRESS_LOVELY_CARE = "empress_lovely_care"
EMPRESS_LOVELY_CARE_TITLE = "Empress_Lovely_Care"
EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES = 2048

#: Instance-metadata key holding the DELIVERY state ("on"/"off").
#: A DELIVERY state only — never an authorization input.
EMPRESS_LOVELY_CARE_BLOCK_STATE_KEY = "empress_lovely_care_block_state"

#: The header that OPENS the AUTHORIZED bullet run (the bullets the flag
#: grants). The trimmer drops whole bullets from the END of this run.
_AUTHORIZED_HEADER = "This authorizes me to:"

#: The header that OPENS the FENCE run (the refusals). NEVER trimmed:
#: the fences are not the flag's grants.
_FENCE_HEADER_PREFIX = "This never authorizes me"


def _body_for_state(state: Any) -> str:
    """The block body for a resolved flag state.

    * ON -> the policy text (the authorizations);
    * UNREADABLE -> the UNREADABLE supersede text (the switch could not
      be READ — a fault, NOT an operator disarm);
    * OFF -> the OFF supersede text (the operator disarmed it).

    The two supersede texts are DISTINCT on purpose: the consumer must
    be able to tell "the Emperor disarmed it" from "we could not read
    it" — but both supersede the ON block.
    """
    if getattr(state, "enabled", False):
        return empress_lovely_care.render_on_text()
    if getattr(state, "source", None) == empress_lovely_care.SOURCE_UNREADABLE:
        return empress_lovely_care.render_unreadable_text()
    return empress_lovely_care.render_off_text()


def _authorized_bullet_line_indexes(lines: list[str]) -> list[int]:
    """The line indexes of the AUTHORIZED bullets (the fences excluded).

    The AUTHORIZED run is the lines between the ``This authorizes me
    to:`` header and the ``This never authorizes me`` fence header. Only
    a WHOLE bullet line counts — one that ENDS the bullet (the next
    line starts the next bullet, or the run ends there). A
    continuation line is never a droppable unit.
    """
    try:
        start = lines.index(_AUTHORIZED_HEADER) + 1
    except ValueError:
        return []
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith(_FENCE_HEADER_PREFIX):
            end = index
            break
    droppable: list[int] = []
    for index in range(start, end):
        if not lines[index].startswith("- "):
            continue
        following = lines[index + 1] if index + 1 < end else None
        if following is None or following.startswith("- ") or not following.strip():
            droppable.append(index)
    return droppable


def _fit_block_to_cap(
    content: str, cap: int, overhead: int
) -> tuple[str, bool]:
    """Drop trailing AUTHORIZED bullets until the block fits ``cap``.

    ``overhead`` is the wrapper's byte count (the
    ``[SYSTEM CONTEXT: <title>]`` envelope) — the cap applies to the
    WRAPPED block, so the body's budget is ``cap - overhead``.

    NEVER cuts a line in half and NEVER touches the ``This never
    authorizes me`` fences: only a WHOLE trailing AUTHORIZED bullet is
    dropped, one at a time, from the END of the run.

    Returns the (possibly) trimmed body and whether anything was
    dropped. The RESIDUAL — a block that is still over the cap when
    nothing is droppable — is reported by the caller (the body is
    returned as measured; it is never silently truncated).
    """
    lines = content.split("\n")
    droppable = _authorized_bullet_line_indexes(lines)
    trimmed = False
    while droppable:
        if len(content.encode("utf-8")) + overhead <= cap:
            break
        index = droppable.pop()
        del lines[index]
        content = "\n".join(lines)
        trimmed = True
    return content, trimmed


def build_empress_lovely_care_context_message(
    state: Any, instance_id: str
) -> HumanMessage:
    """Build the ``[SYSTEM CONTEXT: Empress_Lovely_Care]`` block.

    ``state`` is a :class:`empress_lovely_care.FlagState`; the ON body is used
    when ``state.enabled`` is True, the UNREADABLE body when the state
    could not be read, and the fixed OFF supersede text otherwise. The
    stable id includes the instance id so ``add_messages`` supersedes
    in place.

    THE BYTE CAP IS ENFORCED HERE (``EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES``):
    the WRAPPED block is measured and, when it is over the cap, whole
    trailing AUTHORIZED bullets are dropped (the fences are never
    touched, a line is never cut in half) until it fits. ONE warning
    is emitted when the block was over the cap — including the
    RESIDUAL case where nothing was droppable and the block is
    returned as measured (never silently truncated, never an exception).
    """
    content = _body_for_state(state)
    message = _make_context_message(
        kind=CONTEXT_KIND_EMPRESS_LOVELY_CARE,
        title=EMPRESS_LOVELY_CARE_TITLE,
        content=content,
        id_=_stable_id_for("empress_lovely_care", instance_id=instance_id),
    )
    size = len(message.content.encode("utf-8"))
    if size > EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES:
        overhead = size - len(content.encode("utf-8"))
        trimmed_content, dropped = _fit_block_to_cap(
            content, EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES, overhead
        )
        if dropped:
            content = trimmed_content
            message = _make_context_message(
                kind=CONTEXT_KIND_EMPRESS_LOVELY_CARE,
                title=EMPRESS_LOVELY_CARE_TITLE,
                content=content,
                id_=_stable_id_for("empress_lovely_care", instance_id=instance_id),
            )
            size = len(message.content.encode("utf-8"))
        logger.warning(
            "[Empress_Lovely_Care] block trimmed to %d bytes (cap %d)",
            size,
            EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES,
        )
    return message


def empress_lovely_care_block_state_in(messages: Any) -> str | None:
    """Return ``"on"`` / ``"off"`` / ``None`` for the Empress block.

    Deterministic on content: the OFF body is the fixed
    ``render_off_text()`` string and the UNREADABLE body is the fixed
    ``render_unreadable_text()`` string — BOTH are delivered SUPERSEDEs
    ("off": the ON block is superseded and the authorizations do not
    apply); the ON body is anything else. Does not rely on message
    ordering.
    """
    off_text = empress_lovely_care.render_off_text()
    unreadable_text = empress_lovely_care.render_unreadable_text()
    found_on = False
    found_off = False
    for msg in messages or []:
        kwargs = getattr(msg, "additional_kwargs", None) or {}
        if kwargs.get("context_kind") != CONTEXT_KIND_EMPRESS_LOVELY_CARE:
            continue
        content = str(getattr(msg, "content", "") or "")
        if (off_text and off_text in content) or (
            unreadable_text and unreadable_text in content
        ):
            found_off = True
        else:
            found_on = True
    if found_off and not found_on:
        return "off"
    if found_on:
        return "on"
    if found_off:
        return "off"
    return None


def _read_instance_metadata(repo: Any, instance_id: str, key: str) -> Any:
    """Off-loop instance-metadata read (the memoir flag-read shape)."""
    row = repo.get(instance_id) if repo is not None else None
    if row is None:
        return None
    meta = getattr(row, "instance_metadata", None) or {}
    return meta.get(key)


async def _maybe_empress_lovely_care_context_message(
    instance_id: str,
    agent_meta: Any,
    manager: Any,
    instance_repository: Any,
    user_query: str = "",
) -> HumanMessage | None:
    """The Empress_Lovely_Care seam: gates -> flag read -> builder (never-raise).

    * Gate FIRST on ari (anything else returns None immediately, no flag
      read, no metadata read).
    * Flag read per consult: ``cached_flag_state()`` (SYNC, cache-only).
      On the COLD state, ``await is_empress_lovely_care_enabled()``.
    * Unreadable -> NO block (fail-closed), except the OFF-supersede
      rule below.
    * ON -> the ON block on EVERY assembly.
    * OFF/unreadable -> None, UNLESS instance metadata
      ``empress_lovely_care_block_state == "on"`` -> the one-line OFF supersede.
    * The state write is NOT performed here (AM-22).
    * Never raises.
    """
    # Gate FIRST: ari only.
    if getattr(agent_meta, "id", None) != "ari":
        return None

    repo = (
        instance_repository
        if instance_repository is not None
        else getattr(manager, "_instance_repository", None)
    )

    try:
        state = empress_lovely_care.cached_flag_state()
        # Cold cache -> resolve per consult.
        if (
            getattr(state, "source", None) == "unreadable"
            and getattr(state, "detail", None) == "cold"
        ):
            state = await empress_lovely_care.is_empress_lovely_care_enabled()

        if getattr(state, "enabled", False):
            return build_empress_lovely_care_context_message(state, instance_id)

        # OFF or unreadable -> OFF-supersede rule (metadata read only now).
        if repo is None:
            return None
        try:
            flag = await asyncio.to_thread(
                _read_instance_metadata,
                repo,
                instance_id,
                EMPRESS_LOVELY_CARE_BLOCK_STATE_KEY,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[Empress_Lovely_Care] metadata read failed for "
                f"{instance_id[:8]}...: {exc} — no block this turn"
            )
            return None
        if flag != "on":
            return None
        return build_empress_lovely_care_context_message(state, instance_id)
    except Exception as exc:  # noqa: BLE001 — never-raise
        logger.warning(
            "[Empress_Lovely_Care] block build failed for "
            f"{instance_id[:8]}...: {exc} — no block this turn"
        )
        return None


__all__ = [
    "CONTEXT_KIND_EMPRESS_LOVELY_CARE",
    "EMPRESS_LOVELY_CARE_TITLE",
    "EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES",
    "EMPRESS_LOVELY_CARE_BLOCK_STATE_KEY",
    "build_empress_lovely_care_context_message",
    "empress_lovely_care_block_state_in",
    "_maybe_empress_lovely_care_context_message",
    "_read_instance_metadata",
]
