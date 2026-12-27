"""Agent-facing room tools — the ``room`` category (8 tools).

Agent group chat, Phase 2 / P5 (user-ratified design, 2026-11-15 —
``.agents/shared/planning/group-chat/architecture-recommendation.md``,
the spec of record). The tool surface the user's requirement named:
*"When joined, a new tool + guidelines for working with the team (send
milestone reports, changes to the chatroom via toolcall, ...) are
injected into the instance's SYSTEM MESSAGE."*

The eight verbs
---------------

* ``room_create`` — open a room (room row + the creator's OWNER
  membership row, ONE transaction — D2). The design of record names
  this verb twice (architecture §12 build-vs-reuse ledger + §13 P5
  row); P1-P3 landed the persistence but NO daemon-side creator, so
  without this verb the whole substrate is unreachable. (A-P5-1.)
* ``room_join`` — REGISTER for a channel (the Ari-room rebuild,
  D-ARR-2 / the Emperor's "Ari instance must register/join channel
  manually. Join channel create new if that channel not exist."):
  the ``channel`` omitted (or the reserved name ``ari-room``) ⇒ the
  DEFAULT channel — the GRANT path (M1's ``grant_room_seat``: absent →
  inserted, LEFT → reactivated, ACTIVE → no-op), Ari-only; a named
  channel ⇒ join it (the ordinary admission), or CREATE it — audited
  — when it does not exist in the caller's tree. The default channel
  is SILENT by construction: nothing in it nudges, so it is read with
  ``room_read`` and an ``@tag`` is what interrupts.
* ``room_post`` — post a message, optionally ``@tagging`` members
  (ESCALATION — interrupts; it may REVIVE a seat that just finished a
  turn) and/or ``addressed_to`` members (ROUTING — never interrupts,
  never wakes; architecture §4.4). Its answer carries the ADDITIVE
  ``delivery`` block — what ACTUALLY happened to each target
  (delivered / revived / bounced-with-options, plus a WARNING for a
  route to a sleeping or gone seat). In the DEFAULT channel an
  ``addressed_to`` target is reported as HELD for a manual read: the
  channel is silent (D-ARR-13).
* ``room_read`` — read the room log (the full history lives BEHIND
  this tool; the system message carries only a short digest).
* ``room_task_decision`` — the PARENT's answer to a task proposal:
  the Ruling-A loop-back. The decision is RECORDED ON THE ROOM, so
  the proposal never stays unanswered (the parent-decided tasking
  rule).
* ``room_close`` — the PARENT closes the room (the ``active → closed``
  transition). This is the ONLY producer of the ``closed`` state:
  architecture §3/§5 ratify the closed column of the capability row
  and §10 ratifies the P-close GC arm (``closed_at < now − 14d`` →
  purge), but without a producer the whole closed column was
  unreachable. The verb is OWNER-ONLY ("close = parent tool only").
* ``room_set_working_tags`` — set/replace YOUR working tags (one set
  per instance, visible in every room you belong to; replace-set
  semantics, ``tags=[]`` clears). The write is audit-coupled and
  fails closed on a no-op.
* ``room_rejoin`` — SELF-SERVICE seat recovery: re-acquire YOUR OWN
  seat in a room you already belong to (the seat rows of a member
  whose instance went terminal are reclaimed lazily by the room
  machinery, so an instance that comes back can find itself holding
  ``not-a-member`` on every write verb). Rejoin restores the caller's
  OWN existing (LEFT) seat; it never mints a membership — a caller
  with NO membership row in that room is refused ``not-a-member``
  (membership is granted at spawn only; the turn-start re-assert is
  the internal path that may insert a missing row for a live Ari).
  It can never add a different instance and never cross a tree.

Access posture — TWO layers, BOTH required
------------------------------------------
1. The ``room`` category is PRIVILEGED (entry #23 of
   ``PRIVILEGED_TOOL_CATEGORIES``), so it is opt-in-only and never
   joins the default-grant universe. The explicit ``tools.allow:
   ["room"]`` entries are the visibility path.
2. Every tool body carries its own in-body runtime gates. The
   AUTHORIZATION gate (``_is_authorized``) is the FIRST logic in
   each body: a LITERAL tool name in an allow list bypasses the
   category gate, so the category alone cannot spell the audience.
   The MEMBERSHIP gate (RK-7-before-append) precedes every write,
   carried per verb: ``room_create`` — owner-by-construction (the
   creator's OWNER row is written in the same transaction);
   ``room_post`` — an explicit ACTIVE membership row resolved
   before the append; ``room_read`` — the repository's fail-closed
   read predicate (active member ∪ owner-ancestry), no in-body
   membership check; ``room_task_decision`` — an explicit ACTIVE
   membership row beneath the owner check; ``room_close`` — an
   explicit ACTIVE membership row beneath the OWNER check (close is
   parent-only).

The membership gate is FAIL-CLOSED and it is the pre-append gate:
``room_post`` resolves the caller's membership row BEFORE the append
(the append is the commit point of the room log — an append that
bypassed the membership check would let a non-member write into a
room they cannot even read). RK-2 (the inherited fail-open gate
defect) is the reason this is a hard gate and not a best-effort one.

Registration — the membership row is the only subscription
----------------------------------------------------------------
Membership is granted AT SPAWN (the ``join_room`` spawn parameter),
so a member's membership row exists before its tools are built — the
in-body gate is satisfiable from the first turn. No mid-life tool
mutation is needed or supported. ``room_rejoin`` does NOT break this
rule: it restores the caller's OWN already-granted seat (a LEFT row
of an instance that belongs to the room), never a new grant, and it
adds no tool to a live instance. ``room_join`` is the ONE explicit
registration act (the Ari-room rebuild, D-ARR-2): it GRANTS the
caller a seat in the DEFAULT channel (the channel every live Ari is
required to hold — the grant's authority is the INSTANCE ROW's agent
id, read inside M1's ``grant_room_seat``, never a claim) and it is
the only way a TOPIC channel comes into being from the agent surface
(create-on-join, tree-scoped, ``system_kind`` never written here).

The room FEATURE switch (``ENSEMBLE_ROOM_FEATURE_ENABLED``, D-ARR-6)
----------------------------------------------------------------------------
With the switch OFF every verb refuses with the typed
``feature-disabled`` token — INSIDE the body, right after the layer-2
gate. The tools STAY GRANTED: no ``tools.allow`` list, no
``resolve_tool_filter`` result and no privileged-category grant is
narrowed to implement the switch (the v0.32.142 tool-surface cure's
fence). The switch is read at CALL TIME through
``daemon.services.room_feature.resolve_room_feature_enabled``.

House rules honored here:

* Tools NEVER raise — every failure returns a typed envelope string.
* An UNEXPECTED exception is logged SERVER-SIDE and answered with a
  generic envelope (the PB-F1 leak class: ``str(exc)`` /
  ``traceback`` / ``repr(exc)`` never reach the payload).
* Every message-path DB touch is OFF-LOOP (``asyncio.to_thread`` via
  the room service — the v0.27.14 event-loop discipline).

**Why this file is large (~2,150 lines).** The 1,000–3,000-line band
requires a why-large note: the eight room verbs share ONE
authorization gate + refusal envelope — splitting them puts the gate
ordering across a module boundary where the compiler cannot hold it.
The room_post DELIVERY SUMMARY (the author-facing rendering of what
actually happened to each target) lives here too: it is the RENDERING
of the router's outcome dicts, and the router's own decision layer
lives in ``daemon.services.room_revive`` (one home for the vocabulary).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from daemon.repositories.room.models import (
    ROOM_READ_DEFAULT_LIMIT,
    ROOM_READ_MAX_LIMIT,
    SYSTEM_ROOM_KIND_ARI,
    is_global_system_room,
)
from daemon.services.room_feature import (
    ARI_ROOM_JOIN_AGENT_IDS,
    DEFAULT_CHANNEL_NAME,
    is_default_channel,
)
from daemon.services.room_revive import (
    LIVENESS_GONE,
    LIVENESS_SLEEPING,
    OUTCOME_BOUNCED,
    OUTCOME_INJECTED,
    OUTCOME_REVIVED,
)

if TYPE_CHECKING:
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.room_delivery import RoomDeliveryService
    from daemon.services.room_post_cap import RoomPostTurnCap

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Room"

CATEGORY_DOC = """\
Agent group chat — the sibling-collaboration room surface.

Tools in this category:
- ``room_create`` — open a chat-room (the creator becomes its OWNER member)
- ``room_join`` — register for a channel: the default channel (omit ``channel``; silent — read it with room_read, an @tag still interrupts) or a named channel (joined, or created if it does not exist)
- ``room_post`` — post a message; ``@name`` tags INTERRUPT a member, ``to:`` names ROUTE to one
- ``room_read`` — read the room log (after_seq + limit)
- ``room_task_decision`` — the parent's recorded answer to a task proposal
- ``room_close`` — the OWNER closes the room (a closed room is read-only; it is purged 14 days later)
- ``room_set_working_tags`` — set/replace your working tags (replace-set; ``tags=[]`` clears)
- ``room_rejoin`` — re-acquire your own seat in a room you belong to (e.g. the Ari room after a seat is lost)

