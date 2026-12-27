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
The block renders FIVE things per room, in this order:

1. the member's OWN NAME FIRST (Ruling B — self-recognition: the
   member must be able to spot a message aimed at it);
2. the guidelines (the STATIC CONSTANT below — milestone-level
   messaging, the warm-join steer, the addressing convention);
3. FOR YOU — what is waiting for THIS member (the DURABLE pending
   projection: the routed / interrupt counts + one line per pending
   row). It is the personal half of the block, and it is the FIRST
   content section;
4. the digest — the last-N SHARED messages + the SELF-EXCLUDING
   unread count (NEVER the full history; a bounce-proposal row is not
   shared — it belongs to its author);
5. the roster, INCLUDING the owner — and every seat's REAL liveness
   (live / sleeping / gone), the gone seats COLLAPSED to a count.

THE TRUTHFULNESS LANE (2026-12-22) made the block HONEST and PERSONAL
without making it BIGGER: the FOR-YOU section is RESERVED FIRST out of
the block budget (the digest body shrinks to pay for it), the roster
carries the liveness the delivery lane decides (ONE classifier — see
``daemon/services/room_revive.py``), and the unread count no longer
counts the member's OWN posts.

THE SILENCE (2026-12-27, the Ari-room rebuild / M2): the DEFAULT
CHANNEL — the ONE global system room (``ari-room``) — is EXCLUDED from
this block (D-ARR-11, design §2.2). The Emperor's contract is "a
default channel that never notifies": the per-turn block is the
AUTOMATIC surface, so the default channel must not appear in it — no
digest, no FOR-YOU, no roster, no guidelines, no budget share. The
suppression is a SERVER-SIDE predicate over the room identity (the ONE
predicate: ``daemon.services.room_feature.is_default_channel`` — the
default channel is the sentinel-scoped ``system_kind='ari_room'`` room),
never a prompt sentence (no agents/*.md file carries it). The
SEAT-LOST section still renders — it is about the SEAT, not about the
messages — and it now names the recovery verb PER CAUSE (a LEFT seat
is restored by ``room_rejoin``; a NO-ROW seat is GRANTED by
``room_join``) plus ONE sentence saying what the silence means.

THE ROOM FEATURE SWITCH (defect D / D-ARR-6): with
``ENSEMBLE_ROOM_FEATURE_ENABLED`` OFF there is NO block at all (and no
seat re-assert) — read at CALL TIME. The switch NEVER narrows a tool
grant; it only stops the automatic surfaces (the agent-facing verbs
refuse in their bodies — M3's lane).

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
    ARI_ROOM_JOIN_AGENT_IDS,
    DEFAULT_CHANNEL_NAME,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    RoomState,
    TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
)
from daemon.services.room_feature import (
    is_default_channel,
    resolve_room_auto_join_enabled,
    resolve_room_feature_enabled,
)
from daemon.services.room_revive import (
    LIVENESS_GONE,
    LIVENESS_LIVE,
    LIVENESS_SLEEPING,
    classify_member,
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

# ── the FOR-YOU section (the delivery-truthfulness lane) ─────────────────
#
# The FOR-YOU section is the PERSONAL half of the block: it answers
# "what is waiting for ME?" — the rows this member is addressed to,
# above both of this member's cursors. It is the SAME durable
# projection the room substrate derives (``derive_pending_for_member``),
# so it survives a daemon restart.

#: The FOR-YOU derivation's row cap — the ONE bounded read of "waiting
#: for me" (the repository's own cap; the NEWEST rows win).
ROOM_FOR_YOU_QUERY_LIMIT = 50
#: How many pending rows the FOR-YOU section RENDERS (the NEWEST).
#: The COUNTS in the header always carry the FULL total, so a member
#: never sees a smaller number than it has waiting — only fewer LINES.
ROOM_FOR_YOU_MAX_ROWS = 5
#: How many characters of a pending row's body the FOR-YOU section keeps
#: (one line, whitespace flattened — a row body is untrusted free text).
ROOM_FOR_YOU_LINE_MAX_CHARS = 120
#: The author's own bounce-proposal scan's cap — a bounded read of the
#: room's NEWEST rows, filtered to the proposals this member authored.
#: The window is the newest N rows (a bounce notice is a FRESH, still
#: actionable event; the scan is deliberately not a full-history walk).
ROOM_PROPOSAL_SCAN_LIMIT = 50
#: How many extra rows the shared digest looks back, so a
#: ``task_proposal`` row never eats a shared RECENT slot (the bounce
#: notice belongs to its AUTHOR, not to the room).
ROOM_DIGEST_PROPOSAL_LOOKBACK = 6
#: The message kind of a bounce-proposal row (the Ruling-A proposal
#: machinery row) — it is NOT shared, it is addressed to its author.
ROOM_TASK_PROPOSAL_KIND = "task_proposal"
#: The message kind of a DECISION row (the parent's answer to a
#: proposal, minted by ``record_task_decision``): its
#: ``source_message_id`` is the PROPOSAL row's own id — the back-link
#: the FOR-YOU scan reads to know a proposal is no longer waiting.
ROOM_TASK_DECISION_KIND = "task_decision"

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
#
# THE DEFAULT CHANNEL'S IDENTITY (M1 moved the DEFINITION down to the
# substrate; this module RE-EXPORTS it — ONE definition, ONE value):
#
# * ``ARI_ROOM_NAME`` is an ALIAS of ``DEFAULT_CHANNEL_NAME`` (the same
#   str object) — the historical public spelling survives unchanged;
# * ``ARI_ROOM_JOIN_AGENT_IDS`` is IMPORTED from
#   ``daemon.repositories.room.models`` (the substrate that owns the
#   identity predicate ``is_global_system_room``), so the constant and
#   the predicate can never drift apart.
#
# "Is this room THE default channel?" is ONE predicate —
# ``daemon.services.room_feature.is_default_channel`` (a thin delegate
# to ``is_global_system_room``). This module NEVER carries a second copy
# of it.
ARI_ROOM_NAME = DEFAULT_CHANNEL_NAME

#: THE SILENCE SENTENCE — the ONE line that tells an Ari what the
#: default channel's silence MEANS (it rides the seat-lost section, in
#: BOTH branches). It states the three facts an agent needs and nothing
#: else: nothing in the channel nudges you (it is never rendered into
#: your turn and it never arms a nudge), you read it explicitly with
#: ``room_read`` when you want it, and an ``@tag`` still reaches you
#: (the @tag lane is the one deliberate exception to the silence).
#:
#: IT IS NOT A PROMPT SENTENCE: it is part of the SERVER-SIDE context
#: block this module renders, and it is a FACT about the delivery path
#: (the channel is excluded from the block and from the nudge scan) —
#: no agents/*.md file carries it.
_DEFAULT_CHANNEL_SILENCE_LINE = (
    "The default channel is SILENT — nothing in it nudges you (it is "
    "never rendered into your turn and it never arms a nudge); read it "
    "with room_read when you want it; an @tag still reaches you."
)

#: SYSTEM-LEVEL COMMISSION #2 — the global materialization lock key.
#: FIXED and GLOBAL: one system room per database, so one lock key per
#: database. (The per-tree key is GONE, and this comment deliberately
#: does NOT quote it: a quoted key would make the XR-C-14 count two
#: instead of one — C4.) The lock ordering is fixed everywhere:
#: materialize -> room. The per-room lock is a string-keyed LRU
#: (service.py:158-183, MAX_ROOM_LOCKS=1000).
SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"


async def _ensure_global_system_room(room_service: Any) -> dict | None:
    """SYSTEM-LEVEL COMMISSION #2 — the ONE global system room.

    LOOKUP BY THE SENTINEL-ROOM PREDICATE (D-XR-15 / T1.8a): the
    scope key is what makes a legacy per-tree ari_room row invisible
    here, so PATH 1 can never ADOPT one as the global room.

    CREATE it (sentinel-owned) if absent; on the typed base RoomError
    (the DB-level backstop uq_chatrooms_system_kind_active rejects a
    SECOND active row for this system_kind) re-look-up and ADOPT the
    winner: never create a second row, never fail the spawn. Within
    one daemon the global lock prevents the race outright — this path
    is a belt, not the mechanism.

    The caller MUST already hold SYSTEM_ROOM_LOCK_KEY (the lock is
    NOT re-acquired here: get_room_lock returns a non-reentrant
    asyncio.Lock and re-acquiring it would deadlock — the same wedge
    the prior lane's R-2 rule names for join_room).
    """
    import asyncio as _asyncio
    from daemon.repositories.room.repository import (
        MemberNameCollisionError,
        RoomError,
    )

    repo = room_service._repo
    room = await _asyncio.to_thread(
        repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
    )
    if room is not None:
        return room
    try:
        created = await room_service.create_room(
            name=ARI_ROOM_NAME,
            tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_member_name="system",
            owner_agent_id="ari",
            system_kind=SYSTEM_ROOM_KIND_ARI,
        )
    except RoomError as exc:
        # The CORRECTED belt (P-16): create_room never lets a raw
        # IntegrityError escape — the repository's typed classifier
        # (repository.py:250-269, the wrapper at :600) maps a
        # chatrooms-level unique violation to the BASE RoomError.
        # MemberNameCollisionError is a SUBCLASS of RoomError (:192)
        # and is a DIFFERENT fault (the room row exists; only the
        # owner row collided) => re-raise it, never launder it into
        # an "adopt".
        if isinstance(exc, MemberNameCollisionError):
            raise
        adopted = await _asyncio.to_thread(
            repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
        )
        if adopted is None:
            raise
        return adopted
    return created.get("room") if isinstance(created, dict) else None


async def _reattempt_system_room_index(manager: Any) -> dict | None:
    """SYSTEM-LEVEL COMMISSION #2 (D2 / D-XR-14 (v)) — re-attempt the
    GUARDED creation of uq_chatrooms_system_kind_active at the end of a
    successful reconcile: the legacy rows are retired by then, so the
    index lands. Fail-soft by construction (Phase 1's T1.9).

    ⚠️ C5 — the helper is a SYNCHRONOUS database call, so it runs in
    ``asyncio.to_thread``: calling it directly on the event loop would
    BLOCK the loop for the duration of the DDL (and of the conflict
    COUNT query the failure path runs). The event-loop discipline
    (constraint 4) applies to this call exactly as it applies to every
    repository call in the reconcile.

    ⚠️ C5 — the re-attempt is GATED on "the index is absent" at the
    CALLER (Phase 3's reconcile calls this only when the guarded
    helper's own payload says the index has not landed —
    ``created=False``): idempotent or not, a per-spawn DDL retry would
    re-run the conflict COUNT on every Ari spawn for no gain. Gating
    lives with the caller; this wrapper stays single-shot and
    fail-soft.
    """
    import asyncio as _asyncio

    try:
        return await _asyncio.to_thread(
            manager._ensure_system_room_unique_index
        )
    except Exception as exc:  # noqa: BLE001 — never abort the reconcile
        logger.warning(
            "ari-room index re-attempt failed: %s", type(exc).__name__
        )
        return None


#: C5 — the process-local "the guarded index is known to exist" flag. It
#: makes the steady state FREE: the reconcile's presence probe is not
#: even needed once the index is known to exist. ⚠️ The free-steady-state
#: claim is TRUE only because STEP 4 consults this flag FIRST.
_SYSTEM_INDEX_CREATED: bool = False


def _mark_system_room_index_created() -> None:
    """C5 — record that the guarded index exists (the process-local flag)."""
    global _SYSTEM_INDEX_CREATED
    _SYSTEM_INDEX_CREATED = True


def _system_room_index_present(engine: Any) -> bool:
    """C5 — is the partial unique index present?

    Dialect-neutral: ``sqlalchemy.inspect(engine).get_indexes("chatrooms")``
    ⇒ any index named ``uq_chatrooms_system_kind_active``. A faulted
    probe returns **False** (⇒ the re-attempt runs; it is idempotent, so
    a false negative costs one DDL, never a wrong outcome).

    ⚠️ This is a SYNCHRONOUS database call — the reconcile reaches it
    through ``asyncio.to_thread`` (event-loop discipline).
    """
    try:
        import sqlalchemy as _sqlalchemy

        indexes = _sqlalchemy.inspect(engine).get_indexes("chatrooms")
    except Exception as exc:  # noqa: BLE001 — a faulted probe is False
        logger.warning(
            "ari-room system-room index probe failed reason=%s",
            type(exc).__name__,
        )
        return False
    return any(
        str(idx.get("name") or "") == "uq_chatrooms_system_kind_active"
        for idx in indexes
    )


def _instance_agent_ids_for_rooms(
    repo: Any, instance_ids: list[str]
) -> dict[str, str | None]:
    """W1 — the INSTANCE row's ``agent_id`` for each id, ONE batched query.

    The INSTANCE row is AUTHORITATIVE; the MEMBERSHIP row's ``agent_id``
    is NOT (the legacy materializer hard-coded ``owner_agent_id="ari"``
    on the owner row). A missing id maps to ``None`` — the instance row
    is GONE (``Instance.agent_id`` is NOT NULL, so a present row always
    yields a string).

    SYNC — runs inside ``asyncio.to_thread`` (event-loop discipline).
    """
    if not instance_ids:
        return {}
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    instance_repo = SQLModelInstanceRepository(engine=repo._engine)
    return instance_repo.get_agent_ids_for(instance_ids)


def _instance_status_for_rooms(repo: Any, instance_id: str) -> str | None:
    """The instance's ``status``, or ``None`` when the row is missing.

    Read through the INSTANCE repository (the same construction as
    :func:`_instance_agent_ids_for_rooms`). SYNC — runs inside
    ``asyncio.to_thread`` (event-loop discipline).
    """
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    instance_repo = SQLModelInstanceRepository(engine=repo._engine)
    row = instance_repo.get(instance_id)
    if row is None:
        return None
    return getattr(row, "status", None)


def _write_reconcile_disclosure_sync(
    manager: Any,
    instance_id: str,
    disclosure: dict[str, Any],
) -> None:
    """The durable write (SYNC — runs in ``asyncio.to_thread``).

    D-XR-18 — the disclosure is written to the calling instance's
    ``instance_metadata`` (the JSONB column already used for
    ``working_tags``) under the key ``ari_room_legacy_reconcile``. The
    stored value carries the SAME key names as the returned dict (no
    second vocabulary) and only ids, names and reasons — never a legacy
    room's title or message content (constraint 3).
    """
    instance_repo = getattr(manager, "_instance_repository", None)
    if instance_repo is None:
        return
    instance_repo.set_metadata(
        instance_id, "ari_room_legacy_reconcile", disclosure
    )


async def _persist_reconcile_disclosure(
    manager: Any,
    instance_id: str,
    disclosure: dict,
) -> None:
    # D-XR-18 — persist the reconcile's disclosure.
    # A no-op run writes NOTHING (the early return below) and leaves the
    # LAST SUBSTANTIVE disclosure intact, so run 2 can never hide run 1's
    # carry (S3 - the earlier wording said it "writes no_op: true", which
    # this code does not do). The payload carries ids, names and reasons
    # only (constraint 3).
    import asyncio as _asyncio

    if disclosure.get("no_op"):
        return
    try:
        await _asyncio.to_thread(
            _write_reconcile_disclosure_sync, manager, instance_id, disclosure
        )
    except Exception as exc:  # noqa: BLE001 — never abort the reconcile
        logger.warning(
            "ari-room reconcile disclosure persist failed reason=%s instance=%s",
            type(exc).__name__,
            instance_id,
        )


async def _reconcile_legacy_per_tree_ari_rooms(
    room_service: Any,
    manager: Any,
    instance_id: str,
) -> dict[str, Any]:
    """SYSTEM-LEVEL COMMISSION #2 §4 — one-time (idempotent) legacy
    reconcile. Retires per-tree ari_room rows and carries their LIVE
    Ari members into the global room.

    ORDER (AMD-XR-1): the unique index uq_chatrooms_system_kind_active
    allows only ONE ACTIVE row per system_kind, so the legacy rows hold
    the slot the global room needs — ALL the legacy rooms are RETIRED
    FIRST (N of them, under the ONE global lock), then the global room
    is ensured, then the members are carried. A fault between the retire
    and the carry is RECOVERABLE: the enumeration covers legacy rooms in
    ANY state, so a later run completes the carry (already-carried
    members hit the idempotent skip).

    N-GENERAL (D11): the legacy set is N rooms, NOT one — live prod
    holds FOUR ACTIVE ari_room rows today and the count is a MOVING
    TARGET while the old per-tree materializer runs (decisions.md §0.2
    E6/E8). The enumeration below is therefore a SNAPSHOT OF THE
    DATABASE AT RECONCILE TIME, never a pre-computed list: every run
    re-enumerates. A fault BETWEEN two rooms leaves the already-retired
    rooms retired (their slots freed) and the not-yet-carried rooms
    untouched; the re-run re-enumerates in ANY state, skips the members
    already carried (idempotent skip), carries the rest, and re-attempts
    the index at the end. The disclosure lists scale to N: one entry per
    room, each carrying {room_id, tree_root_id, member_count}.

    ⚠️ C3 — THE RUN REACHES A STEADY STATE. The earlier body set
    ``no_op`` from "the legacy enumeration was empty", which is NEVER
    true on live: a retired row keeps ``tree_root_id != sentinel`` until
    the P-close purge, so every Ari spawn re-persisted a disclosure (the
    D-XR-18 failure) and re-fired the DDL re-attempt. ⇒ ``no_op`` is now
    "**nothing retired AND nothing carried AND no carry failures this
    run**" — a statement about what THIS RUN did, not about the
    database's shape.

    LOCKING (leader ruling D3 / A-3): the carry runs UNDER the global
    room's PER-ROOM LOCK, taken around the LOCK-HELD INTERNAL API
    (membership.join_room_in_session, reached through _join_member_sync)
    — NEVER the service join_room, which re-acquires the non-reentrant
    lock (service.py:341-342). join_room_in_session's CONTRACT requires
    the caller to hold that lock (membership.py:337-341): without it a
    concurrent PATH-2 auto-join can interleave the read→insert and
    UNIQUE(room_id, member_name) fires, aborting the whole reconcile.

    EVENT LOOP: EVERY repository call below goes through
    asyncio.to_thread — no synchronous repository call inside async
    (decisions.md §4 constraint 4). The index re-attempt (STEP 4) is a
    SYNCHRONOUS DB call too and is therefore run in asyncio.to_thread
    (C5). The index PRESENCE PROBE (STEP 4) is a synchronous DB call as
    well (sqlalchemy.inspect(engine).get_indexes) and is therefore run
    in asyncio.to_thread too — and it is SKIPPED entirely once the
    process-local _SYSTEM_INDEX_CREATED flag is set, so the steady state
    costs no probe at all (revision 5, N2).

    FAULT ISOLATION — THE TRUTH, PRECISELY (review follow-up): NOT
    every room's step is isolated. The ISOLATED steps are the READS and
    the per-MEMBER carry: the legacy member read (a room-level failure
    is disclosed and the loop continues — W5), the duplicate member read
    (same), the per-room carry read (same) and every per-member carry
    step (a member-level failure is disclosed and the loop continues).
    The THREE STEPS THAT ARE **NOT** ISOLATED PER ROOM are: the legacy
    retire (``repo.retire_system_room`` — a fault there PROPAGATES and
    aborts the run), the duplicate retire (same) and the BATCHED
    agent-id read (``_instance_agent_ids_for_rooms`` — one fault for the
    whole batch PROPAGATES). Those three abort the reconcile by design:
    the retire is what frees the unique-index slot, and the agent-id
    read is what decides WHO is carried — a partial answer would carry
    the wrong set. The run stays RECOVERABLE: the enumeration covers
    every state, the disclosure is persisted BEFORE the carry (D-XR-18)
    and the next run re-enumerates and retries.

    DURABLE DISCLOSURE (D-XR-18): the dict is PERSISTED, not logged
    only; a later no-op run records no_op: true and LEAVES THE LAST
    SUBSTANTIVE DISCLOSURE INTACT (run 2 must not hide run 1's carry).

    Carried:     members whose INSTANCE row says ``agent_id == 'ari'``
                 (W1 — the INSTANCE row is authoritative, NOT the
                 membership row: the legacy materializer HARD-CODED
                 ``owner_agent_id="ari"`` on the owner row) whose
                 instance row exists and is non-terminal (reclaim
                 semantics).
    Not carried: non-Ari members (the global room is Ari-only),
                  UNIDENTIFIED members (no resolvable agent id), and
                  terminal/missing-row members (reclaimable) — all
                 DISCLOSED in the returned dict, each with its OWN
                 reason string.
    Names:       short_id_member_name against the global room's
                 registered names; tier-4 suffix registry
                 (join_room_in_session) is the collision backstop.
    Tags:        working tags are INSTANCE-GLOBAL
                 (instances.instance_metadata['working_tags'],
                 service.py:451-501) — carried automatically by
                 membership; NO pins column exists on ChatRoomMember
                 (verified model :277-368) => nothing room-scoped to
                 lose.
    Fate:        legacy rooms are RETIRED (state=closed, closed_at=now)
                 via repo.retire_system_room - never deleted, never
                 orphaned; their message history stays readable by
                 their former members (no state check in
                 _require_room_access, repository.py:874-905) until the
                 P-close purge (14d, room_gc.py:90/:359-373).
    """
    import asyncio as _asyncio

    repo = room_service._repo
    disclosure = {
        "rooms_retired": [],
        "rooms_already_closed": [],
        "members_carried": [],
        "members_skipped": [],
        "non_ari_members_left": [],
        "unidentified_members_left": [],
        "membership_agent_id_mismatch": [],
        "carry_failures": [],
        "duplicate_system_rooms_retired": [],
        "no_op": False,
    }

    # ── STEP 0 — ENUMERATE (ANY state), AT RECONCILE TIME (D11). N rooms,
    #    not one: live holds FOUR today and the count is a MOVING TARGET
    #    (decisions.md §0.2 E6/E8) — a list captured before the promote
    #    would under-count and leave legacy rows ACTIVE. Every run
    #    re-enumerates, so the reconcile is re-runnable.
    #    list_system_rooms_by_kind is deliberately NOT scope-keyed
    #    (D-XR-15): this call must SEE the legacy rooms.
    all_system_rooms = await _asyncio.to_thread(
        repo.list_system_rooms_by_kind, SYSTEM_ROOM_KIND_ARI
    )

    # (a) the LEGACY set — every system room of the kind whose scope key
    #     is NOT the sentinel, in ANY state. The ANY-state enumeration is
    #     the RECOVERY surface (AC3.19): a room retired by an EARLIER run
    #     is still enumerated, so its not-yet-carried members are still
    #     carried. C3: a CLOSED legacy room is NOT re-retired (STEP 1
    #     skips it) — it is only re-read for the carry.
    legacy = [
        r
        for r in all_system_rooms
        if r.get("tree_root_id") != SYSTEM_ROOM_TREE_SCOPE_ID
    ]

    # (b) the SENTINEL-SCOPED set — the global room(s). W10: a DUPLICATE
    #     sentinel-scoped row (the per-room lock is a string-keyed LRU —
    #     MAX_ROOM_LOCKS=1000, service.py:158-183 — and the key can be
    #     EVICTED during the index-absent window, or two daemons can
    #     race) holds the ('ari_room','active') slot forever, so the
    #     index can NEVER land. The CANONICAL winner is DETERMINISTIC:
    #     earliest created_at, then lowest room_id. The rest are retired.
    scoped = [
        r
        for r in all_system_rooms
        if r.get("tree_root_id") == SYSTEM_ROOM_TREE_SCOPE_ID
        and r.get("owner_instance_id") == SYSTEM_ROOM_TREE_SCOPE_ID
    ]
    scoped_sorted = sorted(
        scoped,
        key=lambda r: (
            str(r.get("created_at") or ""),
            str(r.get("room_id") or ""),
        ),
    )
    canonical_scoped_id = scoped_sorted[0]["room_id"] if scoped_sorted else None
    duplicates = (
        [r for r in scoped_sorted[1:]] if len(scoped_sorted) > 1 else []
    )

    if not legacy and not duplicates:
        # Nothing to do: no legacy room, no duplicate. (C3 — this is the
        # ONLY early exit, and it is a genuine "nothing to do", not a
        # proxy for "the database has no legacy rows".)
        disclosure["no_op"] = True
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)
        return disclosure

    # ── STEP 1 — RETIRE FIRST, ALL OF THEM (AMD-XR-1 / D11). The unique
    # index allows one ACTIVE row per system_kind; EVERY legacy ACTIVE
    # row holds that slot, so the slot is only free once all N are
    # retired. N retire steps, ONE global lock (the lock is taken by
    # PATH 1 around this whole call) — no second materializer can
    # interleave. A retire touches only chatrooms.state /
    # closed_at / updated_at — the member rows and the message rows are
    # untouched, so the carry below can still read them. A retire
    # fires NO room_closed broadcast (A-14.3) — disclosed in T3.7.
    for room in legacy:
        # ── REVISION 5b (N3 residual) — read the room's ACTIVE MEMBER ROWS
        #    BEFORE the retire / record, so member_count is the REAL count on
        #    BOTH paths (legacy retire + already-closed record). A closed
        #    legacy room can still hold member rows the STEP 3 carry reads,
        #    so its count must be real, not 0. Fault-isolated: a fault is
        #    attributed to the ROOM (never aborts the run) and the count is
        #    recorded as None (unknown) — never silently 0. (N3: never
        #    hard-code 0 on either path — legacy retire + duplicate retire.)
        legacy_members: list[dict[str, Any]] = []
        legacy_member_read_failed = False
        try:
            legacy_members = await _asyncio.to_thread(
                repo.list_active_member_rows, room["room_id"]
            )
        except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
            legacy_member_read_failed = True
            disclosure["carry_failures"].append(
                {
                    "room_id": room.get("room_id"),
                    "instance_id": None,
                    "reason": type(exc).__name__,
                }
            )
        if room.get("state") != RoomState.ACTIVE.value:
            # C3 — a CLOSED legacy room is NOT re-retired. It stays in the
            # enumeration because the carry below still has to read its
            # members (the recovery surface, AC3.19).
            disclosure["rooms_already_closed"].append(
                {
                    "room_id": room.get("room_id"),
                    "tree_root_id": room.get("tree_root_id"),
                    "member_count": None if legacy_member_read_failed else len(legacy_members),
                }
            )
            continue
        retired = await _asyncio.to_thread(
            repo.retire_system_room,
            room["room_id"],
            reason="superseded-by-global-ari-room",
        )
        disclosure["rooms_retired"].append(
            {
                "room_id": retired.get("room_id"),
                "tree_root_id": retired.get("tree_root_id"),
                "member_count": None if legacy_member_read_failed else len(legacy_members),
            }
        )

    # ── STEP 1b — RETIRE the NON-CANONICAL DUPLICATES of the global room
    #    (W10). Each holds the ('ari_room','active') slot the index needs;
    #    keeping the canonical winner (earliest created_at, then lowest
    #    room_id) and retiring the rest is what lets the index land.
    #    ⚠️ REVISION 5 (N3) — READ the duplicate's ACTIVE MEMBER ROWS BEFORE
    #    retiring it. A duplicate can hold LIVE Aris (the row was
    #    materialized and joined before the duplicate appeared); retiring it
    #    with a hard-coded member_count of 0 would DROP them SILENTLY. The
    #    count below is therefore the REAL count (never a literal 0), and the
    #    members themselves are carried into the canonical global room by the
    #    STEP 3 carry — or disclosed under members_skipped if they cannot be
    #    carried. The member read is fault-isolated like every other read: a
    #    fault is attributed to the ROOM and the retire still proceeds (the
    #    index needs the slot).
    #    REVISION 5b extends the same real-count rule to the LEGACY retire
    #    path (rooms_retired) and the already-closed record
    #    (rooms_already_closed) — both now read active member rows before
    #    recording, so no path hard-codes 0 (legacy retire + duplicate
    #    retire).
    duplicate_member_sources: list[tuple[str, list[dict[str, Any]]]] = []
    for room in duplicates:
        if room.get("state") != RoomState.ACTIVE.value:
            continue
        duplicate_members: list[dict[str, Any]] = []
        duplicate_member_read_failed = False
        try:
            duplicate_members = await _asyncio.to_thread(
                repo.list_active_member_rows, room["room_id"]
            )
        except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
            duplicate_member_read_failed = True
            disclosure["carry_failures"].append(
                {
                    "room_id": room["room_id"],
                    "instance_id": None,
                    "reason": type(exc).__name__,
                }
            )
        retired = await _asyncio.to_thread(
            repo.retire_system_room,
            room["room_id"],
            reason="duplicate-global-ari-room",
        )
        disclosure["duplicate_system_rooms_retired"].append(
            {
                "room_id": retired.get("room_id"),
                "tree_root_id": retired.get("tree_root_id"),
                "canonical_room_id": canonical_scoped_id,
                "member_count": None if duplicate_member_read_failed else len(duplicate_members),
            }
        )
        duplicate_member_sources.append((room["room_id"], duplicate_members))

    # ── STEP 1c — PERSIST what has already happened (W5). A fault between
    #    the retire and the carry must not lose the retire record. The
    #    write happens ONLY when this run actually retired something —
    #    otherwise an empty disclosure would OVERWRITE the last
    #    substantive one (the D-XR-18 failure).
    if (
        disclosure["rooms_retired"]
        or disclosure["duplicate_system_rooms_retired"]
    ):
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)

    #    A per-room entry index, so the carry below can fill member_count
    #    for BOTH the rooms retired by this run and the rooms already closed
    #    (D11) — the disclosure scales to N rooms.
    #    ⚠️ REVISION 5 (N3) — the DUPLICATES are in the per-room entry index too,
    #    so their member_count is filled by the same carry step as every other
    #    room (the earlier index excluded them ⇒ the duplicate's count could
    #    never be filled and the hard-coded 0 was final).
    room_entries = {
        entry["room_id"]: entry
        for entry in disclosure["rooms_retired"] + disclosure["rooms_already_closed"]
        + disclosure["duplicate_system_rooms_retired"]
    }

    # ── STEP 2 — ensure the global room exists (the members need a
    # target before they can be carried). The lookup inside
    # _ensure_global_system_room is the SCOPE-KEYED one (D-XR-15).
    global_room = await _ensure_global_system_room(room_service)
    if global_room is None:
        await _persist_reconcile_disclosure(manager, instance_id, disclosure)
        return disclosure
    global_id = global_room["room_id"]

    # ── STEP 3 — CARRY the live Ari members, UNDER THE PER-ROOM LOCK
    # (D3). The members already in the global room are skipped
    # (idempotent re-run / a previously interrupted reconcile).
    # ⚠️ REVISION 5 (N3) — the carry covers EVERY legacy room AND every retired
    # DUPLICATE's members (read BEFORE the duplicate's retire in STEP 1b).
    # A duplicate that held live Aris would otherwise be retired with its
    # members silently dropped. The duplicate's members are pre-loaded
    # (None = read them here).
    carry_sources: list[tuple[str, list[dict[str, Any]] | None]] = [
        (room["room_id"], None) for room in legacy
    ] + list(duplicate_member_sources)
    room_lock = await room_service.get_room_lock(global_id)
    async with room_lock:
        carried_rows = await _asyncio.to_thread(
            repo.list_active_member_rows, global_id
        )
        already = {row["instance_id"] for row in carried_rows}
        existing_names = {
            row["member_name"] for row in carried_rows if row.get("member_name")
        }

        for room_id, preloaded_members in carry_sources:
            # ── W5 — the ROOM-LEVEL read is inside its own try. A fault
            #    here is attributed to the ROOM (not to a member) and the
            #    loop CONTINUES with the next room.
            try:
                members = (
                    preloaded_members
                    if preloaded_members is not None
                    else await _asyncio.to_thread(
                        repo.list_active_member_rows, room_id
                    )
                )
            except Exception as exc:  # noqa: BLE001 — the ROOM is isolated
                disclosure["carry_failures"].append(
                    {
                        "room_id": room_id,
                        "instance_id": None,
                        "reason": type(exc).__name__,
                    }
                )
                continue
            entry = room_entries.get(room_id)
            if entry is not None:
                entry["member_count"] = len(members)
            # ── W1 — the ARI TEST reads the INSTANCE row's agent_id, in
            #    ONE batched query per room. The membership row's
            #    agent_id is NOT evidence: the legacy materializer
            #    HARD-CODED owner_agent_id="ari" on the owner row.
            instance_agent_ids = await _asyncio.to_thread(
                _instance_agent_ids_for_rooms,
                repo,
                [m["instance_id"] for m in members],
            )
            for member in members:
                member_iid = member["instance_id"]
                membership_agent_id = member.get("agent_id")
                instance_agent_id = instance_agent_ids.get(member_iid)
                if instance_agent_id is None:
                    # The INSTANCE row is GONE (Instance.agent_id is NOT
                    # NULL, so a present row always yields a string).
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "missing-instance-row"}
                    )
                    continue
                if instance_agent_id != "ari":
                    if membership_agent_id == "ari":
                        # ── W1's OWN skip reason: the membership row
                        #    CLAIMS 'ari' but the INSTANCE row is not an
                        #    Ari (the legacy materializer hard-coded it).
                        #    Disclosed separately — it is neither
                        #    "non-Ari" nor "unidentified".
                        disclosure["membership_agent_id_mismatch"].append(
                            {
                                "instance_id": member_iid,
                                "room_id": room_id,
                                "membership_agent_id": membership_agent_id,
                                "instance_agent_id": instance_agent_id,
                            }
                        )
                    elif membership_agent_id is None:
                        # ── UNIDENTIFIED — the membership row carries NO
                        #    agent id at all. It is NOT a "non-Ari" member:
                        #    the global room admits Ari only, and an
                        #    unidentified member is neither provably an
                        #    Ari nor provably a non-Ari. Its OWN reason
                        #    (T3.4's disclosure table).
                        disclosure["unidentified_members_left"].append(
                            {"instance_id": member_iid, "room_id": room_id}
                        )
                    else:
                        disclosure["non_ari_members_left"].append(
                            {"instance_id": member_iid, "room_id": room_id}
                        )
                    continue
                if member_iid in already:
                    continue
                try:
                    status = await _asyncio.to_thread(
                        _instance_status_for_rooms, repo, member_iid
                    )
                except Exception as exc:  # noqa: BLE001 — isolated
                    disclosure["carry_failures"].append(
                        {
                            "room_id": room_id,
                            "instance_id": member_iid,
                            "reason": type(exc).__name__,
                        }
                    )
                    continue
                if status is None:
                    # MISSING ROW and TERMINAL are DISTINCT reasons.
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "missing-instance-row"}
                    )
                    continue
                if status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "terminal-instance"}
                    )
                    continue
                try:
                    member_name = await _asyncio.to_thread(
                        _join_member_sync,
                        room_service,
                        global_id,
                        member_iid,
                        short_id_member_name(member_iid, existing_names),
                        instance_agent_id,
                    )
                except Exception as exc:  # noqa: BLE001 — isolated
                    # PER-MEMBER FAULT ISOLATION (D-XR-18): one failure
                    # must not abort the whole reconcile.
                    disclosure["carry_failures"].append(
                        {
                            "room_id": room_id,
                            "instance_id": member_iid,
                            "reason": type(exc).__name__,
                        }
                    )
                    continue
                existing_names.add(member_name)
                already.add(member_iid)
                disclosure["members_carried"].append(
                    {
                        "instance_id": member_iid,
                        "member_name": member_name,
                        "from_room": room_id,
                    }
                )

    # ── STEP 4 — RE-ATTEMPT the guarded index creation (D2 (v) /
    # D-XR-14 (v)), GATED ON "the index is absent" (C5). The legacy rows
    # are retired by now, so the index lands. Fail-soft by construction
    # (Phase 2's helper), and the helper itself is a SYNC DB call ⇒ it
    # runs in asyncio.to_thread (Phase 2's T2.9d).
    # ⚠️ REVISION 5 (N2) — the PRESENCE PROBE is a SYNCHRONOUS DB CALL
    # (sqlalchemy.inspect(engine).get_indexes("chatrooms")) and was
    # running UNWRAPPED on the event loop, under a docstring that
    # promises every repository call goes through asyncio.to_thread.
    # It is now wrapped, and the process-local flag is consulted FIRST
    # so the steady state costs NO probe at all (the free-steady-state
    # claim in the helper list below is TRUE only because of this
    # short-circuit).
    if not _SYSTEM_INDEX_CREATED and not await _asyncio.to_thread(
        _system_room_index_present, room_service._repo._engine
    ):
        result = await _reattempt_system_room_index(manager)
        if isinstance(result, dict) and result.get("created"):
            _mark_system_room_index_created()

    # ── STEP 5 — the disclosure's no_op flag (C3): "nothing retired AND
    # nothing carried AND no carry failures this run". A run that did
    # NOTHING is a no-op even when the database still holds retired
    # legacy rows — that is the steady state.
    disclosure["no_op"] = (
        not disclosure["rooms_retired"]
        and not disclosure["duplicate_system_rooms_retired"]
        and not disclosure["members_carried"]
        and not disclosure["carry_failures"]
    )

    # ── STEP 6 — PERSIST the disclosure (durable, D-XR-18). A no-op run
    # writes NOTHING (the persist helper returns early) ⇒ the LAST
    # SUBSTANTIVE disclosure survives.
    await _persist_reconcile_disclosure(manager, instance_id, disclosure)
    return disclosure


def resolve_working_tags_enabled() -> bool:
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        "ENSEMBLE_ROOM_WORKING_TAGS_ENABLED",
        disable_values=frozenset({"0", "false", "no", "off", "disabled"}),
    )


def resolve_auto_join_enabled() -> bool:
    """THE AUTO-JOIN SWITCH (the narrow one) — the historical public name.

    ALIAS (one behaviour, two names): the substrate's leaf
    ``daemon.services.room_feature.resolve_room_auto_join_enabled``
    owns the switch's SPELLING (the variable name + the disable set);
    this module owns the CALL SITES. The public name keeps working
    unchanged for every existing caller — and it can never drift from
    the leaf, because it IS the leaf's function.

    Read at CALL TIME (an in-process value applies on the very next
    call; an env-FILE edit needs a daemon restart because the process
    environment is fixed at process start).

    Failure modes: none — the helper never raises.
    """
    return resolve_room_auto_join_enabled()


def short_id_member_name(instance_id: str, existing_member_names: set[str]) -> str:
    hexid = str(instance_id).replace("-", "").lower()
    for length in (8, 12, 16):
        prefix = hexid[:length]
        if prefix not in existing_member_names:
            return prefix
    return hexid[:16]


def _resolve_ari_agent_id(
    manager: Any, instance_id: str, agent_id: str
) -> str | None:
    """THE AGENT-ID RESOLUTION LADDER (the nest-room plan's M-11).

    THE PROBLEM: the auto-join gate compared the RAW spawn argument
    against ``ARI_ROOM_JOIN_AGENT_IDS`` (``{"ari"}``), so a spawn spelled
    ``agents/ari`` / ``./agents/ari`` / an absolute agent dir NEVER
    joined the default channel — the same agent, spelled differently,
    silently got no seat.

    THE LADDER (three steps, in order — the first hit wins):

    1. THE REGISTRY — ``get_registry().resolve_to_id(agent_id) or
       agent_id`` (the EXACT pattern ``daemon/manager.py:13198`` uses):
       ``resolve_to_id`` maps ``agents/ari`` / ``./agents/ari`` / an
       absolute agent dir to the canonical id and returns ``None`` for
       an unknown spelling (the raw id is then the candidate);
    2. THE CANDIDATE ITSELF — if the resolved id is an Ari, it IS the
       answer;
    3. THE INSTANCE ROW — a SEPARATE row read (never a variant of
       step 1) of the spawn's OWN instance row: its ``agent_id`` is the
       last resort (the row is the authority — a claim is not).

    THE RESOLVED ID IS THE ONE HANDED TO THE MEMBERSHIP WRITE, so the
    seat's ``agent_id`` column carries the CANONICAL spelling.

    FAIL-CLOSED: an id that resolves to nothing Ari-ish returns
    ``None`` ⇒ NO join (never a wrong join). Never raises.
    """
    candidate = str(agent_id or "")
    try:
        from daemon.registry import get_registry

        resolved = get_registry().resolve_to_id(candidate) or candidate
    except Exception as exc:  # noqa: BLE001 — fail closed (no join)
        logger.warning(
            "ari-room auto-join agent-id resolution failed instance=%s "
            "reason=%s",
            instance_id,
            type(exc).__name__,
        )
        resolved = candidate
    if resolved in ARI_ROOM_JOIN_AGENT_IDS:
        return resolved
    # STEP 3 — the instance ROW's own agent id (a separate read).
    try:
        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is None:
            return None
        row = instance_repo.get(instance_id)
        row_agent_id = str(getattr(row, "agent_id", None) or "")
    except Exception as exc:  # noqa: BLE001 — fail closed (no join)
        logger.warning(
            "ari-room auto-join instance-row read failed instance=%s "
            "reason=%s",
            instance_id,
            type(exc).__name__,
        )
        return None
    if row_agent_id in ARI_ROOM_JOIN_AGENT_IDS:
        return row_agent_id
    return None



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
    if not resolve_room_feature_enabled():
        # THE ROOM FEATURE IS OFF (defect D / D-ARR-6): the default
        # channel's machinery is one of the room-shaped surfaces the
        # switch stops (design §2.10). Read at CALL TIME.
        return None
    # THE AGENT-ID RESOLUTION LADDER (the nest-room plan's M-11): the
    # gate resolves the id FIRST (the registry → the raw id → the
    # instance row) so a spawn spelled ``agents/ari`` joins like any
    # other Ari. Fail-closed: an unresolvable id ⇒ NO join.
    resolved_agent_id = _resolve_ari_agent_id(manager, instance_id, agent_id)
    if resolved_agent_id is None:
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

    room_id: str | None = None
    path1_exc: BaseException | None = None
    # PATH 1: resolve/materialize under the ONE global lock
    try:
        lock = await room_service.get_room_lock(SYSTEM_ROOM_LOCK_KEY)
        async with lock:
            # SYSTEM-LEVEL COMMISSION #2 §4 — the legacy reconcile runs
            # FIRST, under the same global lock, so the per-tree rooms
            # are retired and their live Ari members carried BEFORE the
            # global room is resolved. It is idempotent: after the first
            # run it finds nothing to do.
            try:
                disclosure = await _reconcile_legacy_per_tree_ari_rooms(
                    room_service, manager, instance_id
                )
            except Exception as exc:
                logger.warning(
                    "ari-room legacy reconcile failed reason=%s instance=%s",
                    type(exc).__name__,
                    instance_id,
                )
            else:
                if disclosure.get("rooms_retired") or disclosure.get("members_carried"):
                    logger.info(
                        "ari-room legacy reconcile retired=%d carried=%d skipped=%d non_ari_left=%d",
                        len(disclosure.get("rooms_retired", [])),
                        len(disclosure.get("members_carried", [])),
                        len(disclosure.get("members_skipped", [])),
                        len(disclosure.get("non_ari_members_left", [])),
                    )
            try:
                room = await _ensure_global_system_room(room_service)
            except Exception as exc:
                # An UNREADABLE room is not an ABSENT room — re-raise so
                # the outer handler stamps + skips instead of falling
                # through to create_room (which could materialise a
                # SECOND system_kind='ari_room' row for one database).
                path1_exc = exc
                raise
            if room is not None:
                room_id = room.get("room_id") if isinstance(room, dict) else None
                logger.info(
                    "ari-room auto-join outcome=resolved reason=global-room room=%s tree=%s instance=%s",
                    room_id,
                    tree_root,
                    instance_id,
                )
    except Exception as exc:
        path1_exc = exc
        room_id = None

    if not room_id:
        _stamp_skip_reason = type(path1_exc).__name__ if path1_exc is not None else "Exception"
        await _asyncio.to_thread(_stamp_skip, manager, instance_id, _stamp_skip_reason)
        logger.warning(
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
            # validate — the RESOLVED agent id (the canonical spelling)
            # rides the admission predicate, so the default channel's
            # cross-tree waiver applies to a spawn spelled ``agents/ari``.
            await room_service.validate_room_join(
                room_id=room_id,
                joiner_tree_root=tree_root,
                agent_id=resolved_agent_id,
            )
            # join in session — OFF-LOOP (the module's own rule: every
            # DB touch runs in asyncio.to_thread; the sync helper opens
            # the session, joins, commits and reads the final name).
            final_name = await _asyncio.to_thread(
                _join_member_sync,
                room_service,
                room_id,
                instance_id,
                short_id,
                resolved_agent_id,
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
        logger.info(
            "ari-room auto-join outcome=joined reason=joined room=%s tree=%s instance=%s",
            room_id,
            tree_root,
            instance_id,
        )
        # THE OUTCOME IS STAMPED IN BOTH OUTCOMES: the instance's own
        # metadata carries the JOINED facts (status + room id + the final
        # member name) — the instance can read its own outcome (its
        # metadata is readable by it). The key stays ``ari_room_auto_join``
        # and the payload gains the joined fields. Never fatal.
        await _asyncio.to_thread(
            _stamp_joined, manager, instance_id, room_id, final_name
        )
        return f"room join: room={room_id} member_name='{final_name}' (naming: tier 1 parent-provided)"
    except Exception as exc:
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
    """Reclaim the seats of PROVABLY DEAD members (off-loop).

    The dead predicate lives in the ROOM SUBSTRATE, not here: the
    service's ``list_reclaimable_member_instance_ids`` returns ACTIVE
    non-owner seats whose instance is ``{terminated, error, failed}`` or
    whose instance ROW IS GONE. ``completed`` is deliberately NOT
    reclaimable — it is the between-turns state of a LIVE Ari root
    (``send_message`` revives it), so sweeping it would strip a live Ari
    of its seat on every new Ari auto-join (the seat-loss defect this
    module fixes). This is a SEAT policy, not a revival verdict:
    ``instance_messaging`` revives ALL FOUR terminal statuses
    (``is_terminal_revival``) — the turn-start re-assert backstops a live
    Ari whose seat was reclaimed anyway.

    Per-member leave faults are logged and never abort the sweep (a dead
    member left in place still counts against the cap, so the fault has
    to be visible).

    Args:
        room_service: The async room service facade.
        room_id: The room whose seats are swept.

    Returns:
        The instance ids whose seats were reclaimed (a leave fault does
        not remove an id from the list — the attempt was made).
    """
    ids = await room_service.list_reclaimable_member_instance_ids(room_id=room_id)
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
    return list(ids)


async def _read_caller_instance_row(room_service: Any, instance_id: str) -> Any:
    """Read one instance row through the ROOM repository's ENGINE.

    The manager is deliberately NOT consulted: a caller-side manager can
    be a test double (``MagicMock``), so its attributes prove nothing
    about the instance row. The room service's repository engine IS the
    database the roster is read from, so the row read here is the row
    the seat means.

    NEVER raises — a read fault returns ``None`` (the caller degrades to
    "not an Ari / no re-assert", never to a broken turn).
    """
    import asyncio as _asyncio

    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    def _sync() -> Any:
        repo = SQLModelInstanceRepository(engine=room_service._repo._engine)
        return repo.get(instance_id)

    try:
        return await _asyncio.to_thread(_sync)
    except Exception as exc:  # noqa: BLE001 — never-raise
        logger.warning(
            "ari-room seat: instance row read failed instance=%s reason=%s",
            instance_id,
            type(exc).__name__,
        )
        return None


async def _reassert_ari_system_room_seat(
    instance_id: str,
    manager: Any,
    room_service: Any,
    agent_id: str,
    *,
    caller_row: Any = None,
) -> None:
    """IDEMPOTENT turn-start re-assert of an Ari's seat (NEVER raises).

    Why this exists: the room substrate reclaims seats of members that
    LOOK terminal, and an Ari root sits ``completed`` between turns —
    so an Ari can lose its seat to a sweep (or to an explicit leave) and
    then answer honestly-but-uselessly ``not-a-member`` on every write.
    Re-asserting at TURN START — the one moment the instance is provably
    alive — puts the seat back without waiting for a restart or a spawn.

    Flow (all DB touches off-loop):

    1. take the caller's instance row (passed in by the builder, which
       already read it this turn; a standalone call reads it here). It
       must EXIST; the ``agent_id`` is taken from the ROW, never from
       the caller's claim;
    2. resolve the ONE global Ari room — if it does not exist, RETURN
       (this helper NEVER creates a room, never materialises a second
       one);
    3. resolve the tree root — unresolvable ⇒ RETURN;
    4. ``rejoin_room(..., allow_insert=True)`` (idempotent: an
       already-ACTIVE seat is a no-op; the insert opt-in is the
       INTERNAL re-assert lane — the public auto-join/spawn insertion
       stays where it is);
    5. the DEAD-SEAT RECLAIM runs BEFORE the grant (roster hygiene — the
       provably-dead seats leave the roster; it is NOT a cap remedy:
       the default channel is EXEMPT from the member cap, so the old
       "cap hit ⇒ reclaim ⇒ retry ⇒ evict the stalest idle seat" chain
       could never fire here and was REMOVED as dead code);
    6. any ``RoomJoinError`` (or other exception) is logged and
       swallowed (the never-raise contract).

    Args:
        instance_id: The caller instance.
        manager: The instance manager (kept for the call-site shape —
            deliberately NOT trusted for repository access).
        room_service: The async room service facade.
        agent_id: The caller's agent id (already gated by the caller).
        caller_row: The instance row the caller ALREADY read this turn
            (ONE instance-row read per turn). ``None`` ⇒ read it here.
    """
    import asyncio as _asyncio

    from daemon.repositories.room.membership import (
        RoomJoinError,
    )

    try:
        row = caller_row
        if row is None:
            row = await _read_caller_instance_row(room_service, instance_id)
        if row is None:
            return
        row_agent_id = str(getattr(row, "agent_id", None) or agent_id or "")
        if row_agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
            return
        room = await _asyncio.to_thread(
            room_service._repo.find_active_system_room_by_kind,
            SYSTEM_ROOM_KIND_ARI,
        )
        if not isinstance(room, dict):
            # No global room yet ⇒ materialisation belongs to the
            # auto-join path (it holds the global lock). Never create.
            return
        room_id = room.get("room_id")
        if not room_id:
            return
        from daemon.repositories.instance.repository import (
            SQLModelInstanceRepository,
        )

        def _tree_root() -> str | None:
            repo = SQLModelInstanceRepository(engine=room_service._repo._engine)
            return repo.get_tree_root_id(instance_id)

        tree_root = await _asyncio.to_thread(_tree_root)
        if not tree_root:
            return

        kwargs = {
            "room_id": room_id,
            "instance_id": instance_id,
            "joiner_tree_root": tree_root,
            "agent_id": row_agent_id,
            # INTERNAL re-assert opt-in: this lane re-seats the caller that
            # is provably alive THIS turn (the builder only runs inside its
            # own turn), so an ABSENT membership row is inserted here. The
            # public auto-join / spawn insertion is a separate lane.
            "allow_insert": True,
        }
        try:
            # THE DEAD-SEAT RECLAIM RUNS BEFORE THE GRANT (roster
            # hygiene): the provably-dead seats leave the roster before
            # the caller is seated. It is NOT a cap remedy any more —
            # the default channel is EXEMPT from the member cap (M1 /
            # D-ARR-5), so the old "cap hit ⇒ reclaim ⇒ retry ⇒ evict
            # the stalest idle seat" chain could NO LONGER FIRE here
            # (dead code that claims a remedy that cannot happen is a
            # lie to the next reader). The substrate keeps
            # ``evict_stale_idle_seat`` / ``select_stalest_idle_seat_id``
            # as primitives for the rooms that DO carry the cap.
            try:
                await _reclaim_dead_members(room_service, room_id)
            except Exception as exc:  # noqa: BLE001 — hygiene never blocks
                logger.warning(
                    "ari-room seat re-assert reclaim failed room=%s "
                    "instance=%s reason=%s",
                    room_id,
                    instance_id,
                    type(exc).__name__,
                )
            await room_service.rejoin_room(**kwargs)
        except RoomJoinError as exc:
            logger.warning(
                "ari-room seat re-assert refused room=%s instance=%s reason=%s",
                room_id,
                instance_id,
                type(exc).__name__,
            )
    except Exception as exc:  # noqa: BLE001 — NEVER raises (the contract)
        logger.warning(
            "ari-room seat re-assert failed instance=%s reason=%s",
            instance_id,
            type(exc).__name__,
        )


async def _ari_seat_lost_section(room_service: Any, instance_id: str) -> str | None:
    """The SEAT-LOST ``[TEAM ROOM]`` section (or ``None``).

    Rendered when the caller IS an Ari but holds no ACTIVE seat in the
    ONE global Ari room while that room EXISTS — either its membership
    row is LEFT or there is no row at all. The section says FOUR
    things, because each one changes the agent's next move:

    1. you are NOT an active member — the seat is LOST (and WHY: a LEFT
       row vs no row — an agent holding a LEFT row has history and a
       name waiting, one with no row never joined);
    2. the roster in earlier turns is STALE (it described a seat that is
       gone — do not act on it);
    3. THE RECOVERY VERB — ONE VERB PER BRANCH (defect B-ii /
       D-ARR-3): a LEFT seat is RESTORED by ``room_rejoin`` (omit
       ``room_id``), and a NO-ROW seat is GRANTED by ``room_join``
       (omit ``channel``) — the grant path (M1/M3's primitive). ONE
       verb for both branches was a DEAD END in the no-row branch: the
       rejoin restores an EXISTING seat and never grants one, so the
       agent was told to do something that could not work;
    4. THE DEFAULT CHANNEL IS SILENT — ONE sentence, in both branches:
       nothing in it nudges you (it is not rendered into your turn and
       it never arms a nudge), you read it with ``room_read`` when you
       want it, and an ``@tag`` still reaches you (the @tag lane is the
       one deliberate exception to the silence).

    NEVER raises — a room-store fault yields ``None`` (no block), the
    module's standing degradation rule.
    """
    import asyncio as _asyncio

    try:
        room = await _asyncio.to_thread(
            room_service._repo.find_active_system_room_by_kind,
            SYSTEM_ROOM_KIND_ARI,
        )
        if not isinstance(room, dict):
            return None
        room_id = room.get("room_id")
        if not room_id:
            return None
        member = await _asyncio.to_thread(
            room_service._repo.get_member, room_id, instance_id
        )
        state = ""
        if isinstance(member, dict):
            state = str(member.get("state") or "")
        if state == "active":
            return None
        if not isinstance(member, dict):
            why = (
                "you have NO membership row in this room (you never "
                "joined, or the row was retired)"
            )
            recovery = (
                "Recovery: call room_join — omit channel to target the "
                "default channel (it GRANTS you a seat; you never had "
                "one)."
            )
        else:
            why = (
                "your membership row is "
                f"{state.upper() or 'NOT ACTIVE'} — a non-active row is "
                "not a seat"
            )
            recovery = (
                "Recovery: call room_rejoin — omit room_id to target the "
                "default channel (it restores YOUR seat only; it never "
                "adds anyone else)."
            )
        safe_room_id = escape_for_context_block(str(room_id).replace("\n", " "))
        # The WHOLE why string (the state value is data too) rides the
        # same narrow escape as the room id: & < > can close a fence.
        safe_why = escape_for_context_block(why.replace("\n", " "))
        return (
            "[TEAM ROOM] — SEAT LOST: you are NOT an active member of the "
            "default channel.\n"
            f"room id: {safe_room_id}\n"
            f"why: {safe_why}.\n"
            "The roster you saw in earlier turns is STALE — do not rely on "
            "it, and do not assume a post or @tag will reach anyone.\n"
            f"{recovery}\n"
            + _DEFAULT_CHANNEL_SILENCE_LINE
        )
    except Exception as exc:  # noqa: BLE001 — never-raise
        logger.warning(
            "ari-room seat-lost probe failed instance=%s reason=%s",
            instance_id,
            type(exc).__name__,
        )
        return None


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


def _stamp_joined(
    manager: Any, instance_id: str, room_id: str, member_name: str
) -> None:
    """THE JOINED OUTCOME STAMP — the other half of "both outcomes".

    The auto-join's SKIP was already stamped (``{"status": "skipped",
    "reason": …}``); the JOINED outcome was NOT — so the instance
    itself could never read "did I get my seat?" from its own metadata.
    This stamp carries the joined facts: the status, the room id and the
    FINAL member name (the tier-4 naming registry's answer — the name
    the seat actually carries).

    The metadata KEY stays ``ari_room_auto_join`` (one key, two
    payloads) and the failure mode is the SKIP stamp's: never fatal (a
    stamp fault logs and the join stands).
    """
    try:
        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is None:
            return
        from sqlmodel import Session as _Session

        session = _Session(instance_repo.engine)
        try:
            instance_repo.set_metadata(
                instance_id,
                "ari_room_auto_join",
                {
                    "status": "joined",
                    "room_id": str(room_id or ""),
                    "member_name": str(member_name or ""),
                },
                session=session,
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
    """The FIVE sections of one room's block, BEFORE the budget fit.

    Split out of the renderer so the JOINED builder can size the
    per-room budget across N rooms BEFORE any section is rendered (the
    section-aware fit needs the room count).
    """

    label: str
    own: str
    room_id: str
    guidelines: str
    for_you_header: str
    for_you_body: str
    roster_line: str
    digest_header: str
    digest_body: str


def _member_bit(member: dict[str, Any]) -> str:
    """ONE roster member's rendered bit — name + working tags + owner.

    (Out of the parts factory so the liveness-aware roster renders the
    EXACT member shape the block always rendered.)
    """
    name = member.get("member_name")
    role = member.get("role")
    marker = " (owner)" if role == "owner" else ""
    safe_name = escape_for_context_block(str(name or "").replace("\n", " "))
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
    return f"{safe_name}{tag_suffix}{marker}"


def _member_liveness(
    member: dict[str, Any],
    liveness: dict[str, dict[str, Any]] | None,
) -> str:
    """ONE seat's liveness — the DELIVERY LANE'S classifier, verbatim.

    The block does NOT re-derive the window: the liveness row comes
    from the ONE bulk read (``list_instance_liveness``) and the
    CLASSIFICATION is the foundation's pure ``classify_member`` — the
    same decision the delivery lane makes, so the roster and the
    delivery can never disagree about whether a seat can be woken (one
    truth, one classifier).

    A seat with NO liveness row (no ``instances`` row) reads as
    ``status is None`` → GONE (the fail-closed reading).
    """
    instance_id = str(member.get("instance_id") or "")
    row = (liveness or {}).get(instance_id)
    status = row.get("status") if isinstance(row, dict) else None
    age = row.get("age_seconds") if isinstance(row, dict) else None
    return classify_member(status=status, age_seconds=age)


def _roster_line(
    roster: list[dict[str, Any]],
    liveness: dict[str, dict[str, Any]] | None,
) -> str:
    """The roster line — every seat's REAL state, the gone seats folded.

    THE SHAPE (the truthfulness lane): the seats render GROUPED BY
    LIVENESS — ``live: a, b · sleeping: c · +8 gone``. The state is
    the SAME decision the delivery lane makes (``classify_member``),
    and the GONE seats are COLLAPSED to a count: a roster line that
    names eight dead seats tells a member nothing and costs more
    characters than the FOR-YOU section it feeds.

    Why GROUPS and not a per-member suffix: repeating the state word
    on every member (``sleep-0 (sleeping)``) costs MORE characters
    than the section it is meant to pay for — the grouped shape is
    what keeps the block inside its BEFORE baseline (the size
    invariant). Every seat is still rendered WITH its state: the state
    is the group's.

    The cap (600) and the member-boundary truncation (the "…+N more"
    marker) are unchanged — the gone part and the marker are RESERVED
    inside the cap, so the line never exceeds it.
    """
    order = (LIVENESS_LIVE, LIVENESS_SLEEPING)
    grouped: dict[str, list[str]] = {LIVENESS_LIVE: [], LIVENESS_SLEEPING: []}
    gone = 0
    for member in roster:
        state = _member_liveness(member, liveness)
        if state == LIVENESS_GONE:
            gone += 1
            continue
        grouped.setdefault(state, []).append(_member_bit(member))
    flat = [
        (bit, state) for state in order for bit in grouped.get(state, [])
    ]
    gone_part = f"+{gone} gone" if gone else ""

    def _assemble(kept: list[tuple[str, str]], dropped: int) -> str:
        groups: list[str] = []
        for state in order:
            names = [bit for bit, st in kept if st == state]
            if names:
                groups.append(f"{state}: " + ", ".join(names))
        if gone_part:
            groups.append(gone_part)
        if dropped:
            marker = f"…+{dropped} more"
            named = [i for i, g in enumerate(groups) if not g.startswith("+")]
            if named:
                groups[named[-1]] = groups[named[-1]] + marker
            else:
                groups[-1] = groups[-1] + marker
        if not groups:
            if dropped:
                return f"ROSTER: …+{dropped} more"
            return "ROSTER: (you are alone)"
        return "ROSTER: " + " · ".join(groups)

    kept = list(flat)
    dropped = 0
    line = _assemble(kept, dropped)
    # member-boundary truncation inside 600 — the tail gives way and
    # the "…+N more" marker rides the last NAMED group.
    while len(line) > ROOM_ROSTER_MAX_CHARS and kept:
        kept.pop()
        dropped = len(flat) - len(kept)
        line = _assemble(kept, dropped)
    if len(line) > ROOM_ROSTER_MAX_CHARS:
        # pathological (even the gone part alone does not fit): cut hard
        line = line[: ROOM_ROSTER_MAX_CHARS - 3] + "..."
    return line


def _for_you_section(
    pending_rows: list[dict[str, Any]] | None,
    own_proposal_rows: list[dict[str, Any]] | None,
    cursor: int,
) -> tuple[str, str]:
    """The FOR-YOU section — what is waiting for THIS member.

    THE SHAPE (the truthfulness lane):

    * the HEADER carries the COUNTS — "n routed · m interrupts since
      seq {cursor}" — where ``n`` counts the ROUTED (addressed-only)
      rows and ``m`` the INTERRUPTS (tagged) rows; the cursor is THIS
      member's own (the read/delivered cursor pair — the binding one,
      the max);
    * the BODY carries one line per pending row — "seq {seq} ·
      {author} · {excerpt}" — the excerpt flattened to ONE line and
      bounded;
    * the AUTHOR'S OWN bounce proposals count under the same header (a
      bounce notice is an action the AUTHOR owes, not a shared post) —
      they are ROUTED (a bounce does not interrupt);
    * with nothing pending the section says so — "FOR YOU: nothing
      waiting" — never an EMPTY section.
    """
    rows: list[tuple[int, str, str, bool]] = []
    for row in list(pending_rows or []) + list(own_proposal_rows or []):
        try:
            seq = int(row.get("seq") or 0)
        except (TypeError, ValueError):
            seq = 0
        rows.append(
            (
                seq,
                str(row.get("author_name") or ""),
                str(row.get("text") or ""),
                bool(row.get("is_interrupt")),
            )
        )
    if not rows:
        return ("FOR YOU: nothing waiting", "")
    rows.sort(key=lambda item: item[0])
    routed = sum(1 for item in rows if not item[3])
    interrupts = sum(1 for item in rows if item[3])
    header = (
        f"FOR YOU: {routed} routed · {interrupts} interrupts "
        f"since seq {cursor}"
    )
    shown = rows[-ROOM_FOR_YOU_MAX_ROWS:]
    dropped = len(rows) - len(shown)
    lines: list[str] = []
    for seq, author, text, is_interrupt in shown:
        # A row body is UNTRUSTED free text: the excerpt is flattened to
        # ONE line first (it must never forge block line structure),
        # then bounded, then ESCAPED like every other agent-supplied
        # string in the block.
        excerpt = " ".join(str(text).split())
        if len(excerpt) > ROOM_FOR_YOU_LINE_MAX_CHARS:
            excerpt = excerpt[: ROOM_FOR_YOU_LINE_MAX_CHARS - 3] + "..."
        safe_author = escape_for_context_block(str(author).replace("\n", " "))
        line = (
            f"seq {seq} · {safe_author} · {escape_for_context_block(excerpt)}"
        )
        if is_interrupt:
            # An INTERRUPT row needs the member NOW — the marker rides
            # the END of the line, so the "seq {seq} · {author} ·
            # {excerpt}" shape stays byte-identical in front of it (the
            # header's counts alone cannot say WHICH row is the urgent
            # one).
            line += " (interrupt)"
        lines.append(line)
    if dropped:
        lines.append(f"…+{dropped} more waiting")
    return (header, "\n".join(lines))


def _joined_room_parts(
    *,
    room: dict[str, Any],
    own_name: str,
    roster: list[dict[str, Any]],
    digest_lines: list[str],
    unread: int,
    pending_rows: list[dict[str, Any]] | None = None,
    own_proposal_rows: list[dict[str, Any]] | None = None,
    cursor: int = 0,
    liveness: dict[str, dict[str, Any]] | None = None,
    digest_note: str = "(nothing posted yet)",
) -> _JoinedRoomParts:
    """Collect the FIVE sections of one room's block (pure).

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
    # The room's ID rides the block (D-XR-10): with an OPTIONAL
    # ``room_id`` on the room verbs (D-XR-9), the agent needs the
    # concrete id to use the EXPLICIT path. Escaped exactly like every
    # other block string (the same discipline as the label above).
    room_id = escape_for_context_block(
        str(room.get("room_id") or "").replace("\n", " ")
    )
    # The roster — with each seat's REAL liveness (the delivery lane's
    # classifier) and the GONE seats collapsed to a count. The roster's
    # 600-char cap and its member-boundary truncation live in the
    # helper.
    roster_line = _roster_line(roster, liveness)
    # The FOR-YOU section — what is waiting for THIS member (the
    # durable pending projection + the author's own bounce proposals).
    for_you_header, for_you_body = _for_you_section(
        pending_rows, own_proposal_rows, cursor
    )
    digest_header = f"RECENT (last {len(digest_lines)} · unread {unread}):"
    digest_body = "\n".join(digest_lines) if digest_lines else digest_note
    return _JoinedRoomParts(
        label=room_label,
        own=own_label,
        room_id=room_id,
        guidelines=ROOM_GUIDELINES_TEXT,
        for_you_header=for_you_header,
        for_you_body=for_you_body,
        roster_line=roster_line,
        digest_header=digest_header,
        digest_body=digest_body,
    )


def _render_joined_room_block(parts: _JoinedRoomParts, budget: int) -> str:
    """Render one room's block WITHIN ``budget`` chars.

    The SECTION-AWARE fit (A-P5-17 — the B-1 fix). The FIVE sections
    (the own-name banner / the guidelines / the FOR-YOU section / the
    digest / the roster) are NEVER dropped: an oversized input degrades
    the CONTENT, never the STRUCTURE. The elastic content shrinks in a
    FIXED order — the digest body FIRST (the design's "digest ≤2000
    soft"), then the room label — while the guidelines, the roster,
    the FOR-YOU section and the own name NEVER shrink. (The B-1 defect:
    a blind whole-body slice dropped the ROSTER, then the guidelines,
    leaving the member with a banner and nothing else.)

    THE FOR-YOU SECTION IS RESERVED FIRST (the truthfulness lane): its
    content is charged to the budget BEFORE the elastic digest body
    takes what is left — so when the FOR-YOU section needs room, the
    DIGEST shrinks first (never a section is dropped).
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
    # The block's LINES — the FOR-YOU body rides only when it carries
    # rows (an empty body must not leave a blank line behind).
    lines = [
        f'[TEAM ROOM] "{label}" — your name in this room: {parts.own}',
        f"room id: {parts.room_id}",
        parts.guidelines,
        parts.for_you_header,
    ]
    if parts.for_you_body:
        lines.append(parts.for_you_body)
    lines.append(parts.digest_header)
    lines.append(digest_body)
    lines.append(parts.roster_line)
    # The MANDATORY content: the banner's fixed parts + the own name +
    # the room id + the guidelines + the FOR-YOU section + the roster +
    # the digest's marker line. The elastic content (the label + the
    # digest body) takes what is left.
    fixed = (
        len('[TEAM ROOM] "')
        + len('" — ')
        + len("your name in this room: ")
        + len(parts.own)
        + len("room id: ")
        + len(parts.room_id)
        + len(parts.guidelines)
        + len(parts.for_you_header)
        + (len(parts.for_you_body) if parts.for_you_body else 0)
        + len(parts.roster_line)
        + len(parts.digest_header)
        + (len(lines) - 1)  # the structural newlines of the block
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
    lines[0] = f'[TEAM ROOM] "{label}" — your name in this room: {parts.own}'
    lines[-2] = digest_body
    return "\n".join(lines)


async def build_joined_room_context_message(
    instance_id: str,
    manager: Any,
) -> HumanMessage | None:
    """Build the JOINED-ROOM block for one instance (or ``None``).

    ``None`` when the instance is not an ACTIVE member of any room (the
    common case — most instances never join a room), when the room
    substrate is not wired on this daemon, or when THE ROOM FEATURE IS
    OFF (``ENSEMBLE_ROOM_FEATURE_ENABLED`` — the "room feature off"
    switch, read at CALL TIME): with the feature off there is NO block
    at all (the switch stops the automatic surfaces; it never narrows a
    tool grant).

    THE DEFAULT CHANNEL IS SILENT (defect A / D-ARR-11, design §2.2):
    the per-room loop SKIPS the default channel — no digest, no FOR-YOU,
    no roster, no guidelines, no budget share. The suppression lives in
    the DELIVERY PATH (a server-side predicate over the room identity),
    never in a prompt sentence. The SEAT-LOST section still renders (it
    is about the SEAT, not about the messages).

    The stable id ``joined_room:{instance_id}`` makes ``add_messages``
    SUPERSEDE the previous block in place: exactly ONE joined-room
    block per instance, refreshed every turn (the digest is never
    stale, and the block never accumulates).
    """
    room_service = getattr(manager, "_room_chat_service", None)
    if room_service is None:
        return None
    # THE ROOM FEATURE SWITCH (defect D / D-ARR-6): with the feature
    # OFF there is no block — and no seat re-assert (the re-assert is
    # one of the room-shaped surfaces the switch stops). ONE check, at
    # the top, before any DB work; read at CALL TIME (an in-process
    # value applies on the very next call).
    if not resolve_room_feature_enabled():
        return None

    # ── the CALLER's identity (from the instance ROW — never a claim) ──
    caller_row = await _read_caller_instance_row(room_service, instance_id)
    caller_agent_id = (
        str(getattr(caller_row, "agent_id", None) or "")
        if caller_row is not None
        else ""
    )
    caller_is_ari = caller_agent_id in ARI_ROOM_JOIN_AGENT_IDS

    # ── the TURN-START seat re-assert (idempotent, Ari only) ──────────
    # An Ari root spends its between-turns life ``completed``; the room
    # substrate's reclaim sweep therefore used to take its seat away and
    # the NEXT turn started with a stale roster and a dead seat. Re-assert
    # BEFORE anything is read, so every block below describes the room as
    # it is NOW. Never raises; a room-store fault degrades to "no
    # re-assert" (the roster read below then decides the block).
    if caller_is_ari and resolve_auto_join_enabled():
        await _reassert_ari_system_room_seat(
            instance_id,
            manager,
            room_service,
            caller_agent_id,
            caller_row=caller_row,
        )

    # ── the SEAT-LOST signal (Ari callers only) ───────────────────────
    # Read AFTER the re-assert attempt and BEFORE the roster read: if the
    # re-assert restored the seat, the membership row is ACTIVE here and
    # no section is emitted — and the two reads can never disagree (a
    # seat-lost section alongside an Ari-room roster that shows the
    # caller as a member would be a lie in one direction or the other).
    # The condition is "the global Ari room EXISTS and the caller holds
    # no ACTIVE seat in it" — the roster in earlier turns then described
    # a seat that is gone, which is exactly what the agent must be told.
    # A room-store fault yields None (no section, no block).
    seat_lost_section: str | None = None
    if caller_is_ari:
        seat_lost_section = await _ari_seat_lost_section(room_service, instance_id)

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
    if not memberships and not caller_is_ari:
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
            room_system_kind = room.get("system_kind")
            if (
                room_system_kind is not None
                and str(room.get("state") or "") != "active"
            ):
                # SYSTEM-LEVEL COMMISSION #2 (D6 / D-XR-17 / R-W6):
                # a RETIRED legacy SYSTEM room never surfaces in a
                # live view (the block, the roster, the digest). The
                # membership rows stay ACTIVE (history, Q-XR-5); the
                # VIEW is filtered. ⚠️ R-W6: the filter is SCOPED to
                # the SYSTEM rooms — a NORMAL closed room keeps
                # TODAY's behaviour (it is still rendered).
                continue
            if is_default_channel(room):
                # THE DEFAULT CHANNEL IS SILENT (defect A / D-ARR-11,
                # design §2.2): the per-turn block NEVER renders it —
                # no digest, no FOR-YOU, no roster, no guidelines, no
                # budget share. The suppression is a SERVER-SIDE
                # predicate over the room identity (the ONE predicate
                # — ``is_default_channel``), never a prompt sentence.
                # A LEGACY per-tree ``ari_room`` row is NOT the default
                # channel (the scope key is what makes it invisible),
                # so it stays filtered exactly as the branch above
                # filters it.
                continue
            roster = await room_service.list_members(
                room_id, caller_instance_id=instance_id, active_only=True,
                include_working_tags=resolve_working_tags_enabled(),
            )
            # The unread count WITHOUT the member's OWN posts (the
            # truthfulness lane): a member must never see their own
            # post as unread work.
            unread = await room_service.unread_count_excluding_self(
                room_id, instance_id=instance_id
            )
            # The digest is the LAST N rows — read them by the room's
            # denormalized ``message_count`` (bumped in the SAME
            # transaction as every append, so it IS the latest seq:
            # one append = one row = one seq). The counter is what the
            # digest reads instead of a COUNT(*) over the log (the
            # denormalized-counter discipline).
            message_count = int(room.get("message_count") or 0)
            # The window carries a BOUNDED lookback on top of the last
            # N rows: a ``task_proposal`` row is NOT shared (it belongs
            # to its author), so the window reads deep enough to
            # backfill the shared slot it would have taken.
            window_size = ROOM_DIGEST_LAST_N + ROOM_DIGEST_PROPOSAL_LOOKBACK
            window_from = max(message_count - window_size, 0)
            window = await room_service.read_messages(
                room_id,
                caller_instance_id=instance_id,
                after_seq=window_from,
                limit=window_size,
            )
            # THIS member's own cursor pair (the read/delivered pair).
            # The BINDING cursor is the max of the two: a row above it
            # is unread for this member.
            own_row = next(
                (
                    m
                    for m in roster
                    if str(m.get("instance_id") or "") == str(instance_id)
                ),
                None,
            )
            binding_cursor = 0
            if own_row is not None:
                binding_cursor = max(
                    int(own_row.get("last_read_seq") or 0),
                    int(own_row.get("last_delivered_seq") or 0),
                )
            # The DURABLE "waiting for me" projection — ONE bounded read
            # (the newest rows win), never one query per member.
            pending_rows = await room_service.derive_pending_for_member(
                room_id,
                instance_id=instance_id,
                member_name=own_name,
                limit=ROOM_FOR_YOU_QUERY_LIMIT,
            )
            # The AUTHOR's own bounce proposals — a bounded scan of the
            # room's newest rows, filtered to the proposals this member
            # authored (a bounce notice is an action the AUTHOR owes, so
            # it counts under the author's FOR YOU, not in the shared
            # digest).
            scan_from = max(
                binding_cursor, message_count - ROOM_PROPOSAL_SCAN_LIMIT
            )
            scan = await room_service.read_messages(
                room_id,
                caller_instance_id=instance_id,
                after_seq=scan_from,
                limit=ROOM_PROPOSAL_SCAN_LIMIT,
            )
            # A DECIDED proposal is NOT waiting (invariant I4): the
            # decision rows ride the SAME scan window — a decision is
            # appended AFTER the proposal it answers, so a proposal in
            # the scan always has its decision (if any) in it too — and
            # each one back-links its proposal via ``source_message_id``.
            # Collect the decided proposal ids FIRST, then exclude those
            # proposals below: the exclusion happens BEFORE the section
            # renders, so a decided bounce leaves BOTH the FOR-YOU lines
            # AND the header's counts (a decided bounce must not inflate
            # "n routed").
            decided_ids = {
                int(m.get("source_message_id") or 0)
                for m in scan
                if str(m.get("kind") or "") == ROOM_TASK_DECISION_KIND
            }
            own_proposals = [
                m
                for m in scan
                if str(m.get("kind") or "") == ROOM_TASK_PROPOSAL_KIND
                and str(m.get("author_instance_id") or "") == str(instance_id)
                and int(m.get("seq") or 0) > binding_cursor
                and int(m.get("id") or 0) not in decided_ids
            ]
            # The roster's liveness — ONE BULK read for the whole roster
            # (never one query per member).
            liveness = await room_service.list_instance_liveness(
                [
                    str(m.get("instance_id"))
                    for m in roster
                    if m.get("instance_id")
                ]
            )
        except Exception as exc:  # noqa: BLE001 — never-raise, per-room isolation
            logger.warning(
                "[ContextMessages] joined-room read failed for room "
                f"{room_id}: {exc} — room skipped"
            )
            continue
        # The SHARED digest: a bounce-proposal row is NOT shared — it
        # belongs to its author — so it never occupies a RECENT slot.
        shared = [
            m
            for m in window
            if str(m.get("kind") or "") != ROOM_TASK_PROPOSAL_KIND
        ]
        recent = shared[-ROOM_DIGEST_LAST_N:]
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
        # The digest's empty note — a room whose newest rows are ALL
        # bounce proposals has posts, but no SHARED post.
        digest_note = (
            "(no shared posts yet)"
            if not digest_lines and window
            else "(nothing posted yet)"
        )
        sections.append(
            _joined_room_parts(
                room=room,
                own_name=own_name,
                roster=roster,
                digest_lines=digest_lines,
                unread=int(unread or 0),
                pending_rows=pending_rows,
                own_proposal_rows=own_proposals,
                cursor=binding_cursor,
                liveness=liveness,
                digest_note=digest_note,
            )
        )

    if not sections and seat_lost_section is None:
        return None
    # The SECTION-AWARE budget across the rooms (A-P5-17): the joined
    # body's 4000 chars are split into a per-room share BEFORE any
    # section is rendered, so no room's block is ever cut mid-way (the
    # B-1 defect: the blind whole-body slice dropped the last room's
    # roster, its guidelines and its digest ENTIRELY). The seat-lost
    # section is SHORT and rides on top of the per-room shares (it is
    # never counted as a room — it carries no digest to fit).
    separator = "\n\n"
    room_count = len(sections)
    rendered: list[str] = []
    if room_count:
        per_room_budget = max(
            (
                ROOM_BLOCK_MAX_CHARS
                - _ROOM_BLOCK_WRAPPER_CHARS
                - len(separator) * (room_count - 1)
            )
            // room_count,
            0,
        )
        rendered.extend(
            _render_joined_room_block(section, per_room_budget)
            for section in sections
        )
    if seat_lost_section is not None:
        # The seat-lost section renders LAST: the rooms the caller IS in
        # keep their orientation content, and the lost Ari seat is
        # reported as the closing, actionable fact.
        rendered.append(seat_lost_section)
    body = separator.join(rendered)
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
    "ROOM_FOR_YOU_QUERY_LIMIT",
    "ROOM_FOR_YOU_MAX_ROWS",
    "ROOM_FOR_YOU_LINE_MAX_CHARS",
    "ROOM_PROPOSAL_SCAN_LIMIT",
    "ROOM_DIGEST_PROPOSAL_LOOKBACK",
    "ROOM_TASK_PROPOSAL_KIND",
    "ROOM_TASK_DECISION_KIND",
    "build_joined_room_context_message",
    "ARI_ROOM_NAME",
    "SYSTEM_ROOM_KIND_ARI",
    "SYSTEM_ROOM_TREE_SCOPE_ID",
    "SYSTEM_ROOM_LOCK_KEY",
    "ARI_ROOM_JOIN_AGENT_IDS",
    "resolve_working_tags_enabled",
    "resolve_auto_join_enabled",
    "short_id_member_name",
    "maybe_auto_join_tree_room",
]
