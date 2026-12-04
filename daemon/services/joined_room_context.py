"""The JOINED-ROOM context block — the agent group chat P5 system message.

P6 H2 (2026-11-16) — the structural extraction the P5 tidier
recommended: the joined-room builder + its constants MOVE here from
``daemon/services/context_messages.py`` (which is back under 3000 lines
after the move). The module is a MOVE, not a fork: every name is
re-exported from ``context_messages``, so the historical import surface
(``from daemon.services.context_messages import ROOM_GUIDELINES_TEXT,
build_joined_room_context_message``) keeps working.

THE RULING this block implements (architecture §5): *"system message =
guidelines + short digest ONLY; full history behind the read tool"*.
The block renders FOUR things per room, in this order:

1. the member's OWN NAME FIRST (Ruling B — self-recognition: the
   member must be able to spot a message aimed at it);
2. the guidelines (the STATIC CONSTANT below — milestone-level
   messaging, the warm-join steer, the addressing convention);
3. the roster, INCLUDING the owner;
4. the digest — last-N messages + the unread count (NEVER the full
   history).

Every DB touch is OFF-LOOP (``asyncio.to_thread`` — the v0.27.14
event-loop discipline); the builder never raises (a room-store failure
degrades to NO block, never to a broken turn).
"""

from __future__ import annotations

import logging
from typing import Any, NamedTuple

from langchain_core.messages import HumanMessage

from .context_block import (
    CONTEXT_PREFIX,
    CONTEXT_SUFFIX,
    _make_context_message,
    _stable_id_for,
    escape_for_context_block,
)
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)

logger = logging.getLogger(__name__)


# Agent group chat P5 (2026-11-16): the JOINED-ROOM block kind. The
# "system message = guidelines + short digest ONLY; full history behind
# the read tool" ruling (architecture §5) — this block IS that system
# message: the working guidelines, the member's OWN NAME (self-
# recognition for @tag), the roster (incl. the owner) and a SHORT
# digest (last-N + unread count). NEVER the full history.
#
# Stable message id ``joined_room:{instance_id}`` — one block per
# instance; ``add_messages`` supersedes it in place on every turn, so
# the digest is always FRESH and never accumulates. Stamping
# ``context_kind`` lands the block in the truthy-keyed compaction hoist
# bucket (``daemon/_content_hardening.py`` → ``is_hoisted_injected``),
# so it survives every later compaction VERBATIM with zero new
# compaction plumbing.
#
# The guidelines TEXT is a STATIC CONSTANT in this module — NEVER an
# agents/*.md file. The prompt-artifact baseline (agents/*.md is
# DB-versioned and prompt-sealed) must not move for this feature
# (RK-8), and a static constant keeps the block's content versioned
# with the CODE that renders it.
CONTEXT_KIND_JOINED_ROOM = "joined_room"

#: The room digest's cap — a HARD truncation at 2000 chars: the
#: builder slices the digest and appends an ellipsis once it passes
#: this length, so nothing beyond 2000 survives (the architecture §5
#: "soft" wording does not describe the implemented behavior).
ROOM_DIGEST_MAX_CHARS = 2000
#: The whole joined-room block's hard cap — the DELIVERED-body budget
#: (the design's "4000 hard"). The budget is spent SECTION-AWARE
#: (A-P5-17): every section's mandatory content is reserved FIRST and
#: the elastic content (the digest body, then the room label) takes
#: what is left. A section is never DROPPED.
ROOM_BLOCK_MAX_CHARS = 4000
#: The roster section's cap (architecture §5 — "roster incl. owner
#: ≤600").
ROOM_ROSTER_MAX_CHARS = 600
#: The room LABEL's cap inside the block — the ESCAPED worst case of
#: the creation bound (A-P5-17: 64 raw chars × the 6× expansion of
#: the ``&`` escape). A LEGACY room name (created before the bound) is
#: cut HERE, with the block's visible marker, so it can never crowd
#: out a section (the B-1 defect: an unbounded name voided the
#: ROSTER, then the guidelines).
ROOM_LABEL_MAX_CHARS = 384
#: The room LABEL's floor — the label shrinks before the guidelines /
#: roster / own-name, but never below this (the member must still be
#: able to tell WHICH room the block is about).
ROOM_LABEL_MIN_CHARS = 16
#: The joined-room block's ENVELOPE overhead (the ``[SYSTEM CONTEXT: …]``
#: wrapper + the title). The body budget is reduced by it, so the
#: DELIVERED message (wrapper + body) stays inside
#: ``ROOM_BLOCK_MAX_CHARS`` — the cap is on what the agent actually
#: receives.
_ROOM_BLOCK_WRAPPER_CHARS = (
    len(CONTEXT_PREFIX) + len("Team Room") + len(CONTEXT_SUFFIX)
)
#: How many recent messages the digest carries (architecture §5 — "digest
#: last-3").
ROOM_DIGEST_LAST_N = 3
#: How many characters of a single message body the digest keeps.
ROOM_DIGEST_LINE_MAX_CHARS = 160

