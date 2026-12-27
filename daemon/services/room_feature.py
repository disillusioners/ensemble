"""The room FEATURE leaf — the two env switches + the default-channel helpers.

The shared leaf of the Ari-room rebuild (design
``.agents/shared/planning/ari-room-rebuild/design.md`` §2.10, decision
ledger D-ARR-6). Every module of the lane reads its switches and its
default-channel predicate from HERE, so no two modules can disagree
about what "the default channel" is or whether the room feature is on.

TWO SWITCHES, TWO MEANINGS (D-ARR-6):

* ``ENSEMBLE_ROOM_FEATURE_ENABLED`` (NEW, default ON) — the "room
  feature off" switch. It disables EVERYTHING room-shaped: the per-turn
  context block, both nudge arms, the agent-facing room verbs, the
  delivery/wake lane and the auto-join.
* ``ENSEMBLE_ROOM_AUTO_JOIN_ENABLED`` (EXISTING, narrow) — disables
  ONLY the spawn-time membership grant and the turn-start seat
  re-assert. Widening it to kill the whole feature was REJECTED: its
  name and its documented meaning are about auto-join, and widening it
  would silently change the behaviour of an operator who set it for the
  narrow purpose.

BOTH are read at CALL TIME through :func:`daemon._env_flag.env_flag_enabled`
(an in-process value applies on the very next call; an env-FILE edit
needs a daemon restart because the process environment is fixed at
process start). The disable set is the EXISTING auto-join spelling,
byte-identical: ``{"0", "false", "no", "off", "disabled"}``.

THE GRANT-NARROWING FENCE (load-bearing, D-ARR-6): neither switch is
ever implemented by narrowing an agent's grants — no ``tools.allow``
edit, no ``resolve_tool_filter`` edit, no privileged-category grant
edit. The tools stay exactly as granted; their BODIES refuse with a
typed token. A switch that hid a tool would take the tool away from
the agent's schema (and from every other agent that shared it); a
switch that refuses in the body takes away the BEHAVIOUR and nothing
else.

THE RELATIONSHIP TO ``joined_room_context.resolve_auto_join_enabled``:
that public name (in ``daemon/services/joined_room_context.py`` — the
M2 file) keeps working UNCHANGED. This module carries the substrate's
copy of the SAME behaviour; two names, ONE behaviour. The service
layer aliases its public name to this resolver so the two can never
drift (the substrate owns the switch's spelling; the service layer
owns the call sites).

THE DEFAULT-CHANNEL PREDICATE (ONE definition, no second copy): "is
this the default channel?" is
:func:`daemon.repositories.room.models.is_global_system_room` — the
sentinel scope + ``system_kind == 'ari_room'``. This module's
:func:`is_default_channel` is a THIN DELEGATE to it (it accepts an ORM
row OR a payload Mapping, exactly like the predicate does), and
:func:`default_channel_sql_exclusion` is the SQL-side spelling of the
same predicate, derived from the same constants — the W4 lesson (two
hand-written copies of a predicate drift; two call sites had silently
dropped the owner conjunct).

The constants themselves (``DEFAULT_CHANNEL_NAME`` /
``ARI_ROOM_JOIN_AGENT_IDS``) are DEFINED in
``daemon/repositories/room/models.py`` — the substrate that owns the
identity predicate — and RE-EXPORTED here: the repository layer must
not import the service layer (the one-direction rule), so the
definition had to live below. The values are single objects (a str and
an immutable frozenset), so a re-export cannot diverge from the
definition.
"""

from __future__ import annotations

from typing import Any

from daemon.repositories.room.models import (
    ARI_ROOM_JOIN_AGENT_IDS,
    DEFAULT_CHANNEL_NAME,
    default_channel_sql_exclusion as _default_channel_sql_exclusion,
    is_global_system_room,
)

__all__ = [
    "ROOM_FEATURE_ENV",
    "ROOM_AUTO_JOIN_ENV",
    "ROOM_DISABLE_VALUES",
    "DEFAULT_CHANNEL_NAME",
    #: The legacy public spelling of the default channel's name (the
    #: constant's home before the rebuild). Kept as an ALIAS of
    #: :data:`DEFAULT_CHANNEL_NAME` (the same str object) so every
    #: existing import keeps working while the rebuild settles on one
    #: name.
    "ARI_ROOM_NAME",
    "ARI_ROOM_JOIN_AGENT_IDS",
    "resolve_room_feature_enabled",
    "resolve_room_auto_join_enabled",
    "is_default_channel",
    "default_channel_sql_exclusion",
]

