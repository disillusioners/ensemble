"""Room delivery router — the P3 delivery machinery.

Implements the TOTAL 10-state lane map (architecture §4.1 / decisions
D-S4), the R1 addressing predicate (§4.4), the Ruling-A proposal
machinery (§7), and the §10 boot delivery wiring.

The router is PURE machinery: it does NOT mint work (no room verb mints
work — D-S6). It reads instance status, applies the lane map, and mints
durable proposal rows for the seats that CANNOT be woken — and it DOES
wake a SLEEPING seat (the 2026-12-21 truthfulness ruling: an ``@`` to a
seat whose last turn ended inside the revive window must REACH the seat,
not bounce). All DB I/O goes through the room repository / service
(engine-passed, off-loop); all instance-lifecycle calls go through the
manager facade.

Lane map (total over the 10-member ``InstanceStatus`` enum):

  terminal {completed, error, terminated, failed}  → (c) CLASSIFY: a SLEEPING
                                                       seat (terminal + a last
                                                       turn inside the revive
                                                       window) is REVIVED and
                                                       the row is delivered to
                                                       it; a GONE seat keeps
                                                       today's bounce (parent
                                                       proposal)
  paused                                            → (d) park + audit
  running                                           → (a) injection (DEFECT-A
                                                       guard; race → retry →
                                                       deferred_cursor)
  idle, queued, waiting, waiting_children            → (b) enqueue-family under
                                                       the status CAS

Addressing (§4.4) is ORTHOGONAL and non-escalating: tagged members get
the lanes above; addressed-to (not also tagged) members get the ROUTE
lane — a ``to:`` NEVER wakes anybody and NEVER mints a proposal row (the
Emperor's 2026-12-21 ruling: a route is NOT an error — it is HELD for
the addressee and REPORTED with the addressee's state + age); left →
skip+warning.

THE TWO TRUTHS THIS ROUTER NOW TELLS
-------------------------------------
* an ``@`` (an interrupt) REACHES a sleeping seat: the seat is woken and
  the row is delivered to it (the delivered cursor advances, so the
  completion gate never re-derives the row and the wake cannot loop);
* a ``to:`` (a route) reaches NOTHING by itself: it is held, and the
  author is told WHO the route was for and what state that seat is in.

Both facts are ONE read: the seat's liveness (``status`` + the age of
its last turn + the supersession flag) — see
``daemon/services/room_revive.py`` (the POLICY: the window, the budget,
the kill-switch, the classifier) and
``RoomChatService.get_instance_liveness`` (the durable read).

This module is the service the P5 room tools call; it is also the
boot-delivery entry point and — since the Ari-room rebuild (D-ARR-8) —
the SYSTEM-PRODUCER delivery seam
(:meth:`RoomDeliveryService.deliver_system_tagged_post`): the ONE way a
producer that holds no seat (the futurer sweep's sentinel author) gets
its ``@tag`` to INTERRUPT the tagged live seat through the SAME lane
machinery a hand-written ``@name`` post uses.

THE ROOM FEATURE SWITCH (D-ARR-6, ``ENSEMBLE_ROOM_FEATURE_ENABLED``):
with the feature OFF the router WAKES NOBODY — :meth:`route_post`
answers the standard summary with a ``feature-disabled`` warning, the
boot pass routes nothing and the completion gate's re-attempt defers.
The switch is read at CALL TIME (``daemon.services.room_feature``) and
it never narrows a grant: the room tools stay built, their BODIES refuse.

Why one module this large: the H1/H2 seam split
(``_terminal_outcome`` / ``_park_paused`` / ``_reroute_after_cas_miss``
/ ``_deliver_after_cas_success``) plus the breadth of the total 10-state
lane map keep it monolithic for now — within the house 1000-3000 band,
so no split is owed yet.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Literal, Sequence

from sqlalchemy.engine import Engine

from daemon.repositories.event.models import EventKind
from daemon.repositories.instance.models import InstanceStatus
from daemon.repositories.room.membership import RoomJoinError
from daemon.repositories.room.models import (
    NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    RoomMessageKind,
    is_global_system_room,
    is_reclaimable_instance_status,
)
from daemon.repositories.room.repository import (
    RoomNotFoundError,
    RoomRepository,
)
from daemon.repositories.room.service import RoomChatService
from daemon.services.event_registry import record as _event_registry_record
from daemon.services.room_feature import (
    is_default_channel,
    resolve_room_feature_enabled,
)
from daemon.services.room_revive import (
    LIVENESS_GONE,
    LIVENESS_LIVE,
    LIVENESS_SLEEPING,
    OUTCOME_BOUNCED,
    OUTCOME_REVIVED,
    OUTCOME_ROUTED,
    REASON_REVIVE_BUDGET,
    REASON_REVIVE_DISABLED,
    REASON_REVIVE_NO_AGE,
    REASON_REVIVE_SUPERSEDED,
    REASON_ROUTE_HELD,
    ReviveBudget,
    classify_member,
    resolve_room_revive_enabled,
)

if TYPE_CHECKING:
    from ..manager import InstanceManager

logger = logging.getLogger(__name__)

__all__ = [
    "BOUNCE_OPTIONS",
    "LANE_B_CAS_ALLOWED",
    "REASON_REVIVE_FAILED",
    "RESOLUTION_WARNING_UNRESOLVABLE",
    "ROUTING_WARNING_AUTHOR_NOT_A_MEMBER",
    "ROUTING_WARNING_FEATURE_DISABLED",
    "ROUTING_WARNING_GRANT_REFUSED",
    "ROUTING_WARNING_KIND_POST",
    "ROUTING_WARNING_KIND_ROOM",
    "ROUTING_WARNING_NO_AUTHOR",
    "ROUTING_WARNING_ROOM_NOT_FOUND",
    "ROUTING_WARNING_ROUTING_FAILED",
    "ROUTING_WARNING_TARGET_DEAD",
    "ROUTING_WARNING_TARGET_UNROUTABLE",
    "RoomDeliveryService",
    "TAG_NAME_MAX_CHARS",
    "TAG_NAME_PATTERN",
    "expand_tag_tokens",
    "resolve_room_targets",
    "validate_tag_name",
]

# The derived CAS set for lane (b): non-terminal − {running, paused}.
# Derived STRUCTURALLY from the enum (never from ALIVE_INSTANCE_STATUSES,
# which omits ``waiting``). Membership-pinned against future enum
# additions by the totality pin in test_room_models_and_migration.py.
LANE_B_CAS_ALLOWED: frozenset[str] = NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS - {
    "running",
    "paused",
}

# Dedup probe cap: rows beyond the cap fall through to the
# UNIQUE(source_message_id, trigger, member) backstop — the probe is
# an optimization, not the guarantee.
_DEDUP_PROBE_LIMIT = 10000
# Bounded race-retry attempts for the mid-turn injection window.
_INJECTION_MAX_ATTEMPTS = 2
# Parent notice cap differs from the member excerpt cap by policy.
_PARENT_NOTICE_MAX_CHARS = 400
# Member excerpt cap (proposal text bodies + notice excerpts).
_EXCERPT_MAX_CHARS = 120
# Trigger values feed the dedup UNIQUE(source_message_id, trigger,
# member) key — never free-text.
#:
# ⚠️ The ADDRESSED trigger ("addressed_terminal") is GONE: the 2026-12-21
# truthfulness ruling removed the addressed lane's proposal mint (a
# `to:` route is HELD, never bounced), so the router mints ONE trigger
# only — the tagged terminal branch's.
_TRIGGER_TAG_TERMINAL = "tag_terminal"
# P5: the parent-decision row's trigger. A decision row points at the
# PROPOSAL row (``source_message_id`` = the proposal's own id), so its
# (source_message_id, trigger, member) triple never collides with the
# proposal's own (post_id, "tag_terminal", member) triple — the UNIQUE
# backstop therefore allows exactly ONE decision per (proposal, member).
_TRIGGER_DECISION = "decision"

#: The resolution-warning reason vocabulary (A-P3-16). A closed set:
#: every warning the resolver can mint names one of these.
RESOLUTION_WARNING_UNRESOLVABLE = "unresolvable"

#: The ROUTER-warning KIND vocabulary (closed). Every warning the
#: router mints OUTSIDE the resolver names one of these; the
#: resolver's own kinds are ``"tag"`` / ``"addressed"`` (the
#: ``kind`` argument of :func:`resolve_room_targets`).
ROUTING_WARNING_KIND_ROOM = "room"
ROUTING_WARNING_KIND_POST = "post"

#: The ROUTER-warning REASON vocabulary (closed).
ROUTING_WARNING_ROOM_NOT_FOUND = "room-not-found"
ROUTING_WARNING_NO_AUTHOR = "no-author"
#: The room FEATURE is switched off (``ENSEMBLE_ROOM_FEATURE_ENABLED``,
#: D-ARR-6): the router woke nobody and the row stays durable above
#: the cursors. Minted by :meth:`RoomDeliveryService.route_post`, the
#: boot pass and the system-producer seam alike.
ROUTING_WARNING_FEATURE_DISABLED = "feature-disabled"
#: The post's AUTHOR holds no seat in the room — a SYSTEM PRODUCER (the
#: sweep's sentinel author id; D-ARR-8). The route degraded to the
#: machinery-only roster read, so the TARGETS still resolve; the
#: warning tells the caller the author's own membership was not the
#: access predicate's witness.
ROUTING_WARNING_AUTHOR_NOT_A_MEMBER = "author-not-a-member"
#: A system-producer target that holds NO seat could not be GRANTED one
#: (the grant's fail-closed guard refused it — a dead instance, a
#: non-Ari row, a room that admits no seat). The target is reported as
#: unroutable; the post continues.
ROUTING_WARNING_GRANT_REFUSED = "seat-grant-refused"
#: A system-producer target whose instance is DEAD by the house's ONE
#: death predicate (``is_reclaimable_instance_status``: the row is
#: absent or its status is terminated/error/failed) — no seat is
#: granted to a dead instance (the reclaim sweep would retire it), so
#: the target is reported here AND as unroutable.
ROUTING_WARNING_TARGET_DEAD = "target-dead"
#: A system-producer target that resolves to no routable seat at all
#: (no seat, no grant, or the feature switch is off).
ROUTING_WARNING_TARGET_UNROUTABLE = "target-unroutable"
#: The system-producer seam's routing call FAILED after the durable
#: append — the row is in the log, nobody was woken by this call.
ROUTING_WARNING_ROUTING_FAILED = "routing-failed"

#: THE BOUNCE OPTIONS — what the author may do with a row that could not
#: be delivered (the durable ``task_proposal`` row carries the same three
#: options in its text). Offered on a BOUNCE only.
BOUNCE_OPTIONS: tuple[str, ...] = ("revive", "reroute", "answer-in-room")

#: The revive was ATTEMPTED and the WAKE FAILED (the enqueue raised) —
#: the row falls back to the bounce, because a failed wake must never
#: silently drop the notification.
#:
#: NOTE: this token lives HERE (not in ``daemon/services/room_revive.py``)
#: because the foundation module is FROZEN for this lane and carries only
#: the four GUARD refusals (disabled / superseded / no-age / budget). The
#: enqueue failure is a DELIVERY-side outcome, not a policy verdict.
REASON_REVIVE_FAILED = "revive-failed"

#: The revive notification's EXCERPT cap (the post text a woken seat is
#: shown) and the whole-text cap.
_REVIVE_EXCERPT_MAX_CHARS = 200
_REVIVE_TEXT_MAX_CHARS = 500


def _is_uuid_like(name: str) -> bool:
    """Is this name a UUID-shaped fallback identifier?

    §6's fallback: a UUID resolves to an active roster member whose
    ``instance_id`` matches. WIDENED in P5 (P3-approver constraint (a)):
    the original predicate accepted ONLY the 32-hex UNDASHED form, but
    every real instance id is the 36-char DASHED form
    (``8-4-4-4-12``) — so the fallback was INERT in production (a
    dashed id never matched) and only the un-dashed shape could ever
    resolve. BOTH shapes resolve now: the 32-hex form (kept — it is
    the form the §6 text names) and the 36-char dashed form (the real
    id shape).

    Fail-closed: anything else is NOT uuid-like, so it falls through
    to the exact member_name match and (if that misses) becomes a
    resolution warning.
    """
    if not isinstance(name, str) or not name:
        return False
    if len(name) == 32:
        return all(c in "0123456789abcdef" for c in name.lower())
    if len(name) == 36:
        if not (
            name[8] == "-" and name[13] == "-" and name[18] == "-" and name[23] == "-"
        ):
            return False
        stripped = name.replace("-", "")
        return all(c in "0123456789abcdef" for c in stripped.lower())
    return False


import re as _re

TAG_NAME_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
_TAG_NAME_RE = _re.compile(TAG_NAME_PATTERN)
TAG_NAME_MAX_CHARS = 32


def validate_tag_name(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    if len(name) > TAG_NAME_MAX_CHARS:
        return False
    return _TAG_NAME_RE.match(name) is not None


def expand_tag_tokens(
    members: list[dict[str, Any]],
    tokens: list[str],
    *,
    kind: str,
    author_instance_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    resolved: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    for token in tokens:
        t = token[len("tag:") :] if token.startswith("tag:") else token
        carriers = [
            m for m in members
            if isinstance(m.get("working_tags"), list)
            and t in m.get("working_tags", [])
            and m.get("instance_id") != author_instance_id
        ]
        if carriers:
            for c in carriers:
                if c not in resolved:
                    resolved.append(c)
        else:
            # author-only? check if author carries it
            author_carries = any(
                m.get("instance_id") == author_instance_id
                and isinstance(m.get("working_tags"), list)
                and t in m.get("working_tags", [])
                for m in members
            )
            if not author_carries:
                warnings.append({"kind": kind, "name": f"tag:{t}", "reason": "unknown-tag"})
    return resolved, warnings


def resolve_room_targets(
    members: list[dict[str, Any]],
    names: list[str],
    *,
    kind: Literal["tag", "addressed"],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Resolve per-room target names against the ACTIVE roster.

    THE canonical resolver (architecture §6 / §4.4): exact,
    case-sensitive per-room ``member_name`` match, plus the UUID
    fallback against ``instance_id`` (32-hex OR 36-char dashed — see
    :func:`_is_uuid_like`).

    Fail-soft, never a refusal: an unresolvable name (not on the
    roster, LEFT, or cross-room) is a WARNING and is SKIPPED — the post
    still succeeds (architecture §4.4: "unresolvable / non-member /
    LEFT / cross-room → post SUCCEEDS, routing skips that name").

    Returns ``(resolved_members, warnings)`` where each warning is the
    structured ``{"kind", "name", "reason"}`` shape the P5 row
    persistence carries (A-P3-16).
    """
    by_name = {m["member_name"]: m for m in members}
    by_iid = {m["instance_id"]: m for m in members}
    resolved: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    for name in names:
        member = by_name.get(name)
        if member is None and _is_uuid_like(name):
            member = by_iid.get(name)
        if member is None:
            warnings.append(
                {
                    "kind": kind,
                    "name": name,
                    "reason": RESOLUTION_WARNING_UNRESOLVABLE,
                }
            )
            continue
        resolved.append(member)
    return resolved, warnings