#: THE WORKING GUIDELINES — a STATIC CONSTANT, never an agents/*.md file.
#:
#: The text is the COST DISCIPLINE: the team works at milestone
#: granularity, not as a stream of consciousness (RK-3 — push-bloat is
#: the top risk; the digest + the read tool are the pull-first
#: surface). It also carries the warm-join steer (a member joining
#: mid-flight gets oriented by the roster + digest, not by a wall of
#: history) and the addressing convention (``@`` interrupts, ``to:``
#: routes) that §4.4 makes load-bearing.
ROOM_GUIDELINES_TEXT = (
    "How this team works: report MILESTONES, not a stream of "
    "consciousness — one post per milestone, with what changed, what "
    "you need, and what you are doing next. @name INTERRUPTS a "
    "teammate (use it only when the work genuinely needs them now); "
    "to: name ROUTES to them (they see it in their next digest, it "
    "never interrupts). Address teammates by their room name — the "
    "roster below carries your own name so you can spot a message "
    "aimed at you. The full history stays behind room_read; read it "
    "when you need detail, do not paste it back into the room. "
    "tag:<t> targets every ACTIVE carrier of t other than the author "
    "(interrupt inside tagged, route inside addressed_to)."
)

# ── Ari Room + working tags (deliverable C) constants ────────────────
ARI_ROOM_NAME = "ari-room"
ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] = frozenset({"ari"})


def resolve_working_tags_enabled() -> bool:
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        "ENSEMBLE_ROOM_WORKING_TAGS_ENABLED",
        disable_values=frozenset({"0", "false", "no", "off", "disabled"}),
    )


def resolve_auto_join_enabled() -> bool:
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        "ENSEMBLE_ROOM_AUTO_JOIN_ENABLED",
        disable_values=frozenset({"0", "false", "no", "off", "disabled"}),
    )


def short_id_member_name(instance_id: str, existing_member_names: set[str]) -> str:
    hexid = str(instance_id).replace("-", "").lower()
    for length in (8, 12, 16):
        prefix = hexid[:length]
        if prefix not in existing_member_names:
            return prefix
    return hexid[:16]



async def auto_join_best_effort(
    manager: Any, *, instance_id: str, agent_id: str | None
) -> "str | None":
    """The ONE auto-join call shape — NEVER raises.

    Normalises the agent id ONCE (``str(agent_id or "")``) so the five
    call sites cannot disagree on the spelling, calls
    :func:`maybe_auto_join_tree_room`, and LOGS the returned line — the
    four non-tool sites used to DISCARD it, so an
    ``auto-join: skipped (...)`` never reached the operator.
    """
    try:
        line = await maybe_auto_join_tree_room(
            manager, instance_id=instance_id, agent_id=str(agent_id or "")
        )
    except Exception as exc:  # noqa: BLE001 — NEVER raises (the contract)
        logger.warning(
            "ari-room auto-join result (instance=%s): auto-join: skipped (%s)",
            instance_id,
            type(exc).__name__,
        )
        return None
    if line:
        logger.info("ari-room auto-join result (instance=%s): %s", instance_id, line)
    return line