#: The NEW "room feature off" switch (default ON).
ROOM_FEATURE_ENV = "ENSEMBLE_ROOM_FEATURE_ENABLED"

#: The EXISTING "auto-join off" switch (narrow meaning — see the
#: module docstring).
ROOM_AUTO_JOIN_ENV = "ENSEMBLE_ROOM_AUTO_JOIN_ENABLED"

#: The disable set — the EXISTING auto-join spelling, byte-identical
#: (``daemon/services/joined_room_context.resolve_auto_join_enabled``
#: reads the same variable with the same values).
ROOM_DISABLE_VALUES: frozenset[str] = frozenset(
    {"0", "false", "no", "off", "disabled"}
)

#: The legacy public spelling of the default channel's name — an ALIAS
#: (the same object), never a second copy.
ARI_ROOM_NAME = DEFAULT_CHANNEL_NAME


def resolve_room_feature_enabled() -> bool:
    """Is the room FEATURE on? (the "room feature off" switch)

    CONTRACT: read at CALL TIME from the process environment; the
    switch is OFF only when its value is one of
    :data:`ROOM_DISABLE_VALUES` (case- and whitespace-insensitive). An
    ABSENT or unknown value leaves the feature ON (the house's
    default-ON policy — an operator must never lose the room feature
    by typo).

    Failure modes: none — the helper never raises. An unset variable
    is a normal state, not an error.
    """
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        ROOM_FEATURE_ENV,
        disable_values=ROOM_DISABLE_VALUES,
    )


def resolve_room_auto_join_enabled() -> bool:
    """Is the room AUTO-JOIN on? (the narrow switch)

    CONTRACT: the SAME semantics as today's
    ``daemon.services.joined_room_context.resolve_auto_join_enabled`` —
    the SAME variable (``ENSEMBLE_ROOM_AUTO_JOIN_ENABLED``), the SAME
    disable set (``ROOM_DISABLE_VALUES``, byte-identical), read at
    CALL TIME through the same
    :func:`daemon._env_flag.env_flag_enabled` helper. Two names, ONE
    behaviour: this is the substrate's copy; the service layer aliases
    its public name to this resolver so the two cannot drift, and that
    public name keeps working UNCHANGED for every existing caller.

    Failure modes: none — the helper never raises.
    """
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        ROOM_AUTO_JOIN_ENV,
        disable_values=ROOM_DISABLE_VALUES,
    )


def is_default_channel(room: Any) -> bool:
    """Is this room THE default channel? (a thin delegate)

    CONTRACT: the ONE predicate — the sentinel scope +
    ``system_kind == 'ari_room'``
    (:func:`daemon.repositories.room.models.is_global_system_room`).
    Accepts an ORM row OR a payload Mapping, exactly like the
    predicate does. A LEGACY per-tree ``ari_room`` row is NOT the
    default channel (the scope key is what makes it invisible), so the
    two can never disagree.

    Failure modes: none — a malformed room (missing attributes) reads
    as "not the default channel" (fail-closed on the side that keeps
    ordinary rooms visible).
    """
    return is_global_system_room(room)


def default_channel_sql_exclusion(alias: str) -> tuple[str, dict[str, Any]]:
    """The SQL-side spelling of "is NOT the default channel" + its binds.

    CONTRACT: the LOGICAL NEGATION of
    :func:`is_default_channel`, derived from the SAME constants — one
    predicate, two spellings that agree by construction (the W4
    lesson). The fragment is AND-ed into a WHERE clause so a scan can
    skip the default channel without a hand-written second copy of the
    predicate.

    Args:
        alias: the table alias the fragment is written against (e.g.
            ``"r"`` for a ``chatrooms`` join alias); an empty string
            writes the bare column names.

    Returns:
        ``(sql_fragment, bind_params)`` — bind them onto the statement
        (``text(...).bindparams(**params)``).

    Failure modes:
        :class:`ValueError` for an alias that is not a bare identifier
        (a programming error, never a runtime data path).
    """
    return _default_channel_sql_exclusion(alias)
