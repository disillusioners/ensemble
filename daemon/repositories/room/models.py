"""Agent group chat — room substrate SQL models (Phase 2 / P1).

Three tables, ONE package (the lane's repo home; design
``.agents/shared/planning/group-chat/architecture-recommendation.md``
§1.3, user-ratified 2026-11-15 — the spec of record):

* :class:`ChatRoom` — ``chatrooms`` — room identity + scope + lifecycle.
  One row per chat-room. ``tree_root_id`` anchors the room scope (the
  join predicate compares the joiner's tree root against it);
  ``owner_instance_id`` is the CREATOR (D2 — the owner membership row
  is seeded at create). ``state`` carries exactly ``active | closed`` —
  PURGE is a terminal TRANSITION (whole-row deletion), NOT a persisted
  state (R2: "purged rooms are nonexistent"; no tombstone, no archive
  tables).
* :class:`ChatRoomMember` — ``chatroom_members`` — roster truth + the
  per-participant cursor substrate. EVERY participant has a row,
  INCLUDING the owner (seeded at room create with ``role=owner`` and
  both cursors at 0 — D2). Two UNIQUE constraints: ``(room_id,
  instance_id)`` (one membership row per participant) and ``(room_id,
  member_name)`` (the tier-4 per-room naming-registry backstop).
  ``last_read_seq`` / ``last_delivered_seq`` are the read-watermark
  pair; the re-derivation predicate is
  ``seq > max(last_read_seq, last_delivered_seq)``.
* :class:`RoomMessage` — ``room_messages`` — the durable append-only
  log (BoardNote-adapted). ``UNIQUE(room_id, seq)`` is the per-room
  monotonic-sequence backstop behind the per-room write lock.
  ``addressed_members`` is the R1 structured routing field (resolved
  ``addressed_to`` targets — routing, never escalation);
  ``tagged_members`` is the escalation field (@tags).

Append-only discipline: there is NO update / delete path for a
``room_messages`` row anywhere in this package. The child FKs to
``chatrooms.room_id`` are **NO ACTION** (no ``ondelete=`` clause) so a
hard delete of the parent room is refused by the database UNLESS the
children are deleted first — which is exactly what the purge
transaction does (event row → messages → members → room, one commit).

MIGRATION: the SQLite-side canonical DDL lives in ONE file —
``daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql``
— with all 3 CREATE TABLE statements (the multi-table-single-file
precedent: board tables 20261020_060000, memoir-v2 20261109_021154;
the generic own-.sql-per-table doctrine is explicitly superseded for
this lane by the ratified item #1). Rollback = drop the 3 tables +
delete the migration row (additive-only; ``rollback_safe=true``).
PostgreSQL: ``SQLModel.metadata.create_all`` is the operative
fresh-PG artifact via the pre-create_all registration in
``daemon/manager.py`` (the app_settings / board / POK precedent) —
brand-new tables need NO ``_ensure_postgres_columns`` mirror.

Conventions (house): every string column TEXT on both drivers (never
VARCHAR); ISO-8601 TEXT timestamps; JSON-shaped columns via
:class:`~daemon.repositories.infra.types.JSONBType` (JSONB on PG,
JSON on SQLite); ``seq`` is BigInteger on both drivers (SQLite stores
it as INTEGER — the affinity is dynamic).
"""

from __future__ import annotations

import enum
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel

from daemon.repositories.infra.types import JSONBType
from daemon.repositories.instance.models import InstanceStatus

__all__ = [
    "RoomState",
    "RoomMemberState",
    "RoomMemberRole",
    "RoomMessageKind",
    "ROOM_CLOSED_STATES",
    "ROOM_LIVE_STATES",
    "ROOM_READ_DEFAULT_LIMIT",
    "ROOM_READ_MAX_LIMIT",
    "TERMINAL_INSTANCE_STATUSES_FOR_ROOMS",
    "NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS",
    "RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS",
    "is_reclaimable_instance_status",
    "SYSTEM_ROOM_TREE_SCOPE_ID",
    "SYSTEM_ROOM_KIND_ARI",
    "is_global_system_room",
    "default_channel_sql_exclusion",
    "DEFAULT_CHANNEL_NAME",
    "ARI_ROOM_JOIN_AGENT_IDS",
    "ChatRoom",
    "ChatRoomMember",
    "RoomMessage",
]