async def maybe_auto_join_tree_room(manager: Any, *, instance_id: str, agent_id: str) -> "str | None":
    """Best-effort Ari-only auto-join of the tree's Ari Room.

    NEVER raises. Returns an auto-join result line or None.
    """
    import asyncio as _asyncio

    # Gates
    if not resolve_auto_join_enabled():
        return None
    if agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
        return None
    room_service = getattr(manager, "_room_chat_service", None)
    if room_service is None:
        return None
    instance_repo = getattr(manager, "_instance_repository", None)
    if instance_repo is None:
        return None

    # Resolve tree root
    tree_root: str | None = None
    tree_root_exc: BaseException | None = None
    try:
        tree_root = await _asyncio.to_thread(instance_repo.get_tree_root_id, instance_id)
    except Exception as exc:
        tree_root_exc = exc
        tree_root = None
    if not tree_root:
        # A tree-root FAULT is not "feature off" — it is a skip with a
        # reason. Log it and stamp it (the MEDIUM sweep item).
        reason = (
            type(tree_root_exc).__name__ if tree_root_exc is not None else "tree-root-unresolved"
        )
        logger.warning(
            "ari-room auto-join outcome=skipped reason=%s room=None tree=None instance=%s",
            reason,
            instance_id,
        )
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, reason)
        return f"auto-join: skipped ({reason})"

    foreign_owned = False
    room_id: str | None = None
    path1_exc: BaseException | None = None
    # PATH 1: resolve/materialize under tree-scoped lock
    try:
        lock = await room_service.get_room_lock(f"ari-materialize:{tree_root}")
        async with lock:
            try:
                room = await _asyncio.to_thread(
                    room_service._repo.get_system_room, tree_root, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
                )
            except Exception as exc:
                # An UNREADABLE room is not an ABSENT room — re-raise so
                # the outer handler stamps + skips instead of falling
                # through to create_room (which could materialise a
                # SECOND system_kind='ari_room' row for one tree).
                path1_exc = exc
                raise
            if room is None:
                probe = None
                try:
                    probe = await _asyncio.to_thread(
                        room_service._repo.find_system_room_any_owner, tree_root, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
                    )
                except Exception as exc:
                    # H2: fail closed — an unreadable PROBE is not an
                    # absent marker. Re-raise; the outer handler stamps
                    # and skips (no second materialisation).
                    path1_exc = exc
                    raise
                if probe is not None:
                    # A marker owned by SOMEONE ELSE is invisible to
                    # ``get_system_room`` (the owner conjunct) but
                    # visible to the probe — the room is IGNORED, never
                    # adopted.
                    foreign_owned = True
                    logger.info(
                        "ari-room auto-join outcome=ignored reason=foreign-same-name-room-ignored room=%s tree=%s instance=%s",
                        probe.get("room_id") if isinstance(probe, dict) else None,
                        tree_root,
                        instance_id,
                    )
                else:
                    try:
                        created = await room_service.create_room(
                            name=ARI_ROOM_NAME,
                            tree_root_id=tree_root,
                            owner_instance_id=tree_root,
                            owner_member_name="owner",
                            owner_agent_id="ari",
                            system_kind=SYSTEM_ROOM_KIND_ARI,
                        )
                        room = created.get("room") if isinstance(created, dict) else None
                    except Exception as exc:
                        path1_exc = exc
                        room = None
                    if room is not None:
                        room_id = room.get("room_id") if isinstance(room, dict) else None
                        logger.info(
                            "ari-room auto-join outcome=materialized reason=rematerialized room=%s tree=%s instance=%s",
                            room_id,
                            tree_root,
                            instance_id,
                        )
            else:
                room_id = room.get("room_id") if isinstance(room, dict) else None
                logger.info(
                    "ari-room auto-join outcome=resolved reason=duplicate-marker room=%s tree=%s instance=%s",
                    room_id,
                    tree_root,
                    instance_id,
                )
    except Exception as exc:
        path1_exc = exc
        room_id = None

    if foreign_owned:
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, "foreign-owned-system-room")
        import logging as _l

        _l.getLogger(__name__).warning(
            "ari-room auto-join outcome=skipped reason=foreign-owned-system-room room=None tree=%s instance=%s",
            tree_root,
            instance_id,
        )
        return "auto-join: skipped (foreign-owned-system-room)"

    if not room_id:
        _stamp_skip_reason = type(path1_exc).__name__ if path1_exc is not None else "Exception"
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, _stamp_skip_reason)
        import logging as _l

        _l.getLogger(__name__).warning(
            "ari-room auto-join outcome=skipped reason=%s room=None tree=%s instance=%s",
            _stamp_skip_reason,
            tree_root,
            instance_id,
        )
        return f"auto-join: skipped ({_stamp_skip_reason})"

    # PATH 2: reclaim + join under per-room lock
    # Fetch the REAL existing member-name set so the 8->12->16
    # collision extension (short_id_member_name) can fire when two
    # instance ids share an 8-char prefix. Using an empty set here
    # would always return the 8-char prefix (the bug T2.27 names).
    def _fetch_member_names() -> set[str]:
        from sqlmodel import Session as _S
        from sqlmodel import select as _select
        from daemon.repositories.room.models import ChatRoomMember

        session = _S(room_service._repo._engine)
        try:
            rows = session.exec(
                _select(ChatRoomMember.member_name).where(
                    ChatRoomMember.room_id == room_id
                )
            ).all()
            return set(r for r in rows if r)
        finally:
            session.close()

    try:
        existing_member_names = await _asyncio.to_thread(_fetch_member_names)
    except Exception as exc:
        # H1: the fetch sat OUTSIDE every try — a fault here made the
        # auto-join VANISH (the four call sites swallow the escape with
        # ``except Exception: pass``): no log, no stamp, no result line.
        # Stamp + log + return the skip line instead.
        cls = type(exc).__name__
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, cls)
        logger.warning(
            "ari-room auto-join outcome=skipped reason=%s room=%s tree=%s instance=%s",
            cls,
            room_id,
            tree_root,
            instance_id,
        )
        return f"auto-join: skipped ({cls})"
    # B2: Ari ROOT self-join — the owner row already exists (seeded in
    # PATH 1). Do NOT insert a second `child` row for the same
    # instance_id (PK conflict). Return the owner join line without
    # stamping.
    if instance_id == tree_root:
        # ensure an active owner row exists; if not, fall through to join
        def _has_owner() -> bool:
            from sqlmodel import Session as _S
            from sqlmodel import select as _select
            from daemon.repositories.room.models import ChatRoomMember

            session = _S(room_service._repo._engine)
            try:
                rows = session.exec(
                    _select(ChatRoomMember).where(
                        ChatRoomMember.room_id == room_id,
                        ChatRoomMember.instance_id == instance_id,
                        ChatRoomMember.state == "active",
                    )
                ).all()
                return len(rows) > 0
            finally:
                session.close()

        try:
            has_owner = await _asyncio.to_thread(_has_owner)
        except Exception as exc:
            # H1: same shape — the probe sat outside every try.
            cls = type(exc).__name__
            await _asyncio.to_thread(_stamp_skip, manager, instance_id, cls)
            logger.warning(
                "ari-room auto-join outcome=skipped reason=%s room=%s tree=%s instance=%s",
                cls,
                room_id,
                tree_root,
                instance_id,
            )
            return f"auto-join: skipped ({cls})"
        if has_owner:
            return f"room join: room={room_id} member_name='owner' (naming: tier 1 parent-provided)"
    short_id = short_id_member_name(instance_id, existing_member_names)
    try:
        lock = await room_service.get_room_lock(room_id)
        async with lock:
            # reclaim
            try:
                await _reclaim_dead_members(room_service, room_id)
            except Exception as exc:
                # MEDIUM: a reclaim fault used to vanish silently — the
                # room then keeps its dead members (the cap can stay
                # saturated). Log it; the join still proceeds.
                logger.warning(
                    "ari-room auto-join reclaim failed room=%s tree=%s instance=%s reason=%s",
                    room_id,
                    tree_root,
                    instance_id,
                    type(exc).__name__,
                )
            # validate
            await room_service.validate_room_join(room_id=room_id, joiner_tree_root=tree_root)
            # join in session — OFF-LOOP (the module's own rule: every
            # DB touch runs in asyncio.to_thread; the sync helper opens
            # the session, joins, commits and reads the final name).
            final_name = await _asyncio.to_thread(
                _join_member_sync,
                room_service,
                room_id,
                instance_id,
                short_id,
                agent_id,
            )
            # notify
            try:
                await room_service.notify_spawn_join(room_id=room_id, instance_id=instance_id, role="child")
            except Exception as exc:
                # MEDIUM: the ``room_joined`` lifecycle event is LOST on
                # a notifier fault (the SSE room channel never sees the
                # join). Log it — the membership row is already durable.
                logger.warning(
                    "ari-room auto-join notify failed room=%s tree=%s instance=%s reason=%s",
                    room_id,
                    tree_root,
                    instance_id,
                    type(exc).__name__,
                )
        import logging as _l

        _l.getLogger(__name__).info(
            "ari-room auto-join outcome=joined reason=joined room=%s tree=%s instance=%s",
            room_id,
            tree_root,
            instance_id,
        )
        return f"room join: room={room_id} member_name='{final_name}' (naming: tier 1 parent-provided)"
    except Exception as exc:
        cls = type(exc).__name__
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, cls)
        import logging as _l

        _l.getLogger(__name__).warning(
            "ari-room auto-join outcome=skipped reason=%s room=%s tree=%s instance=%s",
            cls,
            room_id,
            tree_root,
            instance_id,
        )
        return f"auto-join: skipped ({cls})"