Working rules (the guidelines text, mirrored in the joined-room system-message block):
- Report MILESTONES, not a stream of consciousness. One post per milestone; the digest carries the recent ones.
- ``@name`` is for "this needs you now" (it interrupts, and revives a seat that just finished a turn). ``to: name`` is for "this is for your attention" (it never interrupts and never wakes).
- Address teammates by their ROOM NAME — the roster is injected with your own name so you can recognise it.
- Reading is cheap; pulling the whole history into a prompt is not — use room_read with a cursor.
"""

#: The category key — EXACTLY ``room`` (single word, snake_case family
#: word; never a variant like ``rooms`` / ``chat`` / ``group-chat``).
ROOM_CATEGORY_KEY = "room"

#: The EIGHT tool names this module constructs — the canonical list the
#: registry's ``KNOWN_TOOL_NAMES`` / ``DYNAMIC_TOOL_NAMES`` and the
#: registration pin pack agree with (``room_set_working_tags`` was the
#: deliverable-C addition; ``room_rejoin`` is the seat-recovery
#: addition; ``room_join`` is the Ari-room rebuild's registration verb).
ROOM_TOOLS: tuple[str, ...] = (
    "room_create",
    "room_post",
    "room_read",
    "room_task_decision",
    "room_close",
    "room_set_working_tags",
    "room_rejoin",
    "room_join",
)

#: The refusal tokens (the in-process mirror of the door's status
#: semantics — the house refusal envelope shape).
TOKEN_UNKNOWN_AGENT = "unknown-agent"
TOKEN_NOT_AUTHORIZED = "not-authorized"
TOKEN_NO_ROOM_SERVICE = "room-service-unavailable"
#: The DELIVERY (routing) service token — DISTINCT from the room
#: service's: a daemon can carry the room service and NOT the
#: delivery service, and a refusal must never name the wrong
#: component.
TOKEN_NO_DELIVERY_SERVICE = "delivery-service-unavailable"
TOKEN_NOT_A_MEMBER = "not-a-member"
TOKEN_ROOM_NOT_FOUND = "room-not-found"
TOKEN_ROOM_CLOSED = "room-closed"
TOKEN_INVALID_INPUT = "invalid-input"
TOKEN_INTERNAL_ERROR = "internal-error"
TOKEN_NOT_OWNER = "not-the-owner"
TOKEN_NO_PROPOSAL = "no-such-proposal"
TOKEN_DUPLICATE_DECISION = "duplicate-decision"
TOKEN_ROOM_CAP = "room-cap"
#: The seat-recovery refusals (``room_rejoin``): the join admission
#: family, re-used for the REJOIN path so one vocabulary describes
#: both. ``cross-tree`` is the tree-scope refusal (a room is
#: tree-scoped — a joiner from another tree can never take a seat)
#: and ``member-cap`` is the room's 16-member cap (the owner's seat
#: included; LEFT rows are free). Both are DISTINCT, NAMED conditions:
#: the agent can act on ``member-cap`` (wait for a reclaim) in a way it
#: never can on ``cross-tree`` (its tree is not the choice it makes
#: here).
TOKEN_CROSS_TREE = "cross-tree"
TOKEN_MEMBER_CAP = "member-cap"
#: The seat-recovery NAMING-REGISTRY refusal — DISTINCT from
#: ``member-cap`` and from ``not-a-member``: the per-room
#: ``UNIQUE(room_id, member_name)`` registry refused the name, so the
#: rejoin did NOT seat the caller (retry the rejoin; the registry owns
#: the suffix). The class (``MemberNameCollisionError``) subclasses
#: BOTH ``RoomError`` and ``RoomJoinError`` — caught BEFORE the base
#: ``RoomJoinError`` arm, which now answers the no-row refusal and
#: would otherwise mis-report a collision as ``not-a-member``.
TOKEN_MEMBER_NAME_COLLISION = "member-name-collision"
#: The §9 PER-TURN POST BUDGET refusal (A-P6-1) — its OWN token: a
#: budget exhaustion is a NAMED, actionable condition (post again next
#: turn), distinct from the room-count cap above.
TOKEN_POST_CAP = "post-cap"
#: The room-name bound refusal (A-P5-17) — its OWN token, distinct
#: from the generic ``invalid-input`` (a name outside the bound is a
#: NAMED, actionable condition: the agent can fix it by shortening the
#: name, so it deserves a stable token of its own).
TOKEN_INVALID_ROOM_NAME = "invalid-room-name"
TOKEN_RESERVED_ROOM_NAME = "reserved-room-name"
#: The DEFAULT-room refusal (SYSTEM-LEVEL COMMISSION #2 — the optional
#: ``room_id``). Its OWN token: an omitted ``room_id`` is resolved to
#: the caller's system Ari room, and that resolution can fail for two
#: DISTINCT reasons (the caller is not an Ari agent; the system room is
#: not materialized yet) — both are a NAMED, actionable condition
#: ("pass ``room_id`` explicitly" / "wait for the first Ari spawn"),
#: distinct from the membership refusals above (the default is a
#: CONVENIENCE, never a grant — D-XR-9).
TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"
#: The room FEATURE switch refusal (D-ARR-6, ``ENSEMBLE_ROOM_FEATURE_ENABLED``).
#: EVERY verb mints it — INSIDE the body, right after the layer-2 gate —
#: while the tools stay granted: the switch narrows no grant, it refuses
#: the behaviour. The SAME token the (older, narrower) working-tags
#: kill-switch already mints, so one parser reads both; the message
#: names the switch so the agent (and the operator) can tell them apart.
TOKEN_FEATURE_DISABLED = "feature-disabled"
#: The room_read roster bound (D-ARR-5's consequence): the default
#: channel's roster is UNBOUNDED (the cap exemption), and an unbounded
#: roster is a token bomb on a manual read — so the render carries at
#: most this many rows (the most recent by ``joined_at``) plus the
#: total. A topic room's ACTIVE roster is capped at 16
#: (``ROOM_MAX_MEMBERS``), so the bound is invisible there.
ROOM_READ_ROSTER_MAX_ROWS = 25

#: The post body cap (architecture §9 — ``post <= 4000 chars``).
ROOM_POST_MAX_CHARS = 4000

#: The room-NAME bound (A-P5-17) — the name rides the agent-facing
#: JOINED-ROOM block (the banner) on EVERY turn, so an unbounded name
#: crowded the block until the ROSTER, then the guidelines, silently
#: vanished (the B-1 defect: the block lost its REQUIRED content).
#: 64 chars + a conservative charset: the design's room-name idiom
#: ('scene-3 build'). The charset also keeps the name free of the
#: characters the block's escape helper rewrites (``&``/``<``/``>``) —
#: the escape stays as defense-in-depth for LEGACY rows (A-P5-15).
ROOM_NAME_MAX_CHARS = 64
#: The legal room-name shape: an alphanumeric first character, then
#: alphanumerics / spaces / dots / dashes / underscores.
ROOM_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$"
_ROOM_NAME_RE = re.compile(ROOM_NAME_PATTERN)


def _is_valid_room_name(name: Any) -> bool:
    """Is this a legal room name? (the A-P5-17 bound)

    Fail-closed: a non-string, an empty name, an over-long name or a
    name outside the charset is REFUSED. The bound lives in the TOOL
    BODY (not only in the pydantic schema) so the agent-facing failure
    is the house refusal envelope — a typed, pinnable token — instead
    of a generic schema validation string.
    """
    if not isinstance(name, str) or not name:
        return False
    if len(name) > ROOM_NAME_MAX_CHARS:
        return False
    return _ROOM_NAME_RE.match(name) is not None


def _refusal(label: str, token: str, message: str) -> str:
    """The house refusal envelope.

    ``Error: {label} REFUSED — reason={token}: {message}`` — the same
    shape the other privileged categories use, so one parser reads them
    all.
    """
    return f"Error: {label} REFUSED — reason={token}: {message}"


def _is_authorized(agent_id: str) -> bool:
    """Is this agent allowed to hold the room tools at all?

    The category gate (privileged + explicit ``tools.allow``) is the
    FIRST layer; this is the SECOND, independent layer (a literal tool
    name in an allow list bypasses the category gate).

    The room audience is NOT a fixed agent list — it is whoever the
    user's team lanes are. The gate is therefore structural, not
    name-based: the caller must present a NON-EMPTY agent id. The
    AUTHORITY that actually matters is the MEMBERSHIP gate in each
    body (an authorized agent that is not a member of the room still
    gets nothing).
    """
    return isinstance(agent_id, str) and bool(agent_id.strip())


def _gate(
    label: str, caller_agent_id: str, caller_instance_id: str
) -> str | None:
    """The layer-2 gate — the FIRST logic of EVERY room tool body.

    ONE implementation for the verbs (the H1 extraction; the
    fifth verb, ``room_close``, joined in P6): the
    gate is the SECOND, independent authorization layer (a literal
    tool name in an allow list bypasses the category gate), so it must
    be the FIRST thing every body does — before ANY service handle is
    resolved and before any DB touch.

    Args:
        label: The tool name — it names the refusal envelope.
        caller_agent_id: The resolved agent id of the caller.
        caller_instance_id: The caller's instance id.

    Returns:
        The refusal envelope when the caller may not use the room tools
        at all, else ``None`` (the tool continues). The refusal TEXT is
        byte-identical to the pre-extraction shape (the same labels,
        tokens and messages).
    """
    if not _is_authorized(caller_agent_id):
        return _refusal(
            label,
            TOKEN_UNKNOWN_AGENT,
            "the room tools require a resolved agent identity",
        )
    if not caller_instance_id:
        return _refusal(
            label,
            TOKEN_NOT_AUTHORIZED,
            "the room tools require a caller instance id",
        )
    return None


def _feature_disabled_refusal(label: str) -> str | None:
    """The room FEATURE switch — the SECOND logic of EVERY room tool body.

    CONTRACT (D-ARR-6): read at CALL TIME through
    ``daemon.services.room_feature.resolve_room_feature_enabled``; when
    the feature is OFF the verb refuses with the typed
    ``feature-disabled`` token BEFORE any service handle is resolved
    and before any DB touch — the refusal is a pure env read, so a
    switched-off daemon answers every room verb from RAM. Returns
    ``None`` when the feature is on (the tool continues).

    THE FENCE: the tools STAY GRANTED. This helper is what a feature
    switch looks like when it must not narrow a grant — no
    ``tools.allow`` edit, no ``resolve_tool_filter`` edit, no
    privileged-category change; the tool is still in the agent's
    schema and its body says "not now". A switch that HID a tool would
    take it away from every agent that shared it; this one takes away
    the behaviour and nothing else.

    Failure modes: none — the resolver never raises; an unreadable
    switch reads as ON (the house default-ON policy).
    """
    from daemon.services.room_feature import (
        ROOM_FEATURE_ENV,
        resolve_room_feature_enabled,
    )

    if resolve_room_feature_enabled():
        return None
    return _refusal(
        label,
        TOKEN_FEATURE_DISABLED,
        "the room feature is switched off in this daemon "
        f"({ROOM_FEATURE_ENV}) — every room verb refuses while it is "
        "off; the tools stay granted, nothing is executed",
    )


def _resolve_agent_id(agent_id: str) -> str:
    """The agent-id resolution ladder (the nest-room plan's M-11).

    ``daemon.registry.get_registry().resolve_to_id(agent_id) or
    agent_id`` — the EXACT pattern at ``daemon/manager.py`` (the spawn
    preflight): ``agents/ari`` / ``./agents/ari`` / an absolute agent
    dir resolve to the canonical id; an unknown spelling resolves to
    ``None`` and the RAW id is kept, so the Ari check downstream refuses
    it (fail-closed: never a wrong admission on a spelling). Never
    raises — a registry fault degrades to the raw id.
    """
    try:
        from daemon.registry import get_registry

        return get_registry().resolve_to_id(agent_id) or agent_id
    except Exception:  # noqa: BLE001 — degrade to the raw id
        return agent_id


async def _resolve_default_room_id(
    room_id: str | None,
    caller_agent_id: str,
    room_service: Any,
) -> tuple[str | None, str | None]:
    """Resolve the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2).

    Returns (resolved_room_id, refusal_text). A refusal WINS.

    An explicit room_id is returned byte-for-byte — today's behaviour,
    unchanged. An omitted room_id resolves to the caller's system Ari
    room for Ari callers only.

    The default is a CONVENIENCE, never a grant: the resolved id is
    handed to the UNCHANGED membership gate, which still refuses a
    non-member. The prior lane's contract — "room_id is an
    authorization witness" — is preserved: the default only
    substitutes a concrete id for an omitted one.
    """
    if room_id is not None:
        return room_id, None
    from daemon.services.joined_room_context import (
        ARI_ROOM_JOIN_AGENT_IDS,
        SYSTEM_ROOM_KIND_ARI,
    )
    if caller_agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
        return None, (
            "the omitted room_id default is the system Ari room, which "
            "is available to Ari agents only — pass room_id explicitly"
        )
    room = await asyncio.to_thread(
        room_service._repo.find_active_system_room_by_kind,
        SYSTEM_ROOM_KIND_ARI,
    )
    # The lookup is the SCOPE-KEYED one (D-XR-15 / Phase 1's T1.8a): a
    # LEGACY per-tree ari_room room can never become the default.
    if room is None:
        return None, (
            "system room not materialized (it materializes on the first "
            "Ari spawn)"
        )
    return room.get("room_id"), None


def _internal_error_refusal(label: str) -> str:
    """The house internal-error envelope (the never-raise backstop).

    ONE implementation for the verbs (the H1 extraction; the
    fifth verb, ``room_close``, joined in P6): an
    unexpected exception is logged SERVER-SIDE and answered with this
    generic envelope. The raw exception text NEVER reaches the payload
    (the PB-F1 leak class).
    """
    return _refusal(
        label,
        TOKEN_INTERNAL_ERROR,
        "an unexpected error occurred (logged server-side); retry later",
    )


async def _system_room_decision_authority(
    room_service: Any,
    room: dict[str, Any],
    proposal_seq: int,
    caller_instance_id: str,
) -> str | None:
    """The system room's decision authority for a proposal: the TREE
    ROOT OF THE **TARGET MEMBER** (D4 / C1).

    ⚠️ NOT the caller's own tree root. The CALLER is the DECIDER; the
    proposal's `member` is the TERMINAL CHILD the proposal is ABOUT
    (`room_delivery.py:385`, `:898-903`) — a member that cannot call
    tools at all. Only the tree root that OWNS THE TARGET may decide.

    The proposal row's `member` is a MEMBER NAME
    (`models.py:503-509`; `_mint_proposal` stores `member=member_name`,
    `room_delivery.py:1060`) — NOT an instance id. The name maps to an
    instance id through the room's membership rows
    (`UNIQUE(room_id, member_name)`); **LEFT rows KEEP their name
    registered**, so the mapping survives until the whole-room purge —
    which deletes the proposal row too.

    Returns the target member's tree root, or None when it cannot be
    resolved (no readable proposal row, no membership row for the name,
    or the member has no Instance row). **None = FAIL-CLOSED: nobody may
    decide** (the caller is refused `TOKEN_NOT_OWNER`).
    """
    room_id = str(room.get("room_id") or "")
    try:
        messages = await room_service.read_messages(
            room_id,
            caller_instance_id=caller_instance_id,
            after_seq=max(int(proposal_seq) - 1, 0),
            limit=1,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    proposal = next(
        (
            m
            for m in messages
            if int(m.get("seq") or 0) == int(proposal_seq)
        ),
        None,
    )
    if proposal is None:
        return None
    if proposal.get("kind") != "task_proposal":
        return None
    member_name = str(proposal.get("member") or "")
    if not member_name:
        return None
    try:
        members = await room_service.list_members(
            room_id,
            caller_instance_id=caller_instance_id,
            active_only=False,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    target_iid = next(
        (
            str(row.get("instance_id"))
            for row in members
            if str(row.get("member_name") or "") == member_name
        ),
        None,
    )
    if not target_iid:
        return None
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    repo = SQLModelInstanceRepository(engine=room_service._repo._engine)
    return await asyncio.to_thread(repo.get_tree_root_id, target_iid)


def _room_service(manager: Any) -> RoomChatService | None:
    """The room service handle, or None when the daemon has none.

    The ``*_if_available`` posture: a test double / partial-init
    manager without the room service yields a typed refusal, never a
    raise.
    """
    if manager is None:
        return None
    return getattr(manager, "_room_chat_service", None)


def _delivery_service(manager: Any) -> RoomDeliveryService | None:
    """The delivery-service handle, or None."""
    if manager is None:
        return None
    return getattr(manager, "_room_delivery_service", None)


def _post_cap(manager: Any) -> RoomPostTurnCap | None:
    """The §9 per-turn post budget handle, or None.

    The manager ALWAYS carries the cap (``manager._room_post_turn_cap``
    — the manager-level per-instance counter, A-P6-1). The
    ``isinstance`` gate keeps the ``*_if_available`` posture: a
    partial/embedded manager (a test double, a stripped manager) has
    NO cap and therefore NO budget — the cap is a COST control, not an
    admission gate, so a missing cap degrades to "no budget" rather
    than to "every post refused".
    """
    if manager is None:
        return None
    from daemon.services.room_post_cap import RoomPostTurnCap

    cap = getattr(manager, "_room_post_turn_cap", None)
    if isinstance(cap, RoomPostTurnCap):
        return cap
    return None


# ── the DELIVERY SUMMARY (what actually happened, for the AUTHOR) ──────
#
# WHY THIS BLOCK EXISTS
# ---------------------
# ``room_post`` returned a bare outcome list (``member_name`` /
# ``instance_id`` / ``outcome``). That told the AUTHOR almost nothing:
# ``proposal`` did not say whether the seat was ASLEEP, GONE, or already
# up. The measured cost (live nest, 2026-12-21): a sender whose ``@``
# bounced could not tell a sleeping seat from a gone one, so it ran its
# OWN claim-guarded lane on the addressee's files ~50 minutes later —
# duplicate work that the room already knows how to avoid.
#
# THE CONTRACT
# ------------
# * ADDITIVE: the existing response keys (``seq`` / ``room_id`` /
#   ``author`` / ``tagged`` / ``addressed_to`` / ``warnings`` /
#   ``tag_outcomes`` / ``addressed_outcomes`` / ``routing_error`` /
#   ``routing_reason``) stay byte-identical; this block ADDS ONE
#   top-level key — ``delivery``.
# * GRACEFUL: every field of the router's outcome dict is read with
#   ``.get()``. The router's OLD shape (no liveness / age / reason)
#   degrades to ``None`` — it never raises and never crashes the tool.
# * ONE VOCABULARY: the outcome + liveness spellings are NOT re-spelled
#   here — they come from ``daemon.services.room_revive`` (the ONE home
#   the router also reads), so the tool and the router can never spell
#   the same outcome two different ways.
# * A ROUTE IS NEVER AN ERROR: a route to a sleeping or gone seat is a
#   WARNING inside a normal, successful response — the post still
#   landed and the tool still answers with its normal JSON.

#: The BOUNCE OPTIONS — what the author may do about a target whose
#: message bounced. A bounce is not a dead end: it is a CHOICE.
DELIVERY_BOUNCE_OPTIONS: tuple[str, ...] = (
    "revive",
    "reroute",
    "answer-in-room",
)

#: The addressed-lane outcome that means "the tag dominated" — a target
#: that was BOTH tagged and addressed is an INTERRUPT, never a route.
_DELIVERY_TAG_DOMINATES = "tag_dominates"


def _human_age(age_seconds: Any) -> str | None:
    """Render an age in seconds as a human duration ("17 minutes ago").

    ONE small helper for the author-facing prose (the machine-readable
    ``age_seconds`` stays an int right beside it). Bounded and simple:
    four units, no clock read (the caller owns the age), no
    localization. ``None`` for an absent / unusable age — the caller
    then says "not on record" instead of inventing a number.
    """
    if isinstance(age_seconds, bool) or not isinstance(age_seconds, (int, float)):
        return None
    seconds = int(age_seconds)
    if seconds < 0:
        seconds = 0
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute{'' if minutes == 1 else 's'} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'' if hours == 1 else 's'} ago"
    days = hours // 24
    return f"{days} day{'' if days == 1 else 's'} ago"


def _seat_label(member: str, instance_id: str) -> str:
    """The seat's human label — its ROOM NAME plus its short instance id.

    The author knows the room name (they addressed it); the id is the
    disambiguator that makes the line readable as an ADDRESS.
    """
    short = str(instance_id or "")[:8]
    if short and short != member:
        return f"{member} ({short})"
    return member


def _outcome_member(outcome: dict[str, Any]) -> str:
    """The target's member name (the router's ``member_name``)."""
    for key in ("member_name", "member"):
        value = outcome.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _outcome_str(outcome: dict[str, Any], key: str) -> str | None:
    """One optional string field of an outcome dict (``None`` when absent)."""
    value = outcome.get(key)
    if isinstance(value, str) and value:
        return value
    return None


def _outcome_age(outcome: dict[str, Any]) -> int | None:
    """The target's ``age_seconds`` (``None`` when the router did not say)."""
    value = outcome.get("age_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _interrupt_detail(
    member_label: str,
    outcome_name: str,
    age_phrase: str | None,
) -> str:
    """One short human line describing what an INTERRUPT did.

    The three shapes the author must be able to tell apart AT ONCE:
    delivered (it is up), revived (it was woken), bounced (it did not
    reach it — and the bounce list carries the options).
    """
    if outcome_name == OUTCOME_REVIVED:
        detail = f"revived {member_label}"
        if age_phrase:
            detail += f" (last turn ended {age_phrase})"
        return detail + " — the seat was woken and the message was handed to it"
    if outcome_name == OUTCOME_INJECTED:
        return f"delivered to {member_label} now"
    if outcome_name == OUTCOME_BOUNCED:
        detail = f"did not reach {member_label}"
        if age_phrase:
            detail += f" (last turn ended {age_phrase})"
        else:
            detail += " (no last turn on record)"
        return detail + " — it came back as a notice (see the bounce options)"
    detail = f"not delivered to {member_label}"
    if outcome_name:
        detail += f" (outcome={outcome_name})"
    return detail