# ── Room-domain enums ─────────────────────────────────────────────────────


class RoomState(str, enum.Enum):
    """Room lifecycle state — exactly ``active | closed``.

    Forward-only: ``active → closed`` (close is the parent tool's job,
    P5). The third lifecycle outcome, PURGE, is NOT a state — it is the
    transactional deletion of every room row (R2; architecture §2.1
    capability row, third column). A purged room is nonexistent: every
    predicate resolves it as not-found.
    """

    ACTIVE = "active"
    CLOSED = "closed"


class RoomMemberState(str, enum.Enum):
    """Membership row state — ``active | left``.

    Leave sets ``state=left`` (owner exempt — the owner row is retired
    only WITH the room, D2). LEFT rows stay on disk (roster history +
    cursor substrate) but fail every active-membership predicate and
    are FREE vs the membership caps.
    """

    ACTIVE = "active"
    LEFT = "left"


class RoomMemberRole(str, enum.Enum):
    """Membership role.

    ``owner`` = the creator (seeded at room create, D2 — exactly one
    per room). ``child`` = a spawned member. ``parent`` is carried for
    the P2 join surface (a parent instance joining a room it did not
    create); P1 only ever writes ``owner``.
    """

    OWNER = "owner"
    PARENT = "parent"
    CHILD = "child"


class RoomMessageKind(str, enum.Enum):
    """Message row kind.

    ``message`` = an ordinary room post. ``system`` = a room-machinery
    row (reserved). ``task_proposal`` / ``task_decision`` = the
    Ruling-A proposal machinery rows (minted at P3, never by P1 — the
    kind VALUES exist at birth so the P3 rows need no migration).
    """

    MESSAGE = "message"
    SYSTEM = "system"
    TASK_PROPOSAL = "task_proposal"
    TASK_DECISION = "task_decision"


# ── Shared instance-status sets (ONE home; GC + boot regen) ──────────────
#
# Derivation is FROM THE 10-MEMBER ``InstanceStatus`` ENUM, never from
# ``ALIVE_INSTANCE_STATUSES`` (which omits ``waiting`` — a live
# awaiting-input state; constants.py:1066-1072). ``waiting`` counts as
# non-terminal (alive) for room liveness (P-idle GC trigger + boot
# reasoning). The enum-totality pin test asserts the two sets below
# partition the enum exactly (disjoint union == all 10 members) — a
# future enum addition reddens until it is classified here.

TERMINAL_INSTANCE_STATUSES_FOR_ROOMS: frozenset[str] = frozenset({
    "completed",
    "error",
    "terminated",
    "failed",
})

#: SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari room is
#: materialized ONCE per database. The sentinel is BOTH its
#: tree_root_id and its owner_instance_id: a fixed nil-UUID that no
#: UUIDv4 minting can ever produce, therefore:
#:   * the per-tree active-room budget (counted by tree_root_id,
#:     membership.py:296-311 and repository.py:574-588) never mixes
#:     the system room with any tree's rooms;
#:   * _owner_ancestry_chain seeds {sentinel} and finds no Instance
#:     row => the ancestry conjunct grants NOTHING to anyone;
#:   * close_room's owner-equality check (:668-671) is unreachable
#:     => no caller can close the system room.
SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"
#: The one system room kind (moved here from joined_room_context.py:132;
#: joined_room_context re-imports it so its public name survives).
SYSTEM_ROOM_KIND_ARI = "ari_room"


def is_global_system_room(room: Any) -> bool:
    """ONE definition of the global-system-room predicate (D1 / W4).

    THE predicate of this lane: the room is the ONE global system room
    of the HARDCODED kind — ``SYSTEM_ROOM_KIND_ARI`` ('ari_room'), the
    one kind this lane defines — NOT "the room of whatever kind it
    carries". It is used at EVERY site that must recognise the
    global room (the join carve-out, the two read branches, the
    decision gate, the notice target, the default-room resolver's
    consumer) — a second COPY of it would drift (the W4 finding: two
    call sites had silently dropped the owner conjunct).

    Accepts EITHER a ChatRoom ORM row (attribute access) OR a room
    payload dict (item access) — the call sites span four modules.

    The scope-keyed LOOKUP is a SQL WHERE clause and therefore cannot
    call this helper; its conjuncts are the ONE SQL-side spelling and
    gate G1.9 asserts that the two agree.
    """
    def _get(name: str) -> Any:
        if isinstance(room, Mapping):
            return room.get(name)
        return getattr(room, name, None)

    return (
        _get("system_kind") == SYSTEM_ROOM_KIND_ARI
        and _get("tree_root_id") == SYSTEM_ROOM_TREE_SCOPE_ID
        and _get("owner_instance_id") == SYSTEM_ROOM_TREE_SCOPE_ID
    )