def _join_member_sync(
    room_service: Any,
    room_id: str,
    instance_id: str,
    base_name: str,
    agent_id: str,
) -> str:
    """The PATH-2 join — SYNC (runs in ``asyncio.to_thread``).

    Opens its own session on the room repository's engine, inserts the
    membership row through the tier-4 suffix registry, commits, and
    returns the FINAL member name. A failure rolls back and re-raises
    (the caller's ``except Exception`` turns it into the skip line).
    """
    from sqlmodel import Session as _S

    session = _S(room_service._repo._engine)
    try:
        from daemon.repositories.room.membership import join_room_in_session as _join

        row = _join(
            session,
            room_id=room_id,
            instance_id=instance_id,
            base_name=base_name,
            role="child",
            agent_id=agent_id,
        )
        session.commit()
        return getattr(row, "member_name", None) or base_name
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


async def _reclaim_dead_members(room_service: Any, room_id: str) -> list[str]:
    import asyncio as _a

    def _sync() -> list[str]:
        repo = room_service._repo
        session = None
        from sqlmodel import Session as _S

        session = _S(repo._engine)
        try:
            # LEFT JOIN instances
            from sqlmodel import select as _select
            from daemon.repositories.room.models import ChatRoomMember

            stmt = _select(ChatRoomMember).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.state == "active",
                ChatRoomMember.role != "owner",
            )
            members = list(session.exec(stmt).all())
            from daemon.repositories.room.models import TERMINAL_INSTANCE_STATUSES_FOR_ROOMS as _TERM
            terminal = _TERM
            # ONE batched instance fetch (the roster's own shape) — the
            # per-member ``session.get`` was N+1 (≤16 round trips on
            # every auto-join attempt).
            from daemon.repositories.instance.models import Instance
            from sqlmodel import select as _select2

            ids = [m.instance_id for m in members]
            live_ids: set[str] = set()
            if ids:
                inst_rows = session.exec(
                    _select2(Instance).where(Instance.instance_id.in_(ids))
                ).all()
                for inst in inst_rows:
                    if getattr(inst, "status", None) not in terminal:
                        live_ids.add(inst.instance_id)
            # a member whose instance row is MISSING is reclaimable
            to_reclaim = [m.instance_id for m in members if m.instance_id not in live_ids]
            return to_reclaim
        finally:
            session.close()

    ids = await _a.to_thread(_sync)
    for iid in ids:
        try:
            await room_service.leave_room(room_id=room_id, instance_id=iid)
        except Exception as exc:
            # MEDIUM: a per-member leave fault used to vanish — the dead
            # member then still counts against the cap. Log it per
            # member.
            logger.warning(
                "ari-room auto-join reclaim leave failed room=%s member=%s reason=%s",
                room_id,
                iid,
                type(exc).__name__,
            )