def _interrupt_entry(outcome: dict[str, Any]) -> dict[str, Any]:
    """One INTERRUPT (a tagged target) as the author sees it."""
    member = _outcome_member(outcome)
    label = _seat_label(member, str(outcome.get("instance_id") or ""))
    outcome_name = _outcome_str(outcome, "outcome") or ""
    age = _outcome_age(outcome)
    return {
        "member": member,
        "outcome": outcome_name,
        "liveness": _outcome_str(outcome, "liveness"),
        "last_turn_at": _outcome_str(outcome, "last_turn_at"),
        "age_seconds": age,
        "detail": _interrupt_detail(label, outcome_name, _human_age(age)),
    }


def _route_warning(
    member_label: str,
    liveness: str | None,
    age_phrase: str | None,
    *,
    silent_channel: bool = False,
) -> str:
    """One short human line WARNING that a route found a seat asleep/gone.

    A route NEVER wakes anybody — so the author is told WHERE the
    message is parked and WHEN that seat last ran, so they can decide
    whether to wait, reroute, or answer in the room. An empty string
    means "nothing to warn about" (a live seat, or a router that did
    not report the liveness at all).

    ``silent_channel=True`` — the DEFAULT channel (D-ARR-13): the
    route is HELD for a MANUAL read and the channel is SILENT, so the
    warning is UNCONDITIONAL (a live seat is not "nothing to warn
    about" here — the author was promised nothing, and must hear it):
    the row never woke anybody, nothing will nudge the addressee, and
    an ``@tag`` is the lane that interrupts. The seat's state rides
    along when the router reported a sleeping or gone seat.
    """
    if silent_channel:
        warning = (
            f"HELD for {member_label} — this channel is SILENT by "
            "construction: a to: here never woke anybody and nothing "
            "will nudge them; they see it on a manual room_read. Use "
            "an @tag to interrupt."
        )
        if liveness == LIVENESS_SLEEPING and age_phrase:
            warning += f" (that seat is asleep — its last turn ended {age_phrase})"
        elif liveness == LIVENESS_GONE:
            warning += (
                f" (that seat's last turn ended {age_phrase})"
                if age_phrase
                else " (that seat has no last turn on record)"
            )
        return warning
    if liveness == LIVENESS_SLEEPING:
        warning = f"routed to {member_label} — that seat is asleep"
        if age_phrase:
            warning += f" (last turn ended {age_phrase})"
        return warning + "; it will see this when it next starts a turn"
    if liveness == LIVENESS_GONE:
        if age_phrase:
            warning = f"routed to {member_label} — that seat's last turn ended {age_phrase}"
        else:
            warning = f"routed to {member_label} — no last turn on record"
        return warning + "; it will see this when it next starts a turn"
    return ""


def _route_entry(
    outcome: dict[str, Any], *, silent_channel: bool = False
) -> dict[str, Any]:
    """One ROUTE (an addressed-only target) as the author sees it."""
    member = _outcome_member(outcome)
    label = _seat_label(member, str(outcome.get("instance_id") or ""))
    liveness = _outcome_str(outcome, "liveness")
    age = _outcome_age(outcome)
    return {
        "member": member,
        "outcome": _outcome_str(outcome, "outcome") or "",
        "liveness": liveness,
        "last_turn_at": _outcome_str(outcome, "last_turn_at"),
        "age_seconds": age,
        "warning": _route_warning(
            label, liveness, _human_age(age), silent_channel=silent_channel
        ),
    }


def _bounce_entry(outcome: dict[str, Any]) -> dict[str, Any] | None:
    """One BOUNCE — the target the message did NOT reach.

    The bounce list is where the OPTIONS live: the author can revive
    the seat, reroute the message, or answer it in the room. ``None``
    for every outcome that is not a bounce.
    """
    if (_outcome_str(outcome, "outcome") or "") != OUTCOME_BOUNCED:
        return None
    return {
        "member": _outcome_member(outcome),
        "liveness": _outcome_str(outcome, "liveness"),
        "age_seconds": _outcome_age(outcome),
        "reason": _outcome_str(outcome, "reason"),
        "options": list(DELIVERY_BOUNCE_OPTIONS),
    }


def _delivery_summary(
    routing: Any, *, silent_channel: bool = False
) -> dict[str, Any] | None:
    """The author-facing DELIVERY SUMMARY — what actually happened.

    Returns the ``delivery`` block, or ``None`` when there is nothing
    to report: the router never ran (or it failed), in which case the
    ``routing_error`` / ``routing_reason`` keys keep carrying that —
    a summary there would be a lie.

    The router's outcome dicts are read with ``.get()`` throughout: the
    OLD shape (no liveness / age / reason) degrades gracefully to
    ``None`` fields, never a raise.

    ``silent_channel=True`` (the DEFAULT channel, D-ARR-13) changes NO
    key: every ROUTE entry's ``warning`` line becomes the held-in-a-
    silent-channel truth (the one field that is prose for the author).
    The INTERRUPT entries are untouched — an ``@tag`` is the lane the
    silence does NOT extend to (contract §6).
    """
    if not isinstance(routing, dict):
        return None
    if routing.get("routing_error"):
        return None
    tag_outcomes = routing.get("tag_outcomes") or []
    addressed_outcomes = routing.get("addressed_outcomes") or []
    interrupts: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    bounces: list[dict[str, Any]] = []
    seen_bounces: set[str] = set()
    for raw in tag_outcomes or ():
        if not isinstance(raw, dict):
            continue
        interrupts.append(_interrupt_entry(raw))
        bounce = _bounce_entry(raw)
        if bounce is not None and bounce["member"] not in seen_bounces:
            seen_bounces.add(bounce["member"])
            bounces.append(bounce)
    for raw in addressed_outcomes or ():
        if not isinstance(raw, dict):
            continue
        if (_outcome_str(raw, "outcome") or "") == _DELIVERY_TAG_DOMINATES:
            # The target was BOTH tagged and addressed: the tag
            # dominates, so it is an INTERRUPT (already listed above),
            # never a route.
            continue
        routes.append(_route_entry(raw, silent_channel=silent_channel))
        bounce = _bounce_entry(raw)
        if bounce is not None and bounce["member"] not in seen_bounces:
            seen_bounces.add(bounce["member"])
            bounces.append(bounce)
    return {
        "interrupts": interrupts,
        "routes": routes,
        "bounces": bounces,
    }


