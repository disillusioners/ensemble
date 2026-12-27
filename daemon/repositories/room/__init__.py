"""Agent group chat room substrate — Phase 2 / P1 (user-ratified design).

Three tables + sync repository + off-loop async facade:

* :mod:`~daemon.repositories.room.models` — ``chatrooms``,
  ``chatroom_members`` (roster + the per-participant cursor pair),
  ``room_messages`` (the append-only per-room seq log).
* :mod:`~daemon.repositories.room.repository` — engine-passed sync
  mechanics (create+owner seed / append / cursors / fail-closed reads /
  purge / boot-regen derivation).
* :mod:`~daemon.repositories.room.service` — the async facade: the
  per-room LRU lock registry (port of ``sources/dispatcher.py``) +
  ``asyncio.to_thread`` wrapping (off-loop house discipline).

Importing this package registers the three models with
``SQLModel.metadata`` (the pre-``create_all`` convention — the board /
POK precedent), so ``from daemon.repositories.room import ...`` at
manager boot is enough to land the tables on fresh PG databases.

THE DEFAULT CHANNEL (the Ari-room rebuild substrate): the identity of
the ONE global system room is :func:`is_global_system_room` — a SINGLE
predicate, with :func:`default_channel_sql_exclusion` as its ONE
SQL-side spelling (derived from the same constants, so the two cannot
drift). The identity CONSTANTS (``DEFAULT_CHANNEL_NAME`` /
``ARI_ROOM_JOIN_AGENT_IDS``) live here too, because the repository
layer must be able to read them WITHOUT importing the service layer
(the one-direction rule): the service leaf
(:mod:`daemon.services.room_feature`) re-exports them and the two
switch resolvers.
"""

from daemon.repositories.room.models import (
    ARI_ROOM_JOIN_AGENT_IDS,
    DEFAULT_CHANNEL_NAME,
    NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    ChatRoom,
    ChatRoomMember,
    RoomMemberRole,
    RoomMemberState,
    RoomMessage,
    RoomMessageKind,
    RoomState,
    default_channel_sql_exclusion,
    is_global_system_room,
)
from daemon.repositories.room.membership import (
    MEMBER_NAME_MAX_LEN,
    ROOM_MAX_ACTIVE_ROOMS_PER_TREE,
    ROOM_MAX_MEMBERS,
    RoomGrantNotEligibleError,
    RoomJoinCrossTreeError,
    RoomJoinError,
    RoomJoinMemberCapError,
    RoomJoinRoomCapError,
    RoomJoinRoomStateError,
    RoomJoinSpec,
    RoomJoinUnknownRoomError,
    RoomLeaveOwnerError,
    grant_room_seat_in_session,
    join_room_in_session,
    leave_room,
    rejoin_room_member_in_session,
    resolve_member_name,
    restore_eligibility,
    sanitize_member_name,
    validate_room_join,
)
from daemon.repositories.room.repository import (
    MemberNameCollisionError,
    MemberNotFoundError,
    RoomClosedError,
    RoomError,
    RoomNotFoundError,
    RoomNotOwnerError,
    RoomRepository,
    RoomSeqConflictError,
)
from daemon.repositories.room.service import (
    MAX_ROOM_LOCKS,
    RoomChatService,
)

__all__ = [
    # models
    "ChatRoom",
    "ChatRoomMember",
    "RoomMessage",
    "RoomState",
    "RoomMemberState",
    "RoomMemberRole",
    "RoomMessageKind",
    "TERMINAL_INSTANCE_STATUSES_FOR_ROOMS",
    "NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS",
    # the default channel's identity (the ONE predicate + the constants)
    "is_global_system_room",
    "default_channel_sql_exclusion",
    "DEFAULT_CHANNEL_NAME",
    "ARI_ROOM_JOIN_AGENT_IDS",
    # repository
    "RoomRepository",
    "RoomError",
    "RoomNotFoundError",
    "RoomClosedError",
    "RoomNotOwnerError",
    "MemberNotFoundError",
    "MemberNameCollisionError",
    "RoomSeqConflictError",
    # membership (P2)
    "ROOM_MAX_MEMBERS",
    "ROOM_MAX_ACTIVE_ROOMS_PER_TREE",
    "MEMBER_NAME_MAX_LEN",
    "RoomJoinError",
    "RoomJoinUnknownRoomError",
    "RoomJoinRoomStateError",
    "RoomJoinCrossTreeError",
    "RoomJoinMemberCapError",
    "RoomJoinRoomCapError",
    "RoomJoinSpec",
    "RoomGrantNotEligibleError",
    "RoomLeaveOwnerError",
    "validate_room_join",
    "restore_eligibility",
    "sanitize_member_name",
    "resolve_member_name",
    "join_room_in_session",
    "rejoin_room_member_in_session",
    "grant_room_seat_in_session",
    "leave_room",
    # service
    "RoomChatService",
    "MAX_ROOM_LOCKS",
    # the room-feature leaf (LAZY — see the module docstring below)
    "resolve_room_feature_enabled",
    "resolve_room_auto_join_enabled",
    "is_default_channel",
]


# ── The room-feature leaf — a LAZY re-export ───────────────────────────────
#
# ``daemon/services/room_feature.py`` is the SHARED LEAF of the room
# rebuild: the two env switches + the default-channel helpers. Its
# NAMES are re-exported here so the substrate package stays the one
# stop for the room vocabulary.
#
# WHY THE IMPORT IS DEFERRED (the layer direction): the repository
# package must not IMPORT the service layer (the repository returns
# RAW facts; the policy layer classifies). A module-level import would
# put a static ``daemon.repositories -> daemon.services`` edge into the
# import graph, so the re-export resolves through PEP 562's module
# ``__getattr__`` instead — the names are available on demand, and the
# package's own import graph stays repository-only. The LEAF imports
# the substrate (models), never the reverse: no cycle is possible.
_ROOM_FEATURE_EXPORTS = frozenset({
    "resolve_room_feature_enabled",
    "resolve_room_auto_join_enabled",
    "is_default_channel",
})


def __getattr__(name: str):
    """Resolve the room-feature leaf's names on demand (PEP 562).

    Failure modes: :class:`AttributeError` for any other name — the
    standard module-attribute contract.
    """
    if name in _ROOM_FEATURE_EXPORTS:
        from daemon.services import room_feature

        return getattr(room_feature, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