#: The default channel's NAME — the one global system room's human
#: name (``ari-room``). MOVED here from
#: ``daemon/services/joined_room_context.py`` (``ARI_ROOM_NAME``): the
#: default channel's IDENTITY belongs to the substrate that owns the
#: identity PREDICATE (:func:`is_global_system_room`), so the name and
#: the predicate can never drift apart. The service layer re-exports it
#: (``daemon.services.room_feature.DEFAULT_CHANNEL_NAME``) so the old
#: public spelling survives unchanged.
DEFAULT_CHANNEL_NAME = "ari-room"

#: The agent ids that may hold a seat in the default channel — the
#: nest-wide channel is an ARI channel by construction. MOVED here for
#: the same reason as :data:`DEFAULT_CHANNEL_NAME`: the repository
#: layer (the GRANT primitive's agent guard) must be able to read it
#: WITHOUT importing the service layer (the one-direction rule), so the
#: definition lives in the substrate and the service layer re-exports
#: it. ONE definition, ONE value — the frozenset is immutable, so the
#: re-export cannot diverge.
ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] = frozenset({"ari"})

#: A SQL alias must be a bare identifier — the exclusion fragment is
#: built by string interpolation (a WHERE clause cannot call a Python
#: helper), so the ONE untrusted input is refused loudly rather than
#: quoted into the statement.
_SQL_ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def default_channel_sql_exclusion(alias: str) -> tuple[str, dict[str, Any]]:
    """The SQL-side spelling of "is NOT the default channel" + its binds.

    The scope-keyed LOOKUP (and every WHERE clause that must SKIP the
    default channel) is SQL and therefore cannot call
    :func:`is_global_system_room` — the W4 lesson: two call sites had
    silently dropped the owner conjunct, so a second HAND-WRITTEN copy
    of the predicate is exactly what must not happen. This helper is
    that ONE SQL-side spelling, derived from the SAME constants the
    Python predicate reads, so the two agree by construction.

    The fragment is the LOGICAL NEGATION of :func:`is_global_system_room`:
    ``NOT (kind == 'ari_room' AND tree scope == sentinel AND owner
    scope == sentinel)``.

    NULL-SAFE BY CONSTRUCTION: ``COALESCE(system_kind, '')`` — an
    ordinary room carries ``system_kind IS NULL``, and a bare
    ``system_kind = 'ari_room'`` would evaluate to NULL for it, which
    in SQL three-valued logic makes the whole ``NOT (...)`` NULL and
    SILENTLY DROPS EVERY ORDINARY ROOM from the scan. The COALESCE
    keeps the comparison total (FALSE for NULL) so the negation is
    exactly "not the default channel" and nothing else.

    Args:
        alias: the table alias the fragment is written against (e.g.
            ``"r"`` for the ``chatrooms`` alias in a join). An empty
            string writes the bare column names.

    Returns:
        ``(sql_fragment, bind_params)`` — the fragment to AND into a
        WHERE clause, plus the bind parameters it references
        (``dc_kind`` / ``dc_scope``). The caller binds them onto the
        statement (``text(...).bindparams(**params)``).

    Failure modes:
        Raises :class:`ValueError` for an alias that is not a bare
        identifier (a programming error, never a runtime data path).
    """
    if alias and not _SQL_ALIAS_RE.match(alias):
        raise ValueError(f"invalid SQL alias: {alias!r}")
    prefix = f"{alias}." if alias else ""
    fragment = (
        f"NOT (COALESCE({prefix}system_kind, '') = :dc_kind"
        f" AND {prefix}tree_root_id = :dc_scope"
        f" AND {prefix}owner_instance_id = :dc_scope)"
    )
    params: dict[str, Any] = {
        "dc_kind": SYSTEM_ROOM_KIND_ARI,
        "dc_scope": SYSTEM_ROOM_TREE_SCOPE_ID,
    }
    return fragment, params