def _stamp_skip(manager: Any, instance_id: str, reason: str) -> None:
    try:
        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is None:
            return
        from sqlmodel import Session as _Session

        session = _Session(instance_repo.engine)
        try:
            instance_repo.set_metadata(
                instance_id, "ari_room_auto_join", {"status": "skipped", "reason": reason}, session=session
            )
            session.commit()
        except Exception as exc:
            session.rollback()
            logger.warning(
                "ari-room auto-join stamp failed (rolled back) instance=%s reason=%s",
                instance_id,
                type(exc).__name__,
            )
        finally:
            session.close()
    except Exception as exc:
        logger.warning(
            "ari-room auto-join stamp failed instance=%s reason=%s",
            instance_id,
            type(exc).__name__,
        )


# ── JOINED-ROOM block (agent group chat P5) ──────────────────────────────
#
# The "system message = guidelines + short digest ONLY; full history
# behind the read tool" ruling (architecture §5). The builder renders
# FOUR things, in this order:
#
#   1. the member's OWN NAME FIRST (Ruling B — self-recognition: the
#      member must be able to spot a message aimed at it);
#   2. the guidelines (the STATIC CONSTANT above — milestone-level
#      messaging, the warm-join steer, the addressing convention);
#   3. the roster, INCLUDING the owner (≤600 chars);
#   4. the digest — last-N messages + the unread count (≤2000 chars,
#      NEVER the full history).
#
# The whole block is capped at 4000 chars (the hard cap). Every DB
# touch is OFF-LOOP (``asyncio.to_thread`` — the v0.27.14 event-loop
# discipline); the builder never raises (a room-store failure degrades
# to NO block, never to a broken turn).


