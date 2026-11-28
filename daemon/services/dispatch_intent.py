"""Dispatch INTENT at mint — write-once, zero-migration (Seam A, A1).

The stamp lives in ``instances.metadata[DISPATCH_INTENT_KEY]``: one
JSON key written by the spawn transaction, in the SAME commit as the
instance row. There is no ``instances`` column and no backfill — a
pre-stamp row reads as ``unknown`` (observe-only), never as a husk.

This module is PURE: no DB, no engine, no ambient configuration. The
single writer is the ``effective_metadata`` merge inside
``_spawn_instance_db_sync``; a second merge with a DIFFERENT ``kind``
raises :class:`DispatchIntentConflict` INSIDE that transaction, so the
whole spawn rolls back and NO instance row survives.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "DISPATCH_INTENT_KEY",
    "DispatchIntentConflict",
    "KINDS",
    "REASONS",
    "build_inbound_intent",
    "build_intent",
    "intent_kind",
    "key_for_inbound",
    "key_for_job",
    "key_for_schedule",
    "key_for_slack_thread",
    "key_for_spawn",
    "merge_dispatch_intent",
    "read_intent",
]

DISPATCH_INTENT_KEY = "dispatch_intent"

#: Closed vocabularies — module-local (``daemon/constants.py`` is
#: seal-pinned and is NOT touched by this lane).
KINDS: frozenset[str] = frozenset(
    {"inbound-message", "schedule-fire", "spawn-brief", "none-by-design"}
)
REASONS: frozenset[str] = frozenset(
    {
        "slash-new",
        "typed-new",
        "operator-mapping",
        "api-spawn",
        "room-join",
        "mapper-inbound",
        "scheduler-new-instance",
        "spawn-tool",
        "sync-subagent",
        "council-spawn",
        "governor-spawn",
        "slack-thread",
        "job-processor",
        "feedback-observer",
    }
)


class DispatchIntentConflict(ValueError):
    """A second stamp with a different ``kind`` was attempted."""


def build_intent(
    kind: str,
    reason: str,
    by: str | None,
    key: str | None,
    expected_within_s: int,
) -> dict[str, Any]:
    """Build a v1 stamp; adds ``v=1`` and ``minted_at``."""
    if kind not in KINDS:
        raise ValueError(f"unknown dispatch intent kind: {kind!r}")
    if reason not in REASONS:
        raise ValueError(f"unknown dispatch intent reason: {reason!r}")
    return {
        "v": 1,
        "kind": kind,
        "reason": reason,
        "by": by,
        "key": key,
        "expected_within_s": expected_within_s,
        "minted_at": datetime.now(timezone.utc).isoformat(),
    }


def key_for_inbound(source_id: str, ext_id: str | None) -> str | None:
    if ext_id is None:
        return None
    return f"inbound:{source_id}:{ext_id}"


def key_for_spawn(parent: str, child: str) -> str:
    return f"spawn:{parent}:{child}"


def key_for_schedule(source_id: str, run_at: str) -> str:
    return f"scheduler:{source_id}:slot:{run_at}"


def key_for_job(job_id: str) -> str:
    return f"job:{job_id}"


def key_for_slack_thread(workspace_id: str, channel_id: str, thread_ts: str) -> str:
    return f"slack-thread:{workspace_id}:{channel_id}:{thread_ts}"


def build_inbound_intent(
    *,
    source_id: str,
    external_msg_id: str | None,
    force_new: bool,
    command: str | None,
    scheduler_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The INBOUND mint decision (the registry's three shapes).

    * ``/new`` (slash interaction with no message id, or a typed
      ``/new`` message) -> ``none-by-design`` (never a husk).
    * a scheduler ``new_instance`` fire -> ``schedule-fire`` keyed by the
      slot.
    * any other inbound -> ``inbound-message`` keyed by the external
      message id (the triggering message IS the expected first
      dispatch).
    """
    if force_new and command == "/new":
        return build_intent(
            "none-by-design",
            "slash-new" if external_msg_id is None else "typed-new",
            "intake",
            None,
            0,
        )
    if force_new and scheduler_meta:
        slot = (
            scheduler_meta.get("run_at")
            or scheduler_meta.get("trigger_time")
            or "slot"
        )
        return build_intent(
            "schedule-fire",
            "scheduler-new-instance",
            "scheduler",
            key_for_schedule(source_id, str(slot)),
            900,
        )
    return build_intent(
        "inbound-message",
        "mapper-inbound",
        "intake",
        key_for_inbound(source_id, external_msg_id),
        900,
    )


def read_intent(metadata: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return the stamp, or ``None`` when absent / malformed."""
    if not metadata:
        return None
    value = metadata.get(DISPATCH_INTENT_KEY)
    return value if isinstance(value, dict) else None


def intent_kind(metadata: Mapping[str, Any] | None) -> str:
    """Return the stamp's kind, or ``"unknown"`` for an unstamped row."""
    intent = read_intent(metadata)
    if not intent:
        return "unknown"
    kind = intent.get("kind")
    return kind if isinstance(kind, str) and kind else "unknown"


def merge_dispatch_intent(
    effective_metadata: Mapping[str, Any] | None,
    intent: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """WRITE-ONCE merge into a NEW metadata dict.

    * no intent -> unchanged copy (every existing caller is unaffected);
    * no existing stamp -> the stamp is added;
    * existing stamp with the SAME kind -> no-op;
    * existing stamp with a DIFFERENT kind -> raise
      :class:`DispatchIntentConflict` (the caller's spawn txn rolls back).
    """
    merged = dict(effective_metadata or {})
    if not intent:
        return merged
    existing = read_intent(merged)
    if existing is None:
        merged[DISPATCH_INTENT_KEY] = dict(intent)
        return merged
    existing_kind = existing.get("kind")
    new_kind = intent.get("kind")
    if existing_kind == new_kind:
        return merged
    raise DispatchIntentConflict(
        f"dispatch_intent already written with kind={existing_kind!r}, "
        f"refusing kind={new_kind!r}"
    )
