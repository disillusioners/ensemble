"""The daemon-injected ``## Empress_Love`` prompt block for ari (Part 2).

Part 1 landed the flag (``daemon/services/empress_love.py``); this
module turns it into a ``[SYSTEM CONTEXT: Empress_Love]`` block that is
built on demand and delivered to ari, exactly like the POK block today
(AM-22 discipline: the builder BUILDS ONLY, the consumer writes the
delivery-state marker after the persistent half lands).

The block's text is NOT authored here — it comes from
``empress_love.render_on_text()`` / ``render_off_text()`` (the single
source of truth for the policy prose).

Public surface:
* ``CONTEXT_KIND_EMPRESS_LOVE``, ``EMPRESS_LOVE_TITLE``,
  ``EMPRESS_LOVE_BLOCK_MAX_BYTES`` — constants (2048-byte wrapped cap).
* ``build_empress_love_context_message(state, instance_id)`` — factory.
* ``_maybe_empress_love_context_message(...)`` — the seam (gates +
  flag read + OFF-supersede rule, never-raise).
* ``empress_love_block_state_in(messages)`` — consumer detection helper.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage

from .context_block import _make_context_message, _stable_id_for
from . import empress_love

logger = logging.getLogger(__name__)

CONTEXT_KIND_EMPRESS_LOVE = "empress_love"
EMPRESS_LOVE_TITLE = "Empress_Love"
EMPRESS_LOVE_BLOCK_MAX_BYTES = 2048

#: Instance-metadata key holding the DELIVERY state ("on"/"off").
#: A DELIVERY state only — never an authorization input.
EMPRESS_LOVE_BLOCK_STATE_KEY = "empress_love_block_state"


def build_empress_love_context_message(
    state: Any, instance_id: str
) -> HumanMessage:
    """Build the ``[SYSTEM CONTEXT: Empress_Love]`` block.

    ``state`` is a :class:`empress_love.FlagState`; the ON body is used
    when ``state.enabled`` is True, otherwise the fixed OFF supersede
    text. The stable id includes the instance id so ``add_messages``
    supersedes in place.
    """
    content = (
        empress_love.render_on_text()
        if getattr(state, "enabled", False)
        else empress_love.render_off_text()
    )
    return _make_context_message(
        kind=CONTEXT_KIND_EMPRESS_LOVE,
        title=EMPRESS_LOVE_TITLE,
        content=content,
        id_=_stable_id_for("empress_love", instance_id=instance_id),
    )


def empress_love_block_state_in(messages: Any) -> str | None:
    """Return ``"on"`` / ``"off"`` / ``None`` for the Empress block.

    Deterministic on content: the OFF body is the fixed
    ``render_off_text()`` string; both variants share the stable id.
    Does not rely on message ordering.
    """
    off_text = empress_love.render_off_text()
    found_on = False
    found_off = False
    for msg in messages or []:
        kwargs = getattr(msg, "additional_kwargs", None) or {}
        if kwargs.get("context_kind") != CONTEXT_KIND_EMPRESS_LOVE:
            continue
        content = getattr(msg, "content", "") or ""
        if off_text and off_text in str(content):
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


async def _maybe_empress_love_context_message(
    instance_id: str,
    agent_meta: Any,
    manager: Any,
    instance_repository: Any,
    user_query: str = "",
) -> HumanMessage | None:
    """The Empress_Love seam: gates -> flag read -> builder (never-raise).

    * Gate FIRST on ari (anything else returns None immediately, no flag
      read, no metadata read).
    * Flag read per consult: ``cached_flag_state()`` (SYNC, cache-only).
      On the COLD state, ``await is_empress_love_enabled()``.
    * Unreadable -> NO block (fail-closed), except the OFF-supersede
      rule below.
    * ON -> the ON block on EVERY assembly.
    * OFF/unreadable -> None, UNLESS instance metadata
      ``empress_love_block_state == "on"`` -> the one-line OFF supersede.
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
        state = empress_love.cached_flag_state()
        # Cold cache -> resolve per consult.
        if (
            getattr(state, "source", None) == "unreadable"
            and getattr(state, "detail", None) == "cold"
        ):
            state = await empress_love.is_empress_love_enabled()

        if getattr(state, "enabled", False):
            return build_empress_love_context_message(state, instance_id)

        # OFF or unreadable -> OFF-supersede rule (metadata read only now).
        if repo is None:
            return None
        try:
            flag = await asyncio.to_thread(
                _read_instance_metadata,
                repo,
                instance_id,
                EMPRESS_LOVE_BLOCK_STATE_KEY,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[Empress_Love] metadata read failed for "
                f"{instance_id[:8]}...: {exc} — no block this turn"
            )
            return None
        if flag != "on":
            return None
        return build_empress_love_context_message(state, instance_id)
    except Exception as exc:  # noqa: BLE001 — never-raise
        logger.warning(
            "[Empress_Love] block build failed for "
            f"{instance_id[:8]}...: {exc} — no block this turn"
        )
        return None


__all__ = [
    "CONTEXT_KIND_EMPRESS_LOVE",
    "EMPRESS_LOVE_TITLE",
    "EMPRESS_LOVE_BLOCK_MAX_BYTES",
    "EMPRESS_LOVE_BLOCK_STATE_KEY",
    "build_empress_love_context_message",
    "empress_love_block_state_in",
    "_maybe_empress_love_context_message",
    "_read_instance_metadata",
]
