"""Behavior matrix for the group-chat P1 room repository.

Real file-backed SQLite (``tmp_path`` + per-connection PRAGMAs — the
F9-parity harness of
``test_message_queue_clear_all_2arm_disjunction.py``; NOT
``StaticPool``/``:memory:``), ``PRAGMA foreign_keys=ON`` so the NO
ACTION FK shape is actually exercised.

Coverage (commission P1 item 6):
  * owner seed at create (D2 — role/state/cursors, room+member one tx);
  * per-room seq monotonicity (1..N gap-free) + the
    ``UNIQUE(room_id, seq)`` backstop present at the DB level;
  * cursor advance monotonicity + the re-derivation predicate
    (``seq > max(last_read_seq, last_delivered_seq)``);
  * the fail-closed read matrix (active member / owner /
    owner-ancestry / left-member / non-member / purged / absent);
  * closed rooms read-only (capability row);
  * purge transactional completeness (3 tables empty, exactly ONE
    content-free ``room_purged`` event, typed not-found after);
  * the boot-regen pinned pair (members incl. OWNER; active+closed;
    purged structurally excluded).

P3 carry-overs covered here:
  * O-2 window/boundary pins (``list_messages`` after_seq/limit —
    seeded N > limit, window contents, boundary exclusion);
  * the literal cross-room deny + the tree-scoped-ancestor ALLOW;
  * the purge FK-fingerprint classification (retry-noise guard);
  * the corrupt-JSON WARNING pins (O-6 — row excluded, warning
    carries the room identity).
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, select

import daemon.repositories.event.models  # noqa: F401 — register event
import daemon.repositories.instance.models  # noqa: F401 — register instances
from daemon.repositories.event.models import Event, EventKind
from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import ChatRoom, ChatRoomMember, RoomMessage
from daemon.repositories.room.membership import RoomJoinRoomCapError
from daemon.repositories.room.repository import (
    MemberNameCollisionError,
    RoomClosedError,
    RoomError,
    RoomNotFoundError,
    RoomRepository,
    RoomSeqConflictError,
)


# ---------------------------------------------------------------------------
# F9-parity harness — file-backed SQLite (per-connection PRAGMAs, NullPool)
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = create_engine(
        f"sqlite:///{tmp_path}/room_repo_matrix.db",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )

    @event.listens_for(eng, "connect")
    def _enable_pragmas(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def repo(engine: Engine) -> RoomRepository:
    return RoomRepository(engine)


# ---------------------------------------------------------------------------
# Seeding helpers
# ---------------------------------------------------------------------------


def _seed_instance(
    eng: Engine, instance_id: str, parent_id: str | None = None
) -> None:
    with Session(eng) as s:
        s.add(
            Instance(
                instance_id=instance_id,
                agent_id="ari",
                agent_dir="/agents/ari",
                parent_id=parent_id,
                status="idle",
            )
        )
        s.commit()


def _join_member(
    eng: Engine, room_id: str, instance_id: str, member_name: str
) -> None:
    """Add a child membership row directly (P2 owns the join path)."""
    with Session(eng) as s:
        s.add(
            ChatRoomMember(
                room_id=room_id,
                instance_id=instance_id,
                member_name=member_name,
                agent_id="ari",
                role="child",
                joined_at="2026-11-15T08:00:00+00:00",
                last_read_seq=0,
                last_delivered_seq=0,
                state="active",
            )
        )
        s.commit()


def _append(
    repo: RoomRepository,
    room_id: str,
    tree: dict[str, str],
    text_body: str,
    *,
    author: str = "child1",
    tagged: list[str] | None = None,
    addressed: list[str] | None = None,
) -> dict:
    """One-line append through the repo — the matrix's default author
    is child-1. ``author`` selects the (instance, name) pair:
    ``child1`` → (child-1, worker-a), ``owner`` → (parent-1, lead),
    ``lead2`` → (parent-1, lead2 — the second-room owner name),
    ``x`` → (x, x)."""
    authors = {
        "child1": (tree["child1"], "worker-a"),
        "owner": (tree["owner"], "lead"),
        "lead2": (tree["owner"], "lead2"),
        "x": ("x", "x"),
    }
    instance_id, author_name = authors[author]
    return repo.append_message(
        room_id=room_id,
        author_instance_id=instance_id,
        author_name=author_name,
        text_body=text_body,
        tagged_members=tagged,
        addressed_members=addressed,
    )


@pytest.fixture
def tree(engine: Engine) -> dict[str, str]:
    """grand-1 (root) → parent-1 (room owner) → {child-1, child-2}."""
    _seed_instance(engine, "grand-1", None)
    _seed_instance(engine, "parent-1", "grand-1")
    _seed_instance(engine, "child-1", "parent-1")
    _seed_instance(engine, "child-2", "parent-1")
    _seed_instance(engine, "outsider-1", None)  # different tree
    return {
        "root": "grand-1",
        "owner": "parent-1",
        "child1": "child-1",
        "child2": "child-2",
        "outsider": "outsider-1",
    }


@pytest.fixture
def room_id(repo: RoomRepository, tree: dict[str, str]) -> str:
    out = repo.create_room(
        name="alpha",
        tree_root_id=tree["root"],
        owner_instance_id=tree["owner"],
        owner_member_name="lead",
    )
    rid = out["room"]["room_id"]
    _join_member(repo._engine, rid, tree["child1"], "worker-a")
    return rid


# ---------------------------------------------------------------------------
# (a) room birth — the D2 owner seed
# ---------------------------------------------------------------------------


def test_create_room_seeds_owner_membership_row(repo, tree, room_id):
    member = repo.get_member(room_id, tree["owner"])
    assert member is not None
    assert member["role"] == "owner"
    assert member["state"] == "active"
    assert member["member_name"] == "lead"
    assert member["last_read_seq"] == 0
    assert member["last_delivered_seq"] == 0  # cursors 0 at birth


def test_owner_row_is_the_room_row_witness(repo, tree, room_id):
    """Room exists ⇔ owner row exists — the same tx minted both."""
    assert repo.get_room(room_id)["owner_instance_id"] == tree["owner"]
    assert repo.get_member(room_id, tree["owner"]) is not None


def test_create_room_mints_uuid_when_absent(repo, tree):
    out = repo.create_room(
        name="beta",
        tree_root_id=tree["root"],
        owner_instance_id=tree["owner"],
    )
    rid = out["room"]["room_id"]
    assert rid == out["owner_member"]["room_id"]
    # parseable UUID
    uuid.UUID(rid)


def test_duplicate_room_id_refused(repo, tree):
    rid = repo.create_room(
        name="dup", tree_root_id=tree["root"], owner_instance_id=tree["owner"]
    )["room"]["room_id"]
    with pytest.raises(RoomError) as excinfo:
        repo.create_room(
            name="dup",
            tree_root_id=tree["root"],
            owner_instance_id=tree["owner"],
            room_id=rid,
        )
    assert "integrity" in str(excinfo.value).lower()


def test_member_name_collision_typed_mapping(repo):
    """The ``UNIQUE(room_id, member_name)`` mapping recognizes BOTH
    driver message shapes (SQLite constraint-columns form + PG
    constraint-name form) — P2's suffix registry depends on the typed
    refusal. R1: fingerprints ONLY — a composite-PK duplicate (either
    driver shape) must NOT map to the name-collision type."""
    sqlite_shaped = IntegrityError(
        "stmt", {},
        Exception(
            "UNIQUE constraint failed: chatroom_members.room_id, "
            "chatroom_members.member_name"
        ),
    )
    with pytest.raises(MemberNameCollisionError):
        repo._raise_typed_integrity(sqlite_shaped, "room-1", "lead")

    pg_shaped = IntegrityError(
        "stmt", {},
        Exception(
            'duplicate key value violates unique constraint '
            '"uq_chatroom_members_room_member_name"'
        ),
    )
    with pytest.raises(MemberNameCollisionError):
        repo._raise_typed_integrity(pg_shaped, "room-1", "lead")

    unrelated = IntegrityError("stmt", {}, Exception("some other violation"))
    with pytest.raises(RoomError) as excinfo:
        repo._raise_typed_integrity(unrelated, "room-1", "lead")
    assert not isinstance(excinfo.value, MemberNameCollisionError)

    # R1 PK-dup legs — a duplicate composite-PK membership insert (the
    # (room_id, instance_id) PK, NOT the name backstop) falls back to
    # the base RoomError on BOTH driver shapes.
    pk_dup_sqlite = IntegrityError(
        "stmt", {},
        Exception(
            "UNIQUE constraint failed: chatroom_members.room_id, "
            "chatroom_members.instance_id"
        ),
    )
    with pytest.raises(RoomError) as excinfo:
        repo._raise_typed_integrity(pk_dup_sqlite, "room-1", "lead")
    assert not isinstance(excinfo.value, MemberNameCollisionError)

    pk_dup_pg = IntegrityError(
        "stmt", {},
        Exception(
            'duplicate key value violates unique constraint '
            '"chatroom_members_pkey"'
        ),
    )
    with pytest.raises(RoomError) as excinfo:
        repo._raise_typed_integrity(pk_dup_pg, "room-1", "lead")
    assert not isinstance(excinfo.value, MemberNameCollisionError)


def test_append_integrity_fk_violation_is_not_seq_conflict(repo):
    """R2 classification pin: ONLY the ``UNIQUE(room_id, seq)``
    fingerprints (named constraint / dotted-pair columns) map to
    :class:`RoomSeqConflictError`. An FK violation — either driver
    shape — must NOT surface as a seq conflict; it falls back to the
    base :class:`RoomError` with the ``from exc`` chain kept."""
    # FK shapes — SQLite bare message + PG named-FK message.
    fk_sqlite = IntegrityError(
        "stmt", {}, Exception("FOREIGN KEY constraint failed")
    )
    with pytest.raises(RoomError) as excinfo:
        repo._raise_typed_append_integrity(fk_sqlite, "room-1")
    assert not isinstance(excinfo.value, RoomSeqConflictError)
    assert excinfo.value.__cause__ is fk_sqlite  # `from exc` chaining kept

    fk_pg = IntegrityError(
        "stmt", {},
        Exception(
            'insert or update on table "room_messages" violates '
            'foreign key constraint "room_messages_room_id_fkey"'
        ),
    )
    with pytest.raises(RoomError) as excinfo:
        repo._raise_typed_append_integrity(fk_pg, "room-1")
    assert not isinstance(excinfo.value, RoomSeqConflictError)

    # The seq-conflict shapes still map typed (non-vacuous control).
    seq_sqlite = IntegrityError(
        "stmt", {},
        Exception(
            "UNIQUE constraint failed: room_messages.room_id, "
            "room_messages.seq"
        ),
    )
    with pytest.raises(RoomSeqConflictError):
        repo._raise_typed_append_integrity(seq_sqlite, "room-1")

    seq_pg = IntegrityError(
        "stmt", {},
        Exception(
            'duplicate key value violates unique constraint '
            '"uq_room_messages_room_seq"'
        ),
    )
    with pytest.raises(RoomSeqConflictError):
        repo._raise_typed_append_integrity(seq_pg, "room-1")


def test_member_name_unique_backstop_at_db_level(engine, repo, tree, room_id):
    """A second member row with the SAME per-room name is structurally
    impossible (the tier-4 registry backstop)."""
    # child-1 already owns "worker-a" (the room_id fixture) — THIS join
    # collides on UNIQUE(room_id, member_name). One call per scenario:
    # the old second statement inside the raises block was unreachable.
    with pytest.raises(IntegrityError) as excinfo:
        _join_member(engine, room_id, tree["child2"], "worker-a")
    assert "unique" in str(excinfo.value).lower()


# ---------------------------------------------------------------------------
# (b) append — per-room seq monotonicity
# ---------------------------------------------------------------------------


def test_seq_monotonic_gap_free(repo, room_id, tree):
    seqs = [_append(repo, room_id, tree, f"m{i}")["seq"] for i in range(5)]
    assert seqs == [1, 2, 3, 4, 5]


def test_append_bumps_room_counters(repo, room_id, tree):
    _append(repo, room_id, tree, "hello", tagged=["lead"])
    room = repo.get_room(room_id)
    assert room["message_count"] == 1
    assert room["last_post_at"] is not None


def test_append_to_absent_room_typed_not_found(repo, tree):
    with pytest.raises(RoomNotFoundError):
        _append(repo, "no-such-room", tree, "t", author="x")


def test_unique_room_seq_backstop_at_db_level(engine, repo, room_id, tree):
    """The DB-level constraint exists and refuses a duplicated
    (room_id, seq) pair — the backstop behind the per-room lock."""
    seq = _append(repo, room_id, tree, "first")["seq"]
    assert seq == 1
    with pytest.raises(IntegrityError) as excinfo, Session(engine) as session:
        session.execute(
            text(
                "INSERT INTO room_messages (room_id, seq,"
                " author_instance_id, author_name, text, tagged_members,"
                " addressed_members, kind, created_at)"
                " VALUES (:r, :s, :a, :an, :t, '[]', '[]', 'message', :c)"
            ).bindparams(
                r=room_id,
                s=1,
                a=tree["child1"],
                an="worker-a",
                t="dup",
                c="2026-11-15T08:00:00+00:00",
            )
        )
    assert "unique" in str(excinfo.value).lower()
    # and the seq machinery self-heals: next append continues 2, 3.
    assert _append(repo, room_id, tree, "second")["seq"] == 2


def test_room_seq_conflict_error_in_vocabulary():
    """The typed backstop error exists for the (single-daemon-unreachable,
    DB-level) race — RK-13 belt."""
    assert issubclass(RoomSeqConflictError, RoomError)


# ---------------------------------------------------------------------------
# (c) cursor advance — monotonic MAX guards
# ---------------------------------------------------------------------------


def test_cursor_advance_monotonic(repo, room_id, tree):
    assert repo.advance_read_cursor(room_id, tree["owner"], 3) is True
    assert repo.advance_read_cursor(room_id, tree["owner"], 3) is False
    # never decreases
    assert repo.advance_read_cursor(room_id, tree["owner"], 1) is False
    member = repo.get_member(room_id, tree["owner"])
    assert member["last_read_seq"] == 3

    assert repo.advance_delivered_cursor(room_id, tree["owner"], 5) is True
    assert repo.advance_delivered_cursor(room_id, tree["owner"], 2) is False
    member = repo.get_member(room_id, tree["owner"])
    assert member["last_delivered_seq"] == 5


def test_cursor_advance_on_missing_member_fails_clean(repo, room_id):
    assert repo.advance_read_cursor(room_id, "ghost", 1) is False


# ---------------------------------------------------------------------------
# (d) the fail-closed read matrix
# ---------------------------------------------------------------------------


def test_read_matrix_active_member(repo, room_id, tree):
    msgs = repo.list_messages(room_id, caller_instance_id=tree["child1"])
    assert isinstance(msgs, list)


def test_read_matrix_owner_member(repo, room_id, tree):
    _append(repo, room_id, tree, "hi", author="owner")
    assert len(repo.list_messages(room_id, caller_instance_id=tree["owner"])) == 1


def test_read_matrix_owner_ancestry(repo, room_id, tree):
    _append(repo, room_id, tree, "from child")
    # grand-1 is two hops above the owner — pure ancestry, NO member row.
    assert repo.get_member(room_id, tree["root"]) is None
    msgs = repo.list_messages(room_id, caller_instance_id=tree["root"])
    assert len(msgs) == 1
    # unread for a pure-ancestry caller is 0 (no cursor row — member concept)
    assert repo.unread_count(room_id, caller_instance_id=tree["root"]) == 0


def test_read_matrix_left_member_is_not_found(repo, room_id, tree):
    with Session(repo._engine) as s:
        row = s.get(ChatRoomMember, (room_id, tree["child1"]))
        row.state = "left"
        s.add(row)
        s.commit()
    with pytest.raises(RoomNotFoundError):
        repo.list_messages(room_id, caller_instance_id=tree["child1"])
    with pytest.raises(RoomNotFoundError):
        repo.list_members(room_id, caller_instance_id=tree["child1"])


def test_read_matrix_left_ancestor_member_reads_via_ancestry(
    repo, room_id, tree
):
    """PIN (read-predicate docstring, repository.py ~:350-353): the
    owner-ancestry read scope is INDEPENDENT of membership state — a
    member who LEFT the room but sits in the OWNER'S ANCESTRY CHAIN
    still reads via the chain (the chain is scope, membership is
    roster; a typed not-found here would be WRONG).

    B is the owner's ANCESTOR (grand-1, one hop above owner parent-1):
    the chain walk goes UP via ``instances.parent_id``, so a left
    DESCENDANT of the owner is NOT covered — the contrasting case
    (left NON-ancestor member ⇒ typed not-found) is already pinned by
    ``test_read_matrix_left_member_is_not_found`` (referenced, not
    duplicated).
    """
    _append(repo, room_id, tree, "ancestor still reads")
    _join_member(repo._engine, room_id, tree["root"], "grand-watcher")
    with Session(repo._engine) as s:
        row = s.get(ChatRoomMember, (room_id, tree["root"]))
        row.state = "left"
        s.add(row)
        s.commit()
    # the LEFT row kills the member lane (get_member is a raw row read)
    assert repo.get_member(room_id, tree["root"])["state"] == "left"
    # ...but the ancestry chain still admits the read.
    msgs = repo.list_messages(room_id, caller_instance_id=tree["root"])
    assert len(msgs) == 1


def test_read_matrix_non_member_is_not_found(repo, room_id, tree):
    for caller in (tree["outsider"], tree["child2"], "ghost-id"):
        with pytest.raises(RoomNotFoundError):
            repo.list_messages(room_id, caller_instance_id=caller)


def test_read_matrix_purged_room_is_not_found(repo, room_id, tree):
    repo.purge_room(room_id, reason="test")
    for caller in (tree["owner"], tree["child1"], tree["root"]):
        with pytest.raises(RoomNotFoundError):
            repo.list_messages(room_id, caller_instance_id=caller)


def test_read_matrix_absent_room_is_not_found(repo):
    with pytest.raises(RoomNotFoundError):
        repo.list_messages("no-such-room", caller_instance_id="anyone")


def test_read_matrix_roster_query(repo, room_id, tree):
    roster = repo.list_members(room_id, caller_instance_id=tree["root"])
    names = {m["member_name"] for m in roster}
    assert names == {"lead", "worker-a"}
    roles = {m["role"] for m in roster}
    assert roles == {"owner", "child"}


def test_list_messages_rejects_non_positive_limit(repo, room_id, tree):
    """R3 entry bounds pin (house precedent: shared_meta_kv P0-1): a
    non-positive limit is refused with ValueError BEFORE any DB work
    (bounds, not access — an authorized caller is the subject here)."""
    for bad in (0, -1, -200):
        with pytest.raises(ValueError, match="limit"):
            repo.list_messages(room_id, caller_instance_id=tree["owner"], limit=bad)


def test_read_matrix_not_found_classes_hold_on_every_read_surface(
    repo, room_id, tree
):
    """L8 symmetry pin: the fail-closed predicate is SHARED by all
    three read surfaces — a non-member, a purged room and an absent
    room resolve typed not-found on list_messages AND list_members
    AND unread_count (not just the message log)."""
    surfaces = (repo.list_messages, repo.list_members, repo.unread_count)

    # non-member (room still alive here — the class must hold on its own)
    for surf in surfaces:
        with pytest.raises(RoomNotFoundError):
            surf(room_id, caller_instance_id=tree["outsider"])

    # purged (R2: purged = nonexistent)
    repo.purge_room(room_id, reason="symmetry")
    for surf in surfaces:
        with pytest.raises(RoomNotFoundError):
            surf(room_id, caller_instance_id=tree["owner"])

    # absent
    for surf in surfaces:
        with pytest.raises(RoomNotFoundError):
            surf("no-such-room", caller_instance_id=tree["owner"])


# ---------------------------------------------------------------------------
# closed rooms — capability row (read-only)
# ---------------------------------------------------------------------------


def _close_room(repo: RoomRepository, room_id: str) -> None:
    with Session(repo._engine) as s:
        row = s.get(ChatRoom, room_id)
        row.state = "closed"
        row.closed_at = "2026-11-15T09:00:00+00:00"
        s.add(row)
        s.commit()


def test_closed_room_refuses_posts(repo, room_id, tree):
    _close_room(repo, room_id)
    with pytest.raises(RoomClosedError):
        _append(repo, room_id, tree, "late")


def test_closed_room_still_reads(repo, room_id, tree):
    _append(repo, room_id, tree, "before close", tagged=["lead"])
    _close_room(repo, room_id)
    assert len(repo.list_messages(room_id, caller_instance_id=tree["owner"])) == 1
    assert repo.unread_count(room_id, caller_instance_id=tree["owner"]) == 1


# ---------------------------------------------------------------------------
# (e) re-derivation predicate + the boot pinned pair
# ---------------------------------------------------------------------------


def test_rederivation_predicate_and_owner_inclusion(repo, room_id, tree):
    """seq > max(last_read, last_delivered); TAGGED rows only; the
    OWNER participates (D2).

    ADAPTED by the ari-room rebuild (defect A — the AUTHOR's own read
    cursor advances on a self-post): the rows are authored by a
    NON-MEMBER ("x"), so neither member's cursor moves and the cursor
    predicate under test stays non-vacuous. The first two assertions
    are UNCHANGED. The LAST leg is RE-POINTED (F1 — the caught-up
    guard) and now pins BOTH halves of the author-cursor advance: a
    GAPPED author does not advance its cursor (its own row AND the
    other seat's rows stay pending for it), a CAUGHT-UP author DOES
    advance (its own row is not pending for it).
    """
    s1 = _append(
        repo, room_id, tree, "tagged for all", author="x", tagged=["lead"]
    )["seq"]
    _append(repo, room_id, tree, "untagged", author="x")
    s3 = _append(
        repo,
        room_id,
        tree,
        "tagged for worker",
        author="x",
        tagged=["worker-a"],
    )["seq"]

    # Owner read up to s1 → the substrate candidate set is
    # (tagged ∧ above-cursor) WITHOUT target resolution (P3 owns
    # targeting): s1 is now covered by the read cursor, s3 (tagged,
    # above) remains a candidate for the owner; the router filters
    # targeting later.
    repo.advance_read_cursor(room_id, tree["owner"], s1)
    pending = repo.derive_undelivered_tagged()
    owner_pending = [p for p in pending if p["instance_id"] == tree["owner"]]
    assert sorted(p["seq"] for p in owner_pending) == [s3]

    # child-1 did NOT author (the author is the non-member "x") → no
    # cursor advance → s1 (tagged) pending, s2 (UNTAGGED) excluded by
    # the tag filter, s3 tagged pending.
    child_pending = [
        p for p in pending if p["instance_id"] == tree["child1"]
    ]
    assert sorted(p["seq"] for p in child_pending) == [s1, s3]

    # ── THE AUTHOR-CURSOR ADVANCE (F1) — BOTH HALVES, CONDITIONALLY ────
    #
    # (1) THE GAPPED AUTHOR (child-1: cursor 0, with the non-member
    #     "x"'s TAGGED rows still unread below the posted seq): the
    #     caught-up guard REFUSES the advance ⇒ the cursor does NOT
    #     move ⇒ the OTHER seat's rows (s1, s3) AND the author's OWN
    #     row (s4) STAY pending for it. (The pre-F1 truth — "a
    #     member's own rows are read because the cursor advanced on the
    #     self-post" — was the DEFECT: the unguarded advance marked
    #     OTHER seats' rows as read for the poster.)
    s4 = _append(
        repo,
        room_id,
        tree,
        "tagged by the child itself",
        author="child1",
        tagged=["lead"],
    )["seq"]
    pending = repo.derive_undelivered_tagged()
    child_pending = [
        p for p in pending if p["instance_id"] == tree["child1"]
    ]
    assert sorted(p["seq"] for p in child_pending) == sorted([s1, s3, s4])
    # The cursor did NOT move (the author was not caught up).
    assert repo.get_member(room_id, tree["child1"])["last_read_seq"] == 0

    # (2) THE CAUGHT-UP AUTHOR (the owner, after the read ACK up to the
    #     child's row): the advance FIRES ⇒ the cursor MOVES to the
    #     posted seq ⇒ the author's OWN row is NOT pending for it (the
    #     pre-F1 truth still holds HERE — "you have read what you
    #     wrote"). Pinned so the advance can never silently stop being
    #     the substrate's contract.
    repo.advance_read_cursor(room_id, tree["owner"], s4)
    s5 = _append(
        repo,
        room_id,
        tree,
        "tagged by the owner itself",
        author="owner",
        tagged=["worker-a"],
    )["seq"]
    assert repo.get_member(room_id, tree["owner"])["last_read_seq"] == s5
    pending = repo.derive_undelivered_tagged()
    owner_pending = [
        p for p in pending if p["instance_id"] == tree["owner"]
    ]
    assert owner_pending == []


def test_rederivation_delivered_cursor_gates(repo, room_id, tree):
    s1 = _append(repo, room_id, tree, "tagged", tagged=["lead"])["seq"]
    assert repo.derive_undelivered_tagged()  # pending above 0/0
    repo.advance_delivered_cursor(room_id, tree["owner"], s1)
    owner_rows = [
        p
        for p in repo.derive_undelivered_tagged()
        if p["instance_id"] == tree["owner"]
    ]
    assert owner_rows == []


def test_rederivation_covers_closed_not_purged(repo, room_id, tree, engine):
    rid2 = repo.create_room(
        name="gamma",
        tree_root_id=tree["root"],
        owner_instance_id=tree["owner"],
        owner_member_name="lead2",
    )["room"]["room_id"]
    _append(
        repo,
        rid2,
        tree,
        "tagged in closed",
        # ADAPTED (ari-room rebuild, defect A): a NON-MEMBER author —
        # the substrate advances the AUTHOR's own read cursor on a
        # self-post, so a member-author would have read its own row
        # and the "a closed room is still re-derived" pin below would
        # be vacuous.
        author="x",
        tagged=["lead2"],
    )
    _close_room(repo, rid2)
    _append(repo, room_id, tree, "tagged in active", tagged=["worker-a"])

    pending_rooms = {p["room_id"] for p in repo.derive_undelivered_tagged()}
    assert room_id in pending_rooms  # active
    assert rid2 in pending_rooms  # closed — still covered until purge

    repo.purge_room(rid2, reason="test-close-purge")
    pending_rooms = {p["room_id"] for p in repo.derive_undelivered_tagged()}
    assert rid2 not in pending_rooms  # purged = structurally absent


def test_rederivation_skips_left_members(repo, room_id, tree):
    _append(repo, room_id, tree, "tagged", tagged=["worker-a"])
    with Session(repo._engine) as s:
        row = s.get(ChatRoomMember, (room_id, tree["child1"]))
        row.state = "left"
        s.add(row)
        s.commit()
    pending_members = {
        p["instance_id"] for p in repo.derive_undelivered_tagged()
    }
    assert tree["child1"] not in pending_members


# ---------------------------------------------------------------------------
# (f) purge — the R2 transaction
# ---------------------------------------------------------------------------


def test_purge_transactional_completeness(repo, engine, room_id, tree):
    other = repo.create_room(
        name="keepme",
        tree_root_id=tree["root"],
        owner_instance_id=tree["owner"],
        owner_member_name="lead2",
    )["room"]["room_id"]
    for _ in range(3):
        _append(repo, room_id, tree, "doomed content xyzzy")
    _append(repo, other, tree, "survivor", author="lead2")

    counts = repo.purge_room(room_id, reason="p_close_test")
    assert counts["messages_purged"] == 3
    assert counts["members_purged"] == 2  # owner + child-1
    assert counts["reason"] == "p_close_test"

    with Session(engine) as s:
        assert s.exec(
            select(RoomMessage).where(RoomMessage.room_id == room_id)
        ).all() == []
        assert s.exec(
            select(ChatRoomMember).where(ChatRoomMember.room_id == room_id)
        ).all() == []
        assert s.get(ChatRoom, room_id) is None
        # the OTHER room is untouched
        assert s.get(ChatRoom, other) is not None
        assert len(
            s.exec(
                select(RoomMessage).where(RoomMessage.room_id == other)
            ).all()
        ) == 1

    # subsequent reads: typed not-found for EVERY predicate class
    for caller in (tree["owner"], tree["child1"], tree["root"]):
        with pytest.raises(RoomNotFoundError):
            repo.list_messages(room_id, caller_instance_id=caller)


def test_purge_emits_exactly_one_content_free_event(repo, engine, room_id, tree):
    _append(repo, room_id, tree, "SECRET-CONTENT-MARKER", tagged=["lead"])
    repo.purge_room(room_id, reason="p_idle_test")

    with Session(engine) as s:
        events = s.exec(
            select(Event).where(Event.kind == EventKind.ROOM_PURGED.value)
        ).all()
    assert len(events) == 1
    ev = events[0]
    assert ev.instance_id == tree["owner"]  # rides the owner's stream
    data = json.loads(ev.data or "{}")
    # ids + counts ONLY — EXACT key-set equality (§2.1/§2.2 pin): no
    # room_name / room_state_at_purge / reason may ride the event, and
    # no message content may survive the purge.
    assert set(data.keys()) == {
        "room_id",
        "owner_instance_id",
        "tree_root_id",
        "messages_purged",
        "members_purged",
    }
    assert data["room_id"] == room_id
    assert data["owner_instance_id"] == tree["owner"]
    assert data["tree_root_id"] == tree["root"]
    assert data["messages_purged"] == 1
    assert data["members_purged"] == 2
    assert "SECRET-CONTENT-MARKER" not in (ev.data or "")
    assert "SECRET-CONTENT-MARKER" not in str(data)


def test_purge_absent_room_typed_not_found(repo):
    with pytest.raises(RoomNotFoundError):
        repo.purge_room("no-such-room", reason="test")


def test_purge_is_idempotent_via_typed_not_found(repo, room_id):
    repo.purge_room(room_id, reason="first")
    with pytest.raises(RoomNotFoundError):
        repo.purge_room(room_id, reason="second")


# ---------------------------------------------------------------------------
# unread counts
# ---------------------------------------------------------------------------


def test_unread_count_follows_read_cursor(repo, room_id, tree):
    for i in range(3):
        _append(repo, room_id, tree, f"m{i}")
    assert repo.unread_count(room_id, caller_instance_id=tree["owner"]) == 3
    repo.advance_read_cursor(room_id, tree["owner"], 2)
    assert repo.unread_count(room_id, caller_instance_id=tree["owner"]) == 1
    repo.advance_read_cursor(room_id, tree["owner"], 3)
    assert repo.unread_count(room_id, caller_instance_id=tree["owner"]) == 0


def test_unread_count_closed_room_still_computes(repo, room_id, tree):
    _append(repo, room_id, tree, "m")
    _close_room(repo, room_id)
    assert repo.unread_count(room_id, caller_instance_id=tree["owner"]) == 1


def test_unread_count_fails_closed_for_non_member(repo, room_id):
    with pytest.raises(RoomNotFoundError):
        repo.unread_count(room_id, caller_instance_id="outsider")


# ---------------------------------------------------------------------------
# event-kind registry discipline (P1 emits ONLY room_purged)
# ---------------------------------------------------------------------------


def test_p1_emits_only_room_purged_kind(repo, engine, room_id, tree):
    """The full P1 surface runs; the ONLY room_* event kind written is
    room_purged (registry-before-emission — the rest are P3+)."""
    _append(repo, room_id, tree, "t", author="x")
    repo.advance_read_cursor(room_id, "x", 1)
    repo.derive_undelivered_tagged()
    with pytest.raises(RoomNotFoundError):
        repo.list_messages("absent", caller_instance_id="x")
    repo.purge_room(room_id, reason="test")
    with Session(engine) as s:
        kinds = {
            row
            for row in s.exec(
                select(Event.kind).where(Event.kind.startswith("room_"))
            ).all()
        }  # SQLModel exec squashes single-column selects to scalars
    assert kinds == {"room_purged"}


# ---------------------------------------------------------------------------
# O-2 (P3 carry-over) — list_messages window semantics: after_seq /
# limit with MORE rows seeded than the limit
# ---------------------------------------------------------------------------


def _seed_n_messages(repo, room_id, tree, n: int) -> list[int]:
    return [int(_append(repo, room_id, tree, f"m{i}")["seq"]) for i in range(n)]


def test_list_messages_window_seeds_more_than_limit(repo, room_id, tree):
    """O-2 pin (limit-seeding discipline: N=7 rows > limit=3 — a
    below-limit fixture would silently assert nothing). The window is
    the FIRST `limit` rows above the cursor (ORDER BY seq ASC before
    LIMIT) — the pull-model digest contract."""
    seqs = _seed_n_messages(repo, room_id, tree, 7)
    assert seqs == [1, 2, 3, 4, 5, 6, 7]
    window = repo.list_messages(
        room_id, caller_instance_id=tree["owner"], after_seq=0, limit=3
    )
    assert [m["seq"] for m in window] == [1, 2, 3]


def test_list_messages_after_seq_boundary_is_exclusive(repo, room_id, tree):
    """O-2 pin: the boundary row AT after_seq is EXCLUDED (`seq >
    after_seq` — strict greater-than). The window resumes at
    after_seq+1: with rows 1..7 and after_seq=4, the returned window is
    [5, 6, 7] — row 4 itself is never included. This is the exact
    implemented contract (repository list_messages: RoomMessage.seq >
    after_seq); recorded as A-P3-9's neighbor in the appendix."""
    _seed_n_messages(repo, room_id, tree, 7)
    window = repo.list_messages(
        room_id, caller_instance_id=tree["owner"], after_seq=4, limit=10
    )
    assert [m["seq"] for m in window] == [5, 6, 7]
    # The same exclusion at an interior boundary: after_seq=3 → [4..7].
    window = repo.list_messages(
        room_id, caller_instance_id=tree["owner"], after_seq=3, limit=10
    )
    assert [m["seq"] for m in window] == [4, 5, 6, 7]


def test_list_messages_pagination_walk_covers_exactly_once(
    repo, room_id, tree
):
    """O-2 pin: walking consecutive after_seq=last-seen windows covers
    rows 1..7 exactly once — no duplicate, no loss. This is the
    digest/watermark walk the delivery cursor machinery relies on."""
    _seed_n_messages(repo, room_id, tree, 7)
    seen: list[int] = []
    cursor = 0
    while True:
        window = repo.list_messages(
            room_id, caller_instance_id=tree["owner"], after_seq=cursor, limit=3
        )
        if not window:
            break
        seqs = [m["seq"] for m in window]
        assert seqs == sorted(seqs)  # seq-ordered within the window
        seen.extend(seqs)
        cursor = seqs[-1]
    assert seen == [1, 2, 3, 4, 5, 6, 7]


def test_list_messages_after_seq_beyond_max_is_empty(repo, room_id, tree):
    _seed_n_messages(repo, room_id, tree, 3)
    assert (
        repo.list_messages(
            room_id, caller_instance_id=tree["owner"], after_seq=3, limit=10
        )
        == []
    )
    assert (
        repo.list_messages(
            room_id, caller_instance_id=tree["owner"], after_seq=99, limit=10
        )
        == []
    )


# ---------------------------------------------------------------------------
# O-3 (P3 carry-over) — literal cross-room deny + tree-scoped ancestor
# ALLOW (the read predicate's two-room behavior)
# ---------------------------------------------------------------------------


def _make_room_for(repo, *, name, tree_root, owner) -> str:
    return repo.create_room(
        name=name,
        tree_root_id=tree_root,
        owner_instance_id=owner,
        owner_member_name=f"lead-{name}",
    )["room"]["room_id"]


def test_cross_room_member_denied_reading_other_room(
    repo, engine, tree, room_id
):
    """O-3 pin (LITERAL cross-room deny): an ACTIVE member of room A
    gets typed not-found on room B — membership does NOT travel across
    rooms, and room B's owner-ancestry chain does not contain the
    member (different tree). Both directions pinned."""
    room_b = _make_room_for(
        repo, name="beta", tree_root=tree["outsider"], owner=tree["outsider"]
    )
    _seed_instance(engine, "beta-worker", tree["outsider"])
    _join_member(repo._engine, room_b, "beta-worker", "beta-w")

    # child-1 is an ACTIVE member of room A (the room_id fixture) —
    # and has NO relationship to room B's tree.
    with pytest.raises(RoomNotFoundError):
        repo.list_messages(room_b, caller_instance_id=tree["child1"])
    with pytest.raises(RoomNotFoundError):
        repo.unread_count(room_b, caller_instance_id=tree["child1"])
    # The literal reverse: room B's active member on room A.
    with pytest.raises(RoomNotFoundError):
        repo.list_messages(room_id, caller_instance_id="beta-worker")


def test_tree_scoped_ancestor_allow_reads_both_same_tree_rooms(
    repo, engine, tree, room_id
):
    """O-3 pin (tree-scoped ancestor ALLOW): grand-1 sits ABOVE the
    owner (parent-1) of BOTH same-tree rooms and reads BOTH via the
    owner-ancestry chain — with ZERO membership rows in either room.
    The scope is the CHAIN, per room; membership is irrelevant."""
    room_b = _make_room_for(
        repo, name="beta", tree_root=tree["root"], owner=tree["owner"]
    )
    _append(repo, room_id, tree, "in room A", author="owner")
    # Room B's owner member name is "lead-beta" (per-room name, the
    # fixture helper suffixes it) — append through the repo directly.
    repo.append_message(
        room_id=room_b,
        author_instance_id=tree["owner"],
        author_name="lead-beta",
        text_body="in room B",
    )
    # grand-1 has NO membership row in either room.
    assert repo.get_member(room_id, tree["root"]) is None
    assert repo.get_member(room_b, tree["root"]) is None
    assert len(repo.list_messages(room_id, caller_instance_id=tree["root"])) == 1
    assert len(repo.list_messages(room_b, caller_instance_id=tree["root"])) == 1


def test_ancestry_scope_does_not_cross_trees(repo, engine, tree):
    """O-3 pin (tree-SCOPED, negative leg): grand-1's ancestry grants
    nothing on a room owned OUTSIDE its tree — the chain walks UP from
    room B's OWNER (beta-owner → beta-root) and never reaches
    grand-1. Ancestry is per-room-owner, never global."""
    _seed_instance(engine, "beta-root", None)
    _seed_instance(engine, "beta-owner", "beta-root")
    room_b = _make_room_for(
        repo, name="beta", tree_root="beta-root", owner="beta-owner"
    )
    _seed_instance(engine, "beta-worker", "beta-owner")
    _join_member(repo._engine, room_b, "beta-worker", "beta-w")
    with pytest.raises(RoomNotFoundError):
        repo.list_messages(room_b, caller_instance_id=tree["root"])


# ---------------------------------------------------------------------------
# O-6 (P3 carry-over) — corrupt tagged_members JSON: neither raises nor
# silently vanishes (A-P3-9: it WARNs with the row identity)
# ---------------------------------------------------------------------------


def test_corrupt_tagged_json_warns_and_excludes_row(
    repo, engine, room_id, tree, caplog
):
    """O-6 pin: a corrupt tagged_members payload (external mutation —
    the only writer always binds valid JSON) makes
    derive_undelivered_tagged neither raise nor SILENTLY vanish the
    row: the corrupt row is excluded from the pending set AND a
    WARNING carrying the room identity is emitted (A-P3-9)."""
    _append(repo, room_id, tree, "tagged post", tagged=["worker-a"])
    with engine.connect() as conn:
        conn.execute(
            text(
                "UPDATE room_messages SET tagged_members = '{corrupt' "
                "WHERE room_id = :r"
            ),
            {"r": room_id},
        )
        conn.commit()
    with caplog.at_level(
        logging.WARNING, logger="daemon.repositories.room.repository"
    ):
        pending = repo.derive_undelivered_tagged()
    # The corrupt row cannot be tag-delivered — excluded from pending.
    assert pending == []
    corrupt_logs = [
        r for r in caplog.records if "corrupt" in r.getMessage().lower()
    ]
    assert corrupt_logs, (
        "the corrupt row must announce itself — a silent exclusion is "
        "exactly the under-delivery hazard A-P3-9 closes"
    )
    assert room_id in corrupt_logs[0].getMessage()


# ---------------------------------------------------------------------------
# Item 10 (P3 carry-over) — purge-path FK integrity classification
# ---------------------------------------------------------------------------


class TestPurgeFingerprintClassification:
    def _synth(self, msg: str) -> IntegrityError:
        return IntegrityError("stmt", {}, Exception(msg))

    def test_fk_shapes_are_classified_both_drivers(self):
        """Both FK fingerprint shapes label the purge failure as an FK
        integrity failure (PG named-constraint prose / SQLite terse
        form) — and both stay the BASE RoomError type (the classifier
        shapes the message, never the type — no new surface)."""
        from daemon.repositories.room.repository import (
            is_purge_fk_integrity,
            raise_typed_purge_integrity,
        )

        pg_fk = self._synth(
            'UPDATE/DELETE violates foreign key constraint '
            '"fk_room_messages_room_id_chatrooms" on table "room_messages"'
        )
        sqlite_fk = self._synth("FOREIGN KEY constraint failed")
        for exc in (pg_fk, sqlite_fk):
            assert is_purge_fk_integrity(exc) is True
            with pytest.raises(RoomError) as err:
                raise_typed_purge_integrity(exc, "r1")
            assert "purge FK integrity failure" in str(err.value)
            assert not isinstance(err.value, MemberNameCollisionError)

    def test_non_fk_stays_generic_purge_label(self):
        """A UNIQUE-shaped purge failure keeps the generic purge label
        (the FK label is reserved — no fingerprint over-match)."""
        from daemon.repositories.room.repository import (
            is_purge_fk_integrity,
            raise_typed_purge_integrity,
        )

        uniq = self._synth(
            "UNIQUE constraint failed: chatrooms.room_id"
        )
        assert is_purge_fk_integrity(uniq) is False
        with pytest.raises(RoomError) as err:
            raise_typed_purge_integrity(uniq, "r1")
        assert "purge integrity failure" in str(err.value)
        assert "FK" not in str(err.value)

    def test_healthy_purge_path_still_succeeds(self, repo, engine, room_id, tree):
        """The classification is classification-only: the healthy purge
        path is untouched (room gone, typed not-found on the read
        surface, exactly one content-free event)."""
        out = repo.purge_room(room_id, reason="classify-healthy")
        assert out["room_id"] == room_id
        assert repo.get_room(room_id) is None
        with pytest.raises(RoomNotFoundError):
            repo.list_messages(room_id, caller_instance_id=tree["owner"])


# ---------------------------------------------------------------------------
# (i) the create-path room cap (P5 review re-gate / A-P5-14)
# ---------------------------------------------------------------------------


def _fill_tree_with_active_rooms(repo, tree, n: int) -> list[str]:
    """Seed ``n`` ACTIVE rooms in the tree through ``create_room`` —
    the shared setup of both cap tests (identical create kwargs); the
    room ids are returned for tests that need to close one later."""
    return [
        repo.create_room(
            name=f"crowd-{i}",
            tree_root_id=tree["root"],
            owner_instance_id=tree["owner"],
            owner_member_name=f"lead-{i}",
        )["room"]["room_id"]
        for i in range(n)
    ]


def test_create_room_refuses_the_ninth_active_room_in_a_tree(repo, tree):
    """The create path enforces the tree's active-room budget
    (``ROOM_MAX_ACTIVE_ROOMS_PER_TREE`` = 8), fail-closed BEFORE the
    insert, raising the SAME typed error the join path raises (one
    condition, one error type)."""
    _fill_tree_with_active_rooms(repo, tree, 8)
    # 8 ACTIVE rooms — at the cap; the next create is the 9th.
    with pytest.raises(RoomJoinRoomCapError) as excinfo:
        repo.create_room(
            name="one-too-many",
            tree_root_id=tree["root"],
            owner_instance_id=tree["owner"],
            owner_member_name="lead-x",
        )
    assert "ROOM_MAX_ACTIVE_ROOMS_PER_TREE" in str(excinfo.value)
    # The refusal inserted NOTHING — still 8 rows for the tree.
    with Session(repo._engine) as s:
        held = len(
            s.exec(
                select(ChatRoom).where(ChatRoom.tree_root_id == tree["root"])
            ).all()
        )
    assert held == 8, held


def test_create_room_cap_counts_active_only_closed_frees_the_slot(repo, tree):
    """The cap counts ACTIVE rooms only — closing a room frees its
    slot (the same counting base as the join path's cap)."""
    rids = _fill_tree_with_active_rooms(repo, tree, 8)
    with pytest.raises(RoomJoinRoomCapError):
        repo.create_room(
            name="blocked",
            tree_root_id=tree["root"],
            owner_instance_id=tree["owner"],
            owner_member_name="lead-blocked",
        )
    # Close one sibling → 7 ACTIVE → the create fits again.
    with Session(repo._engine) as s:
        room = s.get(ChatRoom, rids[0])
        room.state = "closed"
        s.add(room)
        s.commit()
    out = repo.create_room(
        name="fits-now",
        tree_root_id=tree["root"],
        owner_instance_id=tree["owner"],
        owner_member_name="lead-fits",
    )
    assert out["room"]["state"] == "active"
    assert out["owner_member"]["member_name"] == "lead-fits"


# ---------------------------------------------------------------------------
# Deliverable C — tag filter + append bind + get_system_room + PG drift pin
# ---------------------------------------------------------------------------


def test_list_messages_tag_filter_returns_only_carrying_rows(repo, room_id):
    rid = room_id
    # post a tagged message
    repo.append_message(
        room_id=rid, author_instance_id="child-1", author_name="worker-a",
        text_body="tagged", tags=["backend"],
    )
    repo.append_message(
        room_id=rid, author_instance_id="child-1", author_name="worker-a",
        text_body="untagged",
    )
    rows = repo.list_messages(room_id=rid, caller_instance_id="child-1", tag="backend")
    assert len(rows) == 1
    assert rows[0]["text"] == "tagged"


def test_list_messages_limit_zero_raises_before_db(repo, room_id):
    import pytest as _p
    with _p.raises(ValueError):
        repo.list_messages(room_id=room_id, caller_instance_id="child-1", limit=0, tag="backend")


def test_list_messages_unknown_tag_empty_page(repo, room_id):
    repo.append_message(
        room_id=room_id, author_instance_id="child-1", author_name="worker-a",
        text_body="x", tags=["backend"],
    )
    rows = repo.list_messages(room_id=room_id, caller_instance_id="child-1", tag="nope")
    assert rows == []


def test_list_messages_scalar_json_not_matched(repo, room_id):
    # manually insert a scalar-JSON tags row via raw SQL to prove json_type guard
    from sqlalchemy import text as _t
    # append a normal message first to get seq
    r = repo.append_message(
        room_id=room_id, author_instance_id="child-1", author_name="worker-a",
        text_body="scalar", tags=["backend"],
    )
    # overwrite tags to a scalar JSON string directly
    with repo._engine.begin() as conn:
        conn.execute(_t("UPDATE room_messages SET tags = '\"backend\"' WHERE id = :id"), {"id": r["id"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id="child-1", tag="backend")
    # the scalar row must NOT be returned (json_type != array)
    assert all(row.get("text") != "scalar" for row in rows)


def test_list_messages_require_room_access_gates(repo, room_id):
    import pytest as _p
    with _p.raises(Exception):
        repo.list_messages(room_id=room_id, caller_instance_id="outsider-xyz", tag="backend")


def test_append_bind_tags_stored_and_none_null(repo, room_id):
    r = repo.append_message(
        room_id=room_id, author_instance_id="child-1", author_name="worker-a",
        text_body="t", tags=["a", "b"],
    )
    assert r["tags"] == ["a", "b"]
    # read back
    rows = repo.list_messages(room_id=room_id, caller_instance_id="child-1")
    assert any(row.get("tags") == ["a", "b"] for row in rows)
    r2 = repo.append_message(
        room_id=room_id, author_instance_id="child-1", author_name="worker-a",
        text_body="n", tags=None,
    )
    assert r2["tags"] is None


def test_pg_drift_pin_compiles_cast_contains():
    from sqlalchemy import select
    from sqlalchemy.dialects import postgresql
    from daemon.repositories.room.models import RoomMessage
    from daemon.repositories.room.repository import _build_tag_filter
    stmt = select(RoomMessage).where(_build_tag_filter("backend", "postgresql"))
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "@>" in sql
    assert "LIKE" not in sql


def test_sqlite_branch_has_no_jsonb_token():
    from sqlalchemy import select
    from daemon.repositories.room.models import RoomMessage
    from daemon.repositories.room.repository import _build_tag_filter
    stmt = select(RoomMessage).where(_build_tag_filter("backend", "sqlite"))
    sql = str(stmt.compile())
    assert "JSONB" not in sql.upper()
    assert "json_each" in sql


def test_get_system_room_owner_conjunct_refuses_foreign_owned_marker(repo, tree):
    """The OWNER conjunct refuses the foreign-owned marker — and the
    tie-break across TWO ACTIVE markers is UNREACHABLE (the database
    refuses the second ACTIVE row of that kind).

    The old name promised a tie-break leg that the DB-level invariant
    makes unconstructible; this name states what the test actually
    asserts.
    """
    root = tree["root"]
    # A-7 re-pin (SYSTEM-LEVEL COMMISSION #2): the DB-level invariant
    # ``uq_chatrooms_system_kind_active`` admits AT MOST ONE ACTIVE row
    # per ``system_kind`` ⇒ the two markers cannot both be ACTIVE. The
    # OWNED marker is created and CLOSED first (through the production
    # close path), so the foreign-owned marker is the only ACTIVE one.
    r1 = repo.create_room(
        name="ari-room", tree_root_id=root, owner_instance_id=root,
        owner_member_name="owner", system_kind="ari_room",
    )
    rid1 = r1["room"]["room_id"]
    repo.close_room(rid1, owner_instance_id=root)
    # foreign-owned marker (different owner) should be found by probe but not get_system_room
    r2 = repo.create_room(
        name="ari-room", tree_root_id=root, owner_instance_id="someone-else",
        owner_member_name="x", system_kind="ari_room",
    )
    # get_system_room with owner=root returns NOTHING: the owner
    # conjunct refuses the foreign-owned marker even when it is the
    # only ACTIVE row of that kind (the stronger form of the pin).
    found = repo.get_system_room(root, "ari_room", "ari-room")
    assert found is None, found
    # probe finds any owner — the foreign-owned ACTIVE marker.
    probe = repo.find_system_room_any_owner(root, "ari_room", "ari-room")
    assert probe is not None
    assert probe["room_id"] == r2["room"]["room_id"], probe
    # The tie-break across two ACTIVE markers is no longer reachable —
    # the database refuses the second ACTIVE row of that kind (the new
    # truth this re-pin asserts, not merely a green run).
    with pytest.raises(RoomError):
        repo.create_room(
            name="ari-room", tree_root_id=root, owner_instance_id=root,
            owner_member_name="owner", system_kind="ari_room",
        )


# ── W18: tag-filtered read returns history from a now-terminal member ──
def test_tag_filtered_read_history_from_terminal_member(repo, room_id, tree):
    # post a tagged message
    repo.append_message(
        room_id=room_id, author_instance_id=tree["child1"], author_name="worker-a",
        text_body="tagged", tags=["backend"],
    )
    # make child-1 terminal
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(repo._engine) as s:
        inst = s.get(Instance, tree["child1"])
        if inst is not None:
            inst.status = "completed"
            s.add(inst); s.commit()
    # tag-filtered read still returns the history
    rows = repo.list_messages(room_id=room_id, caller_instance_id=tree["owner"], tag="backend")
    assert len(rows) >= 1
    assert rows[0]["text"] == "tagged"