def _tree_root_id(manager: Any, instance_id: str) -> str | None:
    """Resolve the caller's tree root (the room's scope anchor).

    Sync call — the caller runs it inside ``asyncio.to_thread``.
    """
    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        return None
    return repo.get_tree_root_id(instance_id)


def _member_dict(member: dict[str, Any]) -> dict[str, Any]:
    """The public shape of a roster member (no cursor internals)."""
    payload = {
        "member_name": member.get("member_name"),
        "role": member.get("role"),
        "state": member.get("state"),
        "agent_id": member.get("agent_id"),
    }
    if "working_tags" in member:
        payload["working_tags"] = member.get("working_tags")
    return payload


def _joined_at_key(member: dict[str, Any]) -> tuple[bool, float]:
    """The sort key for "most recent by ``joined_at``".

    ISO-8601 strings parse to epoch seconds; a missing or malformed
    ``joined_at`` sorts OLDEST (``(False, 0.0)``) so it is the first
    row a truncation drops, never the last. Never raises.
    """
    raw = member.get("joined_at")
    if not isinstance(raw, str) or not raw:
        return (False, 0.0)
    try:
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return (True, parsed.timestamp())
    except ValueError:
        return (False, 0.0)


def _bound_roster(
    roster: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool, int]:
    """Bound a roster render to the most recent ``ROOM_READ_ROSTER_MAX_ROWS``.

    Returns ``(bounded_roster, truncated, total)``. The default
    channel's roster is UNBOUNDED (D-ARR-5's cap exemption), and a
    manual ``room_read`` must never pay for every seat the nest has
    ever seated — so the render carries the most recent rows by
    ``joined_at`` (newest first) plus the total count, which is what
    makes the truncation OBSERVABLE rather than a silent loss. A roster
    at or under the bound is returned UNCHANGED (same order, same
    rows) — for a topic room (cap 16) the bound is invisible.
    """
    total = len(roster)
    if total <= ROOM_READ_ROSTER_MAX_ROWS:
        return roster, False, total
    newest_first = sorted(roster, key=_joined_at_key, reverse=True)
    return newest_first[:ROOM_READ_ROSTER_MAX_ROWS], True, total

# ── the input schemas — MODULE LEVEL (c2r-hoist-c) ────────────
# A class statement inside a factory body re-runs on EVERY factory
# call (one fresh pydantic model per assembly). At module level each
# class is built ONCE at import and the schema registry then serves
# every later assembly from cache. VERBATIM move: the fields,
# annotations, defaults and descriptions are unchanged.

class RoomCreateInput(BaseModel):
    """Input schema for room_create."""

    name: Annotated[
        str,
        Field(
            description=(
                "Human-readable room name (what the team calls it, "
                "e.g. 'scene-3 build'). Bounded: at most 64 "
                "characters of letters, digits, spaces, dots, "
                "dashes or underscores, starting with a letter or "
                "a digit — a longer or exotic name is REFUSED "
                "(reason=invalid-room-name)."
            )
        ),
    ]
    member_name: Annotated[
        str,
        Field(
            default="",
            description=(
                "Your purpose name in this room (e.g. 'producer'). "
                "Omit to use your agent id. Teammates address you by "
                "this name."
            ),
        ),
    ]

class RoomPostInput(BaseModel):
    """Input schema for room_post."""

    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
    text: Annotated[
        str,
        Field(
            description=(
                "The message body — a MILESTONE report, not a "
                "stream of consciousness."
            )
        ),
    ]
    tagged: Annotated[
        list[str],
        Field(
            default=[],
            description=(
                "Member names to INTERRUPT (``@name``) — delivered NOW "
                "to a live seat; a seat that just finished a turn is "
                "REVIVED (within a recent-window budget); a gone seat "
                "answers with a notice carrying that seat's state."
            ),
        ),
    ]
    addressed_to: Annotated[
        list[str],
        Field(
            default=[],
            description=(
                "Member names to ROUTE to (``to: name``) — the row is "
                "held for that seat and shown when it next starts a "
                "turn; it NEVER interrupts and NEVER wakes, and a route "
                "to an asleep or gone seat is not an error."
            ),
        ),
    ]

class RoomReadInput(BaseModel):
    """Input schema for room_read."""

    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
    after_seq: Annotated[
        int,
        Field(
            default=0,
            description=(
                "Return messages with seq > this (0 = from the "
                "start). Use the last seq you saw as the cursor."
            ),
        ),
    ]
    limit: Annotated[
        int,
        Field(
            default=ROOM_READ_DEFAULT_LIMIT,
            description=f"How many messages to return (max {ROOM_READ_MAX_LIMIT}).",
        ),
    ]
    tag: Annotated[
        str | None,
        Field(
            default=None,
            description="Optional tag channel filter (bare tag name).",
        ),
    ] = None

class RoomSetWorkingTagsInput(BaseModel):
    """Input schema for room_set_working_tags."""

    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
    tags: Annotated[
        list[str],
        Field(description="The full set of working tags (replace-set)."),
    ]


class RoomTaskDecisionInput(BaseModel):
    """Input schema for room_task_decision."""

    room_id: Annotated[
        str,
        Field(description="The chatroom UUID."),
    ]
    proposal_seq: Annotated[
        int,
        Field(
            description=(
                "The seq of the task_proposal message you are "
                "answering (the seq from the notice)."
            )
        ),
    ]
    decision: Annotated[
        str,
        Field(
            description=(
                "Your decision, e.g. 'revive', 'reroute', "
                "'answer-in-room', 'defer'."
            )
        ),
    ]
    note: Annotated[
        str,
        Field(default="", description="Optional one-line rationale."),
    ]

class RoomCloseInput(BaseModel):
    """Input schema for room_close."""

    room_id: Annotated[
        str,
        Field(description="The chatroom UUID you own."),
    ]


class RoomRejoinInput(BaseModel):
    """Input schema for room_rejoin."""

    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]


class RoomJoinInput(BaseModel):
    """Input schema for ``room_join`` (the Ari-room rebuild's registration verb)."""

    channel: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The channel to register for, BY NAME (e.g. 'scene-3 build'). "
                "Omit it (or pass the reserved name 'ari-room') to register "
                "for the DEFAULT channel — that one is SILENT: nothing in it "
                "nudges you, so read it with room_read, and an @tag is what "
                "interrupts. A named channel that does not exist in your tree "
                "is CREATED for you (you become its owner); one that exists "
                "is joined. Bounded to 64 characters of letters, digits, "
                "spaces, dots, dashes or underscores (reason=invalid-room-name)."
            ),
        ),
    ]
    member_name: Annotated[
        str,
        Field(
            default="",
            description=(
                "Your purpose name in the channel (e.g. 'producer'). Omit to "
                "use your agent id (the default channel: your short id). "
                "Teammates address you by this name."
            ),
        ),
    ]


