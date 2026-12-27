"""The room repository — engine-passed sync CRUD over the chat substrate.

Layer discipline (the POK / memoir precedent): this module NEVER builds
an engine and NEVER reads an ambient ``POSTGRES_*`` variable — the
repository is a thin wrapper around the CALLER'S engine
(``manager._engine``). Tests use a throwaway file-backed SQLite engine;
no ``InstanceManager`` is ever constructed.

What lives here (mechanics only, no policy):

* ``create_room`` — the transactional room birth: the ``chatrooms`` row
  + the OWNER membership row (``role=owner``, both cursors 0 — D2) in
  ONE commit.
* ``close_room`` — the ONLY producer of the ``closed`` state: the
  forward-only ``active → closed`` transition (architecture §3/§5 —
  "close = parent tool only"), stamping ``closed_at``. The P-close
  GC arm (``state=closed AND closed_at < now − 14d`` → purge) is
  unreachable without it — the predicate was ratified, the producer
  was missing.
* ``append_message`` — the per-room monotonic-seq append. The seq is
  assigned by a SINGLE-STATEMENT INSERT
  (``INSERT ... SELECT COALESCE(MAX(seq), 0) + 1 ...``) so no read-max
  race exists inside the statement; ``UNIQUE(room_id, seq)`` is the
  DB-level backstop. Callers MUST hold the per-room lock from
  ``daemon/repositories/room/service.py`` — the lock is the
  single-daemon write-ordering primitive (architecture §1.3 "Seq").
* ``advance_read_cursor`` / ``advance_delivered_cursor`` — the two
  monotonic cursors (MAX guards via ``WHERE cursor < :seq``).
* ``read_messages`` / ``unread_count`` — room-scoped reads behind the
  FAIL-CLOSED predicate: active member (owner included — the seeded
  row) ∪ owner-ancestry chain. A LEFT member and a non-member both get
  the typed NOT-FOUND (the room "does not exist" for them — no
  existence leak). Purged rooms have no rows ⇒ the same typed
  not-found (R2: purged = nonexistent).
* ``purge_room`` — the R2 transaction: ONE content-free ``room_purged``
  event row (ids + counts only) inserted in the SAME transaction, then
  ``room_messages`` → ``chatroom_members`` → ``chatrooms`` deletes —
  commit or roll back atomically. NO archive tables, NO tombstone.
* ``derive_undelivered_tagged`` — the boot regeneration snapshot
  (P1): TAGGED rows with
  ``seq > max(last_read_seq, last_delivered_seq)`` for ACTIVE members
  INCLUDING THE OWNER, across rooms in ``active | closed`` (purged
  rooms have no rows). PURE re-derivation — it routes, wakes, and
  revives NOTHING (the pinned pair, architecture §10).
* ``list_instance_liveness`` / ``get_instance_liveness`` — the SEAT
  LIVENESS read: the instance status + the age of the seat's last turn
  (``instances.last_activity_at``) + the superseded flag, in ONE
  statement for N ids (the ``[TEAM ROOM]`` block must never issue N
  queries). The seat's liveness is NOT the roster's opinion — an
  ACTIVE membership row means "member", not "live".
* ``derive_pending_for_member`` — the DURABLE "waiting for me"
  derivation: the rows addressed OR tagged to THIS member, above THIS
  member's cursor PAIR, with the member's own posts excluded.
* ``unread_count_excluding_self`` — the unread count WITHOUT the
  member's own posts (the baseline count includes them).
* ``cas_instance_status_to_running`` — the P3 lane-(b) CAS over the
  ``instances`` table (NOT a room table): atomically flips status to
  ``running`` iff it is in the caller-derived allowed set, returning
  the affected rowcount.
* ``emit_room_event`` — the content-free ``room_*`` EventKind
  emission surface (ids/counts/outcomes only, never message text).

Policy (caps, admission, tag/address resolution, lane routing, nudges)
lives in the later phases (P2–P5); this file deliberately has none.

Event-loop discipline: every method here is SYNC and blocks its
thread. Async callers MUST go through
``daemon/repositories/room/service.py`` which wraps each call in
``asyncio.to_thread`` (the canonical off-loop idiom — exemplar
``instance_messaging.py:1179-1184``). NEVER call these methods
directly on the event loop (house constraint §4, v0.27.14-class).

**Why this file is large (~1,912 lines).** The 1,000–3,000-line band
requires a why-large note: ONE SQLModel table family with ONE
transactional writer per table and the ONE purge transaction are
co-located here on purpose — the transactional boundaries stay
readable as a single unit.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Collection, Sequence
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import bindparam, or_, text as sql_text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from daemon.repositories.event.models import Event, EventKind
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import membership as _membership
from daemon.repositories.room.models import (
    ARI_ROOM_JOIN_AGENT_IDS,
    ChatRoom,
    ChatRoomMember,
    RoomMemberRole,
    RoomMemberState,
    RoomMessage,
    RoomMessageKind,
    RoomState,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    default_channel_sql_exclusion,
    is_global_system_room,
)
from daemon.repositories.infra.types import JSONBType
from daemon.services.event_registry import record as _event_registry_record

__all__ = [
    "RoomError",
    "RoomNotFoundError",
    "RoomClosedError",
    "RoomNotOwnerError",
    "MemberNotFoundError",
    "MemberNameCollisionError",
    "RoomSeqConflictError",
    "RoomJoinError",
    "RoomJoinUnknownRoomError",
    "RoomJoinRoomStateError",
    "RoomJoinCrossTreeError",
    "RoomJoinMemberCapError",
    "RoomJoinRoomCapError",
    "RoomJoinNotAMemberError",
    "RoomGrantNotEligibleError",
    "RoomLeaveOwnerError",
    "RoomRepository",
]

# Re-exported join/leave vocabulary (membership module owns the
# definitions; the repository is the callers' one-stop import). This
# binding MUST precede the MemberNameCollisionError class body below —
# the dual-family collision (RoomError + RoomJoinError) consumes the
# name at class-creation time.
RoomJoinError = _membership.RoomJoinError
RoomJoinUnknownRoomError = _membership.RoomJoinUnknownRoomError
RoomJoinRoomStateError = _membership.RoomJoinRoomStateError
RoomJoinCrossTreeError = _membership.RoomJoinCrossTreeError
RoomJoinMemberCapError = _membership.RoomJoinMemberCapError
RoomJoinRoomCapError = _membership.RoomJoinRoomCapError
RoomJoinNotAMemberError = _membership.RoomJoinNotAMemberError
RoomGrantNotEligibleError = _membership.RoomGrantNotEligibleError
RoomLeaveOwnerError = _membership.RoomLeaveOwnerError
ROOM_MAX_ACTIVE_ROOMS_PER_TREE = _membership.ROOM_MAX_ACTIVE_ROOMS_PER_TREE

logger = logging.getLogger(__name__)

# Ancestry-walk bound — mirrors ``instance/repository.py``'s
# ``_MAX_TRAVERSAL_DEPTH`` guard shape (fail-closed on pathological
# parent cycles: the walk gives up and the caller is simply not in the
# chain ⇒ typed not-found).
_ANCESTRY_WALK_DEPTH = 256

# The nest-wide list's server-side clamp (NEW local constant — NOT
# daemon/constants.py MAX_PAGE_LIMIT, which is 100). The clamp PATTERN
# (daemon/routers/instances.py:486) is a shape precedent only.
ROOM_LIST_MAX_LIMIT = 500


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_room_id() -> str:
    return str(uuid.uuid4())


# ── Typed errors (fail-closed vocabulary) ─────────────────────────────────


class RoomError(Exception):
    """Base class for every typed room-repository failure."""


class RoomNotFoundError(RoomError):
    """The room does not exist for THIS caller.

    Raised for: a genuinely absent room_id, a PURGED room (R2 — purged
    = nonexistent, no tombstone), and — fail-closed — a room that
    exists but that the caller cannot see (LEFT member / non-member:
    the read predicate reports not-found rather than access-denied so
    room existence never leaks across the boundary).
    """


class RoomClosedError(RoomError):
    """The room exists and is readable, but its state is ``closed`` —
    posts are refused (capability row: closed = read-only)."""


class RoomNotOwnerError(RoomError):
    """The caller is not the room's OWNER.

    The close transition is OWNER-ONLY (architecture §3/§5: "close =
    parent tool only"): the OWNER is the parent that opened the room.
    Raised fail-closed by :meth:`RoomRepository.close_room` — the
    predicate is enforced HERE (the DB layer), not only in the tool
    body, so a caller that bypasses the tool cannot close a room it
    does not own.
    """


class MemberNotFoundError(RoomError):
    """No membership row for (room_id, instance_id)."""


class MemberNameCollisionError(RoomError, RoomJoinError):
    """``UNIQUE(room_id, member_name)`` refused the insert — the
    per-room naming-registry backstop (P2 owns the suffix registry;
    P1 only surfaces the typed refusal).

    DUAL FAMILY, deliberate: it stays a :class:`RoomError` (this
    module's typed repository vocabulary) AND becomes a
    :class:`~daemon.repositories.room.membership.RoomJoinError`
    because it is semantically a JOIN failure — the spawn aborted
    because the room could not admit the member under its name. That
    routes it into the spawn tool's room-join handler, which matches
    it BEFORE the 5 admission-refusal texts and surfaces the DISTINCT
    commit-time message (catch-site audit 2026-11-15: the only
    ``except RoomJoinError`` site is the spawn tool; nothing catches
    ``RoomError``/``MemberNameCollisionError`` directly, so the only
    behavioral delta is the intended one).
    """


class RoomSeqConflictError(RoomError):
    """``UNIQUE(room_id, seq)`` refused the append.

    Reachability (RK-13 amended — the old "never expected" claim was
    an over-claim): WITHIN one daemon the per-room lock makes the
    append single-writer, but the lock REGISTRY is an LRU capped at
    ``MAX_ROOM_LOCKS`` — at >1000 cycling rooms the eviction can drop
    a lock that is CURRENTLY HELD, letting a second writer enter the
    same room concurrently. The consequence is bounded and benign per
    the accepted RK-13 posture (architecture §1.4: the lock is a
    THROUGHPUT layer; correctness lives in the DB backstop): exactly
    one winner, the loser surfaces THIS typed error, and the next
    append self-heals to ``MAX(committed seq) + 1`` (no duplicate, no
    gap, no skip). Always surfaced, never swallowed.
    """


def is_room_member_integrity(exc: BaseException) -> bool:
    """Non-raising fingerprint probe — True iff the IntegrityError is
    the room member-name ``UNIQUE(room_id, member_name)`` fire (the
    ONLY room-table write the spawn commit makes).

    The lifecycle's spawn-commit re-typing GATES on this: a matching
    error re-types to :class:`MemberNameCollisionError`; every other
    IntegrityError (instances-PK, hierarchy, anything non-room)
    propagates UN-RE-TYPED. The fingerprints are the SAME strings the
    raising classifier below matches — one source, extracted here so
    the gate can probe without raising.
    """
    msg = str(exc).lower()
    return (
        "uq_chatroom_members_room_member_name" in msg
        or (
            "chatroom_members.room_id, chatroom_members.member_name"
            in msg
        )
    )


def raise_typed_member_integrity(
    exc: IntegrityError, room_id: str, member_name: str
) -> None:
    """Classify a membership-write IntegrityError → typed failure.

    Module-level (public) so cross-module callers — the lifecycle's
    spawn commit — classify without reaching into the repository
    class. The staticmethod ``RoomRepository._raise_typed_integrity``
    remains as a thin delegating wrapper over this function.
    """
    # Constraint FINGERPRINTS ONLY (the shared probe above is the
    # single source): the named UNIQUE constraint (PG / name-reporting
    # drivers) or the other driver's dotted-pair column message. A
    # bare ``member_name`` substring over-matches — a composite-PK
    # duplicate or any other violation must fall through to the base
    # RoomError, never the name-collision type.
    if is_room_member_integrity(exc):
        raise MemberNameCollisionError(
            f"member_name={member_name!r} already registered in "
            f"room={room_id} (UNIQUE(room_id, member_name) backstop)"
        ) from exc
    raise RoomError(
        f"room write integrity failure for room={room_id}: {exc}"
    ) from exc


def is_purge_fk_integrity(exc: BaseException) -> bool:
    """FK-shape probe for the purge path — True iff the IntegrityError
    message matches the FK-violation fingerprint of EITHER driver:
    PG/psycopg3 reports the named-constraint form
    (``violates foreign key constraint``), SQLite the terse
    ``foreign key constraint failed`` (case folded here). One probe,
    both shapes — the purge must classify identically under either
    driver (P3 carry-over: purge FK-fingerprint classification).
    """
    msg = str(exc).lower()
    return "foreign key" in msg


def raise_typed_purge_integrity(exc: IntegrityError, room_id: str) -> None:
    """Purge-path classification (P3 carry-over: purge FK-fingerprint
    classification).

    The purge is child-first so an integrity failure here is abnormal;
    it surfaces typed as the base :class:`RoomError` either way (NO
    new exception class = no new call-site surface), but an FK-shaped
    failure gets its OWN label in the message — ``purge FK integrity
    failure`` — so a future referencing-table FK (a child table added
    without the child-first ordering) is distinguishable in logs from
    any other integrity shape. Deliberately uniform-raise: the
    fingerprint SHAPES the message, it does not change the type.
    """
    if is_purge_fk_integrity(exc):
        raise RoomError(
            f"purge FK integrity failure for room={room_id} "
            f"(child-first violated? a referencing table exists?): {exc}"
        ) from exc
    raise RoomError(
        f"purge integrity failure for room={room_id}: {exc}"
    ) from exc


# ── The single-statement seq-assigning append (module-level, built ONCE) ──
#
# ``INSERT ... SELECT COALESCE(MAX(seq), 0) + 1 ...`` so no read-max
# race exists inside the statement; ``UNIQUE(room_id, seq)`` is the
# DB-level backstop. RETURNING is supported by PG and by SQLite
# ≥ 3.35 — the house runner already gates on sqlite>=3.35. The JSON
# params carry the PYTHON LIST bound via the house dialect-aware
# JSONBType — a raw json.dumps string binds as VARCHAR and PG refuses
# it (JSONB ≠ varchar); SQLite's JSON branch serializes the same
# list. (Driver fork caught by the PG proof run.) Per-call state
# travels only in the params dict at ``session.execute``.
_APPEND_MESSAGE_STMT = sql_text(
    "INSERT INTO room_messages ("
    "  room_id, seq, author_instance_id, author_name,"
    "  text, tagged_members, addressed_members, kind,"
    "  source_message_id, trigger, member,"
    "  resolution_warnings, tags,"
    "  created_at"
    ") SELECT "
    "  :room_id,"
    "  COALESCE(MAX(seq), 0) + 1,"
    "  :author_instance_id,"
    "  :author_name,"
    "  :text_body,"
    "  :tagged_members,"
    "  :addressed_members,"
    "  :kind,"
    "  :source_message_id,"
    "  :trigger,"
    "  :member,"
    "  :resolution_warnings,"
    "  :tags,"
    "  :created_at"
    " FROM room_messages WHERE room_messages.room_id = :room_id"
    " RETURNING id, seq"
).bindparams(
    bindparam("room_id"),
    bindparam("author_instance_id"),
    bindparam("author_name"),
    bindparam("text_body"),
    bindparam("tagged_members", type_=JSONBType),
    bindparam("addressed_members", type_=JSONBType),
    bindparam("kind"),
    bindparam("source_message_id"),
    bindparam("trigger"),
    bindparam("member"),
    bindparam("resolution_warnings", type_=JSONBType),
    bindparam("tags", type_=JSONBType),
    bindparam("created_at"),
)


# ── The room liveness reads (the "ONE truth about a seat" substrate) ──────
#
# Four READ-ONLY surfaces over the EXISTING room + instance substrate.
# They are the durable substrate the delivery router, the ``[TEAM
# ROOM]`` block and the room tool all read, so the three can never
# disagree about a seat.
#
# There is NO new table and NO new queue here: every statement reads
# the tables that already carry the truth (``instances``,
# ``chatroom_members``, ``room_messages``, ``instance_supersessions``).

#: THE bulk liveness read — ONE statement for N instance ids.
#:
#: The supersession predicate is ROW EXISTENCE against the PREDECESSOR
#: column — the house fence semantics (``daemon/services/supersession.py``
#: ``predecessor_is_fenced``): a row fences the predecessor whatever its
#: status (``pending`` / ``committed`` / ``error`` ALL fence).
_LIVENESS_SELECT_SQL = (
    "SELECT i.instance_id AS instance_id,"
    " i.status AS status,"
    " i.last_activity_at AS last_activity_at,"
    " EXISTS (SELECT 1 FROM instance_supersessions s"
    "  WHERE s.predecessor_instance_id = i.instance_id) AS superseded"
    " FROM instances i"
    " WHERE i.instance_id IN :ids"
)

#: The SAME read WITHOUT the supersession predicate — the fallback for
#: a database that does not carry the ``instance_supersessions`` table
#: (a pre-migration database). The seat is then reported as NOT
#: superseded: the flag is ADDITIVE, and its absence never invents a
#: supersession.
_LIVENESS_SELECT_SQL_NO_SUPERSESSION = (
    "SELECT i.instance_id AS instance_id,"
    " i.status AS status,"
    " i.last_activity_at AS last_activity_at,"
    " 0 AS superseded"
    " FROM instances i"
    " WHERE i.instance_id IN :ids"
)

#: THE durable "waiting for me" derivation (invariant I3).
#:
#: The conjuncts, in the statement:
#:
#:   * the member's OWN membership row, ACTIVE (``m.state``);
#:   * ``seq > BOTH`` cursors — ``(seq > last_read_seq AND seq >
#:     last_delivered_seq)``; exceeding BOTH = exceeding the MAX. An
#:     ``OR`` here would degrade the predicate to exceed-the-MIN and
#:     resurrect already-delivered rows (the pinned re-derivation
#:     predicate's own rule);
#:   * ``author_instance_id != :instance_id`` — THE MEMBER'S OWN POSTS
#:     NEVER COUNT (invariant I4);
#:   * the row is in the room.
#:
#: The TAGGED / ADDRESSED containment filter is applied in PYTHON (the
#: JSON emptiness + containment predicate differs across drivers — JSONB
#: arrives native on PG, TEXT on SQLite; the same discipline as
#: :meth:`derive_undelivered_tagged`).
_DERIVE_PENDING_FOR_MEMBER_SQL = (
    "SELECT msg.id AS message_id,"
    " msg.seq AS seq,"
    " msg.kind AS kind,"
    " msg.author_name AS author_name,"
    " msg.author_instance_id AS author_instance_id,"
    " msg.text AS text,"
    " msg.tagged_members AS tagged_members,"
    " msg.addressed_members AS addressed_members"
    " FROM chatroom_members m"
    " JOIN room_messages msg ON msg.room_id = m.room_id"
    " WHERE m.room_id = :room_id"
    "  AND m.instance_id = :instance_id"
    "  AND m.state = :member_active"
    "  AND (msg.seq > m.last_read_seq AND msg.seq > m.last_delivered_seq)"
    "  AND msg.author_instance_id != :instance_id"
    " ORDER BY msg.seq ASC"
)

#: THE own-post-free unread count (invariant I4): the same cursor
#: (``last_read_seq``) the existing unread count uses, MINUS the
#: member's own posts.
_UNREAD_EXCLUDING_SELF_SQL = (
    "SELECT COUNT(*)"
    " FROM chatroom_members m"
    " JOIN room_messages msg ON msg.room_id = m.room_id"
    " WHERE m.room_id = :room_id"
    "  AND m.instance_id = :instance_id"
    "  AND m.state = :member_active"
    "  AND msg.seq > m.last_read_seq"
    "  AND msg.author_instance_id != :instance_id"
)

#: The pending-row text cap — the excerpt a waiting-for-me projection
#: carries per row (the full text stays in the room log).
_PENDING_TEXT_MAX_CHARS = 200

#: The nudge's "WHO" list — the distinct author names of the unread
#: other-authored rows, in seq order, bounded to 3 (the nudge text is
#: short by construction: it names the senders, it does not list the
#: room).
_NUDGE_UNREAD_AUTHORS_MAX = 3


def _liveness_timestamp(raw: Any) -> datetime | None:
    """Parse a ``last_activity_at`` value into an aware UTC datetime.

    Accepts a ``datetime`` (the ORM / PG shape), an ISO-8601 string
    (SQLite's DATETIME storage shape — ``YYYY-MM-DD HH:MM:SS[.ffffff]``,
    the space-separated ISO variant) and a ``Z``-suffixed string.
    A NAIVE value is read as UTC (the house policy — see
    ``daemon/services/timestamps.to_utc_iso``); anything unparseable
    returns ``None`` (an UNKNOWN age, which the classifier treats as
    fail-closed).
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        parsed = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _liveness_payload(
    instance_id: Any,
    status: Any,
    last_activity_raw: Any,
    superseded: Any,
    *,
    now: datetime,
) -> dict[str, Any]:
    """Build ONE liveness row (the shared payload shape).

    ``age_seconds`` is ``now - last_turn_at`` and is ``None`` when the
    seat never ran a turn (``last_activity_at IS NULL``) — the shape
    the pure classifier consumes. A clock-skewed FUTURE stamp is
    clamped to age 0 (the seat is at least not old).
    """
    parsed = _liveness_timestamp(last_activity_raw)
    if parsed is None:
        last_turn_at = (
            None if last_activity_raw is None else str(last_activity_raw)
        )
        age_seconds: int | None = None
    else:
        last_turn_at = parsed.isoformat()
        age_seconds = int(max(0, (now - parsed).total_seconds()))
    return {
        "instance_id": str(instance_id),
        "status": None if status is None else str(status),
        "last_turn_at": last_turn_at,
        "age_seconds": age_seconds,
        "superseded": bool(superseded),
    }


def _is_missing_table_error(exc: BaseException) -> bool:
    """Is this a "the table does not exist" fault?

    SQLite says ``no such table``; PostgreSQL says ``relation ... does
    not exist`` / ``UndefinedTable``. Only a MISSING TABLE earns the
    supersession-less fallback — any other fault (a DB outage, a
    permission problem) must NOT trigger a second, differently-shaped
    read.
    """
    text = str(exc).lower()
    return (
        "no such table" in text
        or "does not exist" in text
        or "undefinedtable" in text
    )


# ── Detached payload shapes ────────────────────────────────────────────────


def room_payload(room: ChatRoom) -> dict[str, Any]:
    return {
        "room_id": room.room_id,
        "name": room.name,
        "tree_root_id": room.tree_root_id,
        "owner_instance_id": room.owner_instance_id,
        # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): the system-room
        # decision gate needs the kind. Additive — no consumer is
        # affected (no test pins the payload's key set).
        "system_kind": room.system_kind,
        "state": room.state,
        "closed_at": room.closed_at,
        "last_post_at": room.last_post_at,
        "message_count": room.message_count,
        "created_at": room.created_at,
        "updated_at": room.updated_at,
    }


def _room_readable(*, is_active_member: bool, owner_ancestry_ok: bool) -> bool:
    """The shared fail-closed read decision (single definition).

    A room is readable iff the caller is an active member (the owner's
    seeded row satisfies this) OR the caller is in the owner-ancestry
    chain. Fail-closed: False when both inputs are falsey. The "room
    row exists" conjunct stays with the caller — an absent/purged room
    never reaches either branch.
    """
    return is_active_member or owner_ancestry_ok


def member_payload(member: ChatRoomMember, working_tags: list[str] | None = None) -> dict[str, Any]:
    payload = {
        "room_id": member.room_id,
        "instance_id": member.instance_id,
        "member_name": member.member_name,
        "agent_id": member.agent_id,
        "role": member.role,
        "joined_at": member.joined_at,
        "last_read_seq": member.last_read_seq,
        "last_delivered_seq": member.last_delivered_seq,
        "state": member.state,
    }
    if working_tags is not None:
        payload["working_tags"] = working_tags
    return payload


def _message_payload(message: RoomMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "room_id": message.room_id,
        "seq": message.seq,
        "author_instance_id": message.author_instance_id,
        "author_name": message.author_name,
        "text": message.text,
        "tagged_members": list(message.tagged_members or []),
        "addressed_members": list(message.addressed_members or []),
        "kind": message.kind,
        "source_message_id": message.source_message_id,
        "trigger": message.trigger,
        "member": message.member,
        "resolution_warnings": list(message.resolution_warnings or []),
        "tags": list(message.tags or []),
        "created_at": message.created_at,
    }


def _decode_member_list(
    raw: Any,
    *,
    source: str,
    column: str,
    room_id: Any,
    message_id: Any,
    seq: Any,
) -> list[str]:
    """Decode a JSON member-list column into a list of member names.

    JSONB arrives NATIVE (list) on PG via psycopg3; JSON (TEXT) on
    SQLite. Handle both — json.loads on a native list would TypeError
    into the except and SILENTLY DROP the row (under-delivery).

    ``source`` names the calling query so the corrupt-JSON warning
    carries the right provenance; ``column`` names the column being
    decoded (``tagged_members`` / ``addressed_members``) so the two
    are distinguishable in the log. Corrupt JSON in a
    delivery-critical column is a data-integrity signal, NOT expected
    noise: the only writer (append_message) always binds valid JSON via
    JSONBType, so corruption means external mutation. WARN with the row
    identity so it neither raises nor silently vanishes (A-P3-9); the
    row is still excluded from the pending set — it cannot be
    tagged-delivered.
    """
    if isinstance(raw, (list, tuple)):
        return [str(t) for t in raw]
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            return [str(t) for t in json.loads(raw or "[]")]
        except (TypeError, ValueError):
            logger.warning(
                "%s: corrupt %s JSON for room=%s message_id=%s "
                "seq=%s — row excluded from the pending set",
                source, column, room_id, message_id, seq,
            )
            return []
    return []


def _decode_tagged_members(
    raw: Any,
    *,
    source: str,
    room_id: Any,
    message_id: Any,
    seq: Any,
) -> list[str]:
    """Decode a ``tagged_members`` column into a list of member names.

    Thin wrapper over :func:`_decode_member_list` (the ONE decode
    discipline for the JSON member-list columns).
    """
    return _decode_member_list(
        raw,
        source=source,
        column="tagged_members",
        room_id=room_id,
        message_id=message_id,
        seq=seq,
    )



def _build_tag_filter(tag: str, dialect: str):
    """Build the tag-containment WHERE clause (dialect-branched).

    Extracted so the PG drift pin compiles the EXACT statement
    ``list_messages(tag=...)`` produces (W17).
    """
    if dialect == "postgresql":
        from sqlalchemy import cast as _cast

        return _cast(RoomMessage.tags, postgresql.JSONB).contains([tag])
    return sql_text(
        "EXISTS (SELECT 1 FROM json_each(room_messages.tags) "
        "WHERE json_each.value = :tag AND json_type(room_messages.tags) = 'array')"
    ).bindparams(tag=tag)


def _advance_cursor_in_session(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    column: Literal["last_read_seq", "last_delivered_seq"],
    seq: int,
) -> bool:
    """Advance one membership cursor INSIDE the caller's transaction.

    The monotonic guard IS the statement's WHERE clause
    (``WHERE <column> < :seq``), so the cursor never decreases and the
    UPDATE only fires when it actually advances. Returns True iff it
    advanced.

    WHY IT IS IN-SESSION: the public
    :meth:`RoomRepository._advance_cursor` delegates here so the read
    ACK and the delivery ACK cannot drift (both are the monotonic
    "advance to at most this seq" statement).

    NOT the AUTHOR-CURSOR ADVANCE: the append's author-cursor advance
    is a DIFFERENT statement with the CAUGHT-UP GUARD
    (:func:`_advance_author_read_cursor_in_session`) — the author's own
    cursor must not swallow OTHER seats' unread rows — and it runs in
    its OWN transaction, AFTER the post committed (a cursor fault may
    never roll back the durable post).
    """
    if column not in ("last_read_seq", "last_delivered_seq"):
        raise ValueError(f"unknown cursor column: {column}")
    stmt = sql_text(
        f"UPDATE chatroom_members SET {column} = :seq"
        " WHERE room_id = :room_id AND instance_id = :instance_id"
        f" AND {column} < :seq"
    ).bindparams(seq=int(seq), room_id=room_id, instance_id=instance_id)
    result = session.execute(stmt)
    return bool(result.rowcount and result.rowcount > 0)


#: THE AUTHOR-CURSOR ADVANCE (F1 / D-ARR-1) — the author's OWN read
#: cursor, with the CAUGHT-UP GUARD.
#:
#: The advance fires ONLY when the author was ALREADY CAUGHT UP: the
#: ``last_read_seq >= :seq - 1`` conjunct says "nothing unread below
#: the new seq" (unread IS ``seq > last_read_seq``). The monotonic
#: guard (``last_read_seq < :seq``) stays beside it — a cursor that is
#: already ahead stays ahead.
#:
#: WHY THE GUARD IS LOAD-BEARING: the cursor feeds FOUR consumers —
#: the nudge snapshot (``unread = seq > last_read_seq``), the digest's
#: ``_UNREAD_EXCLUDING_SELF_SQL``, the FOR-YOU derivation
#: ``_DERIVE_PENDING_FOR_MEMBER_SQL`` and the boot tag re-derivation
#: ``derive_undelivered_tagged``. An UNGUARDED advance therefore marks
#: EVERY OTHER-AUTHORED ROW BELOW THE NEW SEQ AS READ FOR THEMELVES:
#: a member who posts SILENTLY DROPS another seat's message from all
#: four surfaces. The substrate's own rule ("under-inclusion would
#: silently drop deliverables") is the reason for the guard.
#:
#: The self-exclusion predicates (the nudge's own-post filter, the
#: digest's excluding-self count, the FOR-YOU author conjunct) are what
#: keep an author's OWN post out of "unread" — the advance was never
#: the thing that made that true.
_AUTHOR_CURSOR_ADVANCE_SQL = (
    "UPDATE chatroom_members SET last_read_seq = :seq"
    " WHERE room_id = :room_id AND instance_id = :instance_id"
    " AND last_read_seq < :seq"
    " AND last_read_seq >= :seq - 1"
)


def _advance_author_read_cursor_in_session(
    session: Session,
    *,
    room_id: str,
    instance_id: str,
    seq: int,
) -> bool:
    """Advance the AUTHOR's own read cursor — the CAUGHT-UP GUARD.

    Returns True iff the cursor advanced. A non-member author (a
    system producer, e.g. the sweep's producer id) matches no row ⇒
    0 rows updated ⇒ harmless.
    """
    stmt = sql_text(_AUTHOR_CURSOR_ADVANCE_SQL).bindparams(
        seq=int(seq), room_id=room_id, instance_id=instance_id
    )
    result = session.execute(stmt)
    return bool(result.rowcount and result.rowcount > 0)


class RoomRepository:
    """Sync CRUD + the room transactions over the caller's engine."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ── room birth (a: chatrooms row + OWNER membership row, one tx) ──

    def create_room(
        self,
        *,
        name: str,
        tree_root_id: str,
        owner_instance_id: str,
        owner_member_name: str = "owner",
        owner_agent_id: str | None = None,
        room_id: str | None = None,
        system_kind: str | None = None,
    ) -> dict[str, Any]:
        """Create the room AND seed the owner membership row (D2).

        ONE transaction: the ``chatrooms`` row + the creator's
        ``chatroom_members`` row (``role=owner``, ``state=active``,
        both cursors 0, ``member_name`` per the naming registry —
        the caller resolves it; P1's default is ``"owner"``). The
        owner row is retired only WITH the room.

        Returns the detached ``{"room": ..., "owner_member": ...}``
        payload pair. Raises :class:`MemberNameCollisionError` when
        ``UNIQUE(room_id, member_name)`` refuses the seed (P2's
        suffix registry handles the retry; P1 surfaces the typed
        refusal only). Raises :class:`RoomJoinRoomCapError` when the
        tree's active-room budget (``ROOM_MAX_ACTIVE_ROOMS_PER_TREE``)
        is already exhausted — refused BEFORE the insert, fail-closed
        (P5 re-gate; the cap counts ACTIVE rooms only, a closed room
        frees its slot).
        """
        rid = room_id or _new_room_id()
        now = _utc_now_iso()
        # D2 / naming-cascade tier 4: the owner's member_name goes
        # through the SAME per-room registry as every other member
        # (P2's resolve_member_name). A fresh room has zero registered
        # names, so the caller-provided name survives bare — the
        # registry call is the shared-mechanic pin, not a behavior
        # change (it becomes load-bearing if room-create is ever
        # re-entered for an existing room_id).
        owner_member_name = _membership.resolve_member_name(
            set(), owner_member_name
        )
        room = ChatRoom(
            room_id=rid,
            name=name,
            tree_root_id=tree_root_id,
            owner_instance_id=owner_instance_id,
            state=RoomState.ACTIVE.value,
            closed_at=None,
            last_post_at=None,
            message_count=0,
            created_at=now,
            updated_at=now,
            system_kind=system_kind,
        )
        owner_row = ChatRoomMember(
            room_id=rid,
            instance_id=owner_instance_id,
            member_name=owner_member_name,
            agent_id=owner_agent_id,
            role=RoomMemberRole.OWNER.value,
            joined_at=now,
            last_read_seq=0,
            last_delivered_seq=0,
            state=RoomMemberState.ACTIVE.value,
        )
        # Detached payloads FIRST — every field is client-set (nothing
        # server-generated), so the snapshot is exact; after
        # ``commit()`` the ORM instances expire and reading them
        # detached would raise DetachedInstanceError (the board
        # service's expunge discipline, adapted to snapshot form).
        room_snap = room_payload(room)
        member_snap = member_payload(owner_row)
        try:
            with Session(self._engine) as session:
                # P5 re-gate (A-P5-14): the create path enforces the
                # tree's active-room budget — the SAME constant and the
                # SAME typed error the join path raises (one condition,
                # one error type; the join-side conjunct stays as the
                # anomaly backstop). Refused BEFORE the insert,
                # fail-closed. The count is ACTIVE rooms only — a
                # closed room frees its slot.
                active_rooms = len(
                    session.exec(
                        select(ChatRoom).where(
                            ChatRoom.tree_root_id == tree_root_id,
                            ChatRoom.state == RoomState.ACTIVE.value,
                        )
                    ).all()
                )
                if active_rooms >= ROOM_MAX_ACTIVE_ROOMS_PER_TREE:
                    raise RoomJoinRoomCapError(
                        f"room create refused: tree={tree_root_id} already "
                        f"holds {active_rooms} active rooms "
                        f"(ROOM_MAX_ACTIVE_ROOMS_PER_TREE="
                        f"{ROOM_MAX_ACTIVE_ROOMS_PER_TREE})"
                    )
                session.add(room)
                session.add(owner_row)
                session.commit()
        except IntegrityError as exc:
            self._raise_typed_integrity(exc, rid, owner_member_name)
        return {
            "room": room_snap,
            "owner_member": member_snap,
        }

    @staticmethod
    def _raise_typed_integrity(
        exc: IntegrityError, room_id: str, member_name: str
    ) -> None:
        # Thin delegating wrapper over the module-level
        # ``raise_typed_member_integrity`` (kept: tests/other callers
        # reference the class attribute).
        raise_typed_member_integrity(exc, room_id, member_name)

    @staticmethod
    def _raise_typed_append_integrity(
        exc: IntegrityError, room_id: str
    ) -> None:
        """Append-path classification — the same fingerprints-only
        discipline as :meth:`_raise_typed_integrity`: ONLY the
        ``UNIQUE(room_id, seq)`` fingerprints (named constraint /
        dotted-pair columns) map to :class:`RoomSeqConflictError`; an
        FK violation or any other integrity failure falls back to the
        base :class:`RoomError` — never mis-typed as a seq conflict."""
        msg = str(exc).lower()
        if (
            "uq_room_messages_room_seq" in msg
            or "room_messages.room_id, room_messages.seq" in msg
        ):
            raise RoomSeqConflictError(
                f"append for room={room_id} hit UNIQUE(room_id, seq): {exc}"
            ) from exc
        raise RoomError(
            f"append integrity failure for room={room_id}: {exc}"
        ) from exc

    # ── the close transition (the ONLY producer of ``closed``) ───────

    def close_room(
        self, room_id: str, *, owner_instance_id: str
    ) -> dict[str, Any]:
        """Close the room — the forward-only ``active → closed`` move.

        The ONLY producer of the ``closed`` state (architecture §3/§5:
        *"States forward-only: ``active → closed → (purged)``. Close =
        parent tool only"*). Without this producer the ratified P-close
        GC arm (``state=closed AND closed_at < now − 14d`` → purge) is
        UNREACHABLE — the predicate was right, the producer was
        missing.

        Fail-closed, three typed refusals:

        * :class:`RoomNotFoundError` — the room does not exist (absent
          or already purged — R2: purged = nonexistent).
        * :class:`RoomNotOwnerError` — the caller is not the room's
          OWNER (the owner is the parent that opened the room). The
          ownership predicate is enforced HERE (the DB layer), not
          only in the tool body.
        * :class:`RoomClosedError` — the room is not in the ``active``
          state (the transition is forward-only; there is no reopen).

        The close is ONE UPDATE of the ``chatrooms`` row: ``state`` →
        ``closed`` and ``closed_at`` → now. The room LOG is untouched
        (the capability row: a closed room still reads, still
        re-derives TAGGED rows until the purge). No ``event`` row is
        written — the content-free ``room_closed`` trace rides the
        lifecycle notifier (the SSE room channel), NOT the event
        table (the event registry is ``room_purged`` + the P3 kinds).
        """
        now = _utc_now_iso()
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            if room is None:
                raise RoomNotFoundError(
                    f"room={room_id} not found (absent or already purged)"
                )
            if room.owner_instance_id != owner_instance_id:
                raise RoomNotOwnerError(
                    f"room={room_id} is owned by another instance "
                    "(close is parent-only)"
                )
            if room.state != RoomState.ACTIVE.value:
                raise RoomClosedError(
                    f"room={room_id} is not active (state={room.state}) "
                    "— the close transition is forward-only"
                )
            room.state = RoomState.CLOSED.value
            room.closed_at = now
            room.updated_at = now
            # The detached payload FIRST — every field is client-set,
            # and after ``commit()`` the ORM instance expires (reading
            # it detached would raise DetachedInstanceError).
            snap = room_payload(room)
            session.commit()
        logger.info(
            "room closed: room=%s owner=%s closed_at=%s",
            room_id,
            owner_instance_id,
            now,
        )
        return snap

    # ── reads (room / member lookups) ──────────────────────────────────

    def get_room(self, room_id: str) -> dict[str, Any] | None:
        """Room payload or None — existence WITHOUT any ACL predicate."""
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            return room_payload(room) if room is not None else None

    def get_system_room(
        self, tree_root_id: str, system_kind: str, name: str
    ) -> dict[str, Any] | None:
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.tree_root_id == tree_root_id)
            .where(ChatRoom.name == name)
            .where(ChatRoom.state == "active")
            .where(ChatRoom.system_kind == system_kind)
            .where(ChatRoom.owner_instance_id == tree_root_id)
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
        with Session(self._engine) as session:
            room = session.exec(stmt).first()
            return room_payload(room) if room is not None else None

    def find_system_room_any_owner(
        self, tree_root_id: str, system_kind: str, name: str
    ) -> dict[str, Any] | None:
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.tree_root_id == tree_root_id)
            .where(ChatRoom.name == name)
            .where(ChatRoom.state == "active")
            .where(ChatRoom.system_kind == system_kind)
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
        with Session(self._engine) as session:
            room = session.exec(stmt).first()
            return room_payload(room) if room is not None else None

    # ── SYSTEM-LEVEL COMMISSION #2 machinery-only system-room APIs ────
    # (D-XR-6 / D-XR-15 / leader rulings D1+D2). These are NOT exposed
    # on the agent-facing service surface and NOT on any tool — no new
    # auth surface (constraint 2).

    def find_active_system_room_by_kind(
        self, system_kind: str
    ) -> dict[str, Any] | None:
        """The ONE active GLOBAL system room of this kind.

        SCOPE-KEYED (D-XR-15 / leader ruling D1): the query carries the
        SENTINEL-ROOM predicate — system_kind AND tree_root_id ==
        SYSTEM_ROOM_TREE_SCOPE_ID AND owner_instance_id ==
        SYSTEM_ROOM_TREE_SCOPE_ID AND state == 'active'.

        A legacy per-tree system room (tree_root_id != sentinel) can
        therefore NEVER be adopted as, or read as, the global room: the
        scope key is what turns the intermediate state into
        "no global room => auto-join skips" (fail-closed) instead of
        "cross-tree Aris join a tree-scoped room" (fail-open).

        limit-1 is defence-in-depth; the partial unique index
        uq_chatrooms_system_kind_active is the DB-level backstop.
        """
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .where(ChatRoom.tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.state == "active")
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
        with Session(self._engine) as session:
            room = session.exec(stmt).first()
            return room_payload(room) if room is not None else None

    def list_system_rooms_by_kind(
        self, system_kind: str
    ) -> list[dict[str, Any]]:
        """Every room stamped with this system_kind, ACTIVE ones first
        (the legacy reconcile's enumeration surface).

        DELIBERATELY NOT SCOPE-KEYED (D-XR-15): this API must be able to
        SEE the legacy per-tree rooms so the reconcile can retire and
        carry them. The CALLER filters tree_root_id !=
        SYSTEM_ROOM_TREE_SCOPE_ID (Phase 3, T3.2). Scope-keying it would
        make the legacy rooms invisible and the reconcile a silent
        no-op.
        """
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .order_by(ChatRoom.state.desc(), ChatRoom.created_at.desc())
        )
        with Session(self._engine) as session:
            return [room_payload(r) for r in session.exec(stmt).all()]

    def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:
        """MACHINERY-ONLY retire (the legacy reconcile) — the
        forward-only active->closed move WITHOUT the owner-equality
        authorization check (the caller is the daemon's own reconcile,
        never an agent). NOT exposed on the service's agent surface or
        any tool — no new auth surface (K). Idempotent: an already
        closed room returns its payload unchanged.

        It sets state='closed', closed_at=now, updated_at=now, returns
        the room_payload, refuses nothing else, and writes NO event row
        (the same posture as close_room, repository.py:677-680).

        ⚠️ DISCLOSURE (A-14.3): this retire fires NO ``room_closed``
        lifecycle broadcast — ``close_room`` fires it through the
        service's lifecycle notifier (service.py:242-258), and a
        repository-level retire does not ⇒ SSE subscribers never learn
        that a legacy room closed. The rooms' history stays readable
        (Q-XR-5); only the *notification* is absent. Disclosed, not
        fixed.
        """
        now = _utc_now_iso()
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            if room is None:
                raise RoomNotFoundError(
                    f"room={room_id} not found (absent or already purged)"
                )
            if room.state == RoomState.ACTIVE.value:
                # The forward-only move — no owner-equality check: the
                # caller is the daemon's own reconcile, never an agent.
                room.state = RoomState.CLOSED.value
                room.closed_at = now
                room.updated_at = now
            # The detached payload FIRST — after ``commit()`` the ORM
            # instance expires (close_room's snapshot discipline). An
            # already-closed room falls through here unchanged
            # (idempotent).
            snap = room_payload(room)
            session.commit()
        logger.info(
            "system room retired (machinery): room=%s reason=%s closed_at=%s",
            room_id,
            reason,
            now,
        )
        return snap

    def list_active_member_rows(self, room_id: str) -> list[dict[str, Any]]:
        """MACHINERY-ONLY member-row read (the legacy reconcile) — the
        RAW chatroom_members rows, WITHOUT the fail-closed read
        predicate: the reconciler is not a member of the legacy rooms
        it is retiring and carrying from. NOT exposed on the service's
        agent surface or any tool — no new auth surface (K)."""
        stmt = select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.state == RoomMemberState.ACTIVE.value,
        )
        with Session(self._engine) as session:
            return [
                {
                    "instance_id": m.instance_id,
                    "member_name": m.member_name,
                    "role": m.role,
                    "agent_id": m.agent_id,
                    "state": m.state,
                }
                for m in session.exec(stmt).all()
            ]

    def get_member(
        self, room_id: str, instance_id: str
    ) -> dict[str, Any] | None:
        with Session(self._engine) as session:
            row = session.get(ChatRoomMember, (room_id, instance_id))
            return member_payload(row) if row is not None else None

    def list_members(
        self,
        room_id: str,
        *,
        caller_instance_id: str,
        active_only: bool = True,
        include_working_tags: bool = False,
    ) -> list[dict[str, Any]]:
        """Roster read — behind the SAME fail-closed read predicate."""
        self._require_room_access(room_id, caller_instance_id)
        stmt = select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id
        )
        if active_only:
            stmt = stmt.where(ChatRoomMember.state == RoomMemberState.ACTIVE.value)
        stmt = stmt.order_by(ChatRoomMember.joined_at)
        with Session(self._engine) as session:
            members = list(session.exec(stmt).all())
            tags_map: dict[str, list[str]] = {}
            if include_working_tags and members:
                ids = [m.instance_id for m in members]
                try:
                    from daemon.repositories.instance.models import Instance as _Inst

                    inst_stmt = select(_Inst).where(_Inst.instance_id.in_(ids))
                    insts = session.exec(inst_stmt).all()
                    for inst in insts:
                        md = getattr(inst, "instance_metadata", None) or {}
                        if not isinstance(md, dict):
                            md = {}
                        tags = md.get("working_tags")
                        status = getattr(inst, "status", None)
                        from daemon.repositories.room.models import TERMINAL_INSTANCE_STATUSES_FOR_ROOMS as _TERM
                        terminal = status in _TERM
                        if terminal:
                            tags = []
                        if not isinstance(tags, list):
                            tags = [] if tags is None else [str(tags)]
                        # coerce sorted unique
                        try:
                            tags = sorted(set(str(t) for t in tags))
                        except Exception:
                            tags = []
                        tags_map[inst.instance_id] = tags
                except Exception as exc:
                    # MEDIUM: a working-tags fetch fault used to be
                    # swallowed — the roster's channel map silently
                    # BLANKED (and could land MID-LOOP, i.e. a PARTIAL
                    # map). ALL-OR-NOTHING: log it and drop the whole
                    # map, so every member reads as tag-less.
                    logger.warning(
                        "room roster working-tags fetch failed room=%s: %s",
                        room_id,
                        type(exc).__name__,
                    )
                    tags_map = {}
                # orphan rows -> []
                for m in members:
                    if m.instance_id not in tags_map:
                        tags_map[m.instance_id] = []
            if include_working_tags:
                return [
                    member_payload(m, working_tags=tags_map.get(m.instance_id, []))
                    for m in members
                ]
            return [member_payload(m) for m in members]

    def list_member_rooms(
        self,
        instance_id: str,
        *,
        active_only: bool = True,
        include_closed_rooms: bool = False,
    ) -> list[dict[str, Any]]:
        """Every room this instance has a membership row in (P5).

        The INVERSE of :meth:`list_members` — the digest builder needs
        "which rooms am I in?" (the instance's own rooms), while the
        roster read needs "who is in this room?". The lookup is by the
        ``idx_chatroom_members_instance_id`` index.

        NOT behind the read predicate: the subject of the query IS the
        caller (their own membership rows), so there is nothing to
        authorize — the row set is the caller's own. The returned rows
        carry the membership state so the caller can filter LEFT rows
        (``active_only=False`` returns them).

        SYSTEM-LEVEL COMMISSION #2 (leader ruling D6 / D-XR-17): the
        ROOM-state filter. A RETIRED (closed) legacy room must
        never surface in a live view — the joined-room block, the
        rosters, the digests. The membership rows stay ACTIVE (the
        former members keep their 14-day readable history, Q-XR-5), so
        the filter lives on the ROOM's state, not on the membership's.
        ``include_closed_rooms=True`` restores the pre-lane behaviour;
        the only production caller passes the default.
        """
        stmt = (
            select(ChatRoomMember, ChatRoom)
            .join(ChatRoom, ChatRoom.room_id == ChatRoomMember.room_id)
            .where(ChatRoomMember.instance_id == instance_id)
        )
        if active_only:
            stmt = stmt.where(
                ChatRoomMember.state == RoomMemberState.ACTIVE.value
            )
        if not include_closed_rooms:
            # SYSTEM-LEVEL COMMISSION #2 (R-W6): the room-state filter
            # is SCOPED to the SYSTEM rooms — a RETIRED (closed) legacy
            # SYSTEM room must never surface in a live view. A NORMAL
            # closed room keeps TODAY's behaviour (it stays VISIBLE):
            # the filter changes NOTHING for it (KEEP "nothing else
            # changes").
            stmt = stmt.where(
                or_(
                    ChatRoom.system_kind.is_(None),
                    ChatRoom.state == RoomState.ACTIVE.value,
                )
            )
        stmt = stmt.order_by(ChatRoomMember.joined_at)
        with Session(self._engine) as session:
            return [
                member_payload(member)
                for member, _room in session.exec(stmt).all()
            ]

    # ── the fail-closed read predicate (d) ─────────────────────────────

    def _owner_ancestry_chain(self, session: Session, room: ChatRoom) -> set[str]:
        """The room owner + every ancestor via ``instances.parent_id``.

        Walk bound ``_ANCESTRY_WALK_DEPTH`` (fail-closed on cycles —
        the walk stops and returns what it has; a caller outside the
        collected chain is simply denied). The owner id anchors the
        chain even if its instance row is gone.
        """
        chain: set[str] = {room.owner_instance_id}
        current: str | None = room.owner_instance_id
        for _ in range(_ANCESTRY_WALK_DEPTH):
            if current is None:
                break
            row = session.get(Instance, current)
            if row is None:
                break
            parent = getattr(row, "parent_id", None)
            if parent is None or parent in chain:
                break
            chain.add(parent)
            current = parent
        return chain

    def _require_room_access(
        self, room_id: str, caller_instance_id: str
    ) -> dict[str, Any]:
        """THE read predicate — active member ∪ owner-ancestry, fail-closed.

        Resolution order (all miss ⇒ typed :class:`RoomNotFoundError`):
        1. room row exists? (no row ⇒ not-found — covers purged, R2)
        2. caller has a membership row with ``state=active``? (the
           owner's seeded row satisfies this — D2)
        3. caller ∈ owner-ancestry chain (owner included)?
        A LEFT membership row does NOT satisfy (2) and does NOT
        short-circuit (3) — a left member who is ALSO an ancestor is
        still ancestor-readable (the chain is scope, membership is
        roster; the two predicates are independent).
        """
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            if room is None:
                raise RoomNotFoundError(
                    f"room={room_id} not found (absent or purged — R2: "
                    f"purged rooms are nonexistent)"
                )
            member = session.get(ChatRoomMember, (room_id, caller_instance_id))
            is_active_member = (
                member is not None
                and member.state == RoomMemberState.ACTIVE.value
            )
            # The ancestry walk is the EXPENSIVE half of the predicate
            # (up to ``_ANCESTRY_WALK_DEPTH`` row gets). The decision is
            # an OR, so an active member already satisfies it — walk only
            # when the membership branch missed (the shipped 10 s-poll
            # perf shape). Behaviour is identical: the walk could only
            # ever flip a False to True, and False OR x == x.
            owner_ancestry_ok = False
            if not is_active_member:
                chain = self._owner_ancestry_chain(session, room)
                owner_ancestry_ok = caller_instance_id in chain
            if is_global_system_room(room):
                # SYSTEM-LEVEL COMMISSION #2: the cross-tree system Ari
                # room is MEMBERS-ONLY. Owner-ancestry grants nothing —
                # the owner is the system sentinel (no Instance row,
                # so the chain is {sentinel}); this branch makes the
                # narrowing explicit instead of emergent. The branch
                # is SENTINEL-SCOPED (the same predicate as the join
                # carve-out, D-XR-15 / T1.10): a LEGACY per-tree
                # ari_room row keeps the normal predicate, so NO other
                # room's readability moves.
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if readable:
                return room_payload(room)
            raise RoomNotFoundError(
                f"room={room_id} not found for caller={caller_instance_id} "
                f"(fail-closed: not an active member and not in the "
                f"owner-ancestry chain)"
            )

    # ── membership (P2): admission, join, leave, restore ────────────────

    def validate_room_join(
        self,
        *,
        room_id: str,
        joiner_tree_root: str | None,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        """THE pinned spawn-time admission predicate (P2).

        Thin delegation to
        :func:`daemon.repositories.room.membership.validate_room_join`
        — 5 conjuncts, one distinct typed :class:`RoomJoinError`
        subclass per failure, room payload on success. Sync; async
        callers go through the service's ``asyncio.to_thread`` wrap.
        """
        return _membership.validate_room_join(
            self._engine,
            room_id=room_id,
            joiner_tree_root=joiner_tree_root,
            agent_id=agent_id,
        )

    def join_room(
        self,
        *,
        room_id: str,
        instance_id: str,
        base_name: str,
        role: str = RoomMemberRole.CHILD.value,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        """The member-add public surface (tester F1 gap, closed).

        ONE transaction: read the room's registered names (ALL rows —
        LEFT included), run the tier-4 suffix registry
        (:func:`membership.resolve_member_name` — bare for the first
        bearer, smallest-free ``-N`` for colliders), INSERT the
        membership row. Caller MUST hold the per-room lock (the
        service's ``join_room`` takes it); ``UNIQUE(room_id,
        member_name)`` is the DB backstop — its fire surfaces as
        :class:`MemberNameCollisionError` via the same
        fingerprint-only classifier as the create path.

        NOTE: the SPAWN path does NOT use this method — it calls
        :func:`membership.join_room_in_session` inside
        ``_spawn_instance_db_sync``'s transaction so the membership
        row and the instance JSONB keys commit atomically. This
        method is the standalone surface (tests, future late-join).
        """
        try:
            with Session(self._engine) as session:
                row = _membership.join_room_in_session(
                    session,
                    room_id=room_id,
                    instance_id=instance_id,
                    base_name=base_name,
                    role=role,
                    agent_id=agent_id,
                )
                payload = member_payload(row)
                session.commit()
        except IntegrityError as exc:
            self._raise_typed_integrity(exc, room_id, base_name)
        return payload

    def leave_room(self, *, room_id: str, instance_id: str) -> dict[str, Any]:
        """Membership ``state → left`` (owner exempt — D2).

        The row is NEVER deleted (roster history + cursor substrate);
        its NAME stays registered (the UNIQUE backstop spans LEFT
        rows); LEFT rows are FREE vs ``ROOM_MAX_MEMBERS``. Emits ONE
        content-free ``room_leave`` audit event. Raises
        :class:`RoomNotFoundError` / :class:`MemberNotFoundError` /
        :class:`RoomLeaveOwnerError`.
        """
        return _membership.leave_room(
            self, room_id=room_id, instance_id=instance_id
        )

    def rejoin_room(
        self,
        *,
        room_id: str,
        instance_id: str,
        joiner_tree_root: str | None,
        agent_id: str | None = None,
        base_name: str | None = None,
        allow_insert: bool = False,
    ) -> dict[str, Any]:
        """Re-seat a participant — the three-state upsert (idempotent).

        The public rejoin surface (async callers go through
        :meth:`RoomChatService.rejoin_room`, which holds the per-room
        lock across this call).

        State machine:

        * **room absent/purged** → :class:`RoomJoinUnknownRoomError`;
          **``state != active``** → :class:`RoomJoinRoomStateError`
          (the room resolution is typed and fail-closed).
        * **already ACTIVE** — returned as-is with ``rejoined: False``
          and NO admission validation, NO write, NO event. A full room
          must never refuse a member it already holds: the seating
          predicate would otherwise be self-defeating (the member is
          inside the cap already, so re-checking the cap is not just
          redundant — it makes an idempotent call flaky as the room
          fills).
        * **no membership row, ``allow_insert=False``** (the default) →
          :class:`RoomJoinNotAMemberError` raised BEFORE admission: a
          no-row caller is refused not-a-member regardless of caps or
          tree scope. An explicit rejoin restores an existing seat; it
          never grants one. ``allow_insert=True`` is the INTERNAL
          opt-in for the turn-start re-assert's missing-row backstop.
        * **LEFT row** or **no row with ``allow_insert=True``** — the
          admission predicate runs FIRST (:meth:`validate_room_join`:
          5 conjuncts, typed :class:`RoomJoinError` subclasses —
          unknown room, room state, cross-tree, member cap, room cap),
          THEN the membership transaction stages the
          reactivation/insert and commits. ``rejoined: True``.

        Tree scoping, the system-room Ari waiver, and every cap are
        therefore the SAME predicate as a join — a rejoin can never
        bypass an admission rule. This method NEVER creates a room.

        ``RoomJoin*Error`` instances propagate UNWRAPPED (the caller's
        typed refusal handling is identical to the join path); an
        ``IntegrityError`` at commit is classified by the same
        fingerprint-only helper as the create/join paths.
        """
        # FIRST read (before any admission check): the room resolves (or
        # refuses) typed, an already-ACTIVE member short-circuits without
        # validation, and a no-row caller is refused before caps/tree.
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            if room is None:
                raise RoomJoinUnknownRoomError(
                    f"room rejoin refused: room={room_id} not found "
                    f"(absent or purged — R2: purged rooms are nonexistent)"
                )
            if room.state != RoomState.ACTIVE.value:
                raise RoomJoinRoomStateError(
                    f"room rejoin refused: room={room_id} "
                    f"state={room.state!r} (only active rooms admit members)"
                )
            existing = session.get(ChatRoomMember, (room_id, instance_id))
            if (
                existing is not None
                and existing.state == RoomMemberState.ACTIVE.value
            ):
                return {**member_payload(existing), "rejoined": False}
            if existing is None and not allow_insert:
                raise RoomJoinNotAMemberError(
                    f"room rejoin refused: instance={instance_id} holds no "
                    f"membership row in room={room_id} (an explicit rejoin "
                    f"restores an existing seat, never grants one)"
                )

        self.validate_room_join(
            room_id=room_id,
            joiner_tree_root=joiner_tree_root,
            agent_id=agent_id,
        )
        try:
            with Session(self._engine) as session:
                row, changed = _membership.rejoin_room_member_in_session(
                    session,
                    room_id=room_id,
                    instance_id=instance_id,
                    base_name=base_name,
                    agent_id=agent_id,
                    allow_insert=allow_insert,
                )
                payload = member_payload(row)
                session.commit()
        except IntegrityError as exc:
            self._raise_typed_integrity(
                exc, room_id, base_name or instance_id
            )
        payload["rejoined"] = changed
        return payload

    def grant_room_seat(
        self,
        *,
        room_id: str,
        instance_id: str,
        joiner_tree_root: str | None,
        agent_id: str | None = None,
        base_name: str | None = None,
    ) -> dict[str, Any]:
        """GRANT a seat to an instance that holds NO membership row.

        The GRANT primitive (defect B-i / D-ARR-2) — the public,
        fail-closed surface over
        :func:`~daemon.repositories.room.membership.grant_room_seat_in_session`.
        Distinct from :meth:`rejoin_room` (which RESTORES an existing
        seat and refuses a no-row caller).

        Three states, ONE transaction:

        * **ACTIVE seat** — a NO-OP: the member payload with
          ``{"granted": False, "rejoined": False}``; NO write, NO event.
          An idempotent grant must not re-broadcast a seat the room
          already knows about.
        * **LEFT seat** — REACTIVATED in place (name + cursors + role
          kept, ``joined_at`` refreshed) — the rejoin's semantics, which
          the grant subsumes: ``{"granted": False, "rejoined": True}``.
        * **NO row** — INSERTED through the tier-4 naming registry (the
          same mechanics as a join — one implementation): the durable
          ``room_join`` Event carries ``"granted": true`` and the
          payload says ``{"granted": True, "rejoined": False}``. THAT is
          the audit distinction: an operator can tell a GRANT from a
          RESTORE.

        The GUARDS (all fail-closed, all typed):

        * the room resolves — absent/purged →
          :class:`RoomJoinUnknownRoomError`; ``state != active`` →
          :class:`RoomJoinRoomStateError`;
        * the INSTANCE row must EXIST and its ``agent_id`` must be an
          Ari agent id (:data:`~daemon.repositories.room.models.ARI_ROOM_JOIN_AGENT_IDS`)
          — else :class:`RoomGrantNotEligibleError` (a
          :class:`RoomJoinError` subclass, so the existing catch sites
          handle it). **The agent id comes from the ROW, never from the
          caller's claim** — a claim can never widen a grant; the
          ``agent_id`` parameter below is accepted for call-site
          symmetry and is NOT what the guard reads;
        * the ADMISSION predicate runs before the write
          (:meth:`validate_room_join` — the tree scope, the room state
          and the caps, with the default channel's member-cap
          exemption and its Ari tree-scope waiver).

        Failure modes: the typed refusals above; an ``IntegrityError``
        at commit is classified by the same fingerprint-only helper as
        the create/join paths (:class:`MemberNameCollisionError`).
        """
        with Session(self._engine) as session:
            room = session.get(ChatRoom, room_id)
            if room is None:
                raise RoomJoinUnknownRoomError(
                    f"room grant refused: room={room_id} not found "
                    f"(absent or purged — R2: purged rooms are nonexistent)"
                )
            if room.state != RoomState.ACTIVE.value:
                raise RoomJoinRoomStateError(
                    f"room grant refused: room={room_id} "
                    f"state={room.state!r} (only active rooms admit members)"
                )
            # THE INSTANCE ROW IS THE TRUTH: the agent id comes from the
            # ROW (never from the caller's claim), and an absent row is
            # an absent holder — a seat for an instance that does not
            # exist would outlive its holder.
            instance_row = session.get(Instance, instance_id)
            if instance_row is None:
                raise RoomGrantNotEligibleError(
                    f"room grant refused: instance={instance_id} has no "
                    f"instance row (a seat is granted to a live instance, "
                    f"never to an absent one)"
                )
            row_agent_id = instance_row.agent_id
            if row_agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
                raise RoomGrantNotEligibleError(
                    f"room grant refused: instance={instance_id} is "
                    f"agent_id={row_agent_id!r} (the default channel is an "
                    f"Ari channel: only {sorted(ARI_ROOM_JOIN_AGENT_IDS)} "
                    f"may hold a seat — the agent id is read from the "
                    f"instance row, never from a caller's claim)"
                )

        # Admission runs BEFORE the write: the tree scope, the room
        # state and the caps are the SAME predicate a join uses (the
        # default channel's member cap is exempt, its tree scope is
        # waived for an Ari).
        self.validate_room_join(
            room_id=room_id,
            joiner_tree_root=joiner_tree_root,
            agent_id=row_agent_id,
        )
        try:
            with Session(self._engine) as session:
                # The pre-state is read in the SAME transaction as the
                # write, so the branch (insert vs restore) cannot be
                # raced by a concurrent grant.
                existing = session.get(ChatRoomMember, (room_id, instance_id))
                prior_state = None if existing is None else existing.state
                row, changed = _membership.grant_room_seat_in_session(
                    session,
                    room_id=room_id,
                    instance_id=instance_id,
                    base_name=base_name,
                    agent_id=row_agent_id,
                )
                payload = member_payload(row)
                session.commit()
        except IntegrityError as exc:
            self._raise_typed_integrity(
                exc, room_id, base_name or instance_id
            )
        payload["granted"] = bool(changed and prior_state is None)
        payload["rejoined"] = bool(changed and prior_state is not None)
        return payload

    def list_reclaimable_member_instance_ids(
        self, *, room_id: str
    ) -> list[str]:
        """ACTIVE non-owner seats whose instance is provably DEAD.

        Thin delegation to
        :func:`membership.list_reclaimable_member_instance_ids` — the
        instance row is absent or its status is an explicit death state
        (``terminated | error | failed``). ``completed`` is NOT
        reclaimable: it is revivable, hence LIVE for seat purposes.
        ONE batched instance query; the owner row and LEFT rows are
        never listed.
        """
        with Session(self._engine) as session:
            return _membership.list_reclaimable_member_instance_ids(
                session, room_id
            )

    def evict_stale_idle_seat(
        self, *, room_id: str, exclude_instance_id: str | None = None
    ) -> str | None:
        """Evict ONE zombie ``idle`` seat (the 16-cap remedy).

        Selects the SINGLE stalest idle seat via
        :func:`membership.select_stalest_idle_seat_id` (owner never
        selected; ``exclude_instance_id`` skips the caller), then leaves
        it with :meth:`leave_room` (ONE content-free ``room_leave``
        event). Returns the evicted instance id, or ``None`` when no
        seat is eligible. Caller holds the per-room lock (the service
        wrapper does).
        """
        iid = _membership.select_stalest_idle_seat_id(
            self._engine,
            room_id=room_id,
            exclude_instance_id=exclude_instance_id,
        )
        if iid is None:
            return None
        self.leave_room(room_id=room_id, instance_id=iid)
        return iid

    def restore_eligibility(
        self, *, room_id: str, instance_id: str
    ) -> dict[str, Any]:
        """The D5 two-conjunct restore rule as a predicate payload.

        Eligible iff ``room.state ∈ {active, closed}`` AND
        ``member.state = active``; a LEFT member's restore grants
        nothing (the pin); purged/absent room → ``room_not_found``.
        The TOOL-grant side of restore is P5 — this predicate is the
        P2 substrate it will consult.
        """
        return _membership.restore_eligibility(
            self._engine, room_id=room_id, instance_id=instance_id
        )

    # ── message append (b) ─────────────────────────────────────────────

    def append_message(
        self,
        *,
        room_id: str,
        author_instance_id: str,
        author_name: str,
        text_body: str,
        tagged_members: list[str] | None = None,
        addressed_members: list[str] | None = None,
        kind: str = RoomMessageKind.MESSAGE.value,
        source_message_id: int | None = None,
        trigger: str | None = None,
        member: str | None = None,
        resolution_warnings: list[dict[str, Any]] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Append one message — per-room monotonic seq, single statement.

        The caller MUST hold the per-room lock
        (``daemon/repositories/room/service.py``). The seq is computed
        INSIDE the INSERT statement
        (``SELECT COALESCE(MAX(seq), 0) + 1 FROM room_messages WHERE
        room_id = :room_id``) so the statement is atomic on both
        drivers; ``UNIQUE(room_id, seq)`` is the backstop
        (:class:`RoomSeqConflictError` if it ever fires).

        Room-state gate (capability row): active ⇒ append; closed ⇒
        :class:`RoomClosedError`; absent/purged ⇒
        :class:`RoomNotFoundError`. The append ALSO bumps the room's
        denormalized ``message_count`` + ``last_post_at`` in the same
        transaction.

        ``resolution_warnings`` (P5 / A-P3-16) is the DURABLE
        addressing-resolution warning set — written AT APPEND time
        because the log is append-only (no UPDATE path exists for a
        ``room_messages`` row). The caller resolves the targets BEFORE
        the append (the append is the commit point) and hands the
        per-name reasons over here.

        THE AUTHOR'S OWN CURSOR ADVANCES (F1 / D-ARR-1): the append moves
        the author's ``last_read_seq`` to the new seq — but ONLY when the
        author was already CAUGHT UP (the ``last_read_seq >= :seq - 1``
        conjunct, beside the monotonic guard), and ONLY AFTER the post
        committed, in its OWN best-effort transaction: a cursor fault may
        never roll back the durable post, and an UNGUARDED advance would
        silently mark OTHER seats' unread rows as read (the cursor feeds
        the nudge count, the digest's unread count, the FOR-YOU
        derivation and the boot tag re-derivation). A non-member author
        (a system producer) matches no row and is unaffected.
        """
        now = _utc_now_iso()
        try:
            with Session(self._engine) as session:
                room = session.get(ChatRoom, room_id)
                if room is None:
                    raise RoomNotFoundError(
                        f"room={room_id} not found (absent or purged)"
                    )
                if room.state != RoomState.ACTIVE.value:
                    raise RoomClosedError(
                        f"room={room_id} is closed — posts are refused "
                        f"(capability row: closed = read-only)"
                    )
                # The typed binds live on the module-level statement —
                # the JSONBType'd list params are the load-bearing part
                # (PG JSONB ≠ varchar; see _APPEND_MESSAGE_STMT).
                result = session.execute(_APPEND_MESSAGE_STMT, {
                    "room_id": room_id,
                    "author_instance_id": author_instance_id,
                    "author_name": author_name,
                    "text_body": text_body,
                    "tagged_members": list(tagged_members or []),
                    "addressed_members": list(addressed_members or []),
                    "kind": kind,
                    "source_message_id": source_message_id,
                    "trigger": trigger,
                    "member": member,
                    "resolution_warnings": list(resolution_warnings or []),
                    "tags": list(tags) if tags is not None else None,
                    "created_at": now,
                }).first()
                if result is None:
                    raise RoomSeqConflictError(
                        f"append for room={room_id} returned no row — "
                        f"UNIQUE(room_id, seq) backstop fired"
                    )
                new_id, new_seq = int(result[0]), int(result[1])
                self._bump_room_counters(session, room_id, now)
                # THE POST IS THE COMMIT POINT: the durable row (and the
                # room's denormalized counters) commit HERE. The author's
                # own read cursor does NOT ride this transaction any more
                # (F1): a cursor fault may never roll back the durable
                # post — the advance runs AFTER the commit, in its OWN
                # transaction, best-effort.
                session.commit()
        except IntegrityError as exc:
            self._raise_typed_append_integrity(exc, room_id)
        # THE AUTHOR'S OWN READ CURSOR ADVANCES (F1 / D-ARR-1) — AFTER
        # the post committed, in its OWN transaction, and ONLY when the
        # author was already CAUGHT UP ("you have read what you wrote"
        # must not swallow OTHER seats' unread rows — the cursor feeds
        # the nudge count, the digest's unread count, the FOR-YOU
        # derivation and the boot tag re-derivation). The advance stays
        # inside the caller's per-room write lock (the caller holds it
        # across this whole call). A NON-MEMBER author (a system
        # producer, e.g. the sweep's producer id) simply matches no row
        # ⇒ 0 rows updated ⇒ harmless.
        self._advance_author_cursor_best_effort(
            room_id=room_id,
            instance_id=author_instance_id,
            seq=new_seq,
        )
        return {
            "id": new_id,
            "room_id": room_id,
            "seq": new_seq,
            "author_instance_id": author_instance_id,
            "author_name": author_name,
            "text": text_body,
            "tagged_members": list(tagged_members or []),
            "addressed_members": list(addressed_members or []),
            "kind": kind,
            "source_message_id": source_message_id,
            "trigger": trigger,
            "member": member,
            "resolution_warnings": list(resolution_warnings or []),
            "tags": list(tags) if tags is not None else None,
            "created_at": now,
        }

    def _advance_author_cursor_best_effort(
        self, room_id: str, instance_id: str, seq: int
    ) -> bool:
        """Advance the author's own read cursor — BEST-EFFORT, own tx.

        Called AFTER the post committed, still under the caller's
        per-room write lock. The advance carries the CAUGHT-UP GUARD
        (:func:`_advance_author_read_cursor_in_session`): it fires ONLY
        when the author had nothing unread below the new seq, so the
        author's post never marks ANOTHER seat's row as read.

        A fault here is logged and swallowed: the post is ALREADY
        durable, so a cursor fault may never fail the append nor roll
        the post back. The cursor is a best-effort witness, not part of
        the post's durability.

        Returns True iff the cursor advanced.
        """
        try:
            with Session(self._engine) as session:
                advanced = _advance_author_read_cursor_in_session(
                    session,
                    room_id=room_id,
                    instance_id=instance_id,
                    seq=seq,
                )
                session.commit()
            return advanced
        except Exception as exc:  # noqa: BLE001 — the post is already durable
            logger.warning(
                "[RoomRepo] the author cursor advance failed "
                "(room=%s instance=%s seq=%s): %s: %s — the cursor stays "
                "where it is (the post is durable)",
                room_id,
                instance_id,
                seq,
                type(exc).__name__,
                exc,
            )
            return False

    @staticmethod
    def _bump_room_counters(session: Session, room_id: str, now: str) -> None:
        """Same-transaction denormalized counters bump (no drift by
        construction) — the append's ``chatrooms`` UPDATE, extracted
        so the append body reads as gate → INSERT → bump → commit."""
        session.execute(
            sql_text(
                "UPDATE chatrooms SET message_count = message_count + 1,"
                " last_post_at = :now, updated_at = :now"
                " WHERE room_id = :room_id"
            ).bindparams(now=now, room_id=room_id)
        )

    def list_messages(
        self,
        room_id: str,
        *,
        caller_instance_id: str,
        after_seq: int = 0,
        limit: int = 200,
        tag: str | None = None,
    ) -> list[dict[str, Any]]:
        """Room log read (seq-ordered) behind the fail-closed predicate.

        State-aware per the capability row: ``active`` and ``closed``
        both read; purged/absent resolves typed not-found.
        """
        if limit <= 0:
            raise ValueError(f"limit must be positive: {limit}")
        self._require_room_access(room_id, caller_instance_id)
        stmt = (
            select(RoomMessage)
            .where(
                RoomMessage.room_id == room_id,
                RoomMessage.seq > after_seq,
            )
            .order_by(RoomMessage.seq)
            .limit(limit)
        )
        if tag is not None:
            dialect = self._engine.dialect.name
            stmt = stmt.where(_build_tag_filter(tag, dialect))
        with Session(self._engine) as session:
            return [_message_payload(m) for m in session.exec(stmt).all()]

    def unread_count(
        self, room_id: str, *, caller_instance_id: str
    ) -> int:
        """COUNT(*) WHERE seq > last_read_seq — behind the predicate.

        Closed rooms still compute unread (capability row); purged
        rooms resolve typed not-found (no rows — nothing to count).
        """
        self._require_room_access(room_id, caller_instance_id)
        member = self.get_member(room_id, caller_instance_id)
        if member is None or member["state"] != RoomMemberState.ACTIVE.value:
            # Non-member ancestors (owner-ancestry read scope) have no
            # cursor row — unread is a MEMBER concept (the digest is
            # per-participant). Reports 0 for pure-ancestry callers.
            return 0
        stmt = sql_text(
            "SELECT COUNT(*) FROM room_messages"
            " WHERE room_id = :room_id AND seq > :cursor"
        ).bindparams(room_id=room_id, cursor=int(member["last_read_seq"]))
        with Session(self._engine) as session:
            return int(session.execute(stmt).scalar())

    # ── cursor advance (c) — monotonic MAX guards ──────────────────────

    def advance_read_cursor(
        self, room_id: str, instance_id: str, seq: int
    ) -> bool:
        """Advance ``last_read_seq`` — monotonic (never decreases).

        ``WHERE last_read_seq < :seq`` IS the MAX guard: the UPDATE
        only fires when it advances. Returns True iff it advanced.
        """
        return self._advance_cursor(
            room_id, instance_id, "last_read_seq", seq
        )

    def advance_delivered_cursor(
        self, room_id: str, instance_id: str, seq: int
    ) -> bool:
        """Advance ``last_delivered_seq`` — monotonic (never decreases)."""
        return self._advance_cursor(
            room_id, instance_id, "last_delivered_seq", seq
        )

    def _advance_cursor(
        self,
        room_id: str,
        instance_id: str,
        column: Literal["last_read_seq", "last_delivered_seq"],
        seq: int,
    ) -> bool:
        """Advance one cursor in its OWN transaction (monotonic).

        Delegates to :func:`_advance_cursor_in_session` so this path and
        the append's in-transaction advance share ONE statement (they
        cannot drift).
        """
        with Session(self._engine) as session:
            advanced = _advance_cursor_in_session(
                session,
                room_id=room_id,
                instance_id=instance_id,
                column=column,
                seq=seq,
            )
            session.commit()
            return advanced

    # ── purge (f) — R2: event + deletes in ONE transaction ─────────────

    def purge_room(self, room_id: str, *, reason: str) -> dict[str, Any]:
        """Purge the room from the database (R2 — literal DB cleanup).

        ONE transaction per room:
        1. count the rows about to die (messages, members),
        2. insert ONE content-free ``room_purged`` event row (ids +
           counts ONLY — no message content; ``instance_id`` = the
           room owner so the trace rides the owner's event stream),
        3. DELETE ``room_messages`` → ``chatroom_members`` →
           ``chatrooms`` (child-first so the NO ACTION FKs allow it).

        Commit or roll back atomically. NO archive tables, NO
        tombstone — afterwards the room is nonexistent: every read
        resolves typed :class:`RoomNotFoundError`.
        """
        now = _utc_now_iso()
        try:
            with Session(self._engine) as session:
                room = session.get(ChatRoom, room_id)
                if room is None:
                    raise RoomNotFoundError(
                        f"room={room_id} not found (absent or already purged)"
                    )
                # Captured BEFORE the commit: expire_on_commit expires the
                # row attrs, and the L-10 bridge below runs after the
                # session closes (no detached-attribute access allowed).
                _purge_owner_instance_id = room.owner_instance_id
                message_count = int(
                    session.execute(
                        sql_text(
                            "SELECT COUNT(*) FROM room_messages WHERE room_id = :r"
                        ).bindparams(r=room_id)
                    ).scalar()
                )
                member_count = int(
                    session.execute(
                        sql_text(
                            "SELECT COUNT(*) FROM chatroom_members WHERE room_id = :r"
                        ).bindparams(r=room_id)
                    ).scalar()
                )
                # (2) the ONLY trace — content-free, ids + counts only.
                session.add(
                    Event(
                        instance_id=room.owner_instance_id,
                        kind=EventKind.ROOM_PURGED.value,
                        data=json.dumps(
                            {
                                "room_id": room_id,
                                "owner_instance_id": room.owner_instance_id,
                                "tree_root_id": room.tree_root_id,
                                "messages_purged": message_count,
                                "members_purged": member_count,
                            }
                        ),
                        created_at=datetime.now(timezone.utc),
                    )
                )
                # (3) child-first — the NO ACTION FKs demand it.
                session.execute(
                    sql_text(
                        "DELETE FROM room_messages WHERE room_id = :r"
                    ).bindparams(r=room_id)
                )
                session.execute(
                    sql_text(
                        "DELETE FROM chatroom_members WHERE room_id = :r"
                    ).bindparams(r=room_id)
                )
                session.execute(
                    sql_text(
                        "DELETE FROM chatrooms WHERE room_id = :r"
                    ).bindparams(r=room_id)
                )
                session.commit()
            # Phase 5 event registry — class-2 bridge (T5.4/L-10): the
            # committed purge (the durable room_purged row went with it).
            _event_registry_record("event_bus:room_purged",
                                   instance_id=_purge_owner_instance_id,
                                   room_id=room_id)
        except IntegrityError as exc:
            raise_typed_purge_integrity(exc, room_id)
        logger.info(
            "room purge complete: room=%s reason=%s messages=%d members=%d",
            room_id,
            reason,
            message_count,
            member_count,
        )
        return {
            "room_id": room_id,
            "messages_purged": message_count,
            "members_purged": member_count,
            "reason": reason,
            "purged_at": now,
        }

    # ── P3 delivery helpers (instances-table CAS + content-free event) ──
    #
    # These two methods are the P3 lane-(b) CAS and the content-free
    # room_* EventKind emission surface. They touch the ``instances``
    # / ``event`` tables (NOT the room tables) but are policy-free
    # mechanics owned by this repository so that ALL DB I/O stays
    # engine-passed, sync, and off-loop-wrapped by the service layer.
    # They are used ONLY by ``daemon/services/room_delivery.py``.

    def cas_instance_status_to_running(
        self, instance_id: str, allowed: frozenset[str]
    ) -> int:
        """Atomically flip ``instances.status`` to ``running`` iff it is
        currently in ``allowed`` (the derived CAS set). Returns the
        affected row count (0 or 1) — the int rowcount is deliberate
        (vs the cursor methods' bool-on-miss convention) so the caller
        distinguishes miss from flip without a re-read. The caller
        derives ``allowed`` from
        the 10-state enum (non-terminal minus {running, paused}) — this
        method never interprets the set.

        Used by lane (b) to defeat the enqueue's terminal auto-revival:
        by the time ``manager.enqueue_message`` runs, the instance is
        already ``running``, so its internal revive predicate never
        fires for a room-routed member.
        """
        if not allowed:
            return 0
        placeholders = ", ".join(f":s{i}" for i in range(len(allowed)))
        stmt = sql_text(
            f"UPDATE instances SET status = 'running' "
            f"WHERE instance_id = :iid AND status IN ({placeholders})"
        )
        params: dict[str, Any] = {"iid": instance_id}
        for i, v in enumerate(sorted(allowed)):
            params[f"s{i}"] = v
        with Session(self._engine) as session:
            result = session.execute(stmt.bindparams(**params))
            session.commit()
            return int(result.rowcount or 0)

    def get_instance_status(self, instance_id: str) -> str | None:
        """Read the current status of an instance (sync, engine-passed).

        Used by the delivery router for lane assignment + the rowcount-0
        fallback re-read. Returns None when the row is gone.
        """
        with Session(self._engine) as session:
            row = session.get(Instance, instance_id)
            return row.status if row is not None else None

    def emit_room_event(
        self, instance_id: str, kind: str, data: dict[str, Any]
    ) -> None:
        """Insert ONE content-free ``room_*`` EventKind row.

        Content-free contract: ``data`` carries ids/counts/outcomes only,
        never message text. ``instance_id`` is the stream the trace
        rides (the member for tag-delivery, the parent for proposals).
        """
        from daemon.repositories.event.models import Event, EventKind

        now = datetime.now(timezone.utc)
        with Session(self._engine) as session:
            session.add(
                Event(
                    instance_id=instance_id,
                    kind=kind,
                    data=json.dumps(data),
                    created_at=now,
                )
            )
            session.commit()

    # ── P6 read surface: the tree room list (HTTP observability) ──────

    def list_rooms_for_tree(self, tree_root_id: str) -> list[dict[str, Any]]:
        """Every room in the TREE scope, with the FE-facing extras.

        The scope is the room's own anchor: ``chatrooms.tree_root_id``
        (the join predicate's scope key). A room created by ANY member
        of the tree is therefore listed — the P6 modal shows "the
        chatrooms created by that instance('s tree)" (§13.1), not only
        the ones the instance itself opened.

        Per-room extras (both computed here, never by the caller):

        * ``member_count`` — the ACTIVE roster size (``state=active``;
          a LEFT row is retired and is not a member of the room).
        * ``last_message_seq`` — ``MAX(seq)`` of the room's log, or
          ``None`` for a room that has never been posted to.

        Ordering: ``created_at`` then ``room_id`` (stable, insertion
        order for the FE list).
        """
        if not tree_root_id:
            return []
        with Session(self._engine) as session:
            stmt = (
                select(ChatRoom)
                .where(ChatRoom.tree_root_id == tree_root_id)
                .order_by(ChatRoom.created_at, ChatRoom.room_id)
            )
            rooms = session.exec(stmt).all()
            if not rooms:
                return []
            room_ids = [r.room_id for r in rooms]
            member_counts = self._active_member_counts(session, room_ids)
            last_seqs = self._last_message_seqs(session, room_ids)
            out: list[dict[str, Any]] = []
            for room in rooms:
                payload = room_payload(room)
                payload["member_count"] = member_counts.get(room.room_id, 0)
                payload["last_message_seq"] = last_seqs.get(room.room_id)
                out.append(payload)
            return out

    @staticmethod
    def _active_member_counts(
        session: Session, room_ids: list[str]
    ) -> dict[str, int]:
        """``{room_id: active member count}`` — one grouped COUNT."""
        if not room_ids:
            return {}
        stmt = sql_text(
            "SELECT room_id, COUNT(*) FROM chatroom_members"
            " WHERE room_id IN :ids AND state = :state"
            " GROUP BY room_id"
        ).bindparams(
            bindparam("ids", value=list(room_ids), expanding=True),
            state=RoomMemberState.ACTIVE.value,
        )
        return {
            str(row[0]): int(row[1])
            for row in session.execute(stmt).all()
        }

    @staticmethod
    def _last_message_seqs(
        session: Session, room_ids: list[str]
    ) -> dict[str, int]:
        """``{room_id: MAX(seq)}`` — the room's last message sequence."""
        if not room_ids:
            return {}
        stmt = sql_text(
            "SELECT room_id, MAX(seq) FROM room_messages"
            " WHERE room_id IN :ids"
            " GROUP BY room_id"
        ).bindparams(bindparam("ids", value=list(room_ids), expanding=True))
        return {
            str(row[0]): int(row[1])
            for row in session.execute(stmt).all()
        }

    # ── P6 GC scans (mechanics; the POLICY lives in services/room_gc) ─

    def list_rooms_by_state(self, state: str) -> list[dict[str, Any]]:
        """Every room in one lifecycle state (``active`` / ``closed``).

        The GC scan's input set. The age CUTOFFS are applied by the
        sweeper (policy), so this method stays a pure accessor.
        """
        with Session(self._engine) as session:
            stmt = (
                select(ChatRoom)
                .where(ChatRoom.state == state)
                .order_by(ChatRoom.created_at, ChatRoom.room_id)
            )
            return [room_payload(r) for r in session.exec(stmt).all()]

    def list_active_member_instance_ids(
        self, room_ids: list[str]
    ) -> dict[str, list[str]]:
        """``{room_id: [instance_id, ...]}`` for the ACTIVE roster."""
        if not room_ids:
            return {}
        with Session(self._engine) as session:
            return self._active_member_instance_ids(session, room_ids)

    def _active_member_instance_ids(
        self, session: Session, room_ids: list[str]
    ) -> dict[str, list[str]]:
        """Session-accepting variant (W-5) of the roster helper."""
        if not room_ids:
            return {}
        stmt = select(ChatRoomMember).where(
            ChatRoomMember.room_id.in_(room_ids),
            ChatRoomMember.state == RoomMemberState.ACTIVE.value,
        )
        out: dict[str, list[str]] = {}
        for member in session.exec(stmt).all():
            out.setdefault(member.room_id, []).append(member.instance_id)
        return out

    def _attach_extras(
        self,
        rooms: list[ChatRoom],
        member_counts: dict[str, int],
        last_seqs: dict[str, int],
        roster: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        """Assemble the room rows + their batched extras (AM-4/C-1).

        The ONE extras-assembly shape shared by the nest-wide list and
        the caller-scoped list: the base row payload plus the batched
        ``member_count`` / ``last_message_seq`` and the ACTIVE roster.
        """
        out: list[dict[str, Any]] = []
        for room in rooms:
            payload = room_payload(room)
            payload["member_count"] = member_counts.get(room.room_id, 0)
            payload["last_message_seq"] = last_seqs.get(room.room_id)
            payload["member_instance_ids"] = list(
                roster.get(room.room_id, [])
            )
            out.append(payload)
        return out

    def list_all_rooms_with_extras(
        self, limit: int = 200
    ) -> tuple[list[dict[str, Any]], bool]:
        """Nest-wide room list with batched extras (AM-4/C-1).

        ONE row session (rows + counts + seqs) + ONE roster session.
        Server-clamped to ``ROOM_LIST_MAX_LIMIT`` (500). Returns
        ``(rows, truncated)``.
        """
        effective = max(1, min(int(limit), ROOM_LIST_MAX_LIMIT))
        with Session(self._engine) as session:
            stmt = (
                select(ChatRoom)
                .order_by(ChatRoom.created_at, ChatRoom.room_id)
                .limit(effective + 1)
            )
            rooms = list(session.exec(stmt).all())
            truncated = len(rooms) > effective
            rooms = rooms[:effective]
            if not rooms:
                return [], truncated
            room_ids = [r.room_id for r in rooms]
            member_counts = self._active_member_counts(session, room_ids)
            last_seqs = self._last_message_seqs(session, room_ids)
        # roster session (separate)
        roster = self.list_active_member_instance_ids(
            [r.room_id for r in rooms]
        )
        out = self._attach_extras(rooms, member_counts, last_seqs, roster)
        return out, truncated

    def list_readable_rooms_for_caller(
        self,
        caller_instance_id: str,
        *,
        descendant_ids: Collection[str] | None = None,
        limit: int = 200,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Anchor-present list: scan → predicate → clamp (C-1).

        Pre-computes the caller's ACTIVE membership set per room and
        uses the shared ``_room_readable`` decision. Returns
        ``(rows, truncated)`` where ``truncated`` counts readable
        omissions.

        Ordering (C-1(a)): the FULL ``(created_at, room_id)`` scan is
        predicate-checked first, and only THEN clamped — clamp-then-
        filter would silently drop a joined room past the page boundary
        and report an instance as room-less. The heavy batched extras
        (``member_count`` / ``last_message_seq``) are computed only for
        the CLAMPED readable rows: a row the clamp dropped must not pay
        for aggregates it never returns.
        """
        if descendant_ids is None:
            descendant_ids = set()
        descendant_set = set(descendant_ids)
        effective = max(1, min(int(limit), ROOM_LIST_MAX_LIMIT))
        with Session(self._engine) as session:
            stmt = select(ChatRoom).order_by(
                ChatRoom.created_at, ChatRoom.room_id
            )
            all_rooms = list(session.exec(stmt).all())
            if not all_rooms:
                return [], False
            room_ids = [r.room_id for r in all_rooms]
            roster = self._active_member_instance_ids(session, room_ids)
        # SYSTEM-LEVEL COMMISSION #2: the accumulator is RENAMED
        # (``readable`` → ``readable_rooms``) because the plan's
        # sentinel-scoped branch block (XR-C-10, byte-identical below)
        # binds ``readable`` to the BOOLEAN decision — the two names
        # would collide and the block would be unrunnable. The branch
        # block itself is exactly as specified.
        readable_rooms: list[ChatRoom] = []
        for room in all_rooms:
            active_members = set(roster.get(room.room_id, []))
            is_active_member = caller_instance_id in active_members
            owner = room.owner_instance_id
            owner_ancestry_ok = (
                owner == caller_instance_id or owner in descendant_set
            )
            if is_global_system_room(room):
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if not readable:
                continue
            readable_rooms.append(room)
        truncated = len(readable_rooms) > effective
        returned = readable_rooms[:effective]
        if not returned:
            return [], truncated
        returned_ids = [r.room_id for r in returned]
        with Session(self._engine) as session:
            member_counts = self._active_member_counts(session, returned_ids)
            last_seqs = self._last_message_seqs(session, returned_ids)
        out = self._attach_extras(
            returned, member_counts, last_seqs, roster
        )
        return out, truncated

    def get_instance_records(
        self, instance_ids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """``{instance_id: {"status": ..., "parent_id": ...}}``.

        The liveness inputs for the P-idle GC trigger: a participant
        counts as ALIVE iff its status is non-terminal
        (``NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`` — ``waiting`` IS
        alive). A MISSING instance row is not alive (the row is gone;
        the walk simply stops there).
        """
        if not instance_ids:
            return {}
        with Session(self._engine) as session:
            stmt = select(Instance).where(
                Instance.instance_id.in_(instance_ids)
            )
            out: dict[str, dict[str, Any]] = {}
            for row in session.exec(stmt).all():
                out[row.instance_id] = {
                    "status": row.status,
                    "parent_id": getattr(row, "parent_id", None),
                }
            return out

    # ── the liveness reads (the ONE truth about a seat) ────────────────
    #
    # READ-ONLY over the existing substrate. Every method here NEVER
    # raises: a store fault degrades to an EMPTY result plus a
    # server-side log (the house "typed envelope + server-side log"
    # pattern) so a room-store blip can never wedge a turn.

    def list_instance_liveness(
        self, instance_ids: Sequence[str]
    ) -> dict[str, dict[str, Any]]:
        """BULK liveness read — ONE statement for N instance ids.

        The BLOCK-SAFE read: the ``[TEAM ROOM]`` builder needs the
        liveness of every seat in a roster and MUST NOT issue N
        queries (an existing pin bounds the block's query count), so
        the whole roster is read in ONE round trip.

        Args:
            instance_ids: The seats to read. An empty sequence reads
                nothing.

        Returns:
            ``{instance_id: <liveness row>}`` for the ids that have an
            ``instances`` row. A seat WITHOUT a row is ABSENT from the
            mapping (the caller reads "no row" as ``status is None`` →
            GONE — the fail-closed reading). The liveness row is::

                {"instance_id": str,
                 "status": str | None,
                 "last_turn_at": str | None,   # ISO-8601 of last_activity_at
                 "age_seconds": int | None,    # now - last_turn_at
                 "superseded": bool}           # a supersession row fences it

            ``age_seconds`` is ``None`` when the seat NEVER ran a turn
            (``last_activity_at IS NULL``) — an UNKNOWN age, which the
            pure classifier treats as fail-closed (GONE for a terminal
            seat).
        """
        ids = [str(i) for i in (instance_ids or []) if i]
        if not ids:
            return {}
        rows = self._execute_liveness(ids)
        if rows is None:
            return {}
        now = datetime.now(timezone.utc)
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            try:
                payload = _liveness_payload(
                    row.instance_id,
                    row.status,
                    row.last_activity_at,
                    row.superseded,
                    now=now,
                )
            except Exception as exc:  # noqa: BLE001 — never raise out of a read
                logger.warning(
                    "[RoomRepo] liveness row unrenderable (%s): %s — skipped",
                    type(exc).__name__, exc,
                )
                continue
            out[payload["instance_id"]] = payload
        return out

    def _execute_liveness(self, ids: list[str]) -> Any:
        """Run the liveness statement — the supersession-less fallback.

        Returns the result rows, or ``None`` when the read failed
        outright (the caller degrades to "no liveness" — never raises).
        """
        try:
            stmt = sql_text(_LIVENESS_SELECT_SQL).bindparams(
                bindparam("ids", value=ids, expanding=True)
            )
            with Session(self._engine) as session:
                return session.execute(stmt).all()
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            if not _is_missing_table_error(exc):
                logger.warning(
                    "[RoomRepo] instance liveness read failed: %s: %s "
                    "— no liveness",
                    type(exc).__name__, exc,
                )
                return None
            # A database without the supersession table (a pre-migration
            # one): read WITHOUT the predicate — the seat is reported as
            # NOT superseded (the flag is additive).
            logger.warning(
                "[RoomRepo] instance_supersessions unavailable (%s) — "
                "liveness read without the superseded flag",
                type(exc).__name__,
            )
        try:
            stmt = sql_text(_LIVENESS_SELECT_SQL_NO_SUPERSESSION).bindparams(
                bindparam("ids", value=ids, expanding=True)
            )
            with Session(self._engine) as session:
                return session.execute(stmt).all()
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            logger.warning(
                "[RoomRepo] instance liveness read failed: %s: %s "
                "— no liveness",
                type(exc).__name__, exc,
            )
            return None

    def get_instance_liveness(
        self, instance_id: str
    ) -> dict[str, Any] | None:
        """ONE seat's liveness row (the single-id convenience read).

        Same shape as :meth:`list_instance_liveness`'s rows.

        Returns:
            The liveness row, or ``None`` when there is NO
            ``instances`` row for that id (and ``None`` when the read
            itself failed — both readings are "this seat proves
            nothing", which the classifier treats as GONE).
        """
        if not instance_id:
            return None
        return self.list_instance_liveness([instance_id]).get(str(instance_id))

    def derive_pending_for_member(
        self,
        room_id: str,
        *,
        instance_id: str,
        member_name: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """THE DURABLE "WAITING FOR ME" DERIVATION (invariant I3).

        A room row is PENDING for this member iff ALL of:

        (a) the row's ``tagged_members`` OR ``addressed_members``
            CONTAINS ``member_name`` (both are JSON columns — decoded
            with the module's shared decode discipline, never
            ``json.loads``-ed twice);
        (b) ``msg.seq`` exceeds BOTH of the member's cursors
            (``last_read_seq`` AND ``last_delivered_seq``) — exceeding
            BOTH = exceeding the MAX; an ``OR`` would resurrect
            already-delivered rows;
        (c) ``msg.author_instance_id != instance_id`` — THE MEMBER'S
            OWN POSTS NEVER COUNT;
        (d) the member's membership row is ACTIVE (a ``left``
            membership is a DROP, not a purge — and it is not a
            waiting seat either).

        This is the COMPOSED projection of the SAME substrate the boot
        re-derivation reads (same tables, same cursor pair) — NOT a new
        queue and NOT a new scheduler. The difference is the ADDRESSED
        dimension: the existing boot substrate derives TAGGED rows
        only, so an addressed-only row never enters the delivery set;
        this projection covers both dimensions and marks which one a
        row carried (``is_interrupt``).

        Args:
            room_id: The room to derive in.
            instance_id: The member's instance id (the membership row
                is ``(room_id, instance_id)``).
            member_name: The member's per-room name — the value looked
                for in the row's tagged / addressed member lists.
            limit: How many rows to return. When there are MORE
                pending rows than the limit, the NEWEST ``limit`` are
                kept (a waiting-for-me projection shows what is
                waiting NOW, not the oldest backlog).

        Returns:
            The pending rows, OLDEST FIRST (``seq`` ascending), each::

                {"seq": int, "id": int, "kind": str, "author_name": str,
                 "author_instance_id": str, "text": str (≤200 chars),
                 "is_interrupt": bool}

            ``is_interrupt`` is ``True`` when the row carried the
            member in its TAGGED list (an escalation — it interrupts)
            and ``False`` when the row carried the member in its
            ADDRESSED list only (a route — it does not interrupt).
        """
        if not room_id or not instance_id or not member_name:
            return []
        try:
            cap = int(limit)
        except (TypeError, ValueError):
            cap = 0
        if cap <= 0:
            return []
        try:
            stmt = sql_text(_DERIVE_PENDING_FOR_MEMBER_SQL).bindparams(
                room_id=room_id,
                instance_id=instance_id,
                member_active=RoomMemberState.ACTIVE.value,
            )
            with Session(self._engine) as session:
                rows = session.execute(stmt).all()
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            logger.warning(
                "[RoomRepo] pending-for-member derivation failed "
                "(room=%s instance=%s): %s: %s — no pending rows",
                room_id, instance_id, type(exc).__name__, exc,
            )
            return []
        pending: list[dict[str, Any]] = []
        for row in rows:
            try:
                tagged = _decode_member_list(
                    row.tagged_members,
                    source="derive_pending_for_member:tagged",
                    column="tagged_members",
                    room_id=room_id,
                    message_id=row.message_id,
                    seq=row.seq,
                )
                addressed = _decode_member_list(
                    row.addressed_members,
                    source="derive_pending_for_member:addressed",
                    column="addressed_members",
                    room_id=room_id,
                    message_id=row.message_id,
                    seq=row.seq,
                )
                is_interrupt = member_name in tagged
                if not is_interrupt and member_name not in addressed:
                    continue
                body = row.text or ""
                pending.append(
                    {
                        "seq": int(row.seq),
                        "id": int(row.message_id),
                        "kind": str(row.kind or ""),
                        "author_name": str(row.author_name or ""),
                        "author_instance_id": str(row.author_instance_id or ""),
                        "text": body[:_PENDING_TEXT_MAX_CHARS],
                        "is_interrupt": is_interrupt,
                    }
                )
            except Exception as exc:  # noqa: BLE001 — never raise out of a read
                logger.warning(
                    "[RoomRepo] pending row unrenderable (room=%s seq=%s): "
                    "%s: %s — row skipped",
                    room_id, getattr(row, "seq", None),
                    type(exc).__name__, exc,
                )
                continue
        if len(pending) > cap:
            # Keep the NEWEST ``limit`` rows (still seq-ascending).
            pending = pending[-cap:]
        return pending

    def unread_count_excluding_self(
        self, room_id: str, *, instance_id: str
    ) -> int:
        """The member's unread count WITHOUT the member's own posts.

        The existing :meth:`unread_count` counts every row above the
        member's read cursor — INCLUDING the member's own posts. That
        is wrong for a "waiting for me" projection: a member must
        never see their own post as unread work (invariant I4).

        The count uses the SAME cursor the existing unread count uses
        (``last_read_seq``), over the SAME ACTIVE membership row.

        Returns:
            The number of unread rows authored by SOMEONE ELSE. ``0``
            for a non-member, a ``left`` member, or a failed read.
        """
        if not room_id or not instance_id:
            return 0
        try:
            stmt = sql_text(_UNREAD_EXCLUDING_SELF_SQL).bindparams(
                room_id=room_id,
                instance_id=instance_id,
                member_active=RoomMemberState.ACTIVE.value,
            )
            with Session(self._engine) as session:
                return int(session.execute(stmt).scalar() or 0)
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            logger.warning(
                "[RoomRepo] unread-excluding-self count failed "
                "(room=%s instance=%s): %s: %s — 0",
                room_id, instance_id, type(exc).__name__, exc,
            )
            return 0

    def rooms_with_undelivered_tagged(
        self, room_ids: list[str]
    ) -> set[str]:
        """Rooms holding a TAGGED row above a participant's DELIVERED cursor.

        The P-idle CURSOR GUARD (architecture §2.2): such a room is
        SKIPPED by the sweeper — a tagged message that was never
        delivered is still owed to its addressee, so the room's log
        must survive the idle sweep.

        The TAGGED filter is applied in PYTHON (the JSON-emptiness
        predicate differs across drivers — JSONB on PG arrives native,
        TEXT on SQLite; the same discipline as
        :meth:`derive_undelivered_tagged`).
        """
        if not room_ids:
            return set()
        stmt = sql_text(
            "SELECT m.room_id AS room_id,"
            " m.instance_id AS instance_id,"
            " msg.id AS message_id,"
            " msg.seq AS seq,"
            " msg.tagged_members AS tagged_members"
            " FROM chatroom_members m"
            " JOIN room_messages msg ON msg.room_id = m.room_id"
            "  AND msg.seq > m.last_delivered_seq"
            " WHERE m.state = :member_active AND m.room_id IN :ids"
        ).bindparams(
            bindparam("ids", value=list(room_ids), expanding=True),
            member_active=RoomMemberState.ACTIVE.value,
        )
        guarded: set[str] = set()
        with Session(self._engine) as session:
            for row in session.execute(stmt).all():
                tagged = _decode_tagged_members(
                    row.tagged_members,
                    source="rooms_with_undelivered_tagged",
                    room_id=row.room_id,
                    message_id=row.message_id,
                    seq=row.seq,
                )
                if tagged:
                    guarded.add(str(row.room_id))
        return guarded

    # ── boot regeneration snapshot (P1 — the pinned pair, §10) ─────────

    def derive_undelivered_tagged(self) -> list[dict[str, Any]]:
        """Re-derivation snapshot: TAGGED rows above the cursor pair.

        THE PINNED PAIR (architecture §10, D4):

        1. TAGGED undelivered rows for MEMBERS — INCLUDING THE OWNER
           ROW (the owner has a seeded membership row, so the same
           join covers it) — across rooms in ``active | closed``
           (purged rooms have NO rows and are therefore structurally
           excluded; there is no "archived" state to exclude).
        2. This method ROUTES, WAKES, and REVIVES NOTHING — it is a
           pure SELECT returning the per-participant pending set.
           Lane assignment (10-state map) is P3; boot only PREPARES.

        Predicate per the design: a row needs delivery iff
        ``seq > max(last_read_seq, last_delivered_seq)`` for that
        participant — expressed driver-neutrally as ``(seq >
        last_read_seq AND seq > last_delivered_seq)`` (exceed BOTH
        cursors = exceed the max; an ``OR`` here would degrade the
        predicate to exceed-the-MIN and resurrect delivered rows —
        pinned by test_rederivation_delivered_cursor_gates). The
        TAGGED filter (tagged_members non-empty) is applied in Python
        — the JSON emptiness predicate differs across drivers and the
        pending set is bounded by room GC (RK-5).

        SEMANTICS NOTE: this is the SUBSTRATE candidate set —
        per (member, row) pairs where the row is tagged and above
        that member's cursors. TARGET resolution (which @name the row
        is actually FOR — including "not for this member at all") is
        lane-assignment territory (P3's tag resolution + the 10-state
        map); the substrate deliberately over-includes (fail-safe:
        under-inclusion would silently drop deliverables, P3 filters).
        """
        stmt = sql_text(
            "SELECT"
            " m.room_id AS room_id,"
            " m.instance_id AS instance_id,"
            " m.member_name AS member_name,"
            " m.role AS role,"
            " r.state AS room_state,"
            " msg.id AS message_id,"
            " msg.seq AS seq,"
            " msg.tagged_members AS tagged_members"
            " FROM chatroom_members m"
            " JOIN chatrooms r ON r.room_id = m.room_id"
            " JOIN room_messages msg ON msg.room_id = m.room_id"
            "  AND (msg.seq > m.last_read_seq AND msg.seq > m.last_delivered_seq)"
            " WHERE m.state = :member_active"
            "  AND r.state IN (:state_active, :state_closed)"
            " ORDER BY m.room_id, m.instance_id, msg.seq"
        ).bindparams(
            member_active=RoomMemberState.ACTIVE.value,
            state_active=RoomState.ACTIVE.value,
            state_closed=RoomState.CLOSED.value,
        )
        pending: list[dict[str, Any]] = []
        with Session(self._engine) as session:
            for row in session.execute(stmt).all():
                # Shared decode helper (the same discipline as the nudge
                # snapshot): JSONB arrives NATIVE (list) on PG via
                # psycopg3; JSON (TEXT) on SQLite — json.loads on a
                # native list would TypeError into the except and
                # SILENTLY DROP the row (under-delivery).
                tagged = _decode_tagged_members(
                    row.tagged_members,
                    source="derive_undelivered_tagged",
                    room_id=row.room_id,
                    message_id=row.message_id,
                    seq=row.seq,
                )
                if not tagged:
                    continue
                pending.append(
                    {
                        "room_id": row.room_id,
                        "instance_id": row.instance_id,
                        "member_name": row.member_name,
                        "role": row.role,
                        "room_state": row.room_state,
                        "message_id": row.message_id,
                        "seq": int(row.seq),
                    }
                )
        return pending

    def nudge_snapshot_for_instance(
        self, instance_id: str
    ) -> list[dict[str, Any]]:
        """P4 nudge scan: per-room pending picture for ONE instance.

        Agent group chat P4 (nudge hooks) substrate read — the
        coordinator's ONLY DB entry point. Read-only; routes, wakes,
        injects, and advances NOTHING (same discipline as
        :meth:`derive_undelivered_tagged`).

        **ACTIVE ROOMS ONLY (C4 fix, 2026-11-16 review):** rooms in
        ``state='active'`` — a CLOSED room is read-only per the
        ratified capability row ("closed: no" new-activity nudges);
        its members are never nudged to check it. This differs
        deliberately from :meth:`derive_undelivered_tagged` (the
        DELIVERY re-derivation includes closed rooms — messages in a
        closed room still deliver through the lanes; the NUDGE is a
        new-activity prompt, not a delivery). Purged rooms have no
        rows and are structurally excluded.

        For every ACTIVE membership of ``instance_id`` in those
        active rooms, returns one dict:

          {
            "room_id", "room_name", "room_state",
            "member_name",
            # "role" is RESERVED — carried for shape parity with the
            # membership payload; NOT consumed by the nudge arms (a)/(a2).
            "role",
            "unread":   COUNT(seq > last_read_seq AND other-authored),
            "max_seq":  MAX(seq) over the OTHER-authored rows (0 when
                         there are none),
            "unread_authors": [author names, seq order, <= 3],
            "pending_tags": [
              {"seq", "message_id", "tagged_members", "author_instance_id",
               "author_name", "text"} — TAGGED rows for THIS member
              above BOTH cursors (the re-derivation predicate),
            ],
          }

        The tag-target filter (is THIS member named on the row?) is
        applied in Python — the JSONB emptiness/containment predicate
        differs across drivers (same reason
        ``derive_undelivered_tagged`` filters TAGGED in Python). A row
        counts for this member when its member_name OR instance_id
        appears in ``tagged_members`` (the same exact-match + UUID
        fallback shape the P3 tag resolution uses). The
        ``pending_tags`` filter keeps its CURRENT shape (above BOTH
        cursors) — the tag semantics are untouched by this correction.

        **THE DEFAULT CHANNEL IS EXCLUDED (defect A / D-ARR-12):** the
        scan skips it through the ONE SQL-side spelling of "is NOT the
        default channel"
        (:func:`~daemon.repositories.room.models.default_channel_sql_exclusion`
        — derived from the same constants as
        :func:`~daemon.repositories.room.models.is_global_system_room`,
        so the two cannot drift). Consequence: neither nudge arm can
        fire for it — the todo carrier (a) never mentions it and the
        turn-end completion gate (a2) never ends a turn by "checking"
        it. The default channel is read ONLY on an explicit manual
        read.

        **THE MEMBER'S OWN POSTS NEVER COUNT (defect A / D-ARR-1):**
        ``unread`` counts only rows whose ``author_instance_id`` is NOT
        the member's own, and ``max_seq`` is the max seq over those
        OTHER-authored rows — the watermark's meaning ("new messages
        since the last nudge") is about OTHER seats' messages. A room
        with no other-authored rows reports ``max_seq = 0``. (Before
        this correction an instance that posted into a room counted its
        OWN row as unread, so the nudge fired on its own post and
        burned a turn.) ``unread_authors`` names WHO: the distinct
        author names of the unread other-authored rows, in seq order,
        bounded to 3.

        Cost: ONE query over the instance's memberships joined to that
        room's messages (bounded by room GC, RK-5). Instances with no
        room memberships return ``[]`` — the common case is one
        indexed membership probe.
        """
        member_active = RoomMemberState.ACTIVE.value
        # THE DEFAULT-CHANNEL EXCLUSION (defect A / D-ARR-12): the ONE
        # SQL-side spelling of "is NOT the default channel", derived
        # from the same constants as is_global_system_room — no second
        # hand-written copy of the predicate.
        exclusion_sql, exclusion_params = default_channel_sql_exclusion("r")
        stmt = sql_text(
            "SELECT"
            " m.room_id AS room_id,"
            " r.name AS room_name,"
            " r.state AS room_state,"
            " m.member_name AS member_name,"
            " m.role AS role,"
            " m.last_read_seq AS last_read_seq,"
            " m.last_delivered_seq AS last_delivered_seq,"
            " msg.id AS message_id,"
            " msg.seq AS seq,"
            " msg.tagged_members AS tagged,"
            " msg.author_instance_id AS author_iid,"
            " msg.author_name AS author_name,"
            " msg.text AS text"
            " FROM chatroom_members m"
            " JOIN chatrooms r ON r.room_id = m.room_id"
            " LEFT JOIN room_messages msg ON msg.room_id = m.room_id"
            " WHERE m.instance_id = :iid"
            "  AND m.state = :member_active"
            "  AND r.state = :state_active"
            f"  AND {exclusion_sql}"
            " ORDER BY m.room_id, msg.seq"
        ).bindparams(
            iid=instance_id,
            member_active=member_active,
            state_active=RoomState.ACTIVE.value,
            **exclusion_params,
        )
        rooms: dict[str, dict[str, Any]] = {}
        with Session(self._engine) as session:
            for row in session.execute(stmt).all():
                bucket = rooms.get(row.room_id)
                if bucket is None:
                    bucket = {
                        "room_id": row.room_id,
                        "room_name": row.room_name,
                        "room_state": row.room_state,
                        "member_name": row.member_name,
                        # "role" is RESERVED — not consumed by the nudge
                        # arms (a)/(a2); carried for shape parity.
                        "role": row.role,
                        "unread": 0,
                        "max_seq": 0,
                        "unread_authors": [],
                        "pending_tags": [],
                    }
                    rooms[row.room_id] = bucket
                if row.seq is None:
                    # No messages in this room (LEFT JOIN miss).
                    continue
                seq = int(row.seq)
                # THE MEMBER'S OWN POSTS NEVER COUNT (defect A /
                # D-ARR-1): the unread count and the watermark are about
                # OTHER seats' messages. A member that posts into a room
                # must not see its own post as "unread" — that self-echo
                # burned a turn per post and trained seats to ignore the
                # nudge.
                if row.author_iid != instance_id:
                    if seq > bucket["max_seq"]:
                        bucket["max_seq"] = seq
                    if seq > int(row.last_read_seq):
                        bucket["unread"] += 1
                        # WHO — the distinct author names of the unread
                        # other-authored rows, in seq order, bounded to 3.
                        author_name = row.author_name
                        if (
                            author_name
                            and author_name not in bucket["unread_authors"]
                            and len(bucket["unread_authors"])
                            < _NUDGE_UNREAD_AUTHORS_MAX
                        ):
                            bucket["unread_authors"].append(author_name)
                # Tag-target filter in Python (driver-neutral).
                if (
                    seq > int(row.last_read_seq)
                    and seq > int(row.last_delivered_seq)
                ):
                    # Same corruption discipline as
                    # derive_undelivered_tagged (A-P3-9): warn
                    # with row identity, exclude from the
                    # pending set, never raise.
                    tagged = _decode_tagged_members(
                        row.tagged,
                        source="nudge_snapshot_for_instance",
                        room_id=row.room_id,
                        message_id=row.message_id,
                        seq=seq,
                    )
                    if (
                        row.member_name in tagged
                        or instance_id in tagged
                    ):
                        bucket["pending_tags"].append(
                            {
                                "seq": seq,
                                "message_id": row.message_id,
                                "tagged_members": tagged,
                                "author_instance_id": row.author_iid,
                                "author_name": row.author_name,
                                "text": row.text,
                            }
                        )
        return list(rooms.values())

    # ── the seat inventory (defect B-iii) ──────────────────────────────

    def ari_seat_inventory(self) -> dict[str, Any]:
        """THE seat-inventory census — RAW facts, no policy.

        Defect B-iii: "a missing row is invisible from every seat except
        the one that lacks it". This read is the operator's census of the
        default channel: EVERY membership row (ACTIVE and LEFT) plus
        EVERY Ari instance in the database — so the seats that exist and
        the live Aris that hold NO seat are visible side by side.

        Returns::

            {
              "room": <the default channel's payload or None>,
              "seats": [
                {"instance_id", "member_name", "role", "state",
                 "joined_at", "last_read_seq", "status", "age_seconds"},
                ...   # EVERY membership row (ACTIVE AND LEFT)
              ],
              "ari_instances": [
                {"instance_id", "status", "last_activity_at", "age_seconds"},
                ...   # EVERY instances row whose agent_id is an Ari agent id
              ],
            }

        RAW FACTS ONLY: the repository does NOT classify liveness (that
        is the policy layer's job — the delivery lane's ONE classifier),
        does NOT decide who is "live", and does NOT filter the census by
        roster membership. The Ari census is by CENSUS LIVENESS (the
        instance rows), never by roster membership — that is the whole
        point: an Ari with NO seat is exactly the row that would
        otherwise be invisible.

        The default channel is found through the ONE predicate
        (:func:`~daemon.repositories.room.models.is_global_system_room`),
        so a LEGACY per-tree ``ari_room`` row is never mistaken for it.

        ``age_seconds`` is the seconds since the instance's last activity
        — the same ``last_activity_at`` the liveness read uses, parsed
        the same way (``None`` when the instance never ran a turn, and
        clamped at 0 for a clock-skewed future stamp).

        Failure modes: fail-closed, never-raise. A read that fails
        degrades to an empty list (and a warning is logged) — the census
        is an operator surface, not a turn-critical path.
        """
        now = datetime.now(timezone.utc)
        room = self._default_channel_payload()
        seats: list[dict[str, Any]] = []
        if room is not None:
            room_id = room.get("room_id")
            try:
                with Session(self._engine) as session:
                    rows = session.exec(
                        select(ChatRoomMember)
                        .where(ChatRoomMember.room_id == room_id)
                        .order_by(
                            ChatRoomMember.joined_at,
                            ChatRoomMember.instance_id,
                        )
                    ).all()
                liveness = self.list_instance_liveness(
                    [row.instance_id for row in rows]
                )
                for row in rows:
                    live = liveness.get(row.instance_id) or {}
                    seats.append(
                        {
                            "instance_id": row.instance_id,
                            "member_name": row.member_name,
                            "role": row.role,
                            "state": row.state,
                            "joined_at": row.joined_at,
                            "last_read_seq": int(row.last_read_seq),
                            "status": live.get("status"),
                            "age_seconds": live.get("age_seconds"),
                        }
                    )
            except Exception as exc:  # noqa: BLE001 — never raise out of a read
                logger.warning(
                    "[RoomRepo] seat inventory read failed: %s: %s — no seats",
                    type(exc).__name__, exc,
                )
                seats = []
        return {
            "room": room,
            "seats": seats,
            "ari_instances": self._ari_instance_census(now),
        }

    def _default_channel_payload(self) -> dict[str, Any] | None:
        """The default channel's payload, or ``None`` when it has no row.

        Found through the ONE predicate
        (:func:`~daemon.repositories.room.models.is_global_system_room`)
        over the system rooms of the Ari kind — the ACTIVE one first
        (``list_system_rooms_by_kind`` orders state desc, so ``active``
        precedes ``closed``). A legacy per-tree ``ari_room`` row never
        matches the predicate, so it can never be reported as the
        default channel.
        """
        try:
            candidates = self.list_system_rooms_by_kind(SYSTEM_ROOM_KIND_ARI)
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            logger.warning(
                "[RoomRepo] default-channel lookup failed: %s: %s — no room",
                type(exc).__name__, exc,
            )
            return None
        for candidate in candidates:
            if is_global_system_room(candidate):
                return candidate
        return None

    def _ari_instance_census(self, now: datetime) -> list[dict[str, Any]]:
        """Every Ari instance row (the census the sweep also uses).

        By CENSUS LIVENESS, never by roster membership: the rows come
        from ``instances`` and are keyed by the instance's ``agent_id``,
        so an Ari that holds NO seat is IN the census — which is the
        defect state this surface exists to expose.
        """
        try:
            with Session(self._engine) as session:
                rows = session.exec(
                    select(Instance).where(
                        Instance.agent_id.in_(
                            sorted(ARI_ROOM_JOIN_AGENT_IDS)
                        )
                    )
                ).all()
        except Exception as exc:  # noqa: BLE001 — never raise out of a read
            logger.warning(
                "[RoomRepo] ari instance census failed: %s: %s — no rows",
                type(exc).__name__, exc,
            )
            return []
        census: list[dict[str, Any]] = []
        for row in rows:
            parsed = _liveness_timestamp(row.last_activity_at)
            census.append(
                {
                    "instance_id": str(row.instance_id),
                    "status": None if row.status is None else str(row.status),
                    "last_activity_at": (
                        None if parsed is None else parsed.isoformat()
                    ),
                    "age_seconds": (
                        None
                        if parsed is None
                        else int(max(0, (now - parsed).total_seconds()))
                    ),
                }
            )
        return census