# Derived STRUCTURALLY from the enum: non-terminal ≡ enum − terminal,
# so the partition (disjoint union == all members) holds by
# construction; the totality pin's exact-content assertions keep their
# teeth on the TERMINAL classification (hand-written) and the derived
# result.
NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS: frozenset[str] = frozenset(
    s.value
    for s in InstanceStatus
    if s.value not in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS
)

# ── Dead-reclaim liveness (room seat ownership) ───────────────────────────
#
# A room member's SEAT may be reclaimed (and handed to a live participant)
# only when its instance is provably DEAD — a deliberate SUBSET of
# ``TERMINAL_INSTANCE_STATUSES_FOR_ROOMS``, NOT a re-partition of the enum:
#
#   * ``completed`` is TERMINAL for rooms (it fails every "is this lane
#     live right now" predicate) yet it is the BETWEEN-TURNS RESTING STATE
#     of a live Ari root: the instance finishes a turn ``completed`` and is
#     woken by the next message. It stays LIVE for seat purposes.
#   * ``terminated`` / ``error`` / ``failed`` are the explicit terminal
#     EXIT states. Reclaiming their seat is a SEAT-ECONOMICS choice, NOT
#     an "unrevivable" claim: ``instance_messaging`` revives ANY terminal
#     status (completed/terminated/error/failed all ride
#     ``is_terminal_revival`` → RUNNING), so a reclaimed live Ari is
#     recoverable — the turn-start re-assert in
#     ``joined_room_context._reassert_ari_system_room_seat`` re-seats it on
#     its next turn.
#   * a MISSING instance row (``status is None``) is also reclaimable —
#     nothing can ever come back for it (fail-closed on evidence:
#     absence of a row is stronger than any status value).
#
# The two frozensets above are LEFT UNCHANGED (their enum-totality pin
# and every consumer stand); this is an ADDITIONAL, narrower predicate.
RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS: frozenset[str] = frozenset({
    "terminated",
    "error",
    "failed",
})


def is_reclaimable_instance_status(status: str | None) -> bool:
    """True iff a member's seat may be reclaimed — the DEATH predicate.

    Args:
        status: The member's ``instances.status`` value, or ``None``
            when the instance row is ABSENT.

    Returns:
        ``True`` for ``None`` (row gone) and for the explicit terminal
        EXIT states ``{terminated, error, failed}``; ``False`` for every
        other status — ``completed`` INCLUDED (the between-turns resting
        state of a live Ari root; ``instance_messaging`` revives any
        terminal status), and ``idle`` / ``running`` / ``queued`` /
        ``paused`` / ``waiting``.

    Deliberately NOT a negation of
    ``NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS``: the two predicates
    differ by exactly ``completed``, which is why this one exists.
    """
    return status is None or status in RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS


# Room states whose rows are read/targetable. Purged rooms are NOT in
# any set — they have no rows at all.
ROOM_LIVE_STATES: frozenset[str] = frozenset({RoomState.ACTIVE.value})
ROOM_CLOSED_STATES: frozenset[str] = frozenset({RoomState.CLOSED.value})

#: The room-read window bounds — the agent ``room_read`` tool AND the
#: operator route (``GET /rooms/{id}/messages``) share ONE definition.
ROOM_READ_DEFAULT_LIMIT = 50
ROOM_READ_MAX_LIMIT = 200


# ── chatrooms ──────────────────────────────────────────────────────────────