def _lane_outcome(
    outcome: str,
    *,
    liveness: str | None = None,
    last_turn_at: str | None = None,
    age_seconds: int | None = None,
    revived: bool = False,
    reason: str | None = None,
    options: list[str] | None = None,
    warning: str | None = None,
) -> dict[str, Any]:
    """Build ONE lane outcome (the outcome + the additive seat facts).

    The house shape for every lane return: the OUTCOME string (the
    pre-existing vocabulary — "injected" / "enqueued" / "parked_paused" /
    "proposal" / "deferred_cursor" / "revived" / "routed") plus the
    ADDITIVE facts about the seat the row was addressed to.
    """
    return {
        "outcome": outcome,
        "liveness": liveness,
        "last_turn_at": last_turn_at,
        "age_seconds": age_seconds,
        "revived": bool(revived),
        "reason": reason,
        "options": list(options or []),
        "warning": warning,
    }


def _outcome_entry(
    *,
    member_name: str,
    instance_id: str,
    lane: dict[str, Any],
) -> dict[str, Any]:
    """Build ONE ``tag_outcomes`` / ``addressed_outcomes`` entry.

    The pre-existing keys keep their names AND their order
    (``member_name``, ``instance_id``, ``outcome``); the additive seat
    facts follow. Every entry carries the SAME key set — a consumer can
    read ``entry["liveness"]`` without asking which branch produced it.
    """
    return {
        "member_name": member_name,
        "instance_id": instance_id,
        "outcome": lane.get("outcome"),
        "liveness": lane.get("liveness"),
        "last_turn_at": lane.get("last_turn_at"),
        "age_seconds": lane.get("age_seconds"),
        "revived": bool(lane.get("revived")),
        "reason": lane.get("reason"),
        "options": list(lane.get("options") or []),
        "warning": lane.get("warning"),
    }


def _warning_entry(kind: str, name: str, reason: str) -> dict[str, str]:
    """Build ONE router warning — the published ``{"kind", "name", "reason"}`` shape.

    ONE constructor for every router-minted warning (A-P5-5: a bare
    string is never a warning). The resolver's own warnings
    (:func:`resolve_room_targets`) are built to the same keys; the
    closed ``kind`` / ``reason`` vocabularies live beside this helper.
    """
    return {"kind": kind, "name": name, "reason": reason}