def create_room_tools(
    manager,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Create the eight agent group-chat room tools for one instance/agent.

    Args:
        manager: The instance manager — supplies the room service
            (``_room_chat_service``), the delivery service
            (``_room_delivery_service``) and the instance repository
            (the tree-root lookup).
        current_instance_id: The CALLER's instance id — the author
            identity on every write (the membership gate resolves the
            caller's roster row from it).
        agent_id: The caller's agent id — captured into the layer-2
            gate.
        agent_tag: Caller's version tag (signature parity; unused).
    """
    caller_instance_id = current_instance_id or ""
    caller_agent_id = agent_id or ""

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomCreateInput)
    async def room_create(name: str, member_name: str = "") -> str:
        """Open a chat-room for your team. Use tool_help("room_create") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_create", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_create")
        if feature_refusal is not None:
            return feature_refusal
        # ── reserved room name (defence-in-depth, D-AR-1): the
        # machinery-only "ari-room" name is never creatable by agents.
        if name == "ari-room":
            return _refusal(
                "room_create",
                TOKEN_RESERVED_ROOM_NAME,
                "the room name 'ari-room' is reserved for the system",
            )
        # ── the room-NAME bound (A-P5-17): fail-closed BEFORE any DB
        # touch. The name rides the joined-room block on every turn, so
        # an unbounded name could crowd the ROSTER (then the
        # guidelines) out of the block. A schema-only constraint would
        # surface a generic validation string; the BODY check is what
        # makes the refusal TYPED (and pinnable).
        if not _is_valid_room_name(name):
            logger.warning(
                "room_create refused: the room name is outside the bound "
                "(max %s chars, charset %s)",
                ROOM_NAME_MAX_CHARS,
                ROOM_NAME_PATTERN,
            )
            return _refusal(
                "room_create",
                TOKEN_INVALID_ROOM_NAME,
                "the room name must be 1-"
                f"{ROOM_NAME_MAX_CHARS} characters of letters, digits, "
                "spaces, dots, dashes or underscores, and it must start "
                "with a letter or a digit — pick a short team name "
                "(e.g. 'scene-3 build')",
            )
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_create",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        try:
            from daemon.repositories.room.membership import (
                ROOM_MAX_ACTIVE_ROOMS_PER_TREE,
                RoomJoinRoomCapError,
            )

            tree_root = await asyncio.to_thread(
                _tree_root_id, manager, caller_instance_id
            )
            if not tree_root:
                return _refusal(
                    "room_create",
                    TOKEN_INVALID_INPUT,
                    "the caller's tree root could not be resolved — the "
                    "room scope is unknown (fail-closed)",
                )
            owner_name = (member_name or caller_agent_id or "owner").strip()
            if not owner_name:
                owner_name = "owner"
            created = await room_service.create_room(
                name=name,
                tree_root_id=tree_root,
                owner_instance_id=caller_instance_id,
                owner_member_name=owner_name,
                owner_agent_id=caller_agent_id,
            )
            room = created.get("room") or {}
            owner_member = created.get("owner_member") or {}
            return json.dumps(
                {
                    "room_id": room.get("room_id"),
                    "name": room.get("name"),
                    "state": room.get("state"),
                    "your_member_name": owner_member.get("member_name"),
                    "hint": (
                        "spawn teammates with join_room=<room_id> and "
                        "member_name=<their purpose name>; the roster and "
                        "your guidelines arrive in their system message"
                    ),
                },
                indent=2,
            )
        except RoomJoinRoomCapError:
            # The tree's active-room budget is exhausted (the
            # repository refuses BEFORE the insert, A-P5-14) — a typed
            # policy refusal, never the raw repository text.
            logger.warning(
                "room_create refused: the caller's tree is at its "
                "active-room cap (%s)",
                ROOM_MAX_ACTIVE_ROOMS_PER_TREE,
            )
            return _refusal(
                "room_create",
                TOKEN_ROOM_CAP,
                "this tree is at or near the active-room cap "
                f"(ROOM_MAX_ACTIVE_ROOMS_PER_TREE="
                f"{ROOM_MAX_ACTIVE_ROOMS_PER_TREE}) — close a room "
                "before opening another",
            )
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_create failed")
            return _internal_error_refusal("room_create")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomPostInput)
    async def room_post(
        text: str,
        tagged: list[str] | None = None,
        addressed_to: list[str] | None = None,
        room_id: str | None = None,
    ) -> str:
        """Post a milestone message to a chat-room. Use tool_help("room_post") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_post", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_post")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_post",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        # ── the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2 — D-XR-9):
        # the resolution runs AFTER the gate and AFTER the service
        # guard, and BEFORE the first service-handle touch in this
        # body — an explicit id is returned byte-for-byte (today's
        # behaviour, unchanged); an omitted one resolves to the
        # caller's system Ari room (a convenience, NEVER a grant — the
        # membership gate below still refuses a non-member).
        resolved_room_id, default_refusal = await _resolve_default_room_id(
            room_id, caller_agent_id, room_service
        )
        if default_refusal is not None:
            return _refusal(
                "room_post",
                TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                default_refusal,
            )
        room_id = resolved_room_id
        body = (text or "").strip()
        if not body:
            return _refusal(
                "room_post", TOKEN_INVALID_INPUT, "the message body is empty"
            )
        if len(body) > ROOM_POST_MAX_CHARS:
            return _refusal(
                "room_post",
                TOKEN_INVALID_INPUT,
                f"the message is {len(body)} chars — the cap is "
                f"{ROOM_POST_MAX_CHARS} (post a milestone, not a dump)",
            )
        try:
            from daemon.repositories.room.repository import (
                RoomClosedError,
                RoomNotFoundError,
            )
            from daemon.services.joined_room_context import (
                resolve_working_tags_enabled,
            )

            # A PURGED room is NONEXISTENT (R2) — the existence check
            # comes BEFORE the membership check so a purged room reads
            # as not-found, never as "you are not a member".
            room = await room_service.get_room(room_id)
            if room is None:
                return _refusal(
                    "room_post",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            # ── THE MEMBERSHIP GATE (RK-7-before-append, fail-closed):
            # the caller's roster row is resolved BEFORE the append —
            # the append is the commit point of the room log, so a
            # non-member must never reach it. A LEFT row is NOT an
            # active membership.
            member = await room_service.get_member(room_id, caller_instance_id)
            if member is None or member.get("state") != "active":
                return _refusal(
                    "room_post",
                    TOKEN_NOT_A_MEMBER,
                    f"you are not an active member of room {room_id} — "
                    "posting is refused (fail-closed)",
                )
            # ── the §9 PER-TURN POST BUDGET (A-P6-1, BINDING; the M2
            # consume-on-success adjudication, A-P6-25): the CHECK
            # sits at the PRE-APPEND region — the append is the commit
            # point of the room log, so a post beyond the budget must
            # NEVER reach it (the same posture as the membership gate
            # above; A-P6-1's settled posture is unchanged). The
            # CHARGE, however, is applied only AFTER a successful
            # append (the consume site below the append): a post that
            # fails (closed / not-found / a fault) must not spend the
            # budget — the M2 fairness fix. The budget has exactly ONE
            # implementation (the E collapse): ``peek`` is the
            # READ-ONLY check and ``charge`` is the single consuming
            # path, both owned by the cap module — this body no longer
            # re-derives the arithmetic, so no caller can reintroduce
            # consume-on-check. The known race (ACCEPTABLE per
            # A-P6-25): the check is READ-ONLY, so two concurrent
            # posts of the SAME instance in the SAME turn can both
            # pass it before either is charged — a racy extra post can
            # slip through the check-to-charge window. The budget is a
            # soft §9 cost control, not an admission gate: the
            # overshoot costs one extra row, never an unbounded
            # stream. The counter is manager-level, per instance, and
            # resets at the turn boundary.
            post_cap = _post_cap(manager)
            if post_cap is not None:
                allowed, cap_detail = post_cap.peek(caller_instance_id)
                if not allowed:
                    logger.warning(
                        "room_post refused: the per-turn post budget is "
                        "spent (instance=%s room=%s budget=%s)",
                        caller_instance_id,
                        room_id,
                        cap_detail.get("max_posts_per_turn"),
                    )
                    return _refusal(
                        "room_post",
                        TOKEN_POST_CAP,
                        "you already posted "
                        f"{cap_detail.get('posts_this_turn')} message(s) this "
                        f"turn — the budget is "
                        f"{cap_detail.get('max_posts_per_turn')} posts per "
                        "member per turn (post a milestone, not a stream); "
                        "post again next turn",
                    )
            roster = await room_service.list_members(
                room_id, caller_instance_id=caller_instance_id, active_only=True,
                include_working_tags=resolve_working_tags_enabled(),
            )
            from daemon.services.room_delivery import resolve_room_targets
            tagged_names = list(tagged or [])
            addressed_names = list(addressed_to or [])

            # partition
            tagged_tag_tokens: list[str] = []
            tagged_name_tokens: list[str] = []
            addressed_tag_tokens: list[str] = []
            addressed_name_tokens: list[str] = []
            for t in tagged_names:
                if isinstance(t, str) and t.startswith("tag:"):
                    tagged_tag_tokens.append(t)
                else:
                    tagged_name_tokens.append(t)
            for t in addressed_names:
                if isinstance(t, str) and t.startswith("tag:"):
                    addressed_tag_tokens.append(t)
                else:
                    addressed_name_tokens.append(t)

            # kill-switch: any tag token and OFF => feature-disabled (short-circuits first)
            if (tagged_tag_tokens or addressed_tag_tokens) and not resolve_working_tags_enabled():
                return _refusal(
                    "room_post",
                    "feature-disabled",
                    "working tags are disabled",
                )

            # grammar validation for tag tokens
            from daemon.services.room_delivery import validate_tag_name as _vtn

            for t in tagged_tag_tokens + addressed_tag_tokens:
                name_part = t[len("tag:"):]
                if not _vtn(name_part):
                    return _refusal(
                        "room_post",
                        "invalid-tag",
                        "malformed tag token",
                    )

            # expand
            from daemon.services.room_delivery import expand_tag_tokens

            resolved_tag_members, tag_warnings_extra = expand_tag_tokens(
                roster, tagged_tag_tokens, kind="tag", author_instance_id=caller_instance_id
            )
            resolved_addr_tag_members, addr_warnings_extra = expand_tag_tokens(
                roster, addressed_tag_tokens, kind="addressed", author_instance_id=caller_instance_id
            )
            resolved_name_tags, name_tag_warnings = resolve_room_targets(
                roster, tagged_name_tokens, kind="tag"
            )
            resolved_name_addr, name_addr_warnings = resolve_room_targets(
                roster, addressed_name_tokens, kind="addressed"
            )

            # union by instance_id
            def _union(a, b):
                out = list(a)
                ids = {m.get("instance_id") for m in out}
                for m in b:
                    if m.get("instance_id") not in ids:
                        out.append(m)
                        ids.add(m.get("instance_id"))
                return out

            resolved_tags = _union(resolved_tag_members, resolved_name_tags)
            resolved_addressed = _union(resolved_addr_tag_members, resolved_name_addr)
            warnings: list[dict[str, str]] = (
                list(tag_warnings_extra) + list(addr_warnings_extra)
                + list(name_tag_warnings) + list(name_addr_warnings)
            )

            # bare tag tokens for intent column (grammar-valid, deduped, sorted)
            bare_tag_tokens = sorted(set(
                t[len("tag:"):] for t in (tagged_tag_tokens + addressed_tag_tokens)
            ))

            appended = None
            try:
                appended = await room_service.append_message(
                    room_id=room_id,
                    author_instance_id=caller_instance_id,
                    author_name=member["member_name"],
                    text_body=body,
                    tagged_members=[m["member_name"] for m in resolved_tags],
                    addressed_members=[m["member_name"] for m in resolved_addressed],
                    resolution_warnings=warnings,
                    tags=bare_tag_tokens if bare_tag_tokens else None,
                )
            except RoomClosedError:
                return _refusal(
                    "room_post",
                    TOKEN_ROOM_CLOSED,
                    f"room {room_id} is closed — posting is refused "
                    "(the capability row: closed = read-only)",
                )
            except RoomNotFoundError:
                return _refusal(
                    "room_post",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            # ── the §9 CHARGE (the M2 consume-on-success consume site,
            # A-P6-25): the append SUCCEEDED — only now is the slot
            # spent. Every failure path above (closed / not-found /
            # the catch-all) returned or raised BEFORE this site, so a
            # failed append leaves the budget untouched — the next
            # post keeps its full allowance. The charge is the cap's
            # SINGLE consuming path (the E collapse).
            if post_cap is not None:
                post_cap.charge(caller_instance_id)
            # Route the post (the delivery router). Typed error
            # surfacing: the router has no try/except of its own, so
            # the tool owns the boundary — a routing failure NEVER
            # loses the post (the row is already durable) and never
            # raises into the agent turn.
            routing: dict[str, Any] = {"tag_outcomes": [], "addressed_outcomes": []}
            delivery = _delivery_service(manager)
            if delivery is not None:
                try:
                    routing = await delivery.route_post(
                        room_id=room_id, post=appended
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "room_post routing failed (room=%s seq=%s): %r",
                        room_id, appended.get("seq"), exc,
                    )
                    # The EXCEPTION path mints the SAME closed token as
                    # the absent-router path (A-P5-16's follow-up): the
                    # delivery service was present but did NOT deliver,
                    # so the honest signal is the delivery-service token.
                    # A bare ``routing_error: true`` was indistinguishable
                    # from "the router is not there".
                    routing = {
                        "tag_outcomes": [],
                        "addressed_outcomes": [],
                        "routing_error": True,
                        "routing_reason": TOKEN_NO_DELIVERY_SERVICE,
                    }
            else:
                # NO ROUTER: the post LANDED (the append above is the
                # durable truth — P3's boot re-derivation recovers the
                # undelivered tagged rows) but the routing NEVER RAN.
                # The old shape reported routing_error=false, so the
                # agent could not tell "nobody to notify" from "the
                # router is not there". Refusing here would negate an
                # already-persisted row (dishonest the other way), so
                # the honest signal is the error flag + the reason
                # token (A-P5-16).
                routing = {
                    "tag_outcomes": [],
                    "addressed_outcomes": [],
                    "routing_error": True,
                    "routing_reason": TOKEN_NO_DELIVERY_SERVICE,
                }
            # The ADDITIVE delivery summary — what ACTUALLY happened to
            # each target, in the author's own words (delivered /
            # revived / bounced-with-options, plus a WARNING for a
            # route to a sleeping or gone seat). It is ONE added
            # top-level key: every key above stays byte-identical.
            # A router that never ran (or that failed) yields NO
            # summary — the routing_error / routing_reason keys keep
            # carrying that, and a summary there would be a lie.
            payload: dict[str, Any] = {
                "seq": appended.get("seq"),
                "room_id": room_id,
                "author": member["member_name"],
                "tagged": [m["member_name"] for m in resolved_tags],
                "addressed_to": [m["member_name"] for m in resolved_addressed],
                "warnings": warnings,
                "tag_outcomes": routing.get("tag_outcomes", []),
                "addressed_outcomes": routing.get("addressed_outcomes", []),
                "routing_error": bool(routing.get("routing_error")),
                "routing_reason": routing.get("routing_reason") or "",
            }
            delivery = _delivery_summary(
                routing,
                # The DEFAULT channel is SILENT (D-ARR-13): an
                # ``addressed_to`` target there is HELD for a manual
                # read — the author is told so in every route entry.
                # The ONE predicate, from the substrate leaf; an
                # ``@tag`` entry is untouched (contract §6).
                silent_channel=is_default_channel(room),
            )
            if delivery is not None:
                payload["delivery"] = delivery
            return json.dumps(payload, indent=2)
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_post failed")
            return _internal_error_refusal("room_post")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomReadInput)
    async def room_read(
        after_seq: int = 0,
        limit: int = ROOM_READ_DEFAULT_LIMIT,
        tag: str | None = None,
        room_id: str | None = None,
    ) -> str:
        """Read a chat-room's messages. Use tool_help("room_read") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_read", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_read")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_read",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        # ── the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2 — D-XR-9):
        # after the gate, after the service guard, BEFORE the first
        # service-handle touch in this body (an explicit id is
        # returned byte-for-byte; an omitted one resolves to the
        # caller's system Ari room — a convenience, never a grant).
        resolved_room_id, default_refusal = await _resolve_default_room_id(
            room_id, caller_agent_id, room_service
        )
        if default_refusal is not None:
            return _refusal(
                "room_read",
                TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                default_refusal,
            )
        room_id = resolved_room_id
        from daemon.services.joined_room_context import resolve_working_tags_enabled

        try:
            after = max(int(after_seq or 0), 0)
            window = int(limit or ROOM_READ_DEFAULT_LIMIT)
            if window <= 0:
                window = ROOM_READ_DEFAULT_LIMIT
            window = min(window, ROOM_READ_MAX_LIMIT)
            room = await room_service.get_room(room_id)
            if room is None:
                return _refusal(
                    "room_read",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            # tag filter handling
            if tag is not None:
                if not resolve_working_tags_enabled():
                    return _refusal(
                        "room_read", "feature-disabled", "working tags are disabled"
                    )
                from daemon.services.room_delivery import validate_tag_name
                if not validate_tag_name(tag):
                    return _refusal(
                        "room_read", "invalid-tag", "invalid tag name"
                    )
            from daemon.repositories.room.repository import RoomNotFoundError

            try:
                messages = await room_service.read_messages(
                    room_id,
                    caller_instance_id=caller_instance_id,
                    after_seq=after,
                    limit=window,
                    tag=tag,
                )
            except RoomNotFoundError:
                return _refusal(
                    "room_read",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} is not available to you (not a member, "
                    "or it was purged)",
                )
            # The read ACK: the read cursor advances to the highest
            # seq returned (that is what the cursor pair is FOR — the
            # re-derivation predicate is seq > max(read, delivered), so
            # an undelivered row still re-derives).
            if messages and tag is None:
                highest = max(int(m.get("seq") or 0) for m in messages)
                await room_service.advance_read_cursor(
                    room_id, caller_instance_id, highest
                )
            # ── the EPILOGUE try (N-2): the roster read is its OWN
            # failure domain. The messages were already read (and the
            # read ACK already advanced the cursor) — a roster fault
            # DEGRADES the answer (an empty roster + the marker), it
            # never discards them, and the success path and the
            # degradation path are SEPARATELY OBSERVABLE.
            roster: list[dict[str, Any]] = []
            roster_degraded = False
            try:
                roster = await room_service.list_members(
                    room_id,
                    caller_instance_id=caller_instance_id,
                    active_only=True,
                    include_working_tags=resolve_working_tags_enabled(),
                )
            except Exception as exc:  # noqa: BLE001 — degrade, never raise
                logger.warning(
                    "room_read: the roster read failed for room %s (%r) — "
                    "degraded (the messages are returned without it)",
                    room_id,
                    exc,
                )
                roster_degraded = True
            # ── the cursor echo is CLAMPED (N-9): the tool never
            # echoes a cursor beyond the room's latest seq (the HTTP
            # surface clamps the same way — "an unclamped cursor is
            # NEVER echoed"). The denormalized ``message_count`` IS the
            # latest seq (one append = one row = one seq).
            room_last_seq = int(room.get("message_count") or 0)
            last_returned = max(
                [int(m.get("seq") or 0) for m in messages] or [0]
            )
            next_after_seq = (
                last_returned
                if last_returned
                else min(after, room_last_seq)
            )
            # ── the ROSTER BOUND (D-ARR-5's consequence): the default
            # channel's roster is UNBOUNDED (the cap exemption), so the
            # render carries the most recent ROOM_READ_ROSTER_MAX_ROWS
            # rows plus the total — the truncation is OBSERVABLE
            # (``roster_truncated`` / ``roster_total``), never a silent
            # loss. A degraded roster read reports no total (``None``):
            # ``roster_degraded`` carries that truth, and a count of 0
            # would be a lie about the room.
            roster_rows, roster_truncated, roster_total = _bound_roster(roster)
            return json.dumps(
                {
                    "room_id": room_id,
                    "room_name": room.get("name"),
                    "state": room.get("state"),
                    "roster_degraded": roster_degraded,
                    "messages": [
                        {
                            "seq": m.get("seq"),
                            "author": m.get("author_name"),
                            "kind": m.get("kind"),
                            "text": m.get("text"),
                            "tagged": m.get("tagged_members") or [],
                            "addressed_to": m.get("addressed_members") or [],
                            "resolution_warnings": m.get("resolution_warnings") or [],
                            "tags": m.get("tags") or [],
                        }
                        for m in messages
                    ],
                    "roster": [_member_dict(m) for m in roster_rows],
                    "roster_truncated": roster_truncated,
                    "roster_total": None if roster_degraded else roster_total,
                    "next_after_seq": next_after_seq,
                },
                indent=2,
            )
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_read failed")
            return _internal_error_refusal("room_read")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomSetWorkingTagsInput)
    async def room_set_working_tags(
        tags: list[str], room_id: str | None = None
    ) -> str:
        """Set/replace your working tags. Use tool_help("room_set_working_tags") for details."""
        gate_refusal = _gate("room_set_working_tags", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_set_working_tags")
        if feature_refusal is not None:
            return feature_refusal
        # kill switch FIRST
        from daemon.services.joined_room_context import resolve_working_tags_enabled

        if not resolve_working_tags_enabled():
            return _refusal(
                "room_set_working_tags",
                "feature-disabled",
                "working tags are disabled",
            )
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_set_working_tags",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        # ── the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2 — D-XR-9):
        # after the gate, after the service guard, BEFORE the first
        # service-handle touch in this body (an explicit id is
        # returned byte-for-byte; an omitted one resolves to the
        # caller's system Ari room — a convenience, never a grant).
        resolved_room_id, default_refusal = await _resolve_default_room_id(
            room_id, caller_agent_id, room_service
        )
        if default_refusal is not None:
            return _refusal(
                "room_set_working_tags",
                TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                default_refusal,
            )
        room_id = resolved_room_id
        # tag validation (pure, before membership gate — T2.13)
        if not isinstance(tags, list):
            return _refusal("room_set_working_tags", "invalid-tag", "tags must be a list")
        # dedupe + validate each
        seen = set()
        validated: list[str] = []
        for t in tags:
            if not isinstance(t, str):
                return _refusal("room_set_working_tags", "invalid-tag", "tag must be a string")
            import re as _re

            if not _re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", t):
                return _refusal("room_set_working_tags", "invalid-tag", "invalid tag name")
            if len(t) > 32 or len(t) < 1:
                return _refusal("room_set_working_tags", "tag-too-long", "tag name too long")
            if t not in seen:
                seen.add(t)
                validated.append(t)
        if len(validated) > 8:
            return _refusal("room_set_working_tags", "too-many-tags", "too many tags")
        validated.sort()
        # membership gate — a DB FAULT is NOT a policy refusal. The
        # sibling probe (``room_post``) does not swallow either: an
        # unreadable membership row must not be answered to the agent
        # as "you are not a member" (a wrong POLICY statement). The
        # fault PROPAGATES to the verb's own backstop below, which logs
        # it and answers with the internal-error envelope (the census
        # pins EXACTLY ONE backstop per verb).
        member = await room_service.get_member(room_id, caller_instance_id)
        if not member or member.get("state") != "active":
            return _refusal(
                "room_set_working_tags",
                TOKEN_NOT_A_MEMBER,
                f"you are not an active member of room {room_id}",
            )
        try:
            await room_service.set_member_working_tags(
                room_id=room_id,
                instance_id=caller_instance_id,
                tags=validated,
                caller_instance_id=caller_instance_id,
                caller_agent_id=caller_agent_id,
            )
            member_name = member.get("member_name")
            return json.dumps(
                {
                    "room_id": room_id,
                    "member_name": member_name,
                    "instance_id": caller_instance_id,
                    "working_tags": validated,
                },
                indent=2,
            )
        except Exception:  # noqa: BLE001
            logger.exception("room_set_working_tags failed")
            return _internal_error_refusal("room_set_working_tags")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomTaskDecisionInput)
    async def room_task_decision(
        room_id: str,
        proposal_seq: int,
        decision: str,
        note: str = "",
    ) -> str:
        """Record your decision on a task proposal in a chat-room. Use tool_help("room_task_decision") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_task_decision", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_task_decision")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        delivery = _delivery_service(manager)
        # TWO services, TWO refusals: a daemon can carry the room
        # service and NOT the delivery (routing) service. The old
        # single check named the ROOM service for BOTH cases — the
        # message told the agent the wrong component was missing.
        if room_service is None:
            return _refusal(
                "room_task_decision",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        if delivery is None:
            return _refusal(
                "room_task_decision",
                TOKEN_NO_DELIVERY_SERVICE,
                "the chat-room delivery (routing) service is not "
                "available in this daemon",
            )
        if not (decision or "").strip():
            return _refusal(
                "room_task_decision",
                TOKEN_INVALID_INPUT,
                "the decision text is empty",
            )
        try:
            from daemon.repositories.room.repository import (
                RoomClosedError,
                RoomError,
                RoomNotFoundError,
            )

            room = await room_service.get_room(room_id)
            if room is None:
                return _refusal(
                    "room_task_decision",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): in a SYSTEM
            # room the decision authority is the TREE ROOT OF THE TARGET
            # MEMBER — the member the proposal is ABOUT — and only that
            # root may decide. Today the room owner IS the tree root, so
            # this restores the per-tree semantics exactly. The caller is
            # the DECIDER, never the target (C1): the target is a
            # terminal child that cannot call tools at all. The sentinel
            # is NOT an authority (it has no Instance row, so
            # get_tree_root_id returns None for it) and a non-member is
            # never a target, so nothing is granted beyond what the
            # target's tree root already governs. Normal rooms keep the
            # owner-equality gate verbatim.
            if is_global_system_room(room):
                # (1) the MEMBERSHIP check runs FIRST in a system room:
                # the authority resolution must READ the proposal row,
                # and in a system room the read predicate grants exactly
                # the ACTIVE members (the owner is the sentinel, so the
                # owner-ancestry conjunct grants nothing). A caller that
                # cannot read the room is refused `not-a-member` (R-W11)
                # — there is NO notice-only path for a non-member.
                member = await room_service.get_member(
                    room_id, caller_instance_id
                )
                if member is None or member.get("state") != "active":
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_A_MEMBER,
                        "you are not an active member of room "
                        f"{room_id}",
                    )
                # (2) the AUTHORITY — the target member's own tree root.
                authority_iid = await _system_room_decision_authority(
                    room_service,
                    room,
                    int(proposal_seq),
                    caller_instance_id,
                )
                if authority_iid != caller_instance_id:
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_OWNER,
                        "only the target member's own tree root can "
                        "decide a task proposal in the system room — "
                        "tasking is parent-decided",
                    )
            elif room.get("owner_instance_id") != caller_instance_id:
                return _refusal(
                    "room_task_decision",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can decide a task "
                    "proposal — tasking is parent-decided",
                )
            member = await room_service.get_member(room_id, caller_instance_id)
            if member is None or member.get("state") != "active":
                return _refusal(
                    "room_task_decision",
                    TOKEN_NOT_A_MEMBER,
                    f"you are not an active member of room {room_id}",
                )
            try:
                result = await delivery.record_task_decision(
                    room_id=room_id,
                    proposal_seq=int(proposal_seq),
                    decision=decision.strip(),
                    note=(note or "").strip(),
                    decider_instance_id=caller_instance_id,
                    decider_member_name=member["member_name"],
                )
            except RoomNotFoundError:
                return _refusal(
                    "room_task_decision",
                    TOKEN_NO_PROPOSAL,
                    f"no task proposal at seq {proposal_seq} in room {room_id}",
                )
            except RoomClosedError:
                # The room was CLOSED between the owner/member checks
                # and the append (a closed room refuses posts — the
                # repository's forward-only transition). This became
                # REACHABLE when room_close landed (A-P6-30). The
                # generic RoomError branch below would answer
                # ``duplicate-decision`` ("a decision for this proposal
                # is already recorded") — which is FALSE here: the
                # proposal was never decided, the ROOM is closed. The
                # EXISTING room-closed token is the honest member of
                # the closed vocabulary (room_close and room_post
                # already mint it) — NO new token, no vocabulary
                # growth, and the agent can tell the two conditions
                # apart.
                return _refusal(
                    "room_task_decision",
                    TOKEN_ROOM_CLOSED,
                    f"room {room_id} is closed — a closed room is "
                    "read-only, so no decision can be recorded on it",
                )
            except RoomError as exc:
                # PB-F1: the repository raises RoomError with the
                # IntegrityError EMBEDDED (the dedup-UNIQUE refusal —
                # constraint name + DETAIL key values). That detail is
                # server-side only: a static typed refusal below, the
                # raw text to the server log (never the payload).
                logger.warning(
                    "room_task_decision refused: room=%s seq=%s: %s",
                    room_id,
                    proposal_seq,
                    exc,
                )
                return _refusal(
                    "room_task_decision",
                    TOKEN_DUPLICATE_DECISION,
                    "a decision for this proposal is already recorded "
                    "(one decision per proposal, per member — the "
                    "dedup rule); the room log is unchanged",
                )
            return json.dumps({"recorded": True, **result}, indent=2)
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_task_decision failed")
            return _internal_error_refusal("room_task_decision")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomCloseInput)
    async def room_close(room_id: str) -> str:
        """Close a chat-room you own. Use tool_help("room_close") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_close", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_close")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_close",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        try:
            from daemon.repositories.room.repository import (
                RoomClosedError,
                RoomNotFoundError,
                RoomNotOwnerError,
            )

            room = await room_service.get_room(room_id)
            if room is None:
                # A PURGED room is NONEXISTENT (R2) — the same
                # not-found refusal the other verbs mint.
                return _refusal(
                    "room_close",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            # ── the OWNER GATE (architecture §3/§5: "close = parent
            # tool only"). The room's OWNER is the parent that opened
            # it. Fail-closed: a member that does not own the room
            # cannot close it.
            if room.get("owner_instance_id") != caller_instance_id:
                return _refusal(
                    "room_close",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can close a "
                    "chat-room — close is parent-only",
                )
            # ── the MEMBERSHIP GATE beneath the owner check (the house
            # posture — every write is preceded by an explicit ACTIVE
            # membership resolution).
            member = await room_service.get_member(room_id, caller_instance_id)
            if member is None or member.get("state") != "active":
                return _refusal(
                    "room_close",
                    TOKEN_NOT_A_MEMBER,
                    f"you are not an active member of room {room_id}",
                )
            try:
                closed = await room_service.close_room(
                    room_id=room_id,
                    owner_instance_id=caller_instance_id,
                )
            except RoomNotFoundError:
                return _refusal(
                    "room_close",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {room_id} does not exist (absent or purged)",
                )
            except RoomNotOwnerError:
                # The repository re-checks the ownership predicate (the
                # DB layer) — a concurrent owner change lands here.
                return _refusal(
                    "room_close",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can close a "
                    "chat-room — close is parent-only",
                )
            except RoomClosedError:
                # The transition is FORWARD-ONLY (active → closed): a
                # room that is already closed is not re-closable.
                return _refusal(
                    "room_close",
                    TOKEN_ROOM_CLOSED,
                    f"room {room_id} is already closed — a closed room "
                    "is read-only",
                )
            return json.dumps(
                {
                    "room_id": room_id,
                    "name": closed.get("name"),
                    "state": closed.get("state"),
                    "closed_at": closed.get("closed_at"),
                    "hint": (
                        "a closed room is read-only (posts are refused); "
                        "the room is purged from the database 14 days "
                        "after the close"
                    ),
                },
                indent=2,
            )
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_close failed")
            return _internal_error_refusal("room_close")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomRejoinInput)
    async def room_rejoin(room_id: str | None = None) -> str:
        """Rejoin a room you belong to and re-acquire a lost seat. Use tool_help("room_rejoin") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_rejoin", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_rejoin")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_rejoin",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        # ── the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2 — D-XR-9):
        # after the gate, after the service guard, BEFORE the rejoin
        # admission. An explicit id is returned byte-for-byte; an
        # omitted one resolves to the caller's system Ari room — a
        # CONVENIENCE, never a grant (the resolved id still faces the
        # unchanged rejoin admission, which refuses a non-member).
        resolved_room_id, default_refusal = await _resolve_default_room_id(
            room_id, caller_agent_id, room_service
        )
        if default_refusal is not None:
            return _refusal(
                "room_rejoin",
                TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                default_refusal,
            )
        try:
            from daemon.repositories.room.membership import (
                RoomJoinCrossTreeError,
                RoomJoinError,
                RoomJoinMemberCapError,
                RoomJoinRoomCapError,
                RoomJoinRoomStateError,
                RoomJoinUnknownRoomError,
            )
            from daemon.repositories.room.repository import (
                MemberNameCollisionError,
            )

            # The room's scope anchor — the caller's OWN tree root
            # (resolved OFF-LOOP; the same seam the other verbs use).
            tree_root = await asyncio.to_thread(
                _tree_root_id, manager, caller_instance_id
            )
            try:
                result = await room_service.rejoin_room(
                    room_id=resolved_room_id,
                    instance_id=caller_instance_id,
                    joiner_tree_root=tree_root,
                    agent_id=caller_agent_id,
                )
            except RoomJoinUnknownRoomError:
                return _refusal(
                    "room_rejoin",
                    TOKEN_ROOM_NOT_FOUND,
                    f"room {resolved_room_id} does not exist (absent or "
                    "purged) — a purged room is nonexistent",
                )
            except RoomJoinRoomStateError:
                return _refusal(
                    "room_rejoin",
                    TOKEN_ROOM_CLOSED,
                    f"room {resolved_room_id} is closed — a closed room "
                    "is read-only, so no seat can be re-acquired on it",
                )
            except RoomJoinCrossTreeError:
                return _refusal(
                    "room_rejoin",
                    TOKEN_CROSS_TREE,
                    f"room {resolved_room_id} is scoped to another tree — "
                    "a room is tree-scoped, so a joiner from a different "
                    "tree can never take a seat",
                )
            except RoomJoinMemberCapError:
                # The TRUTH after the Ari-room rebuild (D-ARR-5): the
                # stalest-idle-seat eviction is no longer part of the
                # re-assert's remedy chain, and the DEFAULT channel is
                # cap-exempt (every live Ari holds a seat). A TOPIC
                # room at the cap frees when dead seats are reclaimed
                # or a member leaves.
                return _refusal(
                    "room_rejoin",
                    TOKEN_MEMBER_CAP,
                    f"room {resolved_room_id} is at the member cap (16, "
                    "owner included) — a topic room's cap frees when "
                    "dead seats are reclaimed or a member leaves; retry "
                    "later (the default channel has no member cap: every "
                    "live Ari holds a seat there)",
                )
            except RoomJoinRoomCapError:
                return _refusal(
                    "room_rejoin",
                    TOKEN_ROOM_CAP,
                    "this tree is at or near the active-room cap — close "
                    "a room before re-acquiring a seat",
                )
            except MemberNameCollisionError:
                # The per-room naming-registry backstop — a DISTINCT
                # fault, and a DUAL-FAMILY subclass (RoomError AND
                # RoomJoinError): it MUST precede the base arm below or
                # the base arm would swallow it and mis-report a
                # collision as ``not-a-member``.
                return _refusal(
                    "room_rejoin",
                    TOKEN_MEMBER_NAME_COLLISION,
                    f"the room's per-room naming registry refused the "
                    f"name in room {resolved_room_id} (a member-name "
                    "collision) — retry the rejoin",
                )
            except RoomJoinError:
                # The no-row refusal (RoomJoinNotAMemberError, raised
                # by the real service — a RoomJoinError SUBCLASS, so
                # the base arm is the catch site; no import of that
                # class is needed) and any remaining base-family
                # refusal: the caller has NO membership row in this
                # room. Rejoin restores the caller's OWN already-
                # granted (LEFT) seat; it never grants one (membership
                # is granted at spawn) — so a non-member is refused,
                # not admitted.
                return _refusal(
                    "room_rejoin",
                    TOKEN_NOT_A_MEMBER,
                    f"you have no membership row in room "
                    f"{resolved_room_id} — rejoin restores your own "
                    "lost (LEFT) seat, it never grants one (membership "
                    "is granted at spawn)",
                )
            return json.dumps(
                {
                    "room_id": resolved_room_id,
                    "member_name": result.get("member_name"),
                    "state": "active",
                    "rejoined": bool(result.get("rejoined")),
                },
                indent=2,
            )
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_rejoin failed")
            return _internal_error_refusal("room_rejoin")

    @register_tool_category(ROOM_CATEGORY_KEY)
    @tool(args_schema=RoomJoinInput)
    async def room_join(channel: str | None = None, member_name: str = "") -> str:
        """Register for a channel — the default channel (silent), or a named one (joined, or created). Use tool_help("room_join") for details."""
        # ── the layer-2 gate: FIRST logic in the body (the ONE
        # shared helper — the verbs delegate here, H1).
        gate_refusal = _gate("room_join", caller_agent_id, caller_instance_id)
        if gate_refusal is not None:
            return gate_refusal
        # ── the room FEATURE switch (D-ARR-6): the SECOND logic — a pure
        # env read, before any service handle. The tool STAYS granted;
        # the body refuses.
        feature_refusal = _feature_disabled_refusal("room_join")
        if feature_refusal is not None:
            return feature_refusal
        room_service = _room_service(manager)
        if room_service is None:
            return _refusal(
                "room_join",
                TOKEN_NO_ROOM_SERVICE,
                "the chat-room service is not available in this daemon",
            )
        # ── the OPTIONAL channel (the ``_resolve_default_room_id``
        # discipline, D-XR-9): the resolution runs AFTER the gate and
        # the service guard and BEFORE the first service-handle touch.
        # The reserved name (case-insensitive) IS the default channel
        # — so no agent can ever CREATE a room named 'ari-room' (the
        # shadow-room fence, contract §7: the name routes to the ONE
        # global room, never to a birth).
        wanted = channel.strip() if isinstance(channel, str) else ""
        wants_default = not wanted or wanted.lower() == DEFAULT_CHANNEL_NAME
        wanted_name = (member_name or "").strip() or None
        try:
            from daemon.repositories.room.membership import (
                ROOM_MAX_ACTIVE_ROOMS_PER_TREE,
                RoomGrantNotEligibleError,
                RoomJoinCrossTreeError,
                RoomJoinError,
                RoomJoinMemberCapError,
                RoomJoinRoomCapError,
                RoomJoinRoomStateError,
                RoomJoinUnknownRoomError,
            )
            from daemon.repositories.room.repository import (
                MemberNameCollisionError,
            )
            from daemon.repositories.event.models import EventKind

            if wants_default:
                # ══ THE DEFAULT CHANNEL — the GRANT path (D-ARR-2) ══════
                # The caller must be an Ari: the id resolved through the
                # registry ladder first (a DB-free refusal). The grant's
                # OWN guard then reads the agent id from the INSTANCE ROW
                # (M1 — never a claim), so a non-Ari row is refused
                # `RoomGrantNotEligibleError` even past this check.
                resolved_agent = _resolve_agent_id(caller_agent_id)
                if resolved_agent not in ARI_ROOM_JOIN_AGENT_IDS:
                    return _refusal(
                        "room_join",
                        TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                        "the default channel is the system Ari channel — it "
                        "is available to Ari agents only (a NAMED channel is "
                        "how every other agent registers)",
                    )
            # The caller's scope anchor — resolved OFF-LOOP (the same seam
            # the other verbs use). Fail-closed below when it is unknown.
            tree_root = await asyncio.to_thread(
                _tree_root_id, manager, caller_instance_id
            )
            if wants_default:
                if not tree_root:
                    return _refusal(
                        "room_join",
                        TOKEN_CROSS_TREE,
                        "your own tree root could not be resolved — the "
                        "default channel waives tree scoping, not root "
                        "resolution (fail-closed)",
                    )
                # The SCOPE-KEYED lookup (D-XR-15): a legacy per-tree
                # ari_room row can never be adopted as the default.
                room = await asyncio.to_thread(
                    room_service._repo.find_active_system_room_by_kind,
                    SYSTEM_ROOM_KIND_ARI,
                )
                if room is None:
                    return _refusal(
                        "room_join",
                        TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                        "the default channel is not materialized yet (it "
                        "materializes on the first Ari spawn) — retry later",
                    )
                default_room_id = str(room.get("room_id") or "")
                granted = await room_service.grant_room_seat(
                    room_id=default_room_id,
                    instance_id=caller_instance_id,
                    joiner_tree_root=tree_root,
                    agent_id=resolved_agent,
                    base_name=wanted_name,
                )
                return json.dumps(
                    {
                        "room_id": default_room_id,
                        "channel": room.get("name"),
                        "default_channel": True,
                        "member_name": granted.get("member_name"),
                        "state": "active",
                        # Which one happened (M1's three states): a seat
                        # INSERTED (granted), a LEFT seat REACTIVATED
                        # (rejoined), or an idempotent no-op (neither).
                        "granted": bool(granted.get("granted")),
                        "rejoined": bool(granted.get("rejoined")),
                        "created": False,
                        "silent": True,
                        "hint": (
                            "the default channel is SILENT by construction — "
                            "nothing in it nudges you; read it with room_read, "
                            "and an @tag is what interrupts"
                        ),
                    },
                    indent=2,
                )

            # ══ A NAMED CHANNEL — resolve in the caller's OWN tree ═══════
            # The name bound FIRST (A-P5-17, fail-closed BEFORE any DB
            # touch beyond the scope anchor): a channel is born with this
            # name, and an illegal name must never become a room.
            if not _is_valid_room_name(wanted):
                logger.warning(
                    "room_join refused: the channel name is outside the bound "
                    "(max %s chars, charset %s)",
                    ROOM_NAME_MAX_CHARS,
                    ROOM_NAME_PATTERN,
                )
                return _refusal(
                    "room_join",
                    TOKEN_INVALID_ROOM_NAME,
                    "the channel name must be 1-"
                    f"{ROOM_NAME_MAX_CHARS} characters of letters, digits, "
                    "spaces, dots, dashes or underscores, and it must start "
                    "with a letter or a digit — pick a short team name "
                    "(e.g. 'scene-3 build')",
                )
            if not tree_root:
                return _refusal(
                    "room_join",
                    TOKEN_INVALID_INPUT,
                    "the caller's tree root could not be resolved — the "
                    "channel scope is unknown (fail-closed)",
                )
            # Resolve an ACTIVE, NON-SYSTEM room with that name whose
            # tree_root_id IS the caller's tree root (the room's scope
            # anchor must equal it — the join predicate's own scope key).
            # A system room (any kind) is never resolvable here, and a
            # CLOSED room of that name is "not found" to this verb: a
            # channel is its ACTIVE life (closed = read-only, purged 14
            # days later); the create below opens a NEW channel.
            tree_rooms = await room_service.list_rooms_for_tree(tree_root)
            existing = next(
                (
                    row
                    for row in tree_rooms or []
                    if row.get("name") == wanted
                    and row.get("state") == "active"
                    and row.get("system_kind") is None
                    and row.get("tree_root_id") == tree_root
                ),
                None,
            )
            if existing is None:
                # ── CREATE it (the Emperor's "create new if that channel
                # not exist"): tree-scoped to the caller, the caller is
                # the OWNER-member seeded in the SAME transaction (so the
                # creator IS a member). ``system_kind`` is NEVER written
                # here — the agent surface cannot mint a system room
                # (the shadow-room fence); the service's own default
                # (NULL) is what the row gets. The SSE ``room_created``
                # lifecycle broadcast is the service's — the same
                # producer every other create uses.
                created = await room_service.create_room(
                    name=wanted,
                    tree_root_id=tree_root,
                    owner_instance_id=caller_instance_id,
                    owner_member_name=wanted_name or caller_agent_id or "owner",
                    owner_agent_id=caller_agent_id,
                )
                room = created.get("room") or {}
                owner_member = created.get("owner_member") or {}
                new_room_id = str(room.get("room_id") or "")
                # ── the CREATE is AUDITED (contract §5 / mutant M10): a
                # durable ``room_join``-family Event on the creator's
                # stream carrying ``created_channel: true`` — the SAME
                # content-free shape the other room events use (ids + the
                # per-room name; the channel NAME is the created fact).
                # Best-effort AFTER the durable create: a failed emit is
                # logged and reported, never a refusal (the channel exists
                # — an error envelope here would be a lie about it).
                audit: dict[str, Any] = {"recorded": True}
                try:
                    await room_service.emit_room_event(
                        caller_instance_id,
                        EventKind.ROOM_JOIN.value,
                        {
                            "room_id": new_room_id,
                            "instance_id": caller_instance_id,
                            "member_name": str(owner_member.get("member_name") or ""),
                            "created_channel": True,
                            "room_name": wanted,
                        },
                    )
                except Exception as exc:  # noqa: BLE001 — the create is durable; report the gap
                    logger.warning(
                        "room_join create-audit emit failed (room=%s): %r",
                        new_room_id,
                        exc,
                    )
                    audit = {"recorded": False}
                return json.dumps(
                    {
                        "room_id": new_room_id,
                        "channel": room.get("name"),
                        "default_channel": False,
                        "member_name": owner_member.get("member_name"),
                        "state": room.get("state"),
                        "role": owner_member.get("role"),
                        "created": True,
                        "granted": False,
                        "rejoined": False,
                        "silent": False,
                        "audit": audit,
                        "hint": (
                            "you registered for a NEW channel and own it — "
                            "teammates register with room_join(channel=<name>) "
                            "or spawn with join_room=<room_id>"
                        ),
                    },
                    indent=2,
                )
            # ── JOIN it — the ordinary admission (validate_room_join +
            # join_room, the cap included). Three pre-states, so the
            # write never hits the membership PK: an ACTIVE seat is
            # already the registration (no write); a LEFT seat is
            # RESTORED through the explicit rejoin (the same admission
            # predicate runs inside it); no row → the join.
            existing_room_id = str(existing.get("room_id") or "")
            mine = await room_service.get_member(existing_room_id, caller_instance_id)
            if mine is not None and mine.get("state") == "active":
                return json.dumps(
                    {
                        "room_id": existing_room_id,
                        "channel": existing.get("name"),
                        "default_channel": False,
                        "member_name": mine.get("member_name"),
                        "state": "active",
                        "role": mine.get("role"),
                        "created": False,
                        "granted": False,
                        "rejoined": False,
                        "already_registered": True,
                        "silent": False,
                        "audit": {"recorded": True},
                        "hint": "you were already registered for this channel — nothing changed",
                    },
                    indent=2,
                )
            base_name = wanted_name or caller_agent_id or None
            if mine is not None:
                joined = await room_service.rejoin_room(
                    room_id=existing_room_id,
                    instance_id=caller_instance_id,
                    joiner_tree_root=tree_root,
                    agent_id=caller_agent_id,
                    base_name=base_name,
                )
                rejoined = True
            else:
                await room_service.validate_room_join(
                    room_id=existing_room_id,
                    joiner_tree_root=tree_root,
                    agent_id=caller_agent_id,
                )
                joined = await room_service.join_room(
                    room_id=existing_room_id,
                    instance_id=caller_instance_id,
                    base_name=base_name or "member",
                    role="child",
                    agent_id=caller_agent_id,
                )
                rejoined = False
            return json.dumps(
                {
                    "room_id": existing_room_id,
                    "channel": existing.get("name"),
                    "default_channel": False,
                    "member_name": joined.get("member_name"),
                    "state": "active",
                    "role": joined.get("role"),
                    "created": False,
                    "granted": False,
                    "rejoined": bool(rejoined),
                    "already_registered": False,
                    "silent": False,
                    "audit": {"recorded": True},
                    "hint": (
                        "you registered for an existing channel — post "
                        "milestones with room_post, read it with room_read"
                    ),
                },
                indent=2,
            )
        except RoomGrantNotEligibleError:
            # The grant's ROW guard (M1): the caller's instance row is
            # absent or its agent_id is not an Ari — the default channel
            # is an Ari channel (the tool-level token carries the truth
            # to the agent; D-ARR-2 / the nest-room Q2.5 ruling).
            return _refusal(
                "room_join",
                TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                "the default channel is an Ari channel — only an Ari "
                "instance may hold a seat there (the agent id is read "
                "from your instance row, never from a claim)",
            )
        except RoomJoinUnknownRoomError:
            return _refusal(
                "room_join",
                TOKEN_ROOM_NOT_FOUND,
                "the channel could not be resolved (absent or purged) — "
                "a purged channel is nonexistent",
            )
        except RoomJoinRoomStateError:
            return _refusal(
                "room_join",
                TOKEN_ROOM_CLOSED,
                "the channel is closed — a closed channel is read-only "
                "and admits no seat",
            )
        except RoomJoinCrossTreeError:
            return _refusal(
                "room_join",
                TOKEN_CROSS_TREE,
                "the channel is scoped to another tree, or your own tree "
                "root could not be resolved — a channel is tree-scoped, so "
                "a joiner from a different tree can never take a seat "
                "(fail-closed)",
            )
        except RoomJoinMemberCapError:
            return _refusal(
                "room_join",
                TOKEN_MEMBER_CAP,
                "the channel is at the member cap (16, owner included) — "
                "it frees when dead seats are reclaimed or a member "
                "leaves; retry later",
            )
        except RoomJoinRoomCapError:
            return _refusal(
                "room_join",
                TOKEN_ROOM_CAP,
                "this tree is at or near the active-room cap "
                f"(ROOM_MAX_ACTIVE_ROOMS_PER_TREE="
                f"{ROOM_MAX_ACTIVE_ROOMS_PER_TREE}) — close a channel "
                "before opening another",
            )
        except MemberNameCollisionError:
            # The per-room naming-registry backstop — a DUAL-FAMILY
            # subclass (RoomError AND RoomJoinError): it MUST precede
            # the base arm below or the base arm would mis-report a
            # collision as ``not-a-member``.
            return _refusal(
                "room_join",
                TOKEN_MEMBER_NAME_COLLISION,
                "the channel's per-room naming registry refused the name "
                "(a member-name collision) — retry the join",
            )
        except RoomJoinError:
            # The remaining base-family admission refusals (the catch
            # site the five pinned refusals all share): no seat was taken.
            return _refusal(
                "room_join",
                TOKEN_NOT_A_MEMBER,
                "the channel's admission refused the registration — no "
                "seat was taken; retry later",
            )
        except Exception:  # noqa: BLE001 — house pattern: error string, never raise
            logger.exception("room_join failed")
            return _internal_error_refusal("room_join")

    room_create._full_doc_ = _build_full_doc("room_create")
    room_post._full_doc_ = _build_full_doc("room_post")
    room_read._full_doc_ = _build_full_doc("room_read")
    room_task_decision._full_doc_ = _build_full_doc("room_task_decision")
    room_close._full_doc_ = _build_full_doc("room_close")
    room_set_working_tags._full_doc_ = _build_full_doc("room_set_working_tags")
    room_rejoin._full_doc_ = _build_full_doc("room_rejoin")
    room_join._full_doc_ = _build_full_doc("room_join")

    return [
        room_create,
        room_post,
        room_read,
        room_task_decision,
        room_close,
        room_set_working_tags,
        room_rejoin,
        room_join,
    ]


def _build_full_doc(label: str) -> str:
    """The tool's full documentation (tool_help surface).

    Carries the working rules (the guidelines text, in the agent-facing
    voice) and the access posture.
    """
    return (
        f"{label} — one verb of the agent group-chat room surface "
        "(the ``room`` privileged category).\n\n"
        "Working rules\n"
        "-------------\n"
        "Report MILESTONES, not a stream of consciousness. One post per "
        "milestone; the injected digest carries the recent ones and the "
        "full history stays behind room_read.\n"
        "@name INTERRUPTS a member (they stop what they are doing) — "
        "use it when the work genuinely needs them now; a seat that "
        "just finished a turn is revived, a gone seat answers with a "
        "notice.\n"
        "to: name ROUTES to a member (they see it in their next digest) "
        "and never interrupts and never wakes.\n"
        "Address teammates by their ROOM NAME — the roster (and your "
        "own name) arrive in the joined-room system-message block.\n\n"
        "The default channel\n"
        "-------------------\n"
        "The DEFAULT channel ('ari-room') is SILENT by construction: "
        "nothing in it nudges you and it never appears in your digest. "
        "Register for it with room_join (no channel), read it with "
        "room_read when you want it, and remember an @tag is the one "
        "thing that still interrupts there (a to: is held for a manual "
        "read). A named channel you join (or create) behaves like any "
        "team channel.\n\n"
        "Access\n"
        "------\n"
        "The category is PRIVILEGED (entry #23) — opt-in via an explicit "
        "tools.allow entry — AND every call is gated on ROOM MEMBERSHIP: "
        "a non-member is refused BEFORE any write (fail-closed).\n"
        "room_join is the registration act: the default channel grants "
        "an Ari its seat; a named channel is joined, or created in your "
        "tree when it does not exist (the create is audited).\n"
        "room_rejoin restores YOUR OWN existing seat only — a caller "
        "with no membership row is refused not-a-member (room_join is "
        "the verb that grants).\n"
        "room_close is OWNER-only (close = parent tool only): a closed "
        "room is read-only and is purged 14 days after the close.\n"
    )
