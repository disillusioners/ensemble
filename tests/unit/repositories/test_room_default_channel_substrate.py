"""The default channel's SUBSTRATE — the Ari-room rebuild's foundation.

The pins for the substrate the whole rebuild stands on (design
``.agents/shared/planning/ari-room-rebuild/design.md`` §2.4/§2.6/§2.7,
decision ledger D-ARR-1/2/5):

* the MEMBER-CAP EXEMPTION for the default channel (defect C) — a
  20th seat is ADMITTED there, while a TOPIC room still refuses its
  16th ACTIVE seat with the SAME typed error and the SAME message;
* the GRANT primitive (defect B-i) — the three states (insert /
  restore / no-op), the audit marker on the durable Event, and the
  fail-closed eligibility guards (no instance row, a non-Ari row);
* the NUDGE-SNAPSHOT correction (defect A) — the default channel is
  EXCLUDED from the scan, the member's OWN posts never count as
  unread, ``max_seq`` is the max over OTHER-authored rows, and
  ``unread_authors`` names WHO;
* the AUTHOR-CURSOR ADVANCE on a self-post — "you have read what you
  wrote";
* the ONE-PREDICATE pin — the SQL-side exclusion AGREES with
  :func:`is_global_system_room` in BOTH directions (a global system
  room is excluded; a legacy per-tree ``ari_room`` row is NOT the
  default channel);
* the SEAT-INVENTORY census — the seats and the Ari census;
* the room-feature LEAF — the two switches read at CALL TIME, and the
  substrate's auto-join resolver agreeing with the service layer's
  public name (two names, ONE behaviour).

EVERY assertion is mutation-meaningful: the docstring of each test
names the mutant it kills (M2/M3/M4/M5/M6/M7 — the lane's named
mutant list).

Real file-backed SQLite (``tmp_path`` + the house per-connection
PRAGMAs), NOT ``StaticPool``/``:memory:`` — the P1/P2 room-matrix
harness (``tests/helpers/room_harness.py``).
"""

from __future__ import annotations

import json
import uuid
from typing import Iterator

import pytest
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401 — register event
import daemon.repositories.instance.models  # noqa: F401 — register instances
from daemon.repositories.event.models import Event, EventKind
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import (
    RoomGrantNotEligibleError,
    RoomJoinError,
    RoomJoinMemberCapError,
    RoomRepository,
    validate_room_join,
)
from daemon.repositories.room.models import (
    ARI_ROOM_JOIN_AGENT_IDS,
    DEFAULT_CHANNEL_NAME,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
    default_channel_sql_exclusion,
    is_global_system_room,
)
from daemon.services import room_feature
from tests.helpers.room_harness import (
    join_member,
    make_room,
    make_room_engine,
)


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_default_channel_substrate.db")
    yield eng
    eng.dispose()


@pytest.fixture
def repo(engine: Engine) -> RoomRepository:
    return RoomRepository(engine)


def _seed(
    engine: Engine,
    instance_id: str,
    *,
    agent_id: str = "ari",
    status: str = "idle",
) -> str:
    """Insert one Instance row (the agent id is the caller's choice)."""
    with Session(engine) as s:
        s.add(
            Instance(
                instance_id=instance_id,
                agent_id=agent_id,
                agent_dir=f"/agents/{agent_id}",
                status=status,
            )
        )
        s.commit()
    return instance_id