class _JoinedRoomParts(NamedTuple):
    """The FOUR sections of one room's block, BEFORE the budget fit.

    Split out of the renderer so the JOINED builder can size the
    per-room budget across N rooms BEFORE any section is rendered (the
    section-aware fit needs the room count).
    """

    label: str
    own: str
    guidelines: str
    roster_line: str
    digest_header: str
    digest_body: str


def _joined_room_parts(
    *,
    room: dict[str, Any],
    own_name: str,
    roster: list[dict[str, Any]],
    digest_lines: list[str],
    unread: int,
) -> _JoinedRoomParts:
    """Collect the FOUR sections of one room's block (pure).

    The factory contract (``_make_context_message``): untrusted
    content is ESCAPED before it lands in a ``[SYSTEM CONTEXT: …]``
    block — and room/member names ARE agent-supplied free text. The
    same treatment the digest text gets below: embedded newlines are
    flattened first (the module's own digest-text idiom — a name
    must never forge block line structure), then the escape helper
    runs. The helper rewrites the ``&``/``<``/``>`` class; every
    other character round-trips by its documented design (A-P5-15).
    """
    room_label = escape_for_context_block(
        str(room.get("name") or room.get("room_id") or "").replace("\n", " ")
    )
    own_label = escape_for_context_block(
        str(own_name or "").replace("\n", " ")
    )
    roster_bits: list[str] = []
    for member in roster:
        name = member.get("member_name")
        role = member.get("role")
        marker = " (owner)" if role == "owner" else ""
        safe_name = escape_for_context_block(
            str(name or "").replace("\n", " ")
        )
        # working tags render (3-tag cap + +N)
        tags = member.get("working_tags")
        tag_suffix = ""
        if isinstance(tags, list) and tags:
            # Defence-in-depth: the tags ride the roster into the
            # context block, so they are ESCAPED like the member name
            # (the grammar already forbids markup, but the block is
            # agent-visible text and the escape is cheap).
            def _esc(t: Any) -> str:
                return escape_for_context_block(str(t).replace("\n", " "))

            if len(tags) <= 3:
                tag_suffix = "[" + ",".join(_esc(t) for t in tags) + "]"
            else:
                tag_suffix = (
                    "["
                    + ",".join(_esc(t) for t in tags[:3])
                    + ",+"
                    + str(len(tags) - 3)
                    + "]"
                )
        # name cap 24
        if len(safe_name) > 24:
            safe_name = safe_name[:24]
        roster_bits.append(f"{safe_name}{tag_suffix}{marker}")
    roster_line = (
        "ROSTER: " + ", ".join(roster_bits)
        if roster_bits
        else "ROSTER: (you are alone)"
    )
    # member-boundary truncation inside 600
    if len(roster_line) > ROOM_ROSTER_MAX_CHARS:
        # cut at member boundary
        parts_list = roster_bits
        kept = []
        for rb in parts_list:
            # The suffix budget reserves the REAL suffix width ("…+NN
            # more" — up to two digits), not a fixed 8.
            if len("ROSTER: " + ", ".join(kept + [rb])) <= ROOM_ROSTER_MAX_CHARS - len("…+99 more"):
                kept.append(rb)
            else:
                break
        remaining = len(parts_list) - len(kept)
        suffix = f"…+{remaining} more" if remaining > 0 else ""
        roster_line = "ROSTER: " + ", ".join(kept)
        if suffix:
            roster_line = roster_line + suffix
        if not kept:
            roster_line = "ROSTER: (you are alone)"
    digest_header = f"RECENT (last {len(digest_lines)} · unread {unread}):"
    digest_body = (
        "\n".join(digest_lines) if digest_lines else "(nothing posted yet)"
    )
    return _JoinedRoomParts(
        label=room_label,
        own=own_label,
        guidelines=ROOM_GUIDELINES_TEXT,
        roster_line=roster_line,
        digest_header=digest_header,
        digest_body=digest_body,
    )