class ChatRoom(SQLModel, table=True):
    """One chat-room: identity + scope + lifecycle."""

    __tablename__ = "chatrooms"

    __table_args__ = (
        # Room-scope anchor — the join predicate resolves the joiner's
        # tree root and compares it against this column; the per-tree
        # active-room cap counts rows by it (P2).
        Index("idx_chatrooms_tree_root_id", "tree_root_id"),
        # P-close GC trigger: state=closed AND closed_at < now-14d.
        Index("idx_chatrooms_state_closed_at", "state", "closed_at"),
        # P-idle GC trigger: state=active AND last_post_at < now-72h.
        Index("idx_chatrooms_state_last_post_at", "state", "last_post_at"),
        # SYSTEM-LEVEL COMMISSION #2: at most ONE ACTIVE row per
        # system_kind (the global materialization's DB-level race
        # backstop). Partial: NULL system_kind (ordinary rooms) and
        # closed system rows are excluded.
        Index(
            "uq_chatrooms_system_kind_active",
            "system_kind",
            unique=True,
            sqlite_where=text("system_kind IS NOT NULL AND state = 'active'"),
            postgresql_where=text("system_kind IS NOT NULL AND state = 'active'"),
        ),
    )

    room_id: str = Field(
        sa_column=Column("room_id", Text, primary_key=True),
        description="Room UUID — the PK and every child table's FK target.",
    )
    name: str = Field(
        sa_column=Column("name", Text, nullable=False),
        description="Human-readable room name (parent-provided at create).",
    )
    tree_root_id: str = Field(
        sa_column=Column("tree_root_id", Text, nullable=False),
        description=(
            "Instance-tree root the room is scoped to — join admission "
            "compares the joiner's resolved tree root against this."
        ),
    )
    owner_instance_id: str = Field(
        sa_column=Column("owner_instance_id", Text, nullable=False),
        description=(
            "The CREATOR's instance id (D2). Also the owner membership "
            "row's instance_id; the owner row is retired only WITH the "
            "room."
        ),
    )
    state: str = Field(
        default=RoomState.ACTIVE.value,
        sa_column=Column("state", Text, nullable=False),
        description="Lifecycle: active | closed. Purge deletes the row.",
    )
    closed_at: str | None = Field(
        default=None,
        sa_column=Column("closed_at", Text, nullable=True),
        description="Fixed-width UTC ISO-8601 close stamp; NULL while active.",
    )
    last_post_at: str | None = Field(
        default=None,
        sa_column=Column("last_post_at", Text, nullable=True),
        description=(
            "UTC ISO-8601 stamp of the most recent append — the P-idle "
            "GC trigger input. NULL until the first post."
        ),
    )
    message_count: int = Field(
        default=0,
        sa_column=Column("message_count", BigInteger, nullable=False, default=0),
        description=(
            "Denormalized append counter — bumped in the SAME transaction "
            "as each append (no drift). Digests read it instead of "
            "COUNT(*) over the log."
        ),
    )
    created_at: str = Field(
        sa_column=Column("created_at", Text, nullable=False),
        description="Fixed-width UTC ISO-8601 create stamp.",
    )
    updated_at: str = Field(
        sa_column=Column("updated_at", Text, nullable=False),
        description="UTC ISO-8601 — bumped on any room-row mutation.",
    )
    system_kind: str | None = Field(
        default=None,
        sa_column=Column("system_kind", Text, nullable=True),
        description="D-AR-1: durable system-room marker (e.g. 'ari_room').",
    )


# ── chatroom_members ───────────────────────────────────────────────────────


