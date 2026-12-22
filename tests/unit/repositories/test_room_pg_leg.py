"""The PostgreSQL leg of the room substrate's new statements.

WHY THIS FILE EXISTS
--------------------
The "Ari Room delivery truthfulness v1" lane's new SQL was exercised on
SQLite only (the house room harness). The live nest runs PostgreSQL, so
the commissioner's ruling is that SQLite-only is NOT a gate: every NEW
SQL statement must be PROVEN on real PostgreSQL. This leg does exactly
that against the house's disposable PG (local, PostgreSQL 16) inside a
throwaway scratch schema — no production change, no live database.

THE STATEMENTS COVERED (the commissioner's list)
-----------------------------------------------
1. ``RoomRepository.derive_pending_for_member`` (the FOR-YOU
   projection): addressed-only ⇒ pending,``is_interrupt=False``; tagged
   ⇒ pending, ``is_interrupt=True``; at/below the cursor pair ⇒ not
   pending; the member's OWN post ⇒ excluded; another member's row ⇒
   excluded; the newest-``limit`` behaviour; and the JSONB
   NATIVE-LIST decode path PG exercises (SQLite hands back TEXT).
2. ``RoomRepository.advance_delivered_cursor`` (the monotonic MAX
   guard): it advances, it never moves backwards, and the advanced row
   leaves ``derive_pending_for_member``.
3. ``RoomRepository.unread_count_excluding_self``.
4. ``RoomRepository.get_instance_liveness`` + the BULK
   ``list_instance_liveness``: status, the age from
   ``last_activity_at``, the supersession flag, and ONE statement for
   N ids.
5. RESTART SURVIVAL: a FRESH engine + repository over the same schema
   derives the same pending rows (the durable substrate, not
   in-process state).
6. ``ReviveBudget`` (no PG needed): a fresh ledger starts empty (a
   restart resets it — the documented trade), the rolling-hour cap
   (3 allowed, the 4th refused), per-seat independence, and pruning.

MARKER CONTRACT + FAIL-LOUD
--------------------------
The nine PG-requiring tests carry ``@pytest.mark.postgres``: the
house's ``addopts`` (``-m 'not postgres ...'``) DESELECTS them from the
default suite, and the explicit ``pytest -m postgres`` run SELECTS them
(the CLI ``-m`` overrides the addopts filter). The marker is selection
only — it never changes a test body: when the leg IS selected and
PostgreSQL is unconfigured, refused or unreachable, the PG tests FAIL
with a diagnostic message (see ``tests/helpers/room_pg_harness.py``),
never skip: a skip would turn a gate into a disclosure.

The three non-PG pins (the two ``ReviveBudget`` ones and the coordinate
fence) carry NO marker, so they keep running in the default suite.

FENCES
------
The harness refuses a non-loopback host (never the live nest at
10.44.0.2) and a live-shaped database name, creates its tables in a
scratch ``room_pg_<hex>`` schema only (``search_path`` carries NO
``public``), and drops that schema in a ``finally``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlmodel import Session

from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import ChatRoomMember
from daemon.repositories.room.repository import RoomRepository
from daemon.repositories.supersession.models import InstanceSupersession
from daemon.services.room_revive import ReviveBudget
from tests.helpers import room_pg_harness
from tests.helpers.room_pg_harness import RoomPGScratch, pg_room_scratch

#: The seats used across the legs (the same matrix names the SQLite pin
#: uses: tests/unit/repositories/test_room_liveness_core.py).
OWNER = "lead-1"
MEMBER = "worker-a-1"          # the member under test (member_name "worker-a")
OTHER = "worker-b-1"           # another member (member_name "worker-b")
STRANGER = "worker-c-1"        # a member of another room

LONG_TEXT = "x" * 300


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def pg_scratch() -> RoomPGScratch:
    """The disposable scratch schema + its engine (dropped on teardown)."""
    with pg_room_scratch() as scratch:
        yield scratch


@pytest.fixture
def repo(pg_scratch: RoomPGScratch) -> RoomRepository:
    return RoomRepository(pg_scratch.engine)


@pytest.fixture
def select_counter(pg_scratch: RoomPGScratch) -> dict[str, int]:
    """Count the SELECT statements the repository issues on this engine.

    The INTERCEPTION COUNTER: "nothing pending" is only a real result if
    the query ran, and the bulk liveness pin proves N ids cost ONE
    statement.
    """
    counter = {"selects": 0}

    @event.listens_for(pg_scratch.engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    yield counter

    event.remove(pg_scratch.engine, "before_cursor_execute", _count)


# ---------------------------------------------------------------------------
# Seeding helpers
# ---------------------------------------------------------------------------


def _seed_instance(
    engine: Engine,
    instance_id: str,
    *,
    status: str = "idle",
    last_activity_at: datetime | None = None,
) -> None:
    with Session(engine) as s:
        s.add(
            Instance(
                instance_id=instance_id,
                agent_id="ari",
                agent_dir="/agents/ari",
                status=status,
                last_activity_at=last_activity_at,
            )
        )
        s.commit()


def _join_member(
    engine: Engine, room_id: str, instance_id: str, member_name: str
) -> None:
    with Session(engine) as s:
        s.add(
            ChatRoomMember(
                room_id=room_id,
                instance_id=instance_id,
                member_name=member_name,
                agent_id="ari",
                role="child",
                joined_at="2026-12-21T08:00:00+00:00",
                last_read_seq=0,
                last_delivered_seq=0,
                state="active",
            )
        )
        s.commit()


def _set_cursors(
    engine: Engine,
    room_id: str,
    instance_id: str,
    *,
    read: int,
    delivered: int,
) -> None:
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (room_id, instance_id))
        assert row is not None, "the member row must exist before cursors move"
        row.last_read_seq = read
        row.last_delivered_seq = delivered
        s.add(row)
        s.commit()


def _cursor_pair(
    engine: Engine, room_id: str, instance_id: str
) -> tuple[int, int]:
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (room_id, instance_id))
        assert row is not None
        return int(row.last_read_seq), int(row.last_delivered_seq)


def _write_supersession(
    engine: Engine, predecessor_instance_id: str, successor_instance_id: str
) -> None:
    with Session(engine) as s:
        s.add(
            InstanceSupersession(
                predecessor_instance_id=predecessor_instance_id,
                successor_instance_id=successor_instance_id,
                binding_source_id="src-1",
                binding_external_user_id="user-1",
                status="committed",
            )
        )
        s.commit()


@pytest.fixture
def room_id(repo: RoomRepository, pg_scratch: RoomPGScratch) -> str:
    """A room with an owner and two child members, all real instance rows."""
    engine = pg_scratch.engine
    _seed_instance(engine, OWNER, status="idle")
    _seed_instance(engine, MEMBER, status="completed")
    _seed_instance(engine, OTHER, status="idle")
    _seed_instance(engine, STRANGER, status="idle")
    out = repo.create_room(
        name="ari-room",
        tree_root_id="root-1",
        owner_instance_id=OWNER,
        owner_member_name="lead",
    )
    rid = out["room"]["room_id"]
    _join_member(engine, rid, MEMBER, "worker-a")
    _join_member(engine, rid, OTHER, "worker-b")
    return rid


@pytest.fixture
def pending_room(
    repo: RoomRepository, room_id: str, pg_scratch: RoomPGScratch
) -> dict:
    """The discriminating pending matrix (the SQLite pin's, on PG).

    The member ``worker-a`` (instance ``MEMBER``) carries the cursor
    pair ``last_read_seq=5`` / ``last_delivered_seq=3``. The rows:

    ===  ====  ==========================  ==============================
    seq  by    addressed / tagged           verdict
    ===  ====  ==========================  ==============================
    1    other tagged worker-a              below the cursor pair
    2    other addressed worker-a           below the cursor pair
    3    lead  tagged worker-b              another member's row
    4    other tagged worker-a              above DELIVERED, below READ
                                           (the AND-vs-OR discriminator)
    5    lead  tagged worker-b              another member's row (at the
                                           read cursor)
    6    MEMBER tagged worker-a             the MEMBER'S OWN post, above
                                           BOTH cursors
    7    lead  addressed worker-b           another member's row, above
                                           both cursors
    8    other tagged worker-a              PENDING — interrupt
    9    other addressed worker-a           PENDING — route (long text)
    ===  ====  ==========================  ==============================
    """
    appended = {}
    appended["tagged_below"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OTHER,
        author_name="worker-b",
        text_body="below the cursor pair",
        tagged_members=["worker-a"],
    )
    appended["addressed_below"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OTHER,
        author_name="worker-b",
        text_body="below the cursor pair too",
        addressed_members=["worker-a"],
    )
    appended["other_member_below"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OWNER,
        author_name="lead",
        text_body="another member's row",
        tagged_members=["worker-b"],
    )
    appended["cursor_sensitive"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OTHER,
        author_name="worker-b",
        text_body="above delivered, below read",
        tagged_members=["worker-a"],
    )
    appended["other_member_at_cursor"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OWNER,
        author_name="lead",
        text_body="another member's row at the read cursor",
        tagged_members=["worker-b"],
    )
    appended["own_post"] = repo.append_message(
        room_id=room_id,
        author_instance_id=MEMBER,
        author_name="worker-a",
        text_body="the member's own post",
        tagged_members=["worker-a"],
    )
    appended["other_member_above"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OWNER,
        author_name="lead",
        text_body="another member's row above both cursors",
        addressed_members=["worker-b"],
    )
    appended["pending_interrupt"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OTHER,
        author_name="worker-b",
        text_body="waiting for you",
        tagged_members=["worker-a"],
    )
    appended["pending_route"] = repo.append_message(
        room_id=room_id,
        author_instance_id=OTHER,
        author_name="worker-b",
        text_body=LONG_TEXT,
        addressed_members=["worker-a"],
    )
    _set_cursors(pg_scratch.engine, room_id, MEMBER, read=5, delivered=3)
    return appended


# ===========================================================================
# 1. derive_pending_for_member — the FOR-YOU projection
# ===========================================================================


@pytest.mark.postgres
def test_derive_pending_full_conjunct_matrix(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """Every conjunct of the derivation, executed by PostgreSQL."""
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    seqs = [r["seq"] for r in rows]
    assert seqs == [8, 9], (
        "the pending set must be exactly the two rows above BOTH cursors "
        f"that name this member; got {seqs}"
    )
    # the TAGGED row is an INTERRUPT; the ADDRESSED-only row is a route
    assert rows[0]["is_interrupt"] is True
    assert rows[1]["is_interrupt"] is False
    # the row identity is the durable message id
    assert rows[0]["id"] == pending_room["pending_interrupt"]["id"]
    assert rows[1]["id"] == pending_room["pending_route"]["id"]
    assert rows[0]["author_instance_id"] == OTHER
    assert rows[0]["author_name"] == "worker-b"
    assert rows[0]["kind"] == "message"
    # the text is capped at 200 chars
    assert rows[1]["text"] == LONG_TEXT[:200]
    assert len(rows[1]["text"]) == 200
    # the member's OWN post never counts
    assert all(r["author_instance_id"] != MEMBER for r in rows)
    assert pending_room["own_post"]["seq"] not in seqs
    # another member's row never counts
    assert pending_room["other_member_above"]["seq"] not in seqs
    # a row at/below the cursor pair never counts
    for below in (
        "tagged_below",
        "addressed_below",
        "other_member_below",
        "cursor_sensitive",
        "other_member_at_cursor",
    ):
        assert pending_room[below]["seq"] not in seqs


@pytest.mark.postgres
def test_derive_pending_native_jsonb_list_path(
    repo: RoomRepository,
    room_id: str,
    pending_room: dict,
    pg_scratch: RoomPGScratch,
):
    """PG hands the member-list columns back as NATIVE LISTS.

    The repository's ``_decode_member_list`` must accept that shape
    (``json.loads`` on a native list would TypeError into the except and
    silently drop the row). Prove the raw PG value IS a list, and that
    the derivation consuming it returns the same rows.
    """
    with Session(pg_scratch.engine) as s:
        tagged = s.execute(
            text(
                "SELECT tagged_members FROM room_messages"
                " WHERE room_id = :r AND seq = :s"
            ),
            {"r": room_id, "s": pending_room["pending_interrupt"]["seq"]},
        ).scalar()
        addressed = s.execute(
            text(
                "SELECT addressed_members FROM room_messages"
                " WHERE room_id = :r AND seq = :s"
            ),
            {"r": room_id, "s": pending_room["pending_route"]["seq"]},
        ).scalar()
    # The raw column value on PG is a Python list, not a JSON string.
    assert isinstance(tagged, list) and tagged == ["worker-a"]
    assert isinstance(addressed, list) and addressed == ["worker-a"]
    # ... and the derivation over those same rows still finds them.
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    assert [r["seq"] for r in rows] == [8, 9]


@pytest.mark.postgres
def test_derive_pending_limit_keeps_the_newest(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """Over the limit, the NEWEST rows are kept (still seq-ascending)."""
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a", limit=1
    )
    assert [r["seq"] for r in rows] == [9]


@pytest.mark.postgres
def test_derive_pending_empty_is_a_real_result(
    repo: RoomRepository,
    room_id: str,
    pending_room: dict,
    select_counter: dict[str, int],
):
    """A member who was never named has nothing pending — and we queried."""
    select_counter["selects"] = 0
    rows = repo.derive_pending_for_member(
        room_id, instance_id=STRANGER, member_name="worker-c"
    )
    assert select_counter["selects"] >= 1, "the derivation must query the substrate"
    assert rows == []


# ===========================================================================
# 2. advance_delivered_cursor — the monotonic MAX guard
# ===========================================================================


@pytest.mark.postgres
def test_advance_delivered_cursor_is_monotonic_and_derives_away(
    repo: RoomRepository,
    room_id: str,
    pending_room: dict,
    pg_scratch: RoomPGScratch,
):
    """It advances, never moves backwards, and the row drops out."""
    # baseline: both rows pending
    assert [
        r["seq"]
        for r in repo.derive_pending_for_member(
            room_id, instance_id=MEMBER, member_name="worker-a"
        )
    ] == [8, 9]
    # advance to 8 ⇒ True, and row 8 leaves the derivation
    assert repo.advance_delivered_cursor(room_id, MEMBER, 8) is True
    assert _cursor_pair(pg_scratch.engine, room_id, MEMBER) == (5, 8)
    assert [
        r["seq"]
        for r in repo.derive_pending_for_member(
            room_id, instance_id=MEMBER, member_name="worker-a"
        )
    ] == [9]
    # a BACKWARDS advance is refused by the MAX guard ...
    assert repo.advance_delivered_cursor(room_id, MEMBER, 4) is False
    # ... and the cursor really did not move: row 8 is still gone
    assert _cursor_pair(pg_scratch.engine, room_id, MEMBER) == (5, 8)
    assert [
        r["seq"]
        for r in repo.derive_pending_for_member(
            room_id, instance_id=MEMBER, member_name="worker-a"
        )
    ] == [9]
    # the read cursor shares the same guard (one _advance_cursor body)
    assert repo.advance_read_cursor(room_id, MEMBER, 9) is True
    assert repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    ) == []
    assert repo.advance_read_cursor(room_id, MEMBER, 5) is False
    assert _cursor_pair(pg_scratch.engine, room_id, MEMBER) == (9, 8)


# ===========================================================================
# 3. unread_count_excluding_self
# ===========================================================================


@pytest.mark.postgres
def test_unread_count_excluding_self(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """The own post is never unread work for its author."""
    # the member's read cursor is 5 ⇒ rows 6..9 are above it
    without_self = repo.unread_count_excluding_self(room_id, instance_id=MEMBER)
    assert without_self == 3, (
        "rows 6 (own), 7, 8, 9 are above the cursor, so 3 remain; got "
        f"{without_self}"
    )
    # the EXISTING unread count DOES count the member's own post
    with_self = repo.unread_count(room_id, caller_instance_id=MEMBER)
    assert with_self == 4
    assert without_self == with_self - 1


# ===========================================================================
# 4. get_instance_liveness + the bulk list_instance_liveness
# ===========================================================================


@pytest.mark.postgres
def test_liveness_single_and_bulk(
    repo: RoomRepository, room_id: str, pg_scratch: RoomPGScratch
):
    """Status, age from last_activity_at, superseded flag, bulk shape."""
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(seconds=120)).replace(tzinfo=None)
    # UPDATE the seat's last turn (the row already exists from the room
    # fixture — a second INSERT would hit the PK).
    with Session(pg_scratch.engine) as s:
        row = s.get(Instance, MEMBER)
        assert row is not None
        row.last_activity_at = recent
        s.add(row)
        s.commit()

    single = repo.get_instance_liveness(MEMBER)
    assert single is not None
    assert single["instance_id"] == MEMBER
    assert single["status"] == "completed"
    assert single["superseded"] is False
    assert single["last_turn_at"] is not None
    assert single["age_seconds"] is not None
    assert 115 <= single["age_seconds"] <= 125, (
        f"the age must come from last_activity_at (~120s); got "
        f"{single['age_seconds']}"
    )
    # a seat with no instances row proves nothing
    assert repo.get_instance_liveness("no-such-instance") is None

    # a supersession row fences the PREDECESSOR only
    _write_supersession(
        pg_scratch.engine,
        predecessor_instance_id=MEMBER,
        successor_instance_id=OTHER,
    )
    bulk = repo.list_instance_liveness([OWNER, MEMBER, OTHER, STRANGER])
    assert set(bulk) == {OWNER, MEMBER, OTHER, STRANGER}
    assert bulk[MEMBER]["superseded"] is True
    assert bulk[OTHER]["superseded"] is False
    assert bulk[OWNER]["superseded"] is False
    # a seat that never ran a turn has an UNKNOWN age
    assert bulk[OWNER]["last_turn_at"] is None
    assert bulk[OWNER]["age_seconds"] is None


@pytest.mark.postgres
def test_liveness_bulk_is_one_statement_for_n_ids(
    repo: RoomRepository,
    room_id: str,
    select_counter: dict[str, int],
):
    """The block-safe bulk read: ONE SELECT for N ids (never N)."""
    select_counter["selects"] = 0
    out = repo.list_instance_liveness([OWNER, MEMBER, OTHER, STRANGER])
    assert select_counter["selects"] == 1, (
        "the bulk liveness read must be ONE query for N ids; got "
        f"{select_counter['selects']} statements"
    )
    assert set(out) == {OWNER, MEMBER, OTHER, STRANGER}
    # an empty id list reads nothing at all
    select_counter["selects"] = 0
    assert repo.list_instance_liveness([]) == {}
    assert select_counter["selects"] == 0


# ===========================================================================
# 5. RESTART SURVIVAL — a fresh engine sees the same durable substrate
# ===========================================================================


@pytest.mark.postgres
def test_restart_survival_fresh_engine_same_derivation(
    repo: RoomRepository,
    room_id: str,
    pending_room: dict,
    pg_scratch: RoomPGScratch,
):
    """Dispose the engine; a FRESH engine + repository derive the same."""
    before = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    assert [r["seq"] for r in before] == [8, 9]
    before_unread = repo.unread_count_excluding_self(room_id, instance_id=MEMBER)
    assert before_unread == 3

    # A restart: every connection and every in-process object is gone.
    pg_scratch.engine.dispose()
    fresh = pg_scratch.fresh_engine()
    try:
        fresh_repo = RoomRepository(fresh)
        after = fresh_repo.derive_pending_for_member(
            room_id, instance_id=MEMBER, member_name="worker-a"
        )
        assert [(r["seq"], r["is_interrupt"]) for r in after] == [
            (8, True),
            (9, False),
        ], "the derivation must read the same durable rows after a restart"
        assert (
            fresh_repo.unread_count_excluding_self(room_id, instance_id=MEMBER)
            == before_unread
        )
    finally:
        fresh.dispose()


# ===========================================================================
# 6. ReviveBudget — the in-memory rolling-hour ledger (no PG needed)
# ===========================================================================


def test_revive_budget_starts_empty_and_a_restart_resets_it():
    """The ledger is in-memory by design: a fresh one starts empty."""
    spent = ReviveBudget()
    assert [spent.consume("seat-a", now=1000.0 + i) for i in range(3)] == [
        True,
        True,
        True,
    ]
    assert spent.consume("seat-a", now=1003.0) is False

    # A daemon restart = a new ledger. The documented trade: the budget
    # resets (it is a rate limit against a runaway sender, not durable
    # truth).
    restarted = ReviveBudget()
    assert restarted.peek("seat-a", now=1003.0) is True
    assert restarted.consume("seat-a", now=1003.0) is True
    # ... and the spent ledger really was the old one's state
    assert spent.peek("seat-a", now=1003.0) is False


def test_revive_budget_rolling_hour_and_per_seat():
    """3 allowed inside the hour, the 4th refused, per seat, pruned."""
    budget = ReviveBudget()
    assert budget.max_per_hour == 3
    t0 = 1000.0
    for i in range(3):
        assert budget.consume("seat-a", now=t0 + i) is True
    assert budget.consume("seat-a", now=t0 + 3) is False, (
        "the 4th revive inside the rolling hour must be refused"
    )
    # peek is read-only: it never spends
    assert budget.peek("seat-a", now=t0 + 3) is False
    assert budget.consume("seat-a", now=t0 + 3.5) is False
    # a DIFFERENT seat has its own budget
    assert budget.consume("seat-b", now=t0 + 3) is True
    # the window ROLLS: the entries older than an hour are pruned
    assert budget.consume("seat-a", now=t0 + 3601.0) is True


# ===========================================================================
# The coordinate fence (no PG needed) — the leg never contacts the live nest
# ===========================================================================


def test_coordinate_fence_refuses_live_database_and_non_loopback(
    monkeypatch: pytest.MonkeyPatch,
):
    """The harness refuses a live-shaped database and a non-loopback host."""
    for key, value in {
        "PG_TEST_HOST": "127.0.0.1",
        "PG_TEST_PORT": "5432",
        "PG_TEST_DB": "ensemble_test",
        "PG_TEST_USER": "user-1",
        "PG_TEST_PASSWORD": "not-a-real-password",
    }.items():
        monkeypatch.setenv(key, value)

    url = room_pg_harness._resolve_url()
    assert url.host == "127.0.0.1"
    assert url.database == "ensemble_test"

    # A LIVE database is refused whatever the environment says.
    monkeypatch.setenv("PG_TEST_DB", "ensemble_prod")
    with pytest.raises(pytest.fail.Exception):
        room_pg_harness._resolve_url()

    # The live nest's host is refused: the leg is LOCAL only.
    monkeypatch.setenv("PG_TEST_DB", "ensemble_test")
    monkeypatch.setenv("PG_TEST_HOST", "10.44.0.2")
    with pytest.raises(pytest.fail.Exception):
        room_pg_harness._resolve_url()

    # A missing coordinate is a LOUD failure, never a skip.
    monkeypatch.setenv("PG_TEST_HOST", "127.0.0.1")
    monkeypatch.delenv("PG_TEST_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(pytest.fail.Exception):
        room_pg_harness._resolve_url()