def _render_joined_room_block(parts: _JoinedRoomParts, budget: int) -> str:
    """Render one room's block WITHIN ``budget`` chars.

    The SECTION-AWARE fit (A-P5-17 — the B-1 fix). The four sections
    (the own-name banner / the guidelines / the roster / the digest)
    are NEVER dropped: an oversized input degrades the CONTENT, never
    the STRUCTURE. The elastic content shrinks in a FIXED order — the
    digest body FIRST (the design's "digest ≤2000 soft"), then the
    room label — while the guidelines, the roster and the own name
    NEVER shrink. (The B-1 defect: a blind whole-body slice dropped
    the ROSTER, then the guidelines, leaving the member with a banner
    and nothing else.)
    """

    def _cut(text: str, limit: int) -> str:
        """The block's VISIBLE truncation idiom (``...`` marker).

        A non-positive limit yields the empty string — the caller keeps
        the section's MARKER line, so the section stays readable.
        """
        if limit <= 0:
            return ""
        if len(text) <= limit:
            return text
        if limit <= 3:
            return text[:limit]
        return text[: limit - 3] + "..."

    # The room LABEL's own cap first (a legacy name is cut HERE — see
    # ROOM_LABEL_MAX_CHARS), then the budget fit.
    label = _cut(parts.label, ROOM_LABEL_MAX_CHARS)
    # The digest's OWN cap (header + body ≤ ROOM_DIGEST_MAX_CHARS) —
    # the header is the MARKER, so the BODY is what shrinks.
    digest_body = _cut(
        parts.digest_body,
        ROOM_DIGEST_MAX_CHARS - len(parts.digest_header) - 1,
    )
    # The MANDATORY content: the banner's fixed parts + the own name +
    # the guidelines + the roster + the digest's marker line. The
    # elastic content (the label + the digest body) takes what is left.
    fixed = (
        len('[TEAM ROOM] "')
        + len('" — ')
        + len("your name in this room: ")
        + len(parts.own)
        + len(parts.guidelines)
        + len(parts.roster_line)
        + len(parts.digest_header)
        + 4  # the four newlines of the rendered block
    )
    elastic = budget - fixed
    # The room LABEL keeps its FLOOR (the member must still be able to
    # tell WHICH room the block is about) — the digest body yields the
    # space that floor needs (the digest is the elastic section: it
    # shrinks FIRST).
    label_floor = min(len(label), ROOM_LABEL_MIN_CHARS)
    digest_budget = max(elastic - label_floor, 0)
    if len(digest_body) > digest_budget:
        digest_body = _cut(digest_body, digest_budget)
    remaining = elastic - len(digest_body)
    if len(label) > max(remaining, label_floor):
        label = _cut(label, max(remaining, label_floor))
    return (
        f'[TEAM ROOM] "{label}" — '
        f"your name in this room: {parts.own}\n"
        f"{parts.guidelines}\n"
        f"{parts.roster_line}\n"
        f"{parts.digest_header}\n"
        f"{digest_body}"
    )