class ChatRoomMember(SQLModel, table=True):
    """Roster truth + per-participant cursor substrate.

    Every participant has a row — INCLUDING the owner (seeded at room
    create in the same transaction as the room row, D2). The composite
    PK ``(room_id, instance_id)`` makes duplicate membership
    structurally impossible; the ``UNIQUE(room_id, member_name)``
    backstop makes duplicate per-room names structurally impossible
    (the tier-4 naming-registry backstop — colliders get suffixed at
    registration, P2).
    """

    __tablename__ = "chatroom_members"

    __table_args__ = (
        # Per-room name-registry backstop (tier-4). Distinct from the
        # composite PK so the constraint names stay stable on both
        # drivers and the naming collision surfaces as THIS constraint.
        UniqueConstraint(
            "room_id",
            "member_name",
            name="uq_chatroom_members_room_member_name",
        ),
        # Restore / join validation path: find rooms for an instance.
        Index("idx_chatroom_members_instance_id", "instance_id"),
    )

    room_id: str = Field(
        sa_column=Column(
            "room_id",
            Text,
            ForeignKey("chatrooms.room_id"),
            primary_key=True,
        ),
        description=(
            "Owning room — composite PK part 1. Child FK to "
            "chatrooms.room_id is NO ACTION (no ``ondelete=`` clause, "
            "the BoardNote shape): a hard delete of the parent room is "
            "refused by the database UNLESS the children are deleted "
            "first — the purge transaction's child-first order is the "
            "ONLY legal deletion path."
        ),
    )
    instance_id: str = Field(
        sa_column=Column("instance_id", Text, primary_key=True),
        description="Participant instance id — composite PK part 2.",
    )
    member_name: str = Field(
        sa_column=Column("member_name", Text, nullable=False),
        description=(
            "Per-room purpose name (@tag/address target). UNIQUE per "
            "room — the tier-4 registry backstop."
        ),
    )
    agent_id: str | None = Field(
        default=None,
        sa_column=Column("agent_id", Text, nullable=True),
        description="Denormalized agent id of the participant (tag resolution aid).",
    )
    role: str = Field(
        sa_column=Column("role", Text, nullable=False),
        description="owner | parent | child. The owner row is seeded at create.",
    )
    joined_at: str = Field(
        sa_column=Column("joined_at", Text, nullable=False),
        description="Fixed-width UTC ISO-8601 join stamp.",
    )
    last_read_seq: int = Field(
        default=0,
        sa_column=Column(
            "last_read_seq", BigInteger, nullable=False, default=0
        ),
        description=(
            "The only read ack — the read cursor. Re-derivation "
            "predicate input (max of the two cursors)."
        ),
    )
    last_delivered_seq: int = Field(
        default=0,
        sa_column=Column(
            "last_delivered_seq", BigInteger, nullable=False, default=0
        ),
        description=(
            "Delivery floor — advanced on lane admission (P3) and at "
            "proposal admission (Y14). Re-derivation predicate input."
        ),
    )
    state: str = Field(
        default=RoomMemberState.ACTIVE.value,
        sa_column=Column("state", Text, nullable=False),
        description="active | left. LEFT rows fail every active predicate.",
    )


# ── room_messages ──────────────────────────────────────────────────────────