class RoomDeliveryService:
    """The P3 delivery router."""

    def __init__(
        self,
        manager: "InstanceManager",
        room_service: RoomChatService,
        logger: logging.Logger | None = None,
    ) -> None:
        self._manager = manager
        self._room = room_service
        self._logger = logger or logging.getLogger(__name__)
        # The PER-DAEMON revive budget (one ledger for every seat). The
        # manager holds exactly ONE RoomDeliveryService, so this ledger
        # is the daemon's single budget — not a per-call one (a per-call
        # budget would never refuse anything).
        self._revive_budget = ReviveBudget()

    # ── public entry ─────────────────────────────────────────────────────

    async def route_post(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
    ) -> dict[str, Any]:
        """Route a freshly-appended room post per the lane map + addressing.

        THE SENDER IDENTITY COMES FROM THE POST — ONE SOURCE (P5
        constraint (c), P3-approver). The pre-P5 shape took the sender
        as a SEPARATE argument AND read the same identity off the post
        payload: two sources for one fact, and the two could DISAGREE —
        the roster read is behind the fail-closed access predicate
        (``list_members(caller_instance_id=...)``), so a caller-supplied
        ``sender_instance_id`` that differed from the post's author
        would have had the READ evaluated against a DIFFERENT identity
        than the routing. The post IS the committed record of who
        wrote (the append is the commit point, and the P5 tool enforces
        author membership BEFORE the append), so the post is the ONE
        source now.

        Returns a summary dict:
          {
            "tag_outcomes": [{"member_name", "instance_id", "outcome"}, ...],
            "addressed_outcomes": [{"member_name", "instance_id", "outcome"}, ...],
            "warnings": [{"kind", "name", "reason"}, ...],
          }

        EVERY outcome entry also carries the ADDITIVE seat facts, so the
        author is told WHO the row actually reached (the tool module
        renders them)::

            "liveness": "live" | "sleeping" | "gone" | None,
            "last_turn_at": ISO-8601 of the seat's last turn | None,
            "age_seconds": seconds since that turn | None,
            "revived": True iff THIS post woke the seat,
            "reason": the refusal token (why a revive did not happen),
            "options": ["revive", "reroute", "answer-in-room"] on a BOUNCE,
            "warning": one human-readable line for the AUTHOR,

        The pre-existing keys keep their EXACT names and spellings — the
        additive fields never rename or replace one of them.

        EVERY branch mints the SAME warning shape — the router's own
        branches (no-author / room-not-found / feature-disabled /
        author-not-a-member) and the resolver's
        (unresolvable) alike. A bare string is NEVER a warning: a
        dict-consuming caller would raise on it, and the shape is
        the router's published contract (A-P5-5).

        THE ROOM FEATURE SWITCH (D-ARR-6): with
        ``ENSEMBLE_ROOM_FEATURE_ENABLED`` off this method is the FIRST
        branch below — it answers the standard summary with ONE
        ``feature-disabled`` warning and WAKES NOBODY (no lane runs, no
        cursor moves, no event is emitted). The row itself stays
        durable in the log: the switch disables the WAKE, never the
        record.

        THE ROSTER READ: the AUTHOR's own fail-closed read
        (``list_members(caller_instance_id=<author>)``) — and, for a
        NON-MEMBER author (a system producer whose sentinel id holds no
        seat; D-ARR-8), the machinery-only read via
        :meth:`_route_roster`, with the ``author-not-a-member`` warning
        appended so the degradation is never silent. A MEMBER author's
        route is byte-identical to what it always was.
        """
        if not resolve_room_feature_enabled():
            # The feature switch: wake nobody. The SAME summary shape,
            # ONE closed-vocabulary warning — never an exception (the
            # caller's post is already durable).
            self._logger.info(
                "room route skipped: the room feature is off (room=%s seq=%s)",
                room_id,
                post.get("seq"),
            )
            return {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": [
                    _warning_entry(
                        ROUTING_WARNING_KIND_ROOM,
                        room_id,
                        ROUTING_WARNING_FEATURE_DISABLED,
                    )
                ],
            }
        sender_instance_id = str(post.get("author_instance_id") or "")
        sender_member_name = str(post.get("author_name") or "")
        if not sender_instance_id:
            # No author on the post — nothing to route as, and the
            # access predicate has no caller. Fail-closed.
            return {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": [
                    _warning_entry(
                        ROUTING_WARNING_KIND_POST,
                        "",
                        ROUTING_WARNING_NO_AUTHOR,
                    )
                ],
            }
        room = await self._room.get_room(room_id)
        if room is None:
            # The room is gone (purged). The SAME structured warning
            # shape as every other branch — never a bare string.
            return {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": [
                    _warning_entry(
                        ROUTING_WARNING_KIND_ROOM,
                        room_id,
                        ROUTING_WARNING_ROOM_NOT_FOUND,
                    )
                ],
            }
        members, author_is_member = await self._route_roster(
            room_id=room_id, author_instance_id=sender_instance_id
        )

        tagged_raw = list(post.get("tagged_members") or [])
        addressed_raw = list(post.get("addressed_members") or [])

        # Resolve tags (unresolvable → warning, skip).
        tagged_resolved, tag_warnings = resolve_room_targets(
            members, tagged_raw, kind="tag"
        )
        warnings: list[dict[str, str]] = list(tag_warnings)
        if not author_is_member:
            # The author holds no seat (a system producer): the roster
            # came from the machinery read — say so, never silently.
            warnings.append(
                _warning_entry(
                    ROUTING_WARNING_KIND_POST,
                    sender_member_name or sender_instance_id,
                    ROUTING_WARNING_AUTHOR_NOT_A_MEMBER,
                )
            )

        # Resolve addressed (unresolvable / non-member / LEFT → warning, skip).
        addressed_resolved, addr_warnings = resolve_room_targets(
            members, addressed_raw, kind="addressed"
        )
        warnings.extend(addr_warnings)

        tagged_names = {m["member_name"] for m in tagged_resolved}
        tagged_iids = {m["instance_id"] for m in tagged_resolved}

        tag_outcomes: list[dict[str, Any]] = []
        # Tagged lane: per resolved tagged member.
        for m in tagged_resolved:
            lane = await self._tagged_lane(
                room_id=room_id,
                post=post,
                member=m,
                sender_instance_id=sender_instance_id,
                sender_member_name=sender_member_name,
                room=room,
            )
            tag_outcomes.append(
                _outcome_entry(
                    member_name=m["member_name"],
                    instance_id=m["instance_id"],
                    lane=lane,
                )
            )

        # Addressed lane: per resolved addressee NOT also tagged.
        addressed_outcomes: list[dict[str, Any]] = []
        for m in addressed_resolved:
            if m["member_name"] in tagged_names or m["instance_id"] in tagged_iids:
                # Co-presence: tag dominates; addressing adds nothing.
                # The seat's liveness is the TAG lane's reading (the same
                # seat) — reporting it here keeps the two entries telling
                # ONE story about the seat.
                tagged_entry = next(
                    (
                        o
                        for o in tag_outcomes
                        if o["instance_id"] == m["instance_id"]
                    ),
                    None,
                )
                addressed_outcomes.append(
                    _outcome_entry(
                        member_name=m["member_name"],
                        instance_id=m["instance_id"],
                        lane={
                            "outcome": "tag_dominates",
                            "liveness": (
                                tagged_entry.get("liveness")
                                if tagged_entry
                                else None
                            ),
                            "last_turn_at": (
                                tagged_entry.get("last_turn_at")
                                if tagged_entry
                                else None
                            ),
                            "age_seconds": (
                                tagged_entry.get("age_seconds")
                                if tagged_entry
                                else None
                            ),
                            "revived": False,
                            "reason": None,
                            "options": [],
                            "warning": None,
                        },
                    )
                )
                continue
            lane = await self._addressed_lane(
                room_id=room_id,
                post=post,
                member=m,
                sender_instance_id=sender_instance_id,
                sender_member_name=sender_member_name,
                room=room,
            )
            addressed_outcomes.append(
                _outcome_entry(
                    member_name=m["member_name"],
                    instance_id=m["instance_id"],
                    lane=lane,
                )
            )

        # Emit content-free audit for tag-delivery outcomes.
        for o in tag_outcomes:
            try:
                await self._emit_delivery_event(
                    o["instance_id"],
                    room_id,
                    post["seq"],
                    o["member_name"],
                    o["outcome"],
                )
            except Exception as exc:  # noqa: BLE001 — audit must never break delivery
                self._logger.warning(
                    "room_tag_delivery emit failed (room=%s seq=%s member=%s "
                    "outcome=%s): %r",
                    room_id, post["seq"], o["member_name"], o["outcome"], exc,
                )

        return {
            "tag_outcomes": tag_outcomes,
            "addressed_outcomes": addressed_outcomes,
            "warnings": warnings,
        }

    async def redeliver_tag_for_member(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
    ) -> str:
        """P4 strong-form re-attempt: the lane-(a) machinery for ONE member.

        Agent group chat P4 (nudge hooks) — the completion gate's tag
        re-attempt entry. The completion gate (room_nudge coordinator)
        re-derives TAGGED rows pending for the COMPLETING member (above
        both of that member's cursors) and calls this to re-run the
        10-state lane assignment for exactly that member. Scope is
        deliberately SINGLE-MEMBER: re-routing the whole post via
        :meth:`route_post` would re-deliver to OTHER tagged members
        whose cursors already advanced (``_tagged_lane`` does not
        consult the member's own cursors — routing is lane-first).

        This is a composition entry, not a lane change: it re-reads the
        room row and delegates to the UNCHANGED ``_tagged_lane`` — the
        same fresh-status read, DEFECT-A downgrade, injection retry,
        Y14 admission-gated cursor advance, and Ruling-A proposal mint
        as any route-time tagged delivery. No lane internals touched.

        Args:
            room_id: The room whose post is being re-attempted.
            post: The full message payload (id/seq/text/tagged_members/
                addressed_members — the append_message payload shape;
                re-read by the caller from the room log).
            member: The completing member's membership payload
                (instance_id + member_name at minimum).

        Returns:
            The ``_tagged_lane`` outcome string ("injected" /
            "enqueued" / "parked_paused" / "proposal" / "revived" /
            "deferred_cursor") — the caller treats any non-delivered
            outcome as leave-durable (the row re-derives next turn).

        With the room feature switched OFF (D-ARR-6) the re-attempt
        defers (``deferred_cursor``) BEFORE any read: the completion
        gate is itself disabled by the same switch, so this is the
        defence-in-depth leg — a re-attempt must never be the one wake
        path that ignores the switch.
        """
        if not resolve_room_feature_enabled():
            return "deferred_cursor"
        room = await self._room.get_room(room_id)
        if room is None:
            # Purged mid-gate (A-P3-25 class): nothing to deliver.
            return "deferred_cursor"
        lane = await self._tagged_lane(
            room_id=room_id,
            post=post,
            member=member,
            sender_instance_id=str(post.get("author_instance_id") or ""),
            sender_member_name=str(post.get("author_name") or ""),
            room=room,
            at_boot=False,
        )
        return str(lane.get("outcome") or "deferred_cursor")

    # ── tagged lane (10-state map) ────────────────────────────────────────

    async def _tagged_lane(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        sender_instance_id: str,
        sender_member_name: str,
        room: dict[str, Any],
        at_boot: bool = False,
    ) -> dict[str, Any]:
        """The TAGGED lane — the interrupt.

        The lane map, with ONE change: the TERMINAL branch is no longer a
        verdict — it is a CLASSIFICATION. A TERMINAL seat whose last turn
        ended inside the revive window is SLEEPING (it can be woken) and
        the row is DELIVERED to it; a seat that is GONE (too old, or with
        no measurable last turn) keeps today's bounce (the durable
        ``task_proposal`` row + the parent notice).

        Returns the lane outcome dict (the outcome string + the additive
        seat facts — see :func:`_lane_outcome`).
        """
        member_iid = member["instance_id"]
        member_name = member["member_name"]
        seq = int(post["seq"])

        # Read fresh status (lane assignment FIRST).
        status = await self._room.get_instance_status(member_iid)
        if status is None:
            # Instance row gone — leave durable (deferred_cursor).
            self._logger.debug(
                "instance row gone mid-route (room=%s seq=%s member=%s)",
                room_id, seq, member_iid,
            )
            return _lane_outcome("deferred_cursor")

        # The seat's LIVENESS — ONE read, ONE truth (the age of its last
        # turn + the supersession flag ride it). It is what the terminal
        # branch decides on, and what the additive fields report.
        seat = await self._classify_seat(member_iid)

        # Terminal → (c) the CLASSIFICATION branch (revive / bounce).
        if status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
            return await self._terminal_lane(
                room_id=room_id,
                post=post,
                member=member,
                room=room,
                seat=seat,
                at_boot=at_boot,
            )

        # Non-terminal → the rest of the total map (unchanged).
        outcome = await self._dispatch_non_terminal(
            status=status,
            room_id=room_id,
            post=post,
            member=member,
            sender_instance_id=sender_instance_id,
            sender_member_name=sender_member_name,
            room=room,
            at_boot=at_boot,
        )
        return _lane_outcome(
            outcome,
            liveness=LIVENESS_LIVE,
            last_turn_at=(seat or {}).get("last_turn_at"),
            age_seconds=(seat or {}).get("age_seconds"),
        )

    async def _dispatch_non_terminal(
        self,
        *,
        status: str,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        sender_instance_id: str,
        sender_member_name: str,
        room: dict[str, Any],
        at_boot: bool = False,
        allow_classification: bool = True,
    ) -> str:
        """The NON-TERMINAL part of the total map (paused / running /
        lane-(b)) — ONE implementation, shared by the tagged lane and by
        the terminal branch's "the seat is not terminal any more" seam.

        The BEHAVIOUR here is unchanged: it is the same code the tagged
        lane ran before the terminal branch became a classification.

        ``allow_classification`` bounds the RECURSION: the terminal
        branch re-enters this dispatcher when the seat turned out to be
        live, and that re-entry must NOT classify again (one level of
        classification is enough — the seam below it keeps today's
        bounce).
        """
        member_iid = member["instance_id"]
        member_name = member["member_name"]
        seq = int(post["seq"])

        # Paused → (d) park + audit.
        if status == "paused":
            return await self._park_paused(
                member_iid=member_iid,
                room_id=room_id,
                seq=seq,
                member_name=member_name,
            )

        # Running → (a) injection, with DEFECT-A guard.
        if status == "running":
            if not self._manager.has_live_graph_task(member_iid):
                # DEFECT-A downgrade → lane (b) shape. at_boot threads
                # through (A-P3-24): for a running-graphless member the
                # CAS-miss is UNCONDITIONAL (running ∉ allowed set), so
                # the fresh-terminal re-read transit is guaranteed —
                # boot must stay mint-only two hops deep too.
                return await self._lane_b_enqueue(
                    room_id=room_id,
                    post=post,
                    member=member,
                    seq=seq,
                    member_iid=member_iid,
                    graphless=True,
                    at_boot=at_boot,
                    room=room,
                    allow_classification=allow_classification,
                )
            # Race retry: bounded retry.
            for attempt in range(_INJECTION_MAX_ATTEMPTS):
                try:
                    notif = self._notification_text(room_id, sender_member_name, seq)
                    source = (
                        f"room:{room_id}:{sender_member_name}:{seq}:"
                        f"author={sender_instance_id}"
                    )
                    self._manager.set_injection(member_iid, notif, source=source)
                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)
                    return "injected"
                except Exception as exc:  # noqa: BLE001
                    self._logger.warning(
                        "injection attempt %d failed (room=%s seq=%s member=%s): %r",
                        attempt, room_id, seq, member_iid, exc,
                    )
                    if attempt == 0:
                        # yield-only; no backoff by design (race window is in-process)
                        await asyncio.sleep(0)
                        continue
            # Race exhausted → deferred_cursor.
            await self._emit_delivery_event(
                member_iid, room_id, seq, member_name, "deferred_cursor"
            )
            return "deferred_cursor"

        # Lane (b): idle/queued/waiting/waiting_children.
        if status in LANE_B_CAS_ALLOWED:
            return await self._lane_b_enqueue(
                room_id=room_id,
                post=post,
                member=member,
                seq=seq,
                member_iid=member_iid,
                graphless=False,
                at_boot=at_boot,
                room=room,
                allow_classification=allow_classification,
            )

        # Fallback (shouldn't happen — total map covers all 10).
        return "deferred_cursor"

    # ── the seat classification (the truthfulness core) ───────────────────
    #
    # ONE read, ONE truth: the seat's ``instances.status`` + the age of
    # its LAST TURN (``instances.last_activity_at``) + the supersession
    # flag. The POLICY (the window, the vocabulary, the classifier) lives
    # in ``daemon/services/room_revive.py``; this is only the read.

    async def _classify_seat(self, instance_id: str) -> dict[str, Any] | None:
        """Read ONE seat's liveness and CLASSIFY it (off-loop, one read).

        Returns:
            ``{"status", "liveness", "last_turn_at", "age_seconds",
            "superseded"}`` — or ``None`` when the seat proves NOTHING
            (no instance row, or the read failed). Both readings mean
            "this seat is gone": the classifier treats a missing row as
            GONE, and the caller treats an unreadable seat as "leave the
            row durable" (never bounce on an unreadable seat).
        """
        row = await self._room.get_instance_liveness(instance_id)
        if row is None:
            return None
        status = row.get("status")
        age_seconds = row.get("age_seconds")
        return {
            "status": status,
            "liveness": classify_member(
                status=status, age_seconds=age_seconds
            ),
            "last_turn_at": row.get("last_turn_at"),
            "age_seconds": age_seconds,
            "superseded": bool(row.get("superseded")),
        }

    # ── the TERMINAL branch as a CLASSIFICATION ───────────────────────────

    async def _terminal_lane(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        room: dict[str, Any] | None,
        seat: dict[str, Any] | None,
        at_boot: bool = False,
    ) -> dict[str, Any]:
        """The TERMINAL branch — classify, then REVIVE or BOUNCE.

        The three verdicts:

        * SLEEPING (terminal + a last turn inside the revive window) —
          REVIVE the seat and deliver the row to it (the four guards in
          :meth:`_try_revive` decide). A refused revive falls through to
          the bounce, so a guard refusal is never a silent drop.
        * GONE (terminal + an old turn, or a terminal seat with no
          measurable last turn) — TODAY'S BOUNCE, unchanged: the durable
          ``task_proposal`` row + the parent notice.
        * LIVE (the seat is not terminal any more) — deliver to it as the
          live seat it now is. NEVER bounce a live seat.

        A seat that proves NOTHING (no row / unreadable) keeps the
        existing ``deferred_cursor`` posture: the row stays durable and
        re-derives.

        BOOT NEVER REVIVES: at boot the terminal branch stays MINT-ONLY
        (pinned pair #2 — the proposal is durable, the parent is never
        routed, and NO seat is woken). A daemon restart must never wake a
        fleet of seats.
        """
        member_iid = member["instance_id"]
        member_name = member["member_name"]
        seq = int(post["seq"])

        if seat is None:
            # The seat proves nothing — leave durable (deferred_cursor).
            self._logger.debug(
                "instance row gone mid-route (room=%s seq=%s member=%s)",
                room_id, seq, member_iid,
            )
            return _lane_outcome("deferred_cursor")

        liveness = seat["liveness"]
        seat_status = seat.get("status")
        last_turn_at = seat.get("last_turn_at")
        age_seconds = seat.get("age_seconds")

        if seat_status == "paused":
            # The seat is PAUSED (it flipped between the two reads) — park
            # it. A paused seat is NEVER woken: the lane map's parked
            # branch is the truth for it.
            outcome = await self._park_paused(
                member_iid=member_iid,
                room_id=room_id,
                seq=seq,
                member_name=member_name,
            )
            return _lane_outcome(
                outcome,
                liveness=LIVENESS_SLEEPING,
                last_turn_at=last_turn_at,
                age_seconds=age_seconds,
            )

        if liveness == LIVENESS_LIVE:
            # The seat is NOT terminal any more (it flipped between the
            # lane's status read and this one) — deliver to it. NEVER
            # bounce a seat that is awake.
            outcome = await self._dispatch_non_terminal(
                status=seat.get("status") or "",
                room_id=room_id,
                post=post,
                member=member,
                sender_instance_id=str(post.get("author_instance_id") or ""),
                sender_member_name=str(post.get("author_name") or ""),
                room=room or {},
                at_boot=at_boot,
                allow_classification=False,
            )
            return _lane_outcome(
                outcome,
                liveness=LIVENESS_LIVE,
                last_turn_at=last_turn_at,
                age_seconds=age_seconds,
            )

        reason: str | None = None
        if (
            liveness == LIVENESS_SLEEPING
            and not at_boot
            and seat_status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS
        ):
            revived, reason = await self._try_revive(
                room_id=room_id, post=post, member=member, seat=seat
            )
            if revived:
                return _lane_outcome(
                    OUTCOME_REVIVED,
                    liveness=liveness,
                    last_turn_at=last_turn_at,
                    age_seconds=age_seconds,
                    revived=True,
                    warning=self._revive_warning(member_name, age_seconds),
                )

        # GONE — or a revive the guards refused — → today's bounce.
        parent_iid = await self._notice_target_instance_id(
            room or {}, member_iid
        )
        outcome = await self._terminal_outcome(
            room_id=room_id,
            post=post,
            member=member,
            trigger=_TRIGGER_TAG_TERMINAL,
            parent_iid=parent_iid,
            at_boot=at_boot,
        )
        return _lane_outcome(
            outcome,
            liveness=liveness,
            last_turn_at=last_turn_at,
            age_seconds=age_seconds,
            reason=reason,
            options=(
                list(BOUNCE_OPTIONS) if outcome == OUTCOME_BOUNCED else []
            ),
            warning=self._bounce_warning(
                member_name, liveness, age_seconds, reason, outcome
            ),
        )

    async def _try_revive(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        seat: dict[str, Any],
    ) -> tuple[bool, str | None]:
        """REVIVE a sleeping seat and deliver the row to it.

        The FOUR GUARDS, in order (the first refusal wins):

        a. the kill-switch (``resolve_room_revive_enabled``) is ON;
        b. the seat is NOT superseded (its chat binding moved on);
        c. the age of the seat's last turn is KNOWN;
        d. the seat's rolling-hour revive budget still has room.

        A refusal returns ``(False, reason)`` — the caller falls through
        to the bounce, so the row is never lost.

        On success: the seat is WOKEN through the manager's
        ``enqueue_message`` (NOT through ``_lane_b_enqueue`` — that CAS
        only accepts the NON-TERMINAL idle family, so a terminal seat
        would miss it and fall straight back into the bounce) and the
        DELIVERED CURSOR advances — the advance is what makes the
        completion gate's re-attempt safe: without it the gate would
        re-derive this row after the seat finishes and wake it again,
        forever.
        """
        member_iid = member["instance_id"]
        seq = int(post["seq"])

        if not resolve_room_revive_enabled():
            return False, REASON_REVIVE_DISABLED
        if seat.get("superseded"):
            return False, REASON_REVIVE_SUPERSEDED
        if seat.get("age_seconds") is None:
            return False, REASON_REVIVE_NO_AGE
        if not self._revive_budget.consume(member_iid):
            return False, REASON_REVIVE_BUDGET

        text = self._revive_notification_text(
            room_id=room_id,
            sender_name=str(post.get("author_name") or ""),
            seq=seq,
            excerpt=str(post.get("text") or ""),
        )
        try:
            await self._manager.enqueue_message(
                member_iid,
                text,
                source=f"internal_agent:{post['author_instance_id']}",
                metadata={"room_id": room_id, "seq": seq},
            )
        except Exception as exc:  # noqa: BLE001 — a failed wake never
            # drops the notification: the row falls back to the bounce.
            self._logger.warning(
                "room revive enqueue failed (room=%s seq=%s member=%s): %r",
                room_id, seq, member_iid, exc,
            )
            return False, REASON_REVIVE_FAILED

        try:
            await self._room.advance_delivered_cursor(
                room_id, member_iid, seq
            )
        except Exception as exc:  # noqa: BLE001 — the wake already
            # happened; the row may re-derive, but the revive BUDGET
            # caps the repeats.
            self._logger.warning(
                "room revive cursor advance failed (room=%s seq=%s "
                "member=%s): %r",
                room_id, seq, member_iid, exc,
            )
        return True, None

    # ── the extracted lane helpers (P5 tidier H1/H2) ─────────────────────
    #
    # H2 — the TERMINAL branch (lane c / c′) lives in ONE implementation.
    # Pre-P5 the same six-step sequence (mint → admission gate → cursor
    # advance → at_boot gate → parent route) was written out at THREE
    # sites (the tagged lane, the lane-(b) CAS-miss re-route, and the
    # boot pass) — the pinned pair #2 invariant ("never parent-route at
    # boot") was therefore enforced by an ``if at_boot:`` guard repeated
    # three times, and A-P3-21/A-P3-24 already had to repair TWO of the
    # three copies separately. ONE implementation makes the invariant
    # structural.
    async def _terminal_outcome(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        trigger: str,
        parent_iid: str,
        at_boot: bool = False,
    ) -> str:
        """The TERMINAL branch — mint the durable proposal, then route it.

        1. Mint the durable ``task_proposal`` row (admission-gated:
           ``_mint_proposal`` returns True iff a durable row EXISTS —
           A-P3-22). A mint failure returns ``deferred_cursor`` with the
           cursor UNTOUCHED, so boot re-derivation retries the row; the
           cursor must NEVER advance without an admission.
        2. Y14: the terminal member's delivered cursor advances AT
           ADMISSION (the proposal row is the durable carrier).
        3. PINNED PAIR #2: at boot the branch is MINT-ONLY — the
           proposal stays durable pending and is NEVER parent-routed
           (A-P3-21 one-hop, A-P3-24 two-hop). Outside boot, the
           proposal is routed to the parent per the parent-target
           matrix.
        """
        admitted = await self._mint_proposal(
            room_id=room_id,
            post=post,
            member=member,
            trigger=trigger,
            sender_instance_id=post["author_instance_id"],
            sender_member_name=post["author_name"],
        )
        if not admitted:
            # F1/A-P3-22: no durable proposal row exists — advancing the
            # cursor would PERMANENTLY hide the undelivered notification
            # from re-derivation. Leave durable.
            return "deferred_cursor"
        await self._room.advance_delivered_cursor(
            room_id, member["instance_id"], int(post["seq"])
        )
        if at_boot:
            # Pinned pair #2 (absolute wording, A-P3-21/24): proposals
            # are NEVER parent-routed at boot — mint-only, durable.
            return "proposal"
        # Route the proposal to the parent per the parent-target matrix.
        await self._route_proposal_to_parent(
            room_id=room_id,
            post=post,
            member=member,
            parent_iid=parent_iid,
            trigger=trigger,
            sender_member_name=post["author_name"],
        )
        return "proposal"

    async def _park_paused(
        self, *, member_iid: str, room_id: str, seq: int, member_name: str
    ) -> str:
        """The PAUSED branch (lane d) — park the row + audit it.

        One implementation for the two callers (the tagged lane and the
        lane-(b) CAS-miss re-route); the ADDRESSED lane's paused branch
        is deliberately NOT this one — addressing is non-escalating
        (digest at resume, no lane action, §4.4).
        """
        await self._emit_delivery_event(
            member_iid, room_id, seq, member_name, "parked_paused"
        )
        return "parked_paused"

    async def _lane_b_enqueue(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        seq: int,
        member_iid: str,
        graphless: bool,
        at_boot: bool = False,
        room: dict[str, Any] | None = None,
        allow_classification: bool = True,
    ) -> str:
        """Lane (b) — the enqueue family, under the status CAS.

        P5 tidier H1: the body was ~160 lines at five levels of
        nesting; it is now a TWO-branch dispatcher over the two named
        seams — ``_reroute_after_cas_miss`` (the CAS missed: re-read the
        fresh status and take the total map's branch for it) and
        ``_deliver_after_cas_success`` (the CAS succeeded: busy probe →
        busy fallback → enqueue). The behaviour is unchanged; only the
        shape moved.
        """
        # Rowcount-0 fallback: re-read fresh status; take the total map's
        # branch for it.
        rowcount = await self._room.cas_instance_status_to_running(
            member_iid, LANE_B_CAS_ALLOWED
        )
        if rowcount == 0:
            return await self._reroute_after_cas_miss(
                room_id=room_id,
                post=post,
                member=member,
                seq=seq,
                member_iid=member_iid,
                at_boot=at_boot,
                room=room,
                allow_classification=allow_classification,
            )
        return await self._deliver_after_cas_success(
            room_id=room_id,
            post=post,
            member=member,
            seq=seq,
            member_iid=member_iid,
        )

    async def _reroute_after_cas_miss(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        seq: int,
        member_iid: str,
        at_boot: bool,
        room: dict[str, Any] | None,
        allow_classification: bool = True,
    ) -> str:
        """The CAS-MISS seam — the member's status changed under us.

        The lane-(b) CAS only succeeds from the idle family; a
        concurrent flip (or a member that was never in the allowed set
        — e.g. a RUNNING member on the graphless downgrade) misses it.
        The fresh re-read then takes the TOTAL MAP's branch for the
        member's actual status. The at_boot flag rides down (A-P3-24:
        the two-hop boot race reaches this branch — for a running-graphless
        member the CAS-miss is UNCONDITIONAL, so the fresh-terminal
        transit is GUARANTEED, not ms-luck).

        The fresh-terminal branch is a CLASSIFICATION too (a sleeping
        seat is revived, a gone seat keeps the bounce) — unless the
        caller already spent the one level of classification (the
        terminal branch's "the seat is not terminal any more" re-entry),
        in which case today's bounce stands.
        """
        member_name = member["member_name"]
        fresh = await self._room.get_instance_status(member_iid)
        if fresh is None:
            self._logger.debug(
                "instance row gone mid-route (room=%s seq=%s member=%s)",
                room_id, seq, member_iid,
            )
            return "deferred_cursor"
        if fresh in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
            # Re-route as terminal (proposal) — mint + parent route, BOTH
            # gated on admission (F1/A-P3-22), and NEVER parent-routed at
            # boot (A-P3-24 two-hop closure).
            # ⚠️ the `or ""` NORMALIZES THE RESULT TO BASE'S TYPE: base
            # reads `(room or {}).get("owner_instance_id") or ""` ⇒ a
            # `str` (empty-string fallback); the resolver returns
            # `str | None` ⇒ without the coercion a room-less re-route
            # would hand `None` into `_terminal_outcome(parent_iid=…)` —
            # a TYPE DRIFT against the base. (The notice-target resolver
            # itself normalizes to `""` — see its own docstring.)
            if allow_classification:
                seat = await self._classify_seat(member_iid)
                lane = await self._terminal_lane(
                    room_id=room_id,
                    post=post,
                    member=member,
                    room=room or {},
                    seat=seat,
                    at_boot=at_boot,
                )
                return str(lane.get("outcome") or "deferred_cursor")
            parent_iid = (await self._notice_target_instance_id(
                room or {}, member_iid
            )) or ""
            return await self._terminal_outcome(
                room_id=room_id,
                post=post,
                member=member,
                trigger=_TRIGGER_TAG_TERMINAL,
                parent_iid=parent_iid,
                at_boot=at_boot,
            )
        if fresh == "paused":
            return await self._park_paused(
                member_iid=member_iid,
                room_id=room_id,
                seq=seq,
                member_name=member_name,
            )
        if fresh == "running":
            # CAS missed on a concurrent running flip — the lane map
            # still assigns running → (a). Attempt delivery NOW. The
            # pre-fix shape advanced the cursor and returned
            # "enqueued" without injecting or enqueueing: a silent
            # drop of a tagged notification that also defeated boot
            # re-derivation (the pre-advanced cursor hid the row).
            if self._manager.has_live_graph_task(member_iid):
                notif = self._notification_text(room_id, post["author_name"], seq)
                source = (
                    f"room:{room_id}:{post['author_name']}:{seq}:"
                    f"author={post['author_instance_id']}"
                )
                try:
                    self._manager.set_injection(member_iid, notif, source=source)
                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)
                    return "injected"
                except Exception as exc:  # noqa: BLE001
                    self._logger.warning(
                        "post-CAS-miss injection failed for %s: %r", member_iid, exc
                    )
            else:
                # DEFECT-A downgrade → lane (b) shape: running with
                # no live graph task never sees a mid-turn injection.
                try:
                    await self._manager.enqueue_message(
                        member_iid,
                        self._notification_text(room_id, post["author_name"], seq),
                        source=f"internal_agent:{post['author_instance_id']}",
                        metadata={"room_id": room_id, "seq": seq},
                    )
                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)
                    return "enqueued"
                except Exception as exc:  # noqa: BLE001
                    self._logger.warning(
                        "post-CAS-miss enqueue failed for %s: %r", member_iid, exc
                    )
            # Delivery not completed → deferred_cursor with the cursor
            # UNTOUCHED, so boot re-derivation retries the row.
            await self._emit_delivery_event(
                member_iid, room_id, seq, member_name, "deferred_cursor"
            )
            return "deferred_cursor"
        # Unknown/other → deferred.
        await self._emit_delivery_event(
            member_iid, room_id, seq, member_name, "deferred_cursor"
        )
        return "deferred_cursor"

    async def _deliver_after_cas_success(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        seq: int,
        member_iid: str,
    ) -> str:
        """The CAS-SUCCESS seam — the member is now ``running``.

        Busy-guard: mirrors the enqueue path's ``get_queue_stats``
        pending/processing probe. A busy member falls back to an
        injection when it is eligible, and otherwise leaves the row
        durable (``deferred_cursor``, cursor UNTOUCHED) so boot
        re-derivation retries it.
        """
        member_name = member["member_name"]
        try:
            stats = await self._manager.get_queue_stats(member_iid)
            busy = bool(stats.get("pending_count", 0) > 0 or stats.get("processing_count", 0) > 0)
        except Exception as exc:  # noqa: BLE001
            self._logger.debug(
                "queue stats probe failed (room=%s seq=%s member=%s): %r",
                room_id, seq, member_iid, exc,
            )
            busy = False
        if busy:
            # Busy fallback: inject if eligible, else deferred.
            fresh = await self._room.get_instance_status(member_iid)
            if fresh == "running" and self._manager.has_live_graph_task(member_iid):
                notif = self._notification_text(room_id, post["author_name"], seq)
                source = (
                    f"room:{room_id}:{post['author_name']}:{seq}:"
                    f"author={post['author_instance_id']}"
                )
                try:
                    self._manager.set_injection(member_iid, notif, source=source)
                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)
                    return "injected"
                except Exception as exc:  # noqa: BLE001
                    self._logger.warning(
                        "busy-fallback injection failed for %s (room=%s seq=%s): %r",
                        member_iid, room_id, seq, exc,
                    )
            await self._emit_delivery_event(
                member_iid, room_id, seq, member_name, "deferred_cursor"
            )
            return "deferred_cursor"

        # Enqueue (terminal-refusing: member is now running, never terminal).
        try:
            result = await self._manager.enqueue_message(
                member_iid,
                self._notification_text(room_id, post["author_name"], seq),
                source=f"internal_agent:{post['author_instance_id']}",
                metadata={"room_id": room_id, "seq": seq},
            )
        except Exception as exc:  # noqa: BLE001
            self._logger.warning("enqueue failed for %s: %r", member_iid, exc)
            await self._emit_delivery_event(
                member_iid, room_id, seq, member_name, "deferred_cursor"
            )
            return "deferred_cursor"

        # Advance delivered cursor on success.
        await self._room.advance_delivered_cursor(room_id, member_iid, seq)
        return "enqueued"

    # ── addressed lane (§4.4) ─────────────────────────────────────────────

    async def _addressed_lane(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        sender_instance_id: str,
        sender_member_name: str,
        room: dict[str, Any],
    ) -> dict[str, Any]:
        """The ADDRESSED lane — a ``to:`` route is HELD, never delivered.

        THE INVARIANT: a route NEVER wakes anybody and NEVER mints a
        ``task_proposal`` row. The Emperor's 2026-12-21 ruling made the
        old behaviour (a route to a terminal seat minting a proposal row
        + a parent notice) WRONG: a route is not an error, it is a
        pointer. The row is held for the addressee and REPORTED — with
        the addressee's state and age, so the author can be warned
        ("routed to X — X has been gone 11d").

        The old terminal branch (the mint + the parent-notice matrix) is
        GONE: there is no proposal row, no parent notice, no injection
        and no enqueue on this lane. An UNRESOLVABLE name never reaches
        this method at all (the resolver records a warning and skips it).

        Returns the lane outcome dict — ``outcome`` is always
        ``"routed"`` (the vocabulary's ROUTE token).
        """
        member_iid = member["instance_id"]
        member_name = member["member_name"]

        # The addressee's state + age — ONE read (the same truth the
        # tagged lane reads, so the two lanes never disagree).
        seat = await self._classify_seat(member_iid)
        liveness = seat["liveness"] if seat else LIVENESS_GONE
        last_turn_at = seat.get("last_turn_at") if seat else None
        age_seconds = seat.get("age_seconds") if seat else None

        return _lane_outcome(
            OUTCOME_ROUTED,
            liveness=liveness,
            last_turn_at=last_turn_at,
            age_seconds=age_seconds,
            reason=REASON_ROUTE_HELD,
            warning=self._route_warning(
                member_name, liveness, age_seconds
            ),
        )

    # ── proposal minting ──────────────────────────────────────────────────

    async def _mint_proposal(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        trigger: str,
        sender_instance_id: str,
        sender_member_name: str,
    ) -> bool:
        """ADMISSION RESULT (F1, A-P3-22): True iff a durable
        task_proposal row EXISTS after this call — (a) minted here,
        (b) dedup-present (the row was already there — that IS
        admission; treating it as failure would re-deliver proposals
        forever), or (c) concurrent-winner (the UNIQUE
        (source_message_id, trigger, member) backstop raced us; the
        winner's row is verified before admitting). Only a
        NO-durable-row outcome returns False: the caller MUST gate the
        delivered-cursor advance (and parent routing) on admission —
        advancing the cursor on a mint failure would PERMANENTLY hide
        the undelivered notification from re-derivation."""
        post_id = int(post["id"])
        member_name = member["member_name"]

        async def _durable_row_exists() -> bool:
            try:
                msgs = await self._room.read_messages(
                    room_id, caller_instance_id=sender_instance_id,
                    after_seq=0, limit=_DEDUP_PROBE_LIMIT,
                )
            except Exception as exc:  # noqa: BLE001 — probe failure ≠ proof of absence
                self._logger.debug(
                    "dedup probe failed (room=%s post=%s trigger=%s member=%s): %r",
                    room_id, post_id, trigger, member_name, exc,
                )
                return False
            for m in msgs:
                if (
                    m.get("kind") == "task_proposal"
                    and m.get("source_message_id") == post_id
                    and m.get("trigger") == trigger
                    and m.get("member") == member_name
                ):
                    return True
            return False

        # (b) Dedup-present: the row already exists — that IS admission.
        if await _durable_row_exists():
            return True
        text_body = (
            f"[ROOM NOTICE — addressed to a completed member] room={room_id} · "
            f"{sender_member_name}'s post is addressed to {member_name} "
            f"({member['instance_id']}, prior_status=terminal) · "
            f"excerpt: \"{(post.get('text') or '')[:_EXCERPT_MAX_CHARS]}\" (seq {post['seq']})\n"
            f"options: revive {member_name} | reroute | answer in-room · "
            f"full context: room_read(room={room_id}, after_seq={post['seq']})"
        )
        try:
            await self._room.append_message(
                room_id=room_id,
                author_instance_id=sender_instance_id,
                author_name=sender_member_name,
                text_body=text_body,
                kind=RoomMessageKind.TASK_PROPOSAL.value,
                source_message_id=post_id,
                trigger=trigger,
                member=member_name,
                tagged_members=[],
                addressed_members=[],
            )
        except Exception as exc:  # noqa: BLE001
            # (c) Concurrent-winner: the dedup backstop (or any other
            # integrity shape) fired — verify before admitting.
            if await _durable_row_exists():
                return True
            self._logger.warning(
                "proposal mint failed (room=%s seq=%s member=%s trigger=%s): %r",
                room_id, post["seq"], member_name, trigger, exc,
            )
            return False
        await self._room.emit_room_event(
            sender_instance_id,
            EventKind.ROOM_PROPOSAL.value,
            {
                "room_id": room_id,
                "seq": post["seq"],
                "member_name": member_name,
                "trigger": trigger,
                "outcome": "minted",
            },
        )
        # Phase 5 event registry — class-2 bridge (T5.4/L-10).
        _event_registry_record("event_bus:room_proposal",
                               instance_id=sender_instance_id,
                               room_id=room_id, seq=post["seq"],
                               outcome="minted")
        return True

    async def _route_proposal_to_parent(
        self,
        *,
        room_id: str,
        post: dict[str, Any],
        member: dict[str, Any],
        parent_iid: str,
        trigger: str,
        sender_member_name: str,
    ) -> None:
        """Route a minted proposal to the parent per the parent-target matrix.
        One-hop rule: a terminal parent leaves the proposal durable pending
        (no recursion, no revive)."""
        parent_status = await self._room.get_instance_status(parent_iid)
        if parent_status is None:
            # Deliberate debug (zero control-flow): a gone parent row falls
            # through the matrix below as the one-hop pending posture.
            self._logger.debug(
                "instance row gone mid-route (room=%s seq=%s parent=%s)",
                room_id, post["seq"], parent_iid,
            )
        seq = int(post["seq"])
        member_name = member["member_name"]
        member_iid = member["instance_id"]
        notice_text = (
            f"[ROOM NOTICE] room={room_id} · {sender_member_name}'s post "
            f"tagged {member_name} ({member_iid}, terminal) · seq {seq}\n"
            f"options: revive {member_name} | reroute | answer in-room"
        )
        if parent_status == "running" and self._manager.has_live_graph_task(parent_iid):
            try:
                self._manager.set_injection(
                    parent_iid, notice_text[:_PARENT_NOTICE_MAX_CHARS],
                    source=f"room:{room_id}:{sender_member_name}:{seq}:author={post['author_instance_id']}",
                )
            except Exception as exc:  # noqa: BLE001
                self._logger.warning(
                    "parent injection failed (parent=%s room=%s seq=%s): %r",
                    parent_iid, room_id, seq, exc,
                )
        # LANE_B_CAS_ALLOWED (non-terminal − {running, paused}) matches
        # this lane-(b) tuple today.
        elif parent_status == "running" or parent_status in LANE_B_CAS_ALLOWED:
            # DEFECT-A downgrade: a graphless-running parent (running, no
            # live graph task) takes the lane-(b) shape — enqueue —
            # instead of silently leaving the proposal durable-pending.
            try:
                await self._manager.enqueue_message(
                    parent_iid, notice_text[:_PARENT_NOTICE_MAX_CHARS],
                    source=f"internal_agent:{post['author_instance_id']}",
                    metadata={"room_id": room_id, "seq": seq, "kind": "task_proposal"},
                )
            except Exception as exc:  # noqa: BLE001
                self._logger.warning(
                    "parent enqueue failed (parent=%s room=%s seq=%s): %r",
                    parent_iid, room_id, seq, exc,
                )
        elif parent_status == "paused":
            await self._room.emit_room_event(
                parent_iid, EventKind.ROOM_TAG_DELIVERY.value,
                {"room_id": room_id, "seq": seq, "member_name": member_name,
                 "outcome": "parked_paused"},
            )
            # Phase 5 event registry — class-2 bridge (T5.4/L-10): the
            # ADDRESSED lane's paused branch (non-escalating, still a
            # real tag-delivery row).
            _event_registry_record("event_bus:room_tag_delivery",
                                   instance_id=parent_iid,
                                   room_id=room_id, seq=seq,
                                   outcome="parked_paused")
        # parent terminal → one-hop durable pending: do nothing (no
        # recursion, no revive). The proposal row stays in the log and is
        # surfaced when the parent next runs through a legitimate lane.

    # ── the parent-decision record surface (P5) ──────────────────────────

    async def record_task_decision(
        self,
        *,
        room_id: str,
        proposal_seq: int,
        decision: str,
        note: str = "",
        decider_instance_id: str,
        decider_member_name: str,
    ) -> dict[str, Any]:
        """Record the PARENT's decision on a task proposal (P5, (e)).

        The Ruling-A loop-back: a terminal member's tagged post mints a
        durable ``task_proposal`` row and the parent is notified; the
        parent's ANSWER has to land ON THE ROOM, or the proposal stays
        an unanswered row forever (the parent-decided tasking rule:
        siblings PROPOSE, the parent DECIDES).

        The decision row is a ``kind="task_decision"`` message whose
        ``source_message_id`` points at the PROPOSAL row's own id and
        whose ``trigger`` is ``"decision"`` — so the dedup UNIQUE
        (source_message_id, trigger, member) backstop allows exactly ONE
        decision per (proposal, member) and never collides with the
        proposal row itself (a different source_message_id AND a
        different trigger).

        Fail-closed: an unknown proposal (no ``task_proposal`` row at
        that seq) raises :class:`RoomNotFoundError`; a second decision
        for the same proposal raises the append path's
        :class:`RoomError` (the UNIQUE backstop).
        """
        # Locate the proposal row — the read rides the fail-closed read
        # predicate with the DECIDER as the caller (the decider is the
        # room owner, hence a member).
        messages = await self._room.read_messages(
            room_id,
            caller_instance_id=decider_instance_id,
            after_seq=max(int(proposal_seq) - 1, 0),
            limit=1,
        )
        proposal = next(
            (m for m in messages if int(m["seq"]) == int(proposal_seq)), None
        )
        if proposal is None:
            raise RoomNotFoundError(
                f"room={room_id} has no message at seq={proposal_seq} "
                f"(proposal not found — fail-closed)"
            )
        if proposal.get("kind") != RoomMessageKind.TASK_PROPOSAL.value:
            raise RoomNotFoundError(
                f"room={room_id} seq={proposal_seq} is not a task_proposal "
                f"(kind={proposal.get('kind')!r}) — nothing to decide"
            )
        member_name = str(proposal.get("member") or "")
        body = (
            f"[ROOM DECISION] {decider_member_name} decided on "
            f"{member_name or 'the proposal'}: {decision}"
        )
        if note:
            body += f" — {note}"
        body += (
            f" (proposal seq={proposal_seq}, room={room_id}; "
            f"options were revive | reroute | answer in-room)"
        )
        row = await self._room.append_message(
            room_id=room_id,
            author_instance_id=decider_instance_id,
            author_name=decider_member_name,
            text_body=body,
            kind=RoomMessageKind.TASK_DECISION.value,
            source_message_id=int(proposal["id"]),
            trigger=_TRIGGER_DECISION,
            member=member_name or None,
            tagged_members=[],
            addressed_members=[],
        )
        await self._room.emit_room_event(
            decider_instance_id,
            EventKind.ROOM_DECISION.value,
            {
                "room_id": room_id,
                "seq": row["seq"],
                "member_name": member_name,
                "proposal_seq": int(proposal_seq),
                "outcome": "recorded",
            },
        )
        # Phase 5 event registry — class-2 bridge (T5.4/L-10).
        _event_registry_record("event_bus:room_decision",
                               instance_id=decider_instance_id,
                               room_id=room_id, seq=row["seq"],
                               outcome="recorded")
        return {
            "decision": decision,
            "note": note,
            "member_name": member_name,
            "proposal_seq": int(proposal_seq),
            "decision_seq": int(row["seq"]),
            "decision_id": row["id"],
        }

    # ── helpers ───────────────────────────────────────────────────────────

    async def _notice_target_instance_id(
        self,
        room: dict[str, Any],
        member_instance_id: str,
    ) -> str:
        # SYSTEM-LEVEL COMMISSION #2 (leader ruling D4 / D-XR-16): the
        # target of the terminal-member notice.
        #
        # In a SYSTEM room the target is the TARGET MEMBER'S OWN TREE
        # ROOT — today the room owner IS the tree root, so this restores
        # the per-tree semantics exactly. Under sentinel ownership
        # room["owner_instance_id"] is the sentinel, which has no
        # Instance row => get_instance_status(sentinel) is None => the
        # notice is NEVER routed. The sentinel path is unreachable as an
        # authority: get_tree_root_id returns None for it.
        #
        # ⚠️ W4 — the SYSTEM-ROOM test is the ONE helper
        # (is_global_system_room, Phase 1's T1.10a), NOT a re-spelled
        # two-conjunct predicate: the earlier spelling dropped the
        # `owner_instance_id` conjunct, which would have matched a
        # LEGACY per-tree ari_room row too.
        #
        # ⚠️ W6 (review follow-up) — THE BOUNDARY NORMALIZES ``None``.
        # Every caller of this helper feeds the result straight into
        # ``get_instance_status`` (or into ``_terminal_outcome`` →
        # ``_route_proposal_to_parent`` → ``get_instance_status``), and
        # ``session.get(Instance, None)`` raises the SQLAlchemy
        # "fully NULL primary key identity" SAWarning and reads a
        # NULL-keyed row. The resolver returns ``str`` (empty string when
        # unresolved: ``get_tree_root_id`` answers None for a missing
        # Instance row) and a room payload's ``owner_instance_id`` may be
        # absent ⇒ BOTH branches normalize with ``or ""`` — the SAME
        # shape the re-route site already used (``room_delivery.py:741``). An
        # empty string resolves to "no instance row" (a plain SELECT
        # that matches nothing) ⇒ the parent-target matrix takes the
        # same "the parent row is gone" posture it took for None, with
        # no warning and no NULL-keyed read.
        #
        # Normal rooms keep the owner target verbatim.
        if is_global_system_room(room):
            from daemon.repositories.instance.repository import (
                SQLModelInstanceRepository,
            )

            repo = SQLModelInstanceRepository(engine=self._room._repo._engine)
            return (await asyncio.to_thread(
                repo.get_tree_root_id, member_instance_id
            )) or ""
        return room.get("owner_instance_id") or ""

    async def _emit_delivery_event(
        self,
        instance_id: str,
        room_id: str,
        seq: int,
        member_name: str,
        outcome: str,
    ) -> None:
        """Emit ONE content-free ``room_tag_delivery`` audit row (the
        shared 4-field payload: room_id / seq / member_name / outcome)."""
        await self._room.emit_room_event(
            instance_id,
            EventKind.ROOM_TAG_DELIVERY.value,
            {
                "room_id": room_id,
                "seq": seq,
                "member_name": member_name,
                "outcome": outcome,
            },
        )
        # Phase 5 event registry — class-2 bridge (T5.4/L-10): the shared
        # helper's ONE observation covers every _emit_delivery_event
        # caller (each call emits exactly one row).
        _event_registry_record("event_bus:room_tag_delivery",
                               instance_id=instance_id,
                               room_id=room_id, seq=seq, outcome=outcome)

    def _notification_text(self, room_id: str, sender_name: str, seq: int) -> str:
        text = f"Room {room_id} · new tagged message from {sender_name} (seq {seq})"
        if len(text) > 300:
            text = text[:297] + "..."
        return text

    def _revive_notification_text(
        self,
        *,
        room_id: str,
        sender_name: str,
        seq: int,
        excerpt: str,
    ) -> str:
        """The REVIVE notification — it carries the ROW.

        The plain ``_notification_text`` ("new tagged message from X (seq
        N)") is too thin for a WAKE: a woken seat must know WHAT it was
        interrupted for. So the revive text carries the seq, the author
        and a bounded excerpt of the post (≤200 chars; the whole text is
        capped too).
        """
        bounded = (excerpt or "").strip()[:_REVIVE_EXCERPT_MAX_CHARS]
        text = (
            f"[ROOM INTERRUPT — you were woken] room={room_id} · "
            f"{sender_name} tagged you (seq {seq}) · "
            f"excerpt: \"{bounded}\""
        )
        if len(text) > _REVIVE_TEXT_MAX_CHARS:
            text = text[: _REVIVE_TEXT_MAX_CHARS - 3] + "..."
        return text

    # ── the author-facing lines ───────────────────────────────────────────
    #
    # ONE line per outcome — the AUTHOR is told what happened to the row
    # they wrote. The lines carry NO content beyond the state and the age
    # (the excerpt stays in the durable rows).

    @staticmethod
    def _humanize_age(age_seconds: int | None) -> str:
        """``11d`` / ``3h`` / ``17m`` / ``45s`` — the seat's last-turn age."""
        if age_seconds is None:
            return "an unknown time ago"
        seconds = int(age_seconds)
        if seconds < 60:
            return f"{seconds}s ago"
        if seconds < 3600:
            return f"{seconds // 60}m ago"
        if seconds < 86400:
            return f"{seconds // 3600}h ago"
        return f"{seconds // 86400}d ago"

    def _seat_state_phrase(
        self, liveness: str | None, age_seconds: int | None
    ) -> str:
        """The seat's state in one phrase ("has been gone 11d")."""
        if liveness == LIVENESS_SLEEPING:
            return (
                f"is sleeping (its last turn ended "
                f"{self._humanize_age(age_seconds)})"
            )
        if liveness == LIVENESS_GONE:
            if age_seconds is None:
                return "has no measurable last turn (it is gone)"
            return f"has been gone {self._humanize_age(age_seconds)}"
        if liveness == LIVENESS_LIVE:
            return "is live"
        return "is in an unknown state"

    def _route_warning(
        self, member_name: str, liveness: str | None, age_seconds: int | None
    ) -> str:
        """The route line — the author is told the route was HELD."""
        return (
            f"routed to {member_name} — {member_name} "
            f"{self._seat_state_phrase(liveness, age_seconds)} "
            f"(a `to:` route never wakes the addressee)"
        )

    def _bounce_warning(
        self,
        member_name: str,
        liveness: str | None,
        age_seconds: int | None,
        reason: str | None,
        outcome: str,
    ) -> str:
        """The bounce line — the author is told the row did NOT arrive."""
        if outcome != OUTCOME_BOUNCED:
            return (
                f"{member_name} {self._seat_state_phrase(liveness, age_seconds)} "
                f"— the row was NOT delivered and stays durable"
            )
        refusal = f" (the revive was refused: {reason})" if reason else ""
        return (
            f"{member_name} {self._seat_state_phrase(liveness, age_seconds)}"
            f"{refusal} — the row was NOT delivered; a durable proposal was "
            f"minted instead (options: revive | reroute | answer in-room)"
        )

    def _revive_warning(
        self, member_name: str, age_seconds: int | None
    ) -> str:
        """The revive line — the author is told the seat was woken."""
        return (
            f"{member_name} was sleeping (its last turn ended "
            f"{self._humanize_age(age_seconds)}) — it was woken and the row "
            f"was delivered to it"
        )

    # ── boot delivery ─────────────────────────────────────────────────────

    async def boot_deliver(self, engine: Engine) -> dict[str, Any]:
        """Boot-time delivery: re-derive tagged undelivered rows and route
        per the lane map. Proposals/notices stay durable pending (no
        routing) per pinned pair #2.

        F-1 gate: only RESOLVED TAGGED targets are routed. The substrate
        deliberately over-includes — one (member, row) pair per member
        whose cursors sit behind ANY tagged row (repository.py SEMANTICS
        NOTE, P1 resolution #1) — so each pair's target resolution runs
        HERE (route_post's resolver semantics: active roster, name or
        32-hex-UUID identity) BEFORE any lane assignment, CAS flip, or
        cursor advance. Non-target pairs (untagged members and
        addressed-only addressees — the addressed dimension is
        digest/no-wake alive and boot never re-routes notices, D4 pair)
        skip as neither delivered nor deferred (A-P3-20 skip
        discipline).

        Returns a counts dict (mirrors run_room_boot_regen, plus
        ``filtered_not_targets``; with the room feature switched OFF —
        D-ARR-6 — the pass routes NOTHING and the counts carry
        ``feature_disabled: True`` so the boot log says why).
        """
        if not resolve_room_feature_enabled():
            # The feature switch: the boot pass wakes nobody. The rows
            # stay durable above their cursors and re-derive on the
            # next boot with the feature on.
            self._logger.info(
                "room boot delivery skipped: the room feature is off"
            )
            return {
                "pending_rows": 0,
                "rooms_with_pending": 0,
                "members_with_pending": 0,
                "delivered": 0,
                "deferred": 0,
                "filtered_not_targets": 0,
                "feature_disabled": True,
            }
        repo = RoomRepository(engine)
        pending = await asyncio.to_thread(repo.derive_undelivered_tagged)
        rooms = sorted({row["room_id"] for row in pending})
        members = sorted({row["instance_id"] for row in pending})
        # For each pending (member, row) pair, route the tagged row.
        # We need the post payload; reconstruct a minimal post dict from
        # the room log.
        delivered = 0
        deferred = 0
        filtered = 0
        # F-1: resolved target identities per (room_id, seq) — the same
        # post can carry many over-included member pairs; resolve its
        # tag set once per post, not once per pair.
        target_identities: dict[tuple[str, int], tuple[set[str], set[str]]] = {}
        for row in pending:
            try:
                # Fetch the message row to get full post payload.
                msgs = await self._room.read_messages(
                    row["room_id"],
                    caller_instance_id=row["instance_id"],
                    after_seq=row["seq"] - 1,
                    limit=1,
                )
                post = None
                for m in msgs:
                    if int(m["seq"]) == int(row["seq"]):
                        post = m
                        break
                if post is None:
                    # Defensive: the window must contain exactly the pending seq.
                    continue
                # F-1 gate: route only RESOLVED TAGGED targets. The old
                # comment here claimed derive_undelivered_tagged "already
                # filtered tagged non-empty" — it filters ROWS with a
                # non-empty tag LIST, never members INTO the tag set: the
                # substrate deliberately over-includes (repository.py
                # SEMANTICS NOTE, P1 resolution #1), and pre-fix boot
                # trusted the over-included pairs, so a post tagged only
                # to X woke, CAS-flipped, and cursor-advanced every
                # untagged member (including the owner) at boot.
                # Resolution is route_post's resolver semantics IDENTICAL
                # (§6 / A-P3-6): active roster, member_name match or
                # 32-hex UUID→instance_id match; unresolvable names are
                # not targets. The filter gates BEFORE any lane
                # assignment, CAS flip, or cursor advance.
                cache_key = (row["room_id"], int(row["seq"]))
                if cache_key not in target_identities:
                    target_identities[cache_key] = (
                        await self._resolve_tagged_target_identities(
                            room_id=row["room_id"], post=post
                        )
                    )
                t_names, t_iids = target_identities[cache_key]
                if (
                    row["member_name"] not in t_names
                    and row["instance_id"] not in t_iids
                ):
                    # Not a resolved target. Untagged members receive
                    # NOTHING at boot. Addressed-only addressees skip
                    # too: addressing is digest/no-wake for alive
                    # members (§4.4, F3 pin) and boot never re-routes
                    # addressed-to-terminal notices (D4 pair, pinned
                    # pair #2) — the row stays durable above the cursor
                    # and re-derives until the member's read path
                    # consumes it. Counts as neither (A-P3-20).
                    filtered += 1
                    continue
                member = await self._room.get_member(row["room_id"], row["instance_id"])
                if member is None:
                    continue
                room = await self._room.get_room(row["room_id"])
                if room is None:
                    continue
                # Tagged lane only at boot (proposals stay pending).
                # We invoke the tagged lane for the member; if it mints a
                # proposal, that's allowed (tagged terminal → proposal is
                # the lane-(c) outcome, and the proposal row is durable).
                # Pinned pair #2 (absolute wording, A-P3-21): proposals
                # are NEVER parent-routed at boot — enforced by the
                # at_boot flag (mint-only terminal branch), which also
                # covers the ms-scale nick where the member flips
                # terminal between the status read above and the lane's
                # own re-read.
                status = await self._room.get_instance_status(row["instance_id"])
                if status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
                    # ONE implementation of the terminal branch (H2) —
                    # at_boot=True ⇒ MINT-ONLY (pinned pair #2), so the
                    # parent is NEVER routed at boot.
                    parent_iid = await self._notice_target_instance_id(
                        room, member["instance_id"]
                    )
                    outcome = await self._terminal_outcome(
                        room_id=row["room_id"],
                        post=post,
                        member=member,
                        trigger=_TRIGGER_TAG_TERMINAL,
                        parent_iid=parent_iid,
                        at_boot=True,
                    )
                    if outcome == "deferred_cursor":
                        # F1/A-P3-22: no durable proposal row — the cursor
                        # advance would permanently hide the notification.
                        deferred += 1
                        continue
                    delivered += 1
                    continue
                # Otherwise, route normally (injection/enqueue/park).
                # at_boot=True (A-P3-21): a member flipping terminal
                # between the status read above and the lane's re-read
                # must still take the mint-only boot branch — NEVER the
                # parent-routing branch (pinned pair #2, absolute).
                outcome = await self._tagged_lane(
                    room_id=row["room_id"],
                    post=post,
                    member=member,
                    sender_instance_id=post["author_instance_id"],
                    sender_member_name=post["author_name"],
                    room=room,
                    at_boot=True,
                )
                # Outcome-faithful counting: delivered = the cursor
                # advanced this pass (injected / enqueued / proposal);
                # deferred = the row stays above the cursor and will be
                # re-derived next boot (deferred_cursor / parked_paused).
                outcome = str(outcome.get("outcome") or "deferred_cursor")
                if outcome in ("deferred_cursor", "parked_paused"):
                    deferred += 1
                else:
                    delivered += 1
            except Exception as exc:  # noqa: BLE001
                self._logger.warning(
                    "boot deliver row failed (room=%s seq=%s member=%s): %r",
                    row["room_id"], row["seq"], row["instance_id"], exc,
                )
        counts = {
            "pending_rows": len(pending),
            "rooms_with_pending": len(rooms),
            "members_with_pending": len(members),
            "delivered": delivered,
            "deferred": deferred,
            "filtered_not_targets": filtered,
        }
        self._logger.info(
            "room boot delivery: pending_tagged=%d delivered=%d deferred=%d "
            "filtered_not_targets=%d rooms=%d members=%d",
            counts["pending_rows"], delivered, deferred, filtered,
            len(rooms), len(members),
        )
        return counts

    async def _resolve_tagged_target_identities(
        self, *, room_id: str, post: dict[str, Any]
    ) -> tuple[set[str], set[str]]:
        """Resolve a post's tagged names against the room's ACTIVE roster —
        route_post's resolver semantics IDENTICAL (§6 / A-P3-6): a tag
        matches an active roster member_name, or a UUID-shaped tag
        resolves to an active roster instance_id (32-hex OR the 36-char
        dashed form — P5 constraint (a)); unresolvable names are NOT
        targets (route_post warns + skips them). LEFT members are not on
        the active roster, so a tag to a LEFT member resolves to nothing.
        Returns the resolved targets as (member_name set, instance_id
        set). Reads ride the room's fail-closed read predicate with the
        post AUTHOR as caller — the same predicate route_post's roster
        read uses (sender = author); a NON-MEMBER author (a system
        producer's durable row, D-ARR-8) degrades to the machinery
        read through :meth:`_route_roster`, so a producer's tagged row
        boot-delivers exactly like a member's."""
        roster, _author_is_member = await self._route_roster(
            room_id=room_id, author_instance_id=str(post["author_instance_id"])
        )
        resolved, _warnings = resolve_room_targets(
            roster, list(post.get("tagged_members") or []), kind="tag"
        )
        names = {m["member_name"] for m in resolved}
        iids = {m["instance_id"] for m in resolved}
        return names, iids

    # ── the roster read + the system-producer delivery seam ──────────────

    async def _route_roster(
        self, *, room_id: str, author_instance_id: str
    ) -> tuple[list[dict[str, Any]], bool]:
        """The ACTIVE roster a route resolves its targets against.

        CONTRACT: the AUTHOR's own fail-closed read first —
        ``list_members(caller_instance_id=<author>, active_only=True)``,
        the roster read the router always used (the author's membership
        is what the access predicate needs). A NON-MEMBER author (a
        SYSTEM PRODUCER: the sweep's sentinel author id holds no seat,
        and ``append_message`` never checks membership — D-ARR-8)
        cannot read the roster through that predicate, so the read
        DEGRADES to the machinery-only roster
        (``RoomRepository.list_active_member_rows`` — ids, names,
        roles, agent ids, states; no cursor internals, no ACL) instead
        of raising: a producer's ``@tag`` must still reach its target.

        Returns ``(roster, author_is_member)``. The boolean is what the
        caller WARNS on (``author-not-a-member``) — the degradation is
        never silent.

        Failure modes: never raises FOR THE DEGRADATION ITSELF. The
        author's read is attempted EXACTLY as before — only its typed
        ``RoomNotFoundError`` (the author is not a member / the room is
        gone) takes the machinery bridge; any OTHER fault propagates
        as it always did (the member path is byte-identical). A failed
        machinery read yields ``([], False)`` — the resolver's
        unresolvable-warning carries the truth (an empty roster
        resolves no target; the post still succeeds, architecture §4.4).
        """
        try:
            roster = await self._room.list_members(
                room_id, caller_instance_id=author_instance_id, active_only=True
            )
            return list(roster), True
        except RoomNotFoundError:
            # The author is not a member (or the room is gone) — the
            # machinery read below is the system-producer bridge.
            pass
        try:
            roster = await asyncio.to_thread(
                self._room._repo.list_active_member_rows, room_id
            )
        except Exception as exc:  # noqa: BLE001 — degrade, never raise
            self._logger.warning(
                "room route machinery roster read failed (room=%s): %r",
                room_id,
                exc,
            )
            return [], False
        return list(roster), False

    def _tree_root_sync(self, instance_id: str) -> str | None:
        """The instance's tree root — the membership scope anchor.

        Sync call — the seam runs it inside ``asyncio.to_thread``. The
        instance repository is built over the ROOM engine (the seam has
        no manager dependency to lean on: a bare engine + a room
        service is a valid delivery configuration).

        Failure modes: ``None`` for an unknown instance or an
        unreadable row — the grant's admission then fails CLOSED on
        root resolution (never a wrong seat).
        """
        try:
            from daemon.repositories.instance.repository import (
                SQLModelInstanceRepository,
            )

            repo = SQLModelInstanceRepository(engine=self._room._repo._engine)
            root = repo.get_tree_root_id(instance_id)
        except Exception as exc:  # noqa: BLE001 — fail-closed
            self._logger.warning(
                "room seam tree-root resolution failed (instance=%s): %r",
                instance_id,
                exc,
            )
            return None
        return root if isinstance(root, str) and root else None

    async def deliver_system_tagged_post(
        self,
        *,
        room_id: str,
        author_instance_id: str,
        author_name: str,
        text_body: str,
        tagged_instance_ids: Sequence[str],
    ) -> dict[str, Any]:
        """A SYSTEM PRODUCER's tagged post — append AND route (D-ARR-8).

        THE MEASURED GAP THIS CLOSES (design §0.6): the service-level
        ``append_message`` writes the row and NOTHING else —
        :meth:`route_post` was called from exactly one place (the
        ``room_post`` tool) — so the futurer sweep's ``@tag`` reached
        nobody until the seat's next turn, and after the rebuild the
        default channel is in neither the digest nor the nudge. This
        seam is the producer's ONE way through: it appends the durable
        row and then routes it through :meth:`route_post` ⇒ the tagged
        live seat is INTERRUPTED by the SAME lane machinery a
        hand-written ``@name`` post uses (injection for a running seat,
        the enqueue family for idle/queued/waiting, the revive window
        for a sleeping seat, the bounce notice for a gone seat). The
        tagged lane's semantics are NOT changed — this is a composition
        entry, not a lane.

        The census→roster gap (the sweep targets the most recent LIVE
        Ari by CENSUS liveness, never by roster membership): a target
        with NO ACTIVE seat is GRANTED one through
        ``RoomChatService.grant_room_seat`` — but ONLY when the room is
        the default channel (the one channel whose rule is "every live
        Ari holds a seat"; a topic channel is entered only by the
        instance's own ``room_join`` act) and only with the feature
        switch on. Two guards, in order: the house's ONE death
        predicate (``is_reclaimable_instance_status`` — a dead or absent
        instance is never seated) and the grant's own fail-closed guard
        (the agent id read from the INSTANCE ROW, never a claim — a
        non-Ari row is refused). Either refusal reports the target
        UNROUTABLE and the post continues.

        With the room feature switched OFF (D-ARR-6) the durable row is
        still appended (the log is not a UI) and NOTHING is granted or
        routed: the answer carries the ``feature-disabled`` warning.

        Args:
            room_id: the target room.
            author_instance_id: the producer's author id (the sweep's
                sentinel id — it holds no seat, which is the point).
            author_name: the producer's display name on the row.
            text_body: the post body (the append's own caps apply).
            tagged_instance_ids: the target INSTANCE ids (the census
                vocabulary — the sweep tags by id, never by name).

        Returns:
            The routing summary in :meth:`route_post`'s published shape
            (``tag_outcomes`` / ``addressed_outcomes`` / ``warnings``)
            plus the additive facts the caller needs to say what
            happened: ``post`` (the appended row payload, or ``None``
            when nothing was appended — the room was absent/purged),
            ``granted_seats`` (the targets this call seated) and
            ``unroutable_targets`` (the targets that resolved to no
            seat). ``tagged_members`` on the row are the resolved
            member NAMES (names resolve exactly; the ids ride the
            census).

        Failure modes: the APPEND's own typed errors
        (:class:`~daemon.repositories.room.repository.RoomNotFoundError`
        / ``RoomClosedError``) PROPAGATE — nothing was written, and the
        caller owns that policy exactly as it did when it called
        ``append_message`` itself. Everything else degrades to a
        warning: the roster read, a refused grant, a routing fault
        AFTER the durable append (the row is in the log — raising would
        invite a duplicate re-post), and the feature switch.
        """
        warnings: list[dict[str, str]] = []
        room = await self._room.get_room(room_id)
        if room is None:
            return {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": [
                    _warning_entry(
                        ROUTING_WARNING_KIND_ROOM,
                        room_id,
                        ROUTING_WARNING_ROOM_NOT_FOUND,
                    )
                ],
                "post": None,
                "granted_seats": [],
                "unroutable_targets": list(tagged_instance_ids),
            }
        feature_on = resolve_room_feature_enabled()
        default_channel = is_default_channel(room)
        roster, author_is_member = await self._route_roster(
            room_id=room_id, author_instance_id=author_instance_id
        )
        if not author_is_member:
            # The producer holds no seat — the roster came from the
            # machinery read. Say so; never silently.
            warnings.append(
                _warning_entry(
                    ROUTING_WARNING_KIND_POST,
                    author_name or author_instance_id,
                    ROUTING_WARNING_AUTHOR_NOT_A_MEMBER,
                )
            )
        by_iid = {str(m.get("instance_id") or ""): m for m in roster}
        resolved: list[dict[str, Any]] = []
        granted_seats: list[str] = []
        unroutable: list[str] = []
        for raw_target in tagged_instance_ids:
            target_iid = str(raw_target or "")
            if not target_iid:
                continue
            member = by_iid.get(target_iid)
            if member is None and default_channel and feature_on:
                # The census→roster bridge: a live Ari with no seat IS
                # the defect state the rebuild repairs. The house's ONE
                # death predicate decides first — a seat is granted to
                # a LIVE instance only (the reclaim sweep would retire a
                # dead seat anyway; ``completed`` is LIVE for seat
                # purposes — the between-turns resting state of an Ari).
                # The grant's own guard (instance row exists + agent_id
                # is an Ari, read from the ROW) is the authority; a
                # refusal is a warning, never a lost post. (With the
                # switch OFF nothing is granted — the loop reports the
                # target unroutable and the append still lands below.)
                status = await self._room.get_instance_status(target_iid)
                if is_reclaimable_instance_status(status):
                    warnings.append(
                        _warning_entry(
                            ROUTING_WARNING_KIND_POST,
                            target_iid,
                            ROUTING_WARNING_TARGET_DEAD,
                        )
                    )
                else:
                    tree_root = await asyncio.to_thread(
                        self._tree_root_sync, target_iid
                    )
                    try:
                        granted = await self._room.grant_room_seat(
                            room_id=room_id,
                            instance_id=target_iid,
                            joiner_tree_root=tree_root,
                        )
                    except RoomJoinError as exc:
                        self._logger.info(
                            "room seam seat grant refused (room=%s target=%s): %s",
                            room_id,
                            target_iid,
                            type(exc).__name__,
                        )
                        warnings.append(
                            _warning_entry(
                                ROUTING_WARNING_KIND_POST,
                                target_iid,
                                ROUTING_WARNING_GRANT_REFUSED,
                            )
                        )
                    else:
                        member = granted
                        granted_seats.append(target_iid)
            if member is None:
                unroutable.append(target_iid)
                warnings.append(
                    _warning_entry(
                        ROUTING_WARNING_KIND_POST,
                        target_iid,
                        ROUTING_WARNING_TARGET_UNROUTABLE,
                    )
                )
                continue
            resolved.append(member)
        appended = await self._room.append_message(
            room_id=room_id,
            author_instance_id=author_instance_id,
            author_name=author_name,
            text_body=text_body,
            tagged_members=[str(m.get("member_name") or "") for m in resolved],
        )
        if not feature_on:
            # The log is not a UI: the row is durable, nobody is woken.
            warnings.append(
                _warning_entry(
                    ROUTING_WARNING_KIND_ROOM,
                    room_id,
                    ROUTING_WARNING_FEATURE_DISABLED,
                )
            )
            return {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": warnings,
                "post": appended,
                "granted_seats": granted_seats,
                "unroutable_targets": unroutable,
            }
        try:
            routing = await self.route_post(room_id=room_id, post=appended)
        except Exception as exc:  # noqa: BLE001 — the row is durable; report, never raise
            self._logger.warning(
                "room seam routing failed after the durable append "
                "(room=%s seq=%s): %r",
                room_id,
                appended.get("seq"),
                exc,
            )
            routing = {
                "tag_outcomes": [],
                "addressed_outcomes": [],
                "warnings": [
                    _warning_entry(
                        ROUTING_WARNING_KIND_POST,
                        str(appended.get("seq") or ""),
                        ROUTING_WARNING_ROUTING_FAILED,
                    )
                ],
            }
        merged: list[dict[str, str]] = list(warnings)
        for entry in routing.get("warnings") or ():
            if entry not in merged:
                merged.append(entry)
        return {
            "tag_outcomes": list(routing.get("tag_outcomes") or ()),
            "addressed_outcomes": list(routing.get("addressed_outcomes") or ()),
            "warnings": merged,
            "post": appended,
            "granted_seats": granted_seats,
            "unroutable_targets": unroutable,
        }