def _default_channel(repo: RoomRepository) -> str:
    """The ONE global system room (sentinel-scoped ``ari_room``)."""
    return repo.create_room(
        name=DEFAULT_CHANNEL_NAME,
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def _legacy_per_tree_ari_room(engine: Engine, *, state: str = "active") -> str:
    """A LEGACY per-tree ``ari_room`` row — NOT the default channel.

    The partial unique index ``uq_chatrooms_system_kind_active`` allows
    at most ONE ACTIVE row per ``system_kind``, so a legacy row can
    only be seeded as ``closed`` when the default channel exists.
    """
    rid = f"legacy-{uuid.uuid4().hex[:12]}"
    now = "2026-12-27T08:00:00+00:00"
    with Session(engine) as s:
        s.add(
            ChatRoom(
                room_id=rid,
                name=DEFAULT_CHANNEL_NAME,
                tree_root_id="root-1",
                owner_instance_id="root-1",
                state=state,
                closed_at=None if state == "active" else now,
                last_post_at=None,
                message_count=0,
                created_at=now,
                updated_at=now,
                system_kind=SYSTEM_ROOM_KIND_ARI,
            )
        )
        s.commit()
    return rid


def _excluded_by_sql(engine: Engine, room_id: str) -> bool:
    """Is this room EXCLUDED by the SQL-side exclusion fragment?

    Runs the fragment (``default_channel_sql_exclusion``) as a WHERE
    clause over the ``chatrooms`` row — the same spelling the nudge
    scan uses.
    """
    fragment, params = default_channel_sql_exclusion("r")
    stmt = sql_text(
        f"SELECT 1 FROM chatrooms r WHERE r.room_id = :rid AND {fragment}"
    ).bindparams(rid=room_id, **params)
    with Session(engine) as s:
        return s.execute(stmt).first() is None


def _room_join_events(engine: Engine, instance_id: str) -> list[dict]:
    """The durable ``room_join`` Events for one instance (the audit)."""
    with Session(engine) as s:
        rows = s.exec(
            select(Event).where(Event.kind == EventKind.ROOM_JOIN.value)
        ).all()
    out: list[dict] = []
    for row in rows:
        try:
            data = json.loads(row.data)
        except (TypeError, ValueError):
            continue
        if data.get("instance_id") == instance_id:
            out.append(data)
    return out


# ---------------------------------------------------------------------------
# 1. The member-cap exemption (defect C) — kills mutant M5
# ---------------------------------------------------------------------------


def test_the_default_channel_admits_a_seat_past_the_member_cap(
    repo: RoomRepository, engine: Engine
) -> None:
    """M5: the member-cap exemption for the default channel.

    A 20th ACTIVE seat in the default channel is ADMITTED — the cap is
    a per-TREE room economy and the default channel is nest-wide (every
    live Ari is REQUIRED to hold a seat in it). Without the exemption
    this call raises ``RoomJoinMemberCapError``.
    """
    default_room = _default_channel(repo)
    for i in range(20):
        iid = _seed(engine, f"ari-cap-{i}")
        join_member(engine, default_room, iid, f"seat-{i}")

    payload = validate_room_join(
        engine,
        room_id=default_room,
        joiner_tree_root="root-1",
        agent_id="ari",
    )
    assert payload["room_id"] == default_room


def test_a_topic_room_still_refuses_the_sixteenth_active_seat(
    repo: RoomRepository, engine: Engine
) -> None:
    """M5 (the other direction): a TOPIC room keeps the cap.

    The exemption is scoped to the default channel — a topic room at
    ``ROOM_MAX_MEMBERS`` ACTIVE seats is refused with the SAME typed
    error and the SAME message text (the pinned taxonomy is unchanged).
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    # The owner row counts; 15 more reach the cap of 16 ACTIVE seats.
    for i in range(15):
        iid = _seed(engine, f"m-{i}")
        join_member(engine, topic, iid, f"seat-{i}")

    with pytest.raises(RoomJoinMemberCapError) as excinfo:
        validate_room_join(
            engine,
            room_id=topic,
            joiner_tree_root="root-1",
            agent_id="ari",
        )
    assert "ROOM_MAX_MEMBERS=16" in str(excinfo.value)


# ---------------------------------------------------------------------------
# 2. The GRANT primitive (defect B-i) — kills mutants M6/M7
# ---------------------------------------------------------------------------


def test_the_grant_inserts_the_missing_seat_and_audits_it(
    repo: RoomRepository, engine: Engine
) -> None:
    """M6: the grant's INSERT branch.

    An instance that holds NO membership row is granted one, and the
    durable ``room_join`` Event carries ``granted: true`` — the audit
    distinction (a GRANT is not a RESTORE). Without the insert branch
    the caller is refused.
    """
    default_room = _default_channel(repo)
    iid = _seed(engine, "ari-new")

    payload = repo.grant_room_seat(
        room_id=default_room,
        instance_id=iid,
        joiner_tree_root="root-1",
    )
    assert payload["granted"] is True
    assert payload["rejoined"] is False
    assert payload["instance_id"] == iid
    assert payload["state"] == "active"

    with Session(engine) as s:
        row = s.get(ChatRoomMember, (default_room, iid))
        assert row is not None
        assert row.state == "active"

    events = _room_join_events(engine, iid)
    assert len(events) == 1
    assert events[0]["granted"] is True


def test_the_grant_restores_a_left_seat_in_place(
    repo: RoomRepository, engine: Engine
) -> None:
    """M6 (the restore branch): a LEFT seat is reactivated, not re-minted.

    The grant SUBSUMES the rejoin's restore semantics: the name, both
    cursors and the role are kept, ``joined_at`` is refreshed, and the
    payload says ``rejoined`` (a restore) — NOT ``granted`` (the audit
    marker belongs to the insert branch).
    """
    default_room = _default_channel(repo)
    iid = _seed(engine, "ari-left")
    join_member(engine, default_room, iid, "ari-left")
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (default_room, iid))
        row.state = "left"
        row.last_read_seq = 7
        s.commit()

    payload = repo.grant_room_seat(
        room_id=default_room,
        instance_id=iid,
        joiner_tree_root="root-1",
    )
    assert payload["rejoined"] is True
    assert payload["granted"] is False

    with Session(engine) as s:
        row = s.get(ChatRoomMember, (default_room, iid))
        assert row.state == "active"
        assert row.member_name == "ari-left"
        assert row.last_read_seq == 7


def test_the_grant_is_a_no_op_for_an_active_seat(
    repo: RoomRepository, engine: Engine
) -> None:
    """M6 (the no-op branch): an ACTIVE seat is a NO-OP.

    No write and NO event — an idempotent grant must not re-broadcast
    a seat the room already knows about.
    """
    default_room = _default_channel(repo)
    iid = _seed(engine, "ari-active")
    join_member(engine, default_room, iid, "ari-active")

    payload = repo.grant_room_seat(
        room_id=default_room,
        instance_id=iid,
        joiner_tree_root="root-1",
    )
    assert payload["granted"] is False
    assert payload["rejoined"] is False
    assert _room_join_events(engine, iid) == []


def test_the_grant_refuses_an_absent_instance_row(
    repo: RoomRepository, engine: Engine
) -> None:
    """M7 (the eligibility guard): no instance row ⇒ no seat.

    A seat for an instance that does not exist would outlive its
    holder — the refusal is fail-closed and typed
    (``RoomGrantNotEligibleError``, a ``RoomJoinError`` subclass, so
    every existing catch site handles it).
    """
    default_room = _default_channel(repo)

    with pytest.raises(RoomGrantNotEligibleError):
        repo.grant_room_seat(
            room_id=default_room,
            instance_id="ghost-instance",
            joiner_tree_root="root-1",
        )

    with Session(engine) as s:
        rows = s.exec(
            select(ChatRoomMember).where(
                ChatRoomMember.instance_id == "ghost-instance"
            )
        ).all()
    assert rows == []
    assert issubclass(RoomGrantNotEligibleError, RoomJoinError)


def test_the_grant_refuses_a_non_ari_instance_row(
    repo: RoomRepository, engine: Engine
) -> None:
    """M7: the agent-id guard.

    The agent id is read from the INSTANCE ROW, never from a caller's
    claim: a non-Ari instance cannot take a seat in the default
    channel. The guard is fail-closed for every room the grant is
    used on (the Ari channel rule is not a default-channel-only
    courtesy).
    """
    default_room = _default_channel(repo)
    iid = _seed(engine, "not-an-ari", agent_id="leader")

    with pytest.raises(RoomGrantNotEligibleError):
        repo.grant_room_seat(
            room_id=default_room,
            instance_id=iid,
            joiner_tree_root="root-1",
            # A CLAIM of "ari" must not widen the grant.
            agent_id="ari",
        )

    with Session(engine) as s:
        rows = s.exec(
            select(ChatRoomMember).where(ChatRoomMember.instance_id == iid)
        ).all()
    assert rows == []


# ---------------------------------------------------------------------------
# 3. The nudge-snapshot correction (defect A) — kills mutants M2/M3
# ---------------------------------------------------------------------------


def test_the_nudge_scan_excludes_the_default_channel(
    repo: RoomRepository, engine: Engine
) -> None:
    """M2: the default channel is EXCLUDED from the nudge scan.

    Neither nudge arm can fire for it: the todo carrier never mentions
    it and the turn-end completion gate never ends a turn by
    "checking" it. An ordinary (topic) room in the SAME scan is
    untouched — the exclusion is scoped to the default channel.
    """
    default_room = _default_channel(repo)
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    iid = _seed(engine, "ari-1")
    join_member(engine, default_room, iid, "ari-1")
    join_member(engine, topic, iid, "ari-1")
    repo.append_message(
        room_id=default_room,
        author_instance_id="someone-else",
        author_name="someone-else",
        text_body="in the default channel",
    )
    repo.append_message(
        room_id=topic,
        author_instance_id="someone-else",
        author_name="someone-else",
        text_body="in the topic room",
    )

    snapshot = repo.nudge_snapshot_for_instance(iid)
    room_ids = {row["room_id"] for row in snapshot}
    assert default_room not in room_ids
    assert topic in room_ids


def test_the_nudge_unread_ignores_the_members_own_post(
    repo: RoomRepository, engine: Engine
) -> None:
    """M3: the member's OWN posts never count as unread.

    The post is made BEFORE the seat exists (the append's cursor
    advance then matches no row), so the SNAPSHOT's own-post filter is
    what keeps the member's own post out of the unread count — the
    self-echo that burned a turn per post.

    (Without this isolation the append's cursor advance would hide the
    mutant: the member's own post would sit below its own cursor.)
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    iid = _seed(engine, "ari-1")
    repo.append_message(
        room_id=topic,
        author_instance_id=iid,
        author_name="ari-1",
        text_body="my own post",
    )
    join_member(engine, topic, iid, "ari-1")

    snapshot = repo.nudge_snapshot_for_instance(iid)
    assert len(snapshot) == 1
    assert snapshot[0]["unread"] == 0
    assert snapshot[0]["max_seq"] == 0
    assert snapshot[0]["unread_authors"] == []


def test_the_nudge_counts_another_seats_post_and_names_who(
    repo: RoomRepository, engine: Engine
) -> None:
    """M3 (the positive direction): another seat's post DOES count.

    ``unread`` is the count of OTHER seats' unread rows, ``max_seq``
    is their max seq, and ``unread_authors`` names WHO (the distinct
    author names, in seq order).
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    iid = _seed(engine, "ari-1")
    join_member(engine, topic, iid, "ari-1")
    repo.append_message(
        room_id=topic,
        author_instance_id="ari-2",
        author_name="ari-2",
        text_body="theirs",
    )

    snapshot = repo.nudge_snapshot_for_instance(iid)
    assert len(snapshot) == 1
    assert snapshot[0]["unread"] == 1
    assert snapshot[0]["max_seq"] == 1
    assert snapshot[0]["unread_authors"] == ["ari-2"]


def test_the_nudge_max_seq_excludes_the_members_own_row(
    repo: RoomRepository, engine: Engine
) -> None:
    """M3 (the watermark) + M4 (the re-pointed pin): the member's own
    post is the room's highest seq, but the watermark's meaning is
    "new messages since the last nudge", i.e. OTHER seats' messages.

    THE RE-POINTED EXPECTATION (F1): the member's own post does NOT
    swallow the OTHER seat's row. The member posts WITHOUT having
    read ari-2's row ⇒ the author's cursor does NOT advance (the
    caught-up guard) ⇒ ari-2's row stays UNREAD for the member: the
    count is 1 and the WHO list names ari-2. (The old expectation —
    ``unread == 0`` — WAS the defect: an unguarded cursor advance
    marked another seat's row as read for the member who posted.)
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    iid = _seed(engine, "ari-1")
    join_member(engine, topic, iid, "ari-1")
    repo.append_message(
        room_id=topic,
        author_instance_id="ari-2",
        author_name="ari-2",
        text_body="theirs",
    )
    repo.append_message(
        room_id=topic,
        author_instance_id=iid,
        author_name="ari-1",
        text_body="mine",
    )

    snapshot = repo.nudge_snapshot_for_instance(iid)
    assert len(snapshot) == 1
    assert snapshot[0]["max_seq"] == 1  # NOT 2 — the own row never counts
    # The OTHER seat's row is still unread for this member (F1).
    assert snapshot[0]["unread"] == 1
    assert snapshot[0]["unread_authors"] == ["ari-2"]


# ---------------------------------------------------------------------------
# 4. The author-cursor advance (defect A) — kills mutant M4
# ---------------------------------------------------------------------------


def test_the_append_advances_only_the_authors_own_read_cursor(
    repo: RoomRepository, engine: Engine
) -> None:
    """M4: the author's own ``last_read_seq`` advances to the posted seq.

    "You have read what you wrote" — the author's own post is never
    "unread" for them (in the nudge, in the digest, in room_read's
    the two SELF-INCLUSIVE cursor readers - the boot tag re-derivation's candidate set and the
    self-inclusive unread_count (which has NO production caller; `room_read` carries no unread echo).
    ANOTHER member's cursor must NOT move.
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    author = _seed(engine, "ari-1")
    other = _seed(engine, "ari-2")
    join_member(engine, topic, author, "ari-1")
    join_member(engine, topic, other, "ari-2")

    message = repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine",
    )

    with Session(engine) as s:
        author_row = s.get(ChatRoomMember, (topic, author))
        other_row = s.get(ChatRoomMember, (topic, other))
        assert author_row.last_read_seq == message["seq"]
        assert other_row.last_read_seq == 0


def test_the_append_cursor_advance_is_monotonic(
    repo: RoomRepository, engine: Engine
) -> None:
    """M4 (the guard): the advance never DECREASES the cursor.

    The monotonic guard is the statement's WHERE clause — a cursor that
    is already ahead stays ahead.
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    author = _seed(engine, "ari-1")
    join_member(engine, topic, author, "ari-1")
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        row.last_read_seq = 99
        s.commit()

    repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine",
    )
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        assert row.last_read_seq == 99


def test_the_caught_up_author_cursor_advances_to_the_posted_seq(
    repo: RoomRepository, engine: Engine
) -> None:
    """M4 (the caught-up case): the author's cursor DOES advance.

    "You have read what you wrote" stays TRUE when the author was
    already CAUGHT UP (nothing unread below the new seq): the advance
    fires and the author's ``last_read_seq`` EQUALS the posted seq.
    Two legs — the first post (cursor 0 ⇒ seq 1) and the post after a
    READ ACK (the author read the other seat's row ⇒ caught up again
    ⇒ cursor 2 ⇒ seq 3).

    The author has NO self-unread either way: the excluding-self count
    (the digest's surface), the nudge's unread count and the WHO list
    are empty — the SELF-EXCLUSION predicates are what keep an
    author's own post out of "unread", not the cursor advance.
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    author = _seed(engine, "ari-1")
    other = _seed(engine, "ari-2")
    join_member(engine, topic, author, "ari-1")
    join_member(engine, topic, other, "ari-2")

    first = repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine",
    )
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        assert row.last_read_seq == first["seq"]

    # The other seat posts; the author READS it (the read ACK) ⇒ the
    # author is caught up again.
    repo.append_message(
        room_id=topic,
        author_instance_id=other,
        author_name="ari-2",
        text_body="theirs",
    )
    repo.advance_read_cursor(topic, author, 2)
    second = repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine again",
    )
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        assert row.last_read_seq == second["seq"]

    # No self-unread: the author's own rows never count.
    assert repo.unread_count_excluding_self(topic, instance_id=author) == 0
    snapshot = repo.nudge_snapshot_for_instance(author)
    assert len(snapshot) == 1
    assert snapshot[0]["unread"] == 0
    assert snapshot[0]["unread_authors"] == []


def test_the_gapped_author_cursor_does_not_advance_and_the_row_stays_unread(
    repo: RoomRepository, engine: Engine
) -> None:
    """M4 (the re-pointed MUTANT): the caught-up GUARD.

    ari-2's row lands at seq 1 and is UNREAD for ari-1; ari-1 then
    posts seq 2 ⇒ ari-1's cursor is UNCHANGED (the author was NOT
    caught up — seq 1 is still unread), and ari-2's row stays UNREAD
    on EVERY surface that reads the cursor:

    * the nudge snapshot: ``unread == 1`` and the WHO list names
      ``ari-2``;
    * the digest's unread count (excluding self): ``1``;
    * the FOR-YOU derivation: ari-2's TAGGED row is still pending;
    * the boot tag re-derivation (``derive_undelivered_tagged``):
      ari-2's row is still UNDELIVERED for ari-1.

    WITHOUT the ``last_read_seq >= :seq - 1`` conjunct the advance
    fires, the cursor jumps to seq 2, and ari-2's row is marked read
    for ari-1 — it vanishes from ALL FOUR surfaces (the defect: a
    member who posts SILENTLY DROPS another seat's message).
    """
    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    author = _seed(engine, "ari-1")
    other = _seed(engine, "ari-2")
    join_member(engine, topic, author, "ari-1")
    join_member(engine, topic, other, "ari-2")

    theirs = repo.append_message(
        room_id=topic,
        author_instance_id=other,
        author_name="ari-2",
        text_body="theirs",
        tagged_members=["ari-1"],
    )
    assert theirs["seq"] == 1

    mine = repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine",
    )
    assert mine["seq"] == 2

    # The cursor did NOT move (the author was not caught up).
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        assert row.last_read_seq == 0

    # The nudge: the count and the WHO.
    snapshot = repo.nudge_snapshot_for_instance(author)
    assert len(snapshot) == 1
    assert snapshot[0]["unread"] == 1
    assert snapshot[0]["unread_authors"] == ["ari-2"]

    # The digest's unread count (the excluding-self surface).
    assert repo.unread_count_excluding_self(topic, instance_id=author) == 1

    # The FOR-YOU derivation: ari-2's TAGGED row is still pending.
    for_you = repo.derive_pending_for_member(
        topic, instance_id=author, member_name="ari-1"
    )
    assert [row["seq"] for row in for_you] == [1]
    assert for_you[0]["author_instance_id"] == other
    assert for_you[0]["is_interrupt"] is True

    # The boot tag re-derivation: still UNDELIVERED for ari-1.
    pairs = {
        (row["instance_id"], row["seq"])
        for row in repo.derive_undelivered_tagged()
        if row["room_id"] == topic
    }
    assert (author, 1) in pairs


def test_a_faulty_cursor_advance_never_rolls_back_the_durable_post(
    repo: RoomRepository, engine: Engine, monkeypatch
) -> None:
    """M4 (the durability half): the cursor advance does NOT ride the
    post's transaction.

    A cursor fault may NEVER fail the append nor roll the durable post
    back: the post commits FIRST and the cursor advance then runs in
    its OWN best-effort transaction (a fault there is logged and
    swallowed). The row is durable and the cursor simply stays put.
    """
    import daemon.repositories.room.repository as repo_module

    topic = make_room(
        repo,
        tree_root="root-1",
        owner="owner-1",
        name="topic",
        owner_member_name="owner",
    )
    author = _seed(engine, "ari-1")
    join_member(engine, topic, author, "ari-1")

    def _boom(*args, **kwargs):
        raise RuntimeError("cursor advance fault")

    monkeypatch.setattr(
        repo_module, "_advance_author_read_cursor_in_session", _boom
    )

    posted = repo.append_message(
        room_id=topic,
        author_instance_id=author,
        author_name="ari-1",
        text_body="mine",
    )

    # The post is DURABLE.
    messages = repo.list_messages(
        topic, caller_instance_id=author, after_seq=0, limit=10
    )
    assert [row["seq"] for row in messages] == [posted["seq"]]
    # The cursor stayed put — the fault was swallowed.
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (topic, author))
        assert row.last_read_seq == 0


# ---------------------------------------------------------------------------
# 5. The ONE-predicate pin — the SQL spelling agrees with the predicate
# ---------------------------------------------------------------------------


def test_the_sql_exclusion_agrees_with_the_default_channel_predicate(
    repo: RoomRepository, engine: Engine
) -> None:
    """The G1.9-style pin: ONE predicate, two agreeing spellings.

    The SQL-side exclusion is the LOGICAL NEGATION of
    ``is_global_system_room`` — a global system room is EXCLUDED and a
    LEGACY per-tree ``ari_room`` row is NOT (it is not the default
    channel, so it stays in the scan). A hand-written second copy of
    the predicate would drift here.
    """
    default_room = _default_channel(repo)
    legacy_room = _legacy_per_tree_ari_room(engine, state="closed")

    with Session(engine) as s:
        default_row = s.get(ChatRoom, default_room)
        legacy_row = s.get(ChatRoom, legacy_room)

    # The Python predicate (the ONE definition).
    assert is_global_system_room(default_row) is True
    assert is_global_system_room(legacy_row) is False
    # The SQL spelling agrees — in BOTH directions.
    assert _excluded_by_sql(engine, default_room) is True
    assert _excluded_by_sql(engine, legacy_room) is False


def test_a_legacy_per_tree_ari_room_stays_in_the_nudge_scan(
    repo: RoomRepository, engine: Engine
) -> None:
    """The pin's behavioural half: the exclusion is NOT "any system room".

    A legacy per-tree ``ari_room`` row is an ordinary room as far as
    the scan is concerned — it is the SENTINEL SCOPE that makes the one
    default channel, so the exclusion must not swallow it.
    """
    legacy_room = _legacy_per_tree_ari_room(engine)
    iid = _seed(engine, "ari-1")
    join_member(engine, legacy_room, iid, "ari-1")
    repo.append_message(
        room_id=legacy_room,
        author_instance_id="ari-2",
        author_name="ari-2",
        text_body="theirs",
    )

    snapshot = repo.nudge_snapshot_for_instance(iid)
    assert [row["room_id"] for row in snapshot] == [legacy_room]


def test_the_default_channel_predicate_accepts_rows_and_payloads(
    repo: RoomRepository, engine: Engine
) -> None:
    """The predicate's two input shapes agree (ORM row AND payload).

    ``is_default_channel`` (the service leaf's thin delegate) and
    ``is_global_system_room`` must never disagree about the same room.
    """
    default_room = _default_channel(repo)
    with Session(engine) as s:
        row = s.get(ChatRoom, default_room)
        payload = {
            "system_kind": row.system_kind,
            "tree_root_id": row.tree_root_id,
            "owner_instance_id": row.owner_instance_id,
        }
    assert room_feature.is_default_channel(row) is True
    assert room_feature.is_default_channel(payload) is True
    assert room_feature.is_default_channel({"system_kind": "ari_room"}) is False


# ---------------------------------------------------------------------------
# 6. The seat-inventory census (defect B-iii)
# ---------------------------------------------------------------------------


def test_the_seat_inventory_reports_the_seats_and_the_ari_census(
    repo: RoomRepository, engine: Engine
) -> None:
    """The census: EVERY seat (ACTIVE and LEFT) + EVERY Ari instance.

    The Ari census is by CENSUS LIVENESS (the instance rows), never by
    roster membership — an Ari that holds NO seat is exactly the row
    that would otherwise be invisible, so it MUST appear.
    """
    default_room = _default_channel(repo)
    seated = _seed(engine, "ari-1", status="idle")
    left = _seed(engine, "ari-2", status="completed")
    seatless = _seed(engine, "ari-3", status="running")
    not_ari = _seed(engine, "other-1", agent_id="leader")
    join_member(engine, default_room, seated, "ari-1")
    join_member(engine, default_room, left, "ari-2")
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (default_room, left))
        row.state = "left"
        s.commit()

    inventory = repo.ari_seat_inventory()

    assert inventory["room"] is not None
    assert inventory["room"]["room_id"] == default_room

    seat_ids = {seat["instance_id"] for seat in inventory["seats"]}
    assert {seated, left} <= seat_ids
    states = {
        seat["instance_id"]: seat["state"] for seat in inventory["seats"]
    }
    assert states[seated] == "active"
    assert states[left] == "left"

    census_ids = {row["instance_id"] for row in inventory["ari_instances"]}
    assert census_ids == {seated, left, seatless}
    assert not_ari not in census_ids

    seat = next(
        s for s in inventory["seats"] if s["instance_id"] == seated
    )
    assert seat["status"] == "idle"
    assert seat["member_name"] == "ari-1"
    assert seat["role"] == "child"
    assert seat["last_read_seq"] == 0
    assert "age_seconds" in seat


def test_the_seat_inventory_degrades_without_a_default_channel(
    repo: RoomRepository, engine: Engine
) -> None:
    """The census is fail-closed: no default channel ⇒ no room, no seats.

    The Ari census still reports (it is independent of the room) — the
    census is about the Aris, not about the room's existence.
    """
    _seed(engine, "ari-1")
    inventory = repo.ari_seat_inventory()
    assert inventory["room"] is None
    assert inventory["seats"] == []
    assert [row["instance_id"] for row in inventory["ari_instances"]] == [
        "ari-1"
    ]


# ---------------------------------------------------------------------------
# 7. The room-feature leaf — the two switches + the auto-join agreement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0", False),
        ("false", False),
        ("FALSE", False),
        ("no", False),
        ("off", False),
        ("disabled", False),
        ("1", True),
        ("true", True),
        ("on", True),
        ("", True),
        ("something-else", True),
    ],
)
def test_the_room_feature_switch_is_read_at_call_time(
    monkeypatch, raw: str, expected: bool
) -> None:
    """The feature switch: OFF only on the disable spellings, read LIVE.

    An ABSENT variable leaves the feature ON (an operator must never
    lose the room feature by typo) and the value is read at CALL TIME
    (an in-process flip applies on the very next call).
    """
    monkeypatch.delenv(room_feature.ROOM_FEATURE_ENV, raising=False)
    assert room_feature.resolve_room_feature_enabled() is True
    monkeypatch.setenv(room_feature.ROOM_FEATURE_ENV, raw)
    assert room_feature.resolve_room_feature_enabled() is expected


def test_the_auto_join_switch_agrees_with_the_service_layer(
    monkeypatch,
) -> None:
    """Two names, ONE behaviour.

    The substrate's ``resolve_room_auto_join_enabled`` and the service
    layer's public ``resolve_auto_join_enabled`` must return the SAME
    answer for the SAME environment — the service layer aliases its
    public name to this resolver, and that public name keeps working
    unchanged.
    """
    from daemon.services import joined_room_context

    for raw in ("0", "1", "false", "true", "off", "disabled", "wat"):
        monkeypatch.setenv(room_feature.ROOM_AUTO_JOIN_ENV, raw)
        assert (
            room_feature.resolve_room_auto_join_enabled()
            == joined_room_context.resolve_auto_join_enabled()
        ), raw
    monkeypatch.delenv(room_feature.ROOM_AUTO_JOIN_ENV, raising=False)
    assert (
        room_feature.resolve_room_auto_join_enabled()
        == joined_room_context.resolve_auto_join_enabled()
    )


def test_the_room_feature_leaf_exposes_the_default_channel_identity() -> None:
    """The leaf's identity surface: the constants and the predicate.

    The constants are DEFINED in the substrate and RE-EXPORTED by the
    leaf — one definition, one value, no drift.
    """
    assert room_feature.DEFAULT_CHANNEL_NAME == "ari-room"
    assert room_feature.ARI_ROOM_JOIN_AGENT_IDS == frozenset({"ari"})
    assert room_feature.ARI_ROOM_JOIN_AGENT_IDS is ARI_ROOM_JOIN_AGENT_IDS
    fragment, params = room_feature.default_channel_sql_exclusion("r")
    assert "dc_kind" in fragment and "dc_scope" in fragment
    assert params["dc_kind"] == SYSTEM_ROOM_KIND_ARI
    assert params["dc_scope"] == SYSTEM_ROOM_TREE_SCOPE_ID


def test_the_room_package_exports_the_leaf_names() -> None:
    """The substrate package re-exports the leaf's names (lazily).

    The re-export is DEFERRED (PEP 562) so the repository package
    never puts a static ``daemon.repositories -> daemon.services`` edge
    into the import graph — the repository returns RAW facts; the
    policy layer classifies.
    """
    import daemon.repositories.room as room_pkg

    assert (
        room_pkg.resolve_room_feature_enabled
        is room_feature.resolve_room_feature_enabled
    )
    assert (
        room_pkg.resolve_room_auto_join_enabled
        is room_feature.resolve_room_auto_join_enabled
    )
    assert room_pkg.is_default_channel is room_feature.is_default_channel
    with pytest.raises(AttributeError):
        room_pkg.no_such_name  # noqa: B018 — the attribute contract