class RoomMessage(SQLModel, table=True):
    """The durable append-only room log (BoardNote-adapted).

    There is NO update / delete path for a message row anywhere in this
    package. ``UNIQUE(room_id, seq)`` is the per-room monotonic-seq
    backstop behind the per-room write lock; the append INSERT computes
    the seq in a single statement
    (``COALESCE(MAX(seq), 0) + 1``).
    """

    __tablename__ = "room_messages"

    __table_args__ = (
        # THE per-room ordering backstop. Also the room-scoped range
        # read index (room_id prefix + seq ordering).
        UniqueConstraint(
            "room_id",
            "seq",
            name="uq_room_messages_room_seq",
        ),
        # P3 proposal-dedup backstop (R1/Ruling A): at most one
        # task_proposal row per (source_message_id, trigger, member).
        # NULLs are treated as distinct on both drivers, so ordinary
        # message rows (all three NULL) never collide. The index is
        # re-created on existing databases via _ensure_postgres_columns
        # (PG) / the P3 migration (SQLite).
        UniqueConstraint(
            "source_message_id",
            "trigger",
            "member",
            name="uq_room_messages_proposal_dedup",
        ),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
        description=(
            "SERIAL PK on PG (INTEGER PRIMARY KEY AUTOINCREMENT on "
            "SQLite) — the BoardNote shape. Ordering is seq, not id."
        ),
    )
    room_id: str = Field(
        sa_column=Column(
            "room_id",
            Text,
            ForeignKey("chatrooms.room_id"),
            nullable=False,
        ),
        description=(
            "Owning room — child FK to chatrooms.room_id is NO ACTION "
            "(no ``ondelete=`` clause, the BoardNote shape); the purge "
            "transaction deletes children first."
        ),
    )
    seq: int = Field(
        sa_column=Column("seq", BigInteger, nullable=False),
        description=(
            "Per-room monotonic sequence — 1-based, assigned by the "
            "append transaction under the per-room lock; "
            "UNIQUE(room_id, seq) is the backstop."
        ),
    )
    author_instance_id: str = Field(
        sa_column=Column("author_instance_id", Text, nullable=False),
        description="Authoring instance id — stamped by the repository.",
    )
    author_name: str = Field(
        sa_column=Column("author_name", Text, nullable=False),
        description=(
            "Denormalized per-room member name — survives membership "
            "churn for speaker attribution through compaction."
        ),
    )
    text: str = Field(
        sa_column=Column("text", Text, nullable=False),
        description="Post body. Never edited, never deleted (until purge).",
    )
    tagged_members: list[str] | None = Field(
        default=None,
        sa_column=Column(
            "tagged_members", JSONBType, nullable=True, default=list
        ),
        description=(
            "JSONB array of @tagged member names — the ESCALATION "
            "dimension (tags interrupt; addressing routes). Empty list "
            "= untagged."
        ),
    )
    addressed_members: list[str] | None = Field(
        default=None,
        sa_column=Column(
            "addressed_members", JSONBType, nullable=True, default=list
        ),
        description=(
            "JSONB array of RESOLVED addressed_to member names (R1) — "
            "the ROUTING dimension. Non-escalating: addressing alone "
            "never injects."
        ),
    )
    kind: str = Field(
        default=RoomMessageKind.MESSAGE.value,
        sa_column=Column("kind", Text, nullable=False),
        description="message | system | task_proposal | task_decision.",
    )
    # P3 proposal-dedup columns (R1 / Ruling A). All nullable: only
    # task_proposal rows carry them (ordinary posts + decisions leave
    # them NULL). ``source_message_id`` is the id of the triggering
    # room post; ``trigger`` ∈ {tag_terminal, addressed_terminal};
    # ``member`` is the (per-room unique) member name the proposal is
    # about. The UNIQUE(source_message_id, trigger, member) backstop
    # (above) makes the dedup mechanical.
    source_message_id: int | None = Field(
        default=None,
        sa_column=Column("source_message_id", BigInteger, nullable=True),
        description=(
            "P3: id of the triggering room post for a task_proposal row "
            "(NULL for ordinary posts / decisions)."
        ),
    )
    trigger: str | None = Field(
        default=None,
        sa_column=Column("trigger", Text, nullable=True),
        description=(
            "P3: tag_terminal | addressed_terminal for a task_proposal "
            "row (NULL otherwise)."
        ),
    )
    member: str | None = Field(
        default=None,
        sa_column=Column("member", Text, nullable=True),
        description=(
            "P3: the member name a task_proposal row is about (NULL "
            "otherwise)."
        ),
    )
    # P5 (A-P3-16): the DURABLE addressing-resolution warnings.
    #
    # A-P3-16 evaluated the two existing JSONB columns
    # (``tagged_members`` / ``addressed_members``) as carriers and
    # REFUSED both: each is a typed ``list[str] | None`` with a distinct
    # routing semantic (escalation / addressing), and a warning-shaped
    # entry would (a) violate the payload contract every reader assumes
    # (``list(tagged_members or [])`` normalization; the TAGGED filter in
    # ``derive_undelivered_tagged`` would try to lane-route unresolvable
    # names on every boot) and (b) still need a shaped map (name →
    # reason) that a ``list[str]`` cannot carry cleanly.
    #
    # So the warnings get their OWN column: a JSONB array of
    # ``{"kind": "tag"|"addressed", "name": str, "reason": str}``
    # entries, written AT APPEND time (the append is the commit point;
    # the log is append-only, so there is no later UPDATE path).
    # EMPTY LIST = no warnings — the common case.
    resolution_warnings: list[dict[str, Any]] | None = Field(
        default=None,
        sa_column=Column(
            "resolution_warnings", JSONBType, nullable=True, default=list
        ),
        description=(
            "P5 (A-P3-16): durable @tag / addressed_to resolution "
            "warnings — the per-name reasons a target did not resolve "
            "(unresolvable / not-a-member / left / cross-room). The row "
            "carries them so a reader never has to re-resolve against a "
            "drifted roster to learn that a name missed."
        ),
    )
    tags: list[str] | None = Field(
        default=None,
        sa_column=Column("tags", JSONBType, nullable=True),
        description="D-AR-4: tag tokens carried by this message (intent/channel truth).",
    )
    created_at: str = Field(
        sa_column=Column("created_at", Text, nullable=False),
        description="Fixed-width UTC ISO-8601 append stamp.",
    )