async def build_joined_room_context_message(
    instance_id: str,
    manager: Any,
) -> HumanMessage | None:
    """Build the JOINED-ROOM block for one instance (or ``None``).

    ``None`` when the instance is not an ACTIVE member of any room (the
    common case — most instances never join a room) or when the room
    substrate is not wired on this daemon.

    The stable id ``joined_room:{instance_id}`` makes ``add_messages``
    SUPERSEDE the previous block in place: exactly ONE joined-room
    block per instance, refreshed every turn (the digest is never
    stale, and the block never accumulates).
    """
    room_service = getattr(manager, "_room_chat_service", None)
    if room_service is None:
        return None
    try:
        memberships = await room_service.list_member_rooms(
            instance_id, active_only=True
        )
    except Exception as exc:  # noqa: BLE001 — never-raise
        logger.warning(
            "[ContextMessages] joined-room membership read failed for "
            f"{instance_id[:8]}...: {exc} — no block"
        )
        return None
    if not memberships:
        return None

    sections: list[_JoinedRoomParts] = []
    for membership in memberships:
        room_id = membership.get("room_id")
        own_name = str(membership.get("member_name") or "")
        try:
            room = await room_service.get_room(room_id)
            if room is None:
                # Purged rooms are NONEXISTENT (R2) — skip silently.
                continue
            roster = await room_service.list_members(
                room_id, caller_instance_id=instance_id, active_only=True,
                include_working_tags=resolve_working_tags_enabled(),
            )
            unread = await room_service.unread_count(
                room_id, caller_instance_id=instance_id
            )
            # The digest is the LAST N rows — read them by the room's
            # denormalized ``message_count`` (bumped in the SAME
            # transaction as every append, so it IS the latest seq:
            # one append = one row = one seq). The counter is what the
            # digest reads instead of a COUNT(*) over the log (the
            # denormalized-counter discipline).
            message_count = int(room.get("message_count") or 0)
            tail_from = max(message_count - ROOM_DIGEST_LAST_N, 0)
            messages = await room_service.read_messages(
                room_id,
                caller_instance_id=instance_id,
                after_seq=tail_from,
                limit=ROOM_DIGEST_LAST_N,
            )
        except Exception as exc:  # noqa: BLE001 — never-raise, per-room isolation
            logger.warning(
                "[ContextMessages] joined-room read failed for room "
                f"{room_id}: {exc} — room skipped"
            )
            continue
        recent = list(messages)[-ROOM_DIGEST_LAST_N:]
        digest_lines: list[str] = []
        for message in recent:
            author = message.get("author_name")
            seq = message.get("seq")
            text = str(message.get("text") or "").replace("\n", " ").strip()
            if len(text) > ROOM_DIGEST_LINE_MAX_CHARS:
                text = text[: ROOM_DIGEST_LINE_MAX_CHARS - 3] + "..."
            # The AUTHOR name is untrusted too (same contract as the
            # text and the roster/banner names above).
            safe_author = escape_for_context_block(
                str(author or "").replace("\n", " ")
            )
            digest_lines.append(
                f"- {safe_author} (seq {seq}): {escape_for_context_block(text)}"
            )
        sections.append(
            _joined_room_parts(
                room=room,
                own_name=own_name,
                roster=roster,
                digest_lines=digest_lines,
                unread=int(unread or 0),
            )
        )

    if not sections:
        return None
    # The SECTION-AWARE budget across the rooms (A-P5-17): the joined
    # body's 4000 chars are split into a per-room share BEFORE any
    # section is rendered, so no room's block is ever cut mid-way (the
    # B-1 defect: the blind whole-body slice dropped the last room's
    # roster, its guidelines and its digest ENTIRELY).
    separator = "\n\n"
    room_count = len(sections)
    per_room_budget = max(
        (
            ROOM_BLOCK_MAX_CHARS
            - _ROOM_BLOCK_WRAPPER_CHARS
            - len(separator) * (room_count - 1)
        )
        // room_count,
        0,
    )
    body = separator.join(
        _render_joined_room_block(section, per_room_budget)
        for section in sections
    )
    if len(body) > ROOM_BLOCK_MAX_CHARS:
        # The MANDATORY content of every room (the guidelines + the
        # roster + the own name) can exceed the hard cap when an
        # instance belongs to MANY rooms (architecture §5: "Multi-room:
        # v1 one room/instance; builder multi-room-capable"). The block
        # then OVERFLOWS rather than dropping a room's orientation
        # content — and the overflow is LOGGED, never silent.
        logger.warning(
            "[ContextMessages] joined-room block exceeded the hard cap "
            f"({len(body)} > {ROOM_BLOCK_MAX_CHARS}) for {room_count} "
            "room(s) — the mandatory per-room content is never dropped"
        )
    return _make_context_message(
        CONTEXT_KIND_JOINED_ROOM,
        "Team Room",
        body,
        id_=_stable_id_for("joined_room", instance_id=instance_id),
        source="joined_room",
    )


__all__ = [
    "CONTEXT_KIND_JOINED_ROOM",
    "ROOM_GUIDELINES_TEXT",
    "ROOM_DIGEST_MAX_CHARS",
    "ROOM_BLOCK_MAX_CHARS",
    "ROOM_ROSTER_MAX_CHARS",
    "ROOM_LABEL_MAX_CHARS",
    "ROOM_LABEL_MIN_CHARS",
    "ROOM_DIGEST_LAST_N",
    "ROOM_DIGEST_LINE_MAX_CHARS",
    "build_joined_room_context_message",
    "ARI_ROOM_NAME",
    "SYSTEM_ROOM_KIND_ARI",
    "SYSTEM_ROOM_TREE_SCOPE_ID",
    "ARI_ROOM_JOIN_AGENT_IDS",
    "resolve_working_tags_enabled",
    "resolve_auto_join_enabled",
    "short_id_member_name",
    "maybe_auto_join_tree_room",
]
