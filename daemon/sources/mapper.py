"""
Instance mapping and deduplication for message sources.

Provides utilities for mapping external user identities to agent instances,
validating input, and preventing duplicate message processing.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from typing import TYPE_CHECKING

from .base import IncomingMessage
from ..constants import TERMINAL_INSTANCE_STATUSES
from ..registry import get_registry
from ..services.dispatch_intent import build_intent, key_for_inbound

if TYPE_CHECKING:
    from .manager import InstanceManager
    from ..repositories.source.repository import SQLModelSourceRepository

logger = logging.getLogger(__name__)

#: The COMPLETE public surface of this module (a partial ``__all__``
#: would silently narrow ``from mapper import *``).  ``logger`` and the
#: underscore-prefixed internals are deliberately excluded.
__all__ = [
    "MAX_USER_ID_LENGTH",
    "SOURCE_TYPE_TELEGRAM",
    "SOURCE_TYPE_WEBHOOK",
    "SOURCE_TYPE_SLACK",
    "SOURCE_TYPE_DISCORD",
    "VALID_SOURCE_TYPES",
    "SLACK_ID_PATTERN",
    "DISCORD_ID_PATTERN",
    "ValidationError",
    "BoundCallerRefusal",
    "SupersededBindingRefusal",
    "validate_external_user_id",
    "InstanceMapper",
]

# Maximum length for external user IDs
MAX_USER_ID_LENGTH = 256

# Valid source types
SOURCE_TYPE_TELEGRAM = "telegram"
SOURCE_TYPE_WEBHOOK = "webhook"
SOURCE_TYPE_SLACK = "slack"
SOURCE_TYPE_DISCORD = "discord"
VALID_SOURCE_TYPES = {
    SOURCE_TYPE_TELEGRAM,
    SOURCE_TYPE_WEBHOOK,
    SOURCE_TYPE_SLACK,
    SOURCE_TYPE_DISCORD,
}

# Slack composite ID pattern: workspace_id:channel_type:channel_id[:thread_ts]
# workspace_id: starts with T, W, or B followed by alphanumeric
# channel_type: U (user/DM), C (channel), G (private channel)
# channel_id: starts with appropriate prefix
# thread_ts: timestamp with dot (e.g., 1234567890.123456)
SLACK_ID_PATTERN = re.compile(r'^[A-Z0-9]+:[UWC][A-Z0-9]+(:[0-9.]+)?$')

# Discord ID pattern. The single source of truth for canonical external
# user IDs lives in `daemon.sources.adapters.discord.constants`. We
# re-import the literal regex here so the mapper doesn't depend on the
# adapter package (which in turn imports discord.py — a heavy dep that
# we don't want to drag into lightweight mapping validation paths).
# Layout:
#   DM:      dm:{user_id}
#   Channel: {guild_id}:{channel_id}
#   Thread:  {guild_id}:{parent_channel_id}:{thread_id}
# Discord snowflakes are 17-19 digit integers.
DISCORD_ID_PATTERN = (
    r"^(dm:\d{17,19}|\d{17,19}:\d{17,19}(:\d{17,19})?)$"
)

#: Placeholder for an id that is absent at a log/observability site (a
#: missing mapping id or a NULL agent_instance_id) — one spelling so log
#: greps stay stable.
_UNKNOWN_ID = "<unknown>"


class ValidationError(Exception):
    """Raised when input validation fails."""
    pass


class BoundCallerRefusal(Exception):
    """E1 fire-time stranger-spawn refusal (R10 [LEADER-RULED]).

    Raised by :meth:`InstanceMapper.get_or_create_instance` when a mapping
    that is BOUND to a caller instance — ``mapping_metadata`` carries a
    truthy ``bound_to_caller``, as stamped by
    ``self_alarm._bind_schedule_to_caller`` — resolves to a caller instance
    that is CONFIRMED gone (a successful liveness query returned "absent").

    The delivery lane must treat this as the terminal ``refused_permanent``
    outcome (plan-overview.md §C1 / DEC-9 CRIT-1): consume VISIBLY (the
    one-shot is consumed + a ``failed`` execution row carries the reason),
    never as a generic ``failed`` (which re-arms and spins against a dead
    target), and never as a trigger to spawn a stranger instance in the
    caller's place.

    The refusal reason travels as the exception message AND as the
    :attr:`reason` attribute, so the execution row's ``error_message`` can be
    populated without string-matching the exception type
    (``error_message=refusal.reason``, plan-overview.md CRIT-1 part 2).
    """

    #: The refusal reason (also the exception message).
    reason: str
    #: The schedule/source id whose bound caller was confirmed gone.
    source_id: str
    #: The dead caller instance id (``"<unknown>"`` placeholder when the
    #: mapping row carried none).
    dead_agent_instance_id: str

    def __init__(
        self,
        reason: str,
        *,
        source_id: str = "",
        dead_agent_instance_id: str = "",
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.source_id = source_id
        self.dead_agent_instance_id = dead_agent_instance_id


class SupersededBindingRefusal(Exception):
    """The §3.7 loud path — the binding's current instance is superseded.

    Raised at the mapper's target-resolution seam when the supersede
    record bites and the re-point CANNOT be completed in band (the
    successor's row is hard-deleted, the CAS lost to a foreign target,
    or — under the operator's ``fail_closed`` lever — the fence read
    itself failed). The registry catches this BY TYPE, explicitly,
    BEFORE its generic ``except Exception`` arm, translates it into the
    §2.10(b)/D-47 product string via an explicit ``adapter.send(...)``,
    and marks the spool row ``enqueued`` so a redelivery is a dedup.

    NEVER silence. NEVER a mapping delete. House precedent:
    :class:`BoundCallerRefusal` above.
    """

    #: The refusal reason (also the exception message).
    reason: str
    #: The structural reason token (mirror of the fence's tokens).
    token: str
    #: ``chat`` or ``machine`` (the §2.10(a) source-class dimension).
    source_class: str
    #: The binding key being resolved.
    source_id: str
    external_user_id: str
    #: The superseded (fenced) target the binding named.
    predecessor_instance_id: str
    #: The successor from the record, when one was known.
    successor_instance_id: str | None

    def __init__(
        self,
        reason: str,
        *,
        token: str = "superseded-target-refused",
        source_class: str = "chat",
        source_id: str = "",
        external_user_id: str = "",
        predecessor_instance_id: str = "",
        successor_instance_id: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        # The token literal mirrors daemon.services.supersession's
        # SUPERSEDED_TOKEN / SUPERSESSION_READ_FAILED_TOKEN (imported
        # lazily at the raise sites so this module stays import-light).
        self.token = token
        self.source_class = source_class
        self.source_id = source_id
        self.external_user_id = external_user_id
        self.predecessor_instance_id = predecessor_instance_id
        self.successor_instance_id = successor_instance_id


#: The DEAD-instance status set for the mapper's liveness predicate
#: (D5 — ari chat wedge, 2026-12-24: a soft-terminated instance kept its
#: ``instance_mappings`` binding and kept swallowing source messages, which
#: were then lost with "Instance not found"; 66 dangling bindings pointed at
#: dead instances on 2026-12-24).
#:
#: DERIVED from the house terminal SSOT
#: (:data:`daemon.constants.TERMINAL_INSTANCE_STATUSES`) — never a
#: hand-rolled second list — with the NORMAL COMPLETION excluded:
#: ``COMPLETED`` is not a DEATH, it is the normal end of a mission, and
#: the house's REUSE contracts depend on it:
#:   * the scheduler's ``reuse_instance`` mode = "Reuse same instance
#:     across runs" (``docs/design/scheduler-instance-mode.md``), whose
#:     fire REVIVES a completed target
#:     (``daemon/services/instance_messaging.py`` — "Reactivating terminal
#:     instance ... (was completed) for new message");
#:   * the chat continuity — the same revive path carries the next user
#:     message into the SAME chat instance.
#: The house says so itself: "TERMINAL_CANCEL_STATUSES contains instance
#: statuses that represent abnormal termination (not a normal completion).
#: COMPLETED is NOT here because it's a normal completion"
#: (``daemon/services/job_queue_service.py``).
#:
#: So the ABNORMAL terminal statuses — ``terminated`` (soft-terminate),
#: ``error`` (the dead husks) and ``failed`` — are DEAD here: the mapping
#: is stale, the stale-mapping self-heal fires, and the next message for
#: that source mints a FRESH instance.  Widening this set to include
#: ``completed`` is a one-line change and a HOUSE RULING (it changes the
#: chat-reuse and ``reuse_instance`` contracts above), not a coder's call.
_DEAD_INSTANCE_STATUSES: frozenset[str] = TERMINAL_INSTANCE_STATUSES - {
    "completed",
}


def _instance_status_value(instance_meta: object) -> str:
    """The instance row's status as a plain lowercase string.

    ``instances.status`` is a plain string column, but the surfaces that
    hand the row to the mapper may carry an ``InstanceStatus`` enum
    member — a ``str``-mixin enum whose ``__hash__`` is the NAME's hash,
    so a raw ``member in frozenset({"terminated"})`` membership test
    MISSES the member.  Normalising to the enum's ``.value`` keeps the
    comparison against the house status sets a plain string compare.

    An unknown / non-string status normalises to ``""`` — which is in no
    status set, so an unreadable status is treated as NOT dead (the
    fail-safe direction: a mapping is only dropped on a CONFIRMED dead
    status).
    """
    status = getattr(instance_meta, "status", None)
    if status is None:
        return ""
    value = getattr(status, "value", None)
    if isinstance(value, str):
        return value
    if isinstance(status, str):
        return str(status)
    return ""


#: Self-alarm binding keys, stamped into ``instance_mappings.mapping_metadata``
#: by ``self_alarm._bind_schedule_to_caller``:
#: ``{"source": "self_alarm", "bound_to_caller": True, "caller_instance_id": …}``.
#: They are carried forward when the mapper REBUILDS a mapping's metadata
#: (DEC-5 item 3): ``create_instance_mapping`` upserts ``mapping_metadata``
#: wholesale, so a rebuild that dropped them would leave the row looking
#: UNBOUND — silently re-opening the E1 stranger-spawn door for the next fire.
_BINDING_METADATA_KEYS: tuple[str, ...] = (
    "source",
    "bound_to_caller",
    "caller_instance_id",
)


def validate_external_user_id(source_type: str, user_id: str) -> str:
    """Validate and normalize external user ID based on source type.
    
    Args:
        source_type: The type of source ("telegram" or "webhook").
        user_id: The external user ID to validate.
        
    Returns:
        The validated and normalized user ID.
        
    Raises:
        ValidationError: If the user_id is invalid for the given source_type.
    """
    # Check length
    if len(user_id) > MAX_USER_ID_LENGTH:
        raise ValidationError(
            f"User ID exceeds maximum length of {MAX_USER_ID_LENGTH}: {len(user_id)} chars"
        )
    
    if not user_id:
        raise ValidationError("User ID cannot be empty")
    
    # Validate based on source type
    if source_type == SOURCE_TYPE_TELEGRAM:
        # Telegram IDs must be valid integers
        try:
            # Check it's a valid integer (can be negative for groups)
            int(user_id)
            return user_id
        except ValueError:
            raise ValidationError(
                f"Invalid Telegram ID '{user_id}': must be a valid integer"
            )
    
    elif source_type == SOURCE_TYPE_WEBHOOK:
        # Webhook IDs must be alphanumeric (can include hyphens and underscores)
        if not re.match(r'^[a-zA-Z0-9_-]+$', user_id):
            raise ValidationError(
                f"Invalid webhook ID '{user_id}': must be alphanumeric "
                "(can include hyphens and underscores)"
            )
        return user_id

    elif source_type == SOURCE_TYPE_SLACK:
        # Slack composite ID: {workspace}:{channel_type}{id}[:{thread_ts}]
        # Examples:
        # - DM: T123456:U123456
        # - Channel: T123456:C123456
        # - Thread: T123456:C123456:1234567890.123456
        if not SLACK_ID_PATTERN.match(user_id):
            raise ValidationError(
                f"Invalid Slack ID '{user_id}': expected format "
                "{workspace}:{channel_type}{id}[:{thread_ts}] "
                "(e.g., T123456:U123456 or T123456:C123456:1234567890.123456)"
            )
        return user_id

    elif source_type == SOURCE_TYPE_DISCORD:
        # Discord external_user_id formats:
        #   DM:      dm:{user_id}
        #   Channel: {guild_id}:{channel_id}
        #   Thread:  {guild_id}:{parent_channel_id}:{thread_id}
        if not re.match(DISCORD_ID_PATTERN, user_id):
            raise ValidationError(
                f"Invalid Discord ID '{user_id}': expected format "
                "dm:{user_id} or {guild}:{channel}[:{thread}] "
                "(snowflakes are 17-19 digit integers)"
            )
        return user_id

    else:
        # Unknown source type - log warning and allow it (forward compatibility)
        logger.warning(f"Unknown source_type '{source_type}', allowing any user_id")
        return user_id


class InstanceMapper:
    """Maps external user identities to agent instances.

    This class handles:
    - Looking up existing instance mappings
    - Creating new instances when needed
    - Deduplicating incoming messages
    - Tracking last message activity
    - Detecting and recovering from stale mappings whose target instance
      was removed out-of-band (DB reset, manual cleanup, restore, etc.)
      or is DEAD (soft-terminated / errored / failed — the row survives,
      the instance does not; D5, ari chat wedge 2026-12-24).
    - Refusing (typed ``BoundCallerRefusal``) to re-target a caller-BOUND
      mapping whose caller is confirmed gone, so no stranger instance is
      spawned in the caller's place (E1).
    """
    
    def __init__(self, source_repo: "SQLModelSourceRepository", manager: "InstanceManager"):
        """Initialize the instance mapper.
        
        Args:
            source_repo: SQLModelSourceRepository instance for database operations.
            manager: InstanceManager instance for spawning new instances.
        """
        self.source_repo = source_repo
        self.manager = manager
    
    def _mapping_instance_exists(self, mapping: dict) -> bool:
        """Check whether the instance referenced by a mapping is still LIVE.

        A mapping can outlive its target instance if the instance row was
        removed out-of-band (DB restore, manual cleanup, schema reset, etc.).
        Returning a dead instance_id causes the downstream worker to fail with
        ``Instance not found`` and the user message is lost.

        LIVENESS, NOT ROW PRESENCE (D5 — ari chat wedge, 2026-12-24): the
        old check answered "IS THERE A ROW?" (``instance_repo.get(...) is
        not None``).  A soft-terminated instance KEEPS its row, so it kept
        its ``instance_mappings`` binding, kept swallowing source messages,
        and lost them ("Instance not found") — 66 dangling bindings pointed
        at dead instances on 2026-12-24, and the mapper's stale-mapping
        self-heal only ever fired for a MISSING row.  The predicate now
        asks the house's liveness question: is the instance LIVE (row
        present AND status not in :data:`_DEAD_INSTANCE_STATUSES`)?

        The in-memory ``manager.instances`` registry is NOT consulted: its
        value is ``(graph, agent_dir)`` — it carries NO status — so
        presence in it cannot answer the liveness question, and honouring
        it as "alive" would treat a TERMINAL in-memory instance as live
        (the very defect this predicate closes).  The instance ROW's status
        is the authority; the read is one indexed PK lookup per resolution.

        Args:
            mapping: Mapping dict from :meth:`get_mapping`.

        Returns:
            True if the instance is LIVE (present in the DB and not in a
            dead terminal status).
        """
        instance_id = mapping.get("agent_instance_id")
        if not instance_id:
            return False

        # Slow path: check the instance repository (row + status).
        instance_repo = getattr(self.manager, "_instance_repository", None)
        if instance_repo is None:
            # No way to verify — assume it exists to preserve prior behavior.
            return True

        try:
            instance_meta = instance_repo.get(instance_id)
        except Exception as e:
            # If the verification query itself fails, log and fall back to
            # trusting the mapping (matches the legacy behavior so a transient
            # DB hiccup doesn't accidentally cascade into a forced re-spawn).
            logger.warning(
                "Failed to verify instance %s for mapping %s: %s",
                instance_id[:8] if instance_id else "<empty>",
                mapping.get("mapping_id", _UNKNOWN_ID),
                e,
            )
            return True

        if instance_meta is None:
            # The row is gone (out-of-band delete) — the mapping is orphaned.
            return False

        status = _instance_status_value(instance_meta)
        if status in _DEAD_INSTANCE_STATUSES:
            # The row is still there but the instance is DEAD (soft-terminated
            # / errored / failed).  The mapping is stale: keeping it would
            # route the next message into the dead instance ("Instance not
            # found").  Report it so the self-heal is legible in the log.
            logger.info(
                "Mapped instance %s is dead (status=%s) — the mapping is stale",
                instance_id[:8] if instance_id else "<empty>",
                status,
            )
            return False
        return True

    async def _resolve_superseded_binding(
        self,
        mapping: dict,
        source_id: str,
        external_user_id: str,
    ) -> str:
        """The §3.7 mapper auto-heal — a NAMED fence-adjacent behaviour.

        Called at the target RESOLUTION (after the existence check, never
        inside ``_mapping_instance_exists``). Reads the supersede record
        for the resolved instance:

        1. no record → return the resolved target unchanged (the hot
           path for every non-superseded instance — zero side effects);
        2. record AND the record's BINDING KEY MATCHES the
           ``(source_id, external_user_id)`` being resolved AND the
           successor exists → COMPLETE the re-point via the in-place CAS
           (:meth:`~daemon.repositories.source.repository.SQLModelSourceRepository.repoint_instance_mapping`,
           NEVER the wholesale upsert) and route to the successor. The
           binding-key guard is MANDATORY — without it a self-alarm
           mapping row ``(schedule_id, schedule_id)`` would be re-pointed
           to a chat successor;
        3. record AND the successor CANNOT be resolved (its row
           hard-deleted) → raise the typed
           :class:`SupersededBindingRefusal` (loud; NO mapping delete);
        4. the record READ fails → the READ-ERROR LEVER (§7.6):
           ``fail_open`` (DEFAULT) routes as today (logged + counted);
           ``fail_closed`` (operator OPT-IN) raises the typed refusal
           with the distinct ``supersession-read-failed`` token.

        A CAS loser (0 rows — Phase 2 already re-pointed) re-reads the
        mapping and routes to the current target; it never overwrites.
        """
        resolved_id = mapping.get("agent_instance_id")
        manager = self.manager
        engine = getattr(manager, "_engine", None)
        if engine is None:
            # No engine in this context (unit fakes) — today's behaviour.
            return resolved_id
        from daemon.repositories.supersession.repository import (
            InstanceSupersessionRepository,
        )
        from daemon.services.supersession import (
            READ_ERROR_MODE_FAIL_CLOSED,
            SUPERSEDED_TOKEN,
            SUPERSESSION_READ_FAILED_TOKEN,
            supersession_read_error_mode,
        )

        repo = InstanceSupersessionRepository(engine)
        try:
            record = repo.get_for_predecessor(predecessor_instance_id=resolved_id)
        except Exception as exc:
            mode = supersession_read_error_mode(
                getattr(manager, "_settings_service", None)
            )
            detail = (
                "supersession fence read failed while resolving binding "
                f"({source_id}, {external_user_id}) → {resolved_id[:8]}... "
                f"({type(exc).__name__})"
            )
            logger.warning(detail)
            if mode == READ_ERROR_MODE_FAIL_CLOSED:
                raise SupersededBindingRefusal(
                    detail,
                    token=SUPERSESSION_READ_FAILED_TOKEN,
                    source_id=source_id,
                    external_user_id=external_user_id,
                    predecessor_instance_id=resolved_id,
                ) from exc
            # DEFAULT fail_open: NEUTRAL — route as today.
            return resolved_id

        if record is None:
            return resolved_id

        # ── The binding-key match guard (§3.7 item 2, MANDATORY) ─────
        if (
            getattr(record, "binding_source_id", None) != source_id
            or getattr(record, "binding_external_user_id", None)
            != external_user_id
        ):
            # A DIFFERENT binding (e.g. the self-alarm row) names this
            # superseded instance — never re-point it from here. The
            # fence (G1/G3) handles that surface's refusal.
            logger.debug(
                "supersession: superseded target %s... named by a "
                "different binding — no auto-heal for (%s, %s)",
                str(resolved_id)[:8],
                source_id,
                external_user_id,
            )
            return resolved_id

        successor_id = getattr(record, "successor_instance_id", None)
        if not successor_id:
            raise SupersededBindingRefusal(
                "superseded binding has no successor to route to",
                token=SUPERSEDED_TOKEN,
                source_id=source_id,
                external_user_id=external_user_id,
                predecessor_instance_id=resolved_id,
            )

        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is not None:
            try:
                successor_row = instance_repo.get(successor_id)
            except SupersededBindingRefusal:
                raise
            except Exception as exc:
                # An indeterminate successor read must NOT re-open the
                # delete door: fail open ONLY to the LOUD path (never a
                # silent route, never a mapping delete).
                raise SupersededBindingRefusal(
                    "superseded binding's successor could not be verified "
                    f"({type(exc).__name__}) — refusing silently to route",
                    source_id=source_id,
                    external_user_id=external_user_id,
                    predecessor_instance_id=resolved_id,
                    successor_instance_id=successor_id,
                ) from exc
            if successor_row is None:
                # S16: the ONLY real no-successor case under Shape A —
                # the successor's row was hard-deleted.
                raise SupersededBindingRefusal(
                    "superseded binding's successor row is gone — routing "
                    "refused loudly (no mapping delete)",
                    source_id=source_id,
                    external_user_id=external_user_id,
                    predecessor_instance_id=resolved_id,
                    successor_instance_id=successor_id,
                )

        try:
            repointed = await asyncio.to_thread(
                self.source_repo.repoint_instance_mapping,
                source_id,
                external_user_id,
                successor_id,
                resolved_id,
            )
        except SupersededBindingRefusal:
            raise
        except Exception as exc:
            raise SupersededBindingRefusal(
                "supersession CAS re-point failed at routing time "
                f"({type(exc).__name__}) — refusing silently to route",
                source_id=source_id,
                external_user_id=external_user_id,
                predecessor_instance_id=resolved_id,
                successor_instance_id=successor_id,
            ) from exc
        if repointed:
            logger.info(
                "supersession: auto-heal re-pointed binding (%s, %s) "
                "%s... → successor %s...",
                source_id,
                external_user_id,
                str(resolved_id)[:8],
                str(successor_id)[:8],
            )
            return successor_id
        # CAS loser: the binding already moved — re-read, never overwrite.
        current = await asyncio.to_thread(
            self.source_repo.get_instance_mapping, source_id, external_user_id
        )
        if current is None or not current.agent_instance_id:
            raise SupersededBindingRefusal(
                "superseded binding vanished during the CAS re-read",
                source_id=source_id,
                external_user_id=external_user_id,
                predecessor_instance_id=resolved_id,
                successor_instance_id=successor_id,
            )
        return current.agent_instance_id

    async def spawn_unbound_instance(
        self,
        *,
        source_id: str,
        external_user_id: str,
        agent_id: str,
        source_type: str | None = None,
        dispatch_intent: dict | None = None,
        instance_id: str | None = None,
    ) -> str:
        """Spawn a successor instance WITHOUT writing any mapping row.

        The Shape-A S4 split (plan §2.3): the mint precedes the
        tombstone, so the successor's id exists before the record is
        written — the mapping is written LATER by
        :meth:`get_or_create_instance` (the normal path) or by the CAS
        re-point (the supersession path). The FORBIDDEN alternative —
        spawn then DELETE the mapping — is never taken here.
        """
        registry = get_registry()
        resolved_id = registry.resolve_to_id(agent_id)
        effective_agent_id = resolved_id if resolved_id else agent_id
        agent_meta = registry.get(effective_agent_id)
        if agent_meta is None:
            raise ValueError(f"Agent not found: {effective_agent_id}")

        mint_id = instance_id or str(uuid.uuid4())
        try:
            return await self.manager.spawn_instance_with_mcp(
                instance_id=mint_id,
                agent_id=effective_agent_id,
                source_type=source_type,
                dispatch_intent=dispatch_intent,
            )
        except Exception as e:
            # Seam A4 — id-bearing: the pre-generated instance_id is
            # minted above, so the loss point can be joined back to the
            # inbound even when the spawn itself failed. Exception TEXT
            # is never logged (it can embed user content); class only.
            logger.error(
                "[husk-recovery] intake loss at mapper mint: "
                "instance_id=%s source_id=%s external_user_id=%s "
                "error_class=%s",
                mint_id,
                source_id,
                external_user_id,
                type(e).__name__,
            )
            raise

    def get_mapping(
        self,
        source_id: str,
        external_user_id: str
    ) -> dict | None:
        """Get instance mapping for a source and external user.
        
        Args:
            source_id: The source identifier.
            external_user_id: The external user ID.
            
        Returns:
            Mapping dictionary if exists, None otherwise.
        """
        mapping = self.source_repo.get_instance_mapping(source_id, external_user_id)
        if mapping:
            return {
                "mapping_id": mapping.mapping_id,
                "source_id": mapping.source_id,
                "external_user_id": mapping.external_user_id,
                "agent_instance_id": mapping.agent_instance_id,
                "agent_id": mapping.agent_id,
                "agent_dir": mapping.agent_dir,
                "metadata": mapping.mapping_metadata,
                "last_message_at": mapping.last_message_at,
                "created_at": mapping.created_at,
            }
        return None
    
    def update_last_message(
        self, 
        source_id: str, 
        external_user_id: str
    ) -> None:
        """Update the last_message_at timestamp for a mapping.
        
        Args:
            source_id: The source identifier.
            external_user_id: The external user ID.
        """
        self.source_repo.update_mapping_last_message(source_id, external_user_id)
    
    def is_duplicate(
        self, 
        source_id: str, 
        external_message_id: str
    ) -> bool:
        """Check if a message has already been processed.
        
        This is an atomic operation that marks the message as processed
        if it's new, or returns True if it already exists.
        
        Args:
            source_id: The source identifier.
            external_message_id: The external message ID to check.
            
        Returns:
            True if duplicate (already processed), False if new.
        """
        return self.source_repo.check_and_mark_processed(
            source_id,
            external_message_id
        )
    
    async def get_or_create_instance(
        self,
        source_id: str,
        external_user_id: str,
        agent_id: str,
        force_new: bool = False,
        extra_mapping_metadata: dict | None = None,
        source_type: str | None = None,
        dispatch_intent: dict | None = None,
    ) -> str:
        """Get existing instance or create a new one.

        Looks up the mapping for the source and external user. If found,
        returns the existing agent_instance_id. If not found, spawns a new
        instance and creates the mapping.

        Args:
            source_id: The source identifier.
            external_user_id: The external user ID.
            agent_id: The agent identifier.
            force_new: If True, delete any existing mapping and create a fresh instance.
            extra_mapping_metadata: Additional metadata to store with the mapping.
            source_type: Optional chat platform type (e.g. "discord", "slack",
                "telegram"). Threaded into the spawned instance's metadata so
                the platform-context appender can inject formatting rules into
                the root instance's system prompt.

        Returns:
            The agent_instance_id (UUID string).

        Raises:
            BoundCallerRefusal: If the mapping is bound to a caller instance
                that is CONFIRMED gone (E1 fire-time refusal — the mapping is
                kept and no instance is spawned).
            Exception: If instance creation fails.
        """
        # Resolve agent_id to canonical form
        registry = get_registry()
        resolved_id = registry.resolve_to_id(agent_id)
        effective_agent_id = resolved_id if resolved_id else agent_id
        
        # Get agent_dir from registry
        agent_meta = registry.get(effective_agent_id)
        if agent_meta is None:
            raise ValueError(f"Agent not found: {effective_agent_id}")
        effective_agent_dir = str(agent_meta.path)
        
        # Check for existing mapping
        mapping = self.get_mapping(source_id, external_user_id)
        
        if mapping is not None:
            if force_new:
                # Delete existing mapping to force new instance creation
                logger.info(
                    f"force_new=True: Deleting existing mapping: source_id={source_id}, "
                    f"external_user_id={external_user_id}, "
                    f"old_agent_instance_id={mapping['agent_instance_id']}"
                )
                self.source_repo.delete_instance_mapping(mapping["mapping_id"])
            else:
                # Verify the mapped instance is still LIVE. Mappings can outlive
                # their target instance (DB reset, manual cleanup, out-of-band
                # deletion) or point at a DEAD one (soft-terminated / errored /
                # failed — the row survives, the instance does not). Returning a
                # dead id would make the worker fail with ``Instance not
                # found`` and drop the user message.
                if not self._mapping_instance_exists(mapping):
                    # E1 fire-time refusal (R10 [LEADER-RULED] — decisions.md
                    # DEC-5 item 1, as amended by ADR-11 (confirmed absence
                    # only) + DEC-9 CRIT-1 (the ``refused_permanent`` outcome);
                    # plan-overview.md §C3): a mapping BOUND to a caller
                    # instance whose caller is CONFIRMED gone must not be
                    # re-targeted at a fresh stranger instance. The binding
                    # discriminator is already in hand — ``get_mapping``
                    # returned ``mapping_metadata``, so this costs ZERO extra
                    # I/O; ``source_type`` is unusable as the signal because
                    # every self-alarm row is source_type="scheduler".
                    #
                    # Fail closed on a CONFIRMED dead target ONLY: the target
                    # is either ABSENT (the row is gone) or DEAD (the row is
                    # there but its status is terminal). An indeterminate read
                    # (DB error) makes ``_mapping_instance_exists`` return
                    # True (the fail-open path is preserved verbatim), so a
                    # transient DB error can never masquerade as a
                    # confirmed-absence refusal here — it routes to
                    # return-existing, exactly as today.
                    if (mapping.get("metadata") or {}).get("bound_to_caller"):
                        dead_agent_instance_id = (
                            mapping.get("agent_instance_id") or _UNKNOWN_ID
                        )
                        logger.warning(
                            f"E1 refused stranger spawn: source_id={source_id}, "
                            f"external_user_id={external_user_id}, "
                            f"dead_agent_instance_id={dead_agent_instance_id}. "
                            f"Mapping kept intact; no instance spawned."
                        )
                        raise BoundCallerRefusal(
                            (
                                f"Bound caller instance {dead_agent_instance_id} "
                                f"for schedule {source_id} is confirmed gone; "
                                f"refusing to delete the mapping or spawn a "
                                f"stranger instance in its place "
                                f"(E1 fire-time refusal)"
                            ),
                            source_id=source_id,
                            dead_agent_instance_id=dead_agent_instance_id,
                        )
                    # §3.7 belt-and-braces — a superseded binding is
                    # NEVER deleted on the stale-target path: the
                    # auto-heal (or the loud refusal) owns it. The
                    # primary seam is the RESOLUTION RETURN below; this
                    # guard closes the case where the predecessor's row
                    # was hard-deleted out-of-band.
                    healed = await self._resolve_superseded_binding(
                        mapping, source_id, external_user_id
                    )
                    if healed != mapping["agent_instance_id"]:
                        return healed
                    logger.warning(
                        f"Stale instance mapping detected (target missing or "
                        f"dead): source_id={source_id}, "
                        f"external_user_id={external_user_id}, "
                        f"dead_agent_instance_id={mapping['agent_instance_id']}. "
                        f"Deleting orphan mapping and creating a fresh instance."
                    )
                    self.source_repo.delete_instance_mapping(mapping["mapping_id"])
                    # Fall through to create-new path below.
                else:
                    logger.debug(
                        f"Found existing instance: source_id={source_id}, "
                        f"external_user_id={external_user_id}, "
                        f"agent_instance_id={mapping['agent_instance_id']}"
                    )
                    # THE §3.7 AUTO-HEAL SEAM — the RESOLUTION RETURN,
                    # AFTER the existence check (NOT inside
                    # ``_mapping_instance_exists``). Non-superseded →
                    # returns the same id with zero side effects.
                    return await self._resolve_superseded_binding(
                        mapping, source_id, external_user_id
                    )
        
        # No valid mapping exists - create new instance
        logger.info(
            f"Creating new instance: source_id={source_id}, "
            f"external_user_id={external_user_id}, agent_id={effective_agent_id}"
        )
        
        try:
            # Spawn new instance via InstanceManager — the S4 split:
            # ``spawn_unbound_instance`` mints the instance; the mapping
            # write below is the ONLY place this path binds it.
            instance_id = str(uuid.uuid4())
            agent_instance_id = await self.spawn_unbound_instance(
                source_id=source_id,
                external_user_id=external_user_id,
                agent_id=effective_agent_id,
                source_type=source_type,
                dispatch_intent=dispatch_intent,
                instance_id=instance_id,
            )

            # Create mapping
            mapping_id = str(uuid.uuid4())
            metadata = {
                "source_id": source_id,
                "external_user_id": external_user_id,
            }

            # DEC-5 item 3 — binding-key preservation. ``create_instance_mapping``
            # upserts ``mapping_metadata`` WHOLESALE (repository-side semantics,
            # deliberately untouched — the cross-source blast radius is not
            # worth it), so a rebuild would drop the self-alarm binding keys
            # stamped by ``_bind_schedule_to_caller`` and the rebuilt row would
            # LOOK unbound — silently re-opening the E1 stranger-spawn door for
            # the next fire (the refusal is gated on a truthy
            # ``bound_to_caller``). Carry them forward from the prior mapping
            # (if any) at the mapper's own metadata-construction site — the
            # only place that rebuilds a mapping's metadata.
            prior_metadata = (mapping or {}).get("metadata") or {}

            # Merge extra mapping metadata if provided (e.g., for Slack channel_id, thread_ts)
            if extra_mapping_metadata:
                metadata.update(extra_mapping_metadata)

            # The binding keys are applied LAST so the carry is unconditional:
            # a colliding ``extra_mapping_metadata`` key must not be able to
            # defeat DEC-5 item 3 and leave the rebuilt row looking unbound
            # (the fail-closed direction — today no caller passes a binding
            # key here; ``extra_mapping_metadata`` carries Slack
            # channel_id/thread_ts only).
            for binding_key in _BINDING_METADATA_KEYS:
                if binding_key in prior_metadata:
                    metadata[binding_key] = prior_metadata[binding_key]
            
            self.source_repo.create_instance_mapping(
                source_id=source_id,
                external_user_id=external_user_id,
                agent_instance_id=agent_instance_id,
                agent_id=effective_agent_id,
                agent_dir=effective_agent_dir,
                metadata=metadata,
                mapping_id=mapping_id,
            )
            
            logger.info(
                f"Created instance mapping: mapping_id={mapping_id}, "
                f"agent_instance_id={agent_instance_id}"
            )
            
            return agent_instance_id
            
        except Exception as e:
            # Seam A4 — id-bearing: the pre-generated instance_id is
            # minted above, so the loss point can be joined back to the
            # inbound even when the spawn itself failed. Exception TEXT
            # is never logged (it can embed user content); class only.
            logger.error(
                "[husk-recovery] intake loss at mapper mint: "
                "instance_id=%s source_id=%s external_user_id=%s "
                "error_class=%s",
                instance_id,
                source_id,
                external_user_id,
                type(e).__name__,
            )
            raise
    
    async def handle_incoming_message(
        self,
        msg: IncomingMessage,
        default_agent_id: str,
    ) -> tuple[str, str]:
        """Process an incoming message: validate, check duplicate, get/create instance.
        
        Args:
            msg: The incoming message to handle.
            default_agent_id: Default agent identifier for new instances.
            
        Returns:
            Tuple of (agent_instance_id, source_id).
            
        Raises:
            ValidationError: If message validation fails.
            ValueError: If message is a duplicate.
        """
        # Get source type from metadata or derive from source_id
        source_type = msg.metadata.get("source_type", "webhook") if msg.metadata else "webhook"
        
        # Validate external user ID
        try:
            validated_user_id = validate_external_user_id(source_type, msg.external_user_id)
        except ValidationError as e:
            logger.warning(f"Invalid user ID: {e}")
            raise
        
        # Check for duplicate message (using metadata.message_id if available)
        external_message_id = msg.metadata.get("message_id") if msg.metadata else None
        
        if external_message_id:
            if self.is_duplicate(msg.source_id, external_message_id):
                logger.debug(
                    f"Duplicate message ignored: source_id={msg.source_id}, "
                    f"external_message_id={external_message_id}"
                )
                raise ValueError(
                    f"Duplicate message: {external_message_id}"
                )
        
        # Determine agent identifier (use metadata if specified, otherwise default)
        agent_id = msg.metadata.get("agent_id") if msg.metadata else None
        
        if agent_id is None:
            agent_id = default_agent_id
        
        # Get or create instance
        try:
            _msg_meta = msg.metadata or {}
            _ext_id = (
                _msg_meta.get("message_id")
                or (_msg_meta.get("telegram") or {}).get("message_id")
                or (_msg_meta.get("discord") or {}).get("message_id")
                or "unknown"
            )
            agent_instance_id = await self.get_or_create_instance(
                source_id=msg.source_id,
                external_user_id=validated_user_id,
                agent_id=agent_id,
                dispatch_intent=build_intent(
                    "inbound-message",
                    "mapper-inbound",
                    "intake",
                    key_for_inbound(msg.source_id, str(_ext_id)),
                    900,
                ),
            )
        except Exception as e:
            logger.error(f"Failed to get/create instance: {e}")
            raise
        
        # Update last message timestamp
        self.update_last_message(msg.source_id, validated_user_id)
        
        logger.debug(
            f"Handled incoming message: source_id={msg.source_id}, "
            f"external_user_id={validated_user_id}, "
            f"agent_instance_id={agent_instance_id}"
        )
        
        return agent_instance_id, msg.source_id
