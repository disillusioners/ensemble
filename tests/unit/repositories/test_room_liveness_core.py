"""Pins for the room liveness CORE — the "Ari Room delivery truthfulness v1"
foundation (policy + durable reads).

WHAT THIS FILE PINS
-------------------
The commission's foundation module ships TWO halves and this file pins
BOTH:

* the POLICY (``daemon/services/room_revive.py``) — the revive window,
  the per-seat rolling-hour revive budget, the kill-switch and the pure
  liveness classifier;
* the DURABLE READS (``daemon/repositories/room/repository.py``) — the
  bulk liveness read and the durable "waiting for me" derivation.

THE INVARIANTS THE PIN NAMES CARRY
----------------------------------
* ``I1`` — the liveness vocabulary + the classifier's four rules
  (terminal+recent ⇒ sleeping, terminal+old ⇒ gone, terminal+UNKNOWN
  age ⇒ gone, non-terminal ⇒ live, no row ⇒ gone);
* ``I2`` — the revive window (6h) and the per-seat rolling-hour budget
  (3) — the numbers the live measurement fixed;
* ``I3`` — the kill-switch (env, default ON);
* ``I4`` — the durable "waiting for me" derivation (rows addressed OR
  tagged to THIS member, above THIS member's cursor pair, own posts
  excluded);
* ``I5`` — the own-post exclusion (a member's own post is never
  unread work for it);
* ``I6`` — the superseded flag (a supersession row fences the seat);
* ``I7`` — the BULK read is ONE query for N ids (the ``[TEAM ROOM]``
  block must never issue N queries).

MUTATION-PROOF (the "a pin that withholds the CALL discriminates
nothing" rule)
-------------------------------------------------------------------------
Every pin is proven to discriminate by MUTATING THE IMPLEMENTATION
and showing the SAME pin body goes RED:

* the policy pins mutate the SOURCE of ``room_revive.py`` (the window
  flipped, the budget flipped, the kill-switch's env var renamed) and
  re-import the mutated module with ``importlib`` — the pin body is
  written against the CONTRACT values (21600 / 3 / the env var
  name), never against the module's own constants, so a flipped
  constant really moves the outcome;
* the repository pins mutate the SOURCE of ``repository.py`` (the
  own-post conjunct dropped, the cursor pair OR-ed, the containment
  filter removed, the supersession predicate dropped) and re-import
  the mutated module with ``importlib``.

The pins also carry an INTERCEPTION COUNTER (the SQLAlchemy
``before_cursor_execute`` hook): a pin that returns "nothing pending"
must PROVE it actually queried the database, so an empty result can
never be a vacuous pass.

Harness: real file-backed SQLite (per-connection PRAGMAs, NullPool —
the F9-parity harness of ``test_room_repository.py``), no daemon, no
network, no live database.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any, Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel

import daemon.repositories.event.models  # noqa: F401 — register events
import daemon.repositories.instance.models  # noqa: F401 — register instances
import daemon.repositories.supersession.models  # noqa: F401 — register supersessions
from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import ChatRoomMember
import daemon.repositories.room.repository as room_repository_module
from daemon.repositories.room.repository import RoomRepository
from daemon.services import room_revive
from daemon.services.room_revive import ReviveBudget

#: The SOURCE of the repository module — the mutation legs rewrite a
#: COPY of it and re-import it (never the repo bytes).
_REPOSITORY_SOURCE = Path(room_repository_module.__file__)


# ---------------------------------------------------------------------------
# The FROZEN contract values — the pins are written against THESE, never
# against the implementation's own constants (that is what makes a
# mutated constant go RED).
# ---------------------------------------------------------------------------

CONTRACT_WINDOW_SECONDS = 21600
CONTRACT_BUDGET_PER_HOUR = 3
CONTRACT_KILL_SWITCH_ENV = "ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED"

#: The seat ids used by the fixture.
OWNER = "lead-1"
MEMBER = "worker-a-1"          # the member under test (member_name "worker-a")
OTHER = "worker-b-1"           # another member (member_name "worker-b")
STRANGER = "worker-c-1"        # a member of another room


# ---------------------------------------------------------------------------
# Harness — file-backed SQLite (F9-parity), the statement counter
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = create_engine(
        f"sqlite:///{tmp_path}/room_liveness_core.db",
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


@pytest.fixture
def select_counter(engine: Engine) -> dict[str, int]:
    """Count the SELECT statements the repository issues.

    The INTERCEPTION COUNTER: a pin that asserts "nothing pending"
    must prove the read actually RAN (an empty result is only a real
    result if the query was issued), and the bulk-read pin proves the
    N-seat read costs ONE statement.
    """
    counter = {"selects": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    yield counter

    event.remove(engine, "before_cursor_execute", _count)


# ---------------------------------------------------------------------------
# Seeding helpers
# ---------------------------------------------------------------------------


def _seed_instance(
    engine: Engine,
    instance_id: str,
    *,
    status: str = "idle",
    last_activity_at=None,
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


def _write_supersession(
    engine: Engine, predecessor_instance_id: str, successor_instance_id: str
) -> None:
    """Insert ONE ``instance_supersessions`` row (the fence record)."""
    from daemon.repositories.supersession.models import InstanceSupersession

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
def room_id(repo: RoomRepository, engine: Engine) -> str:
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


LONG_TEXT = "x" * 300


@pytest.fixture
def pending_room(repo: RoomRepository, room_id: str, engine: Engine) -> dict:
    """A room whose pending set discriminates EVERY conjunct.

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
                                           BOTH cursors (the own-post
                                           discriminator)
    7    lead  addressed worker-b           another member's row, above
                                           both cursors (the containment
                                           discriminator)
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
    # The member's cursor pair: READ=5, DELIVERED=3.
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (room_id, MEMBER))
        assert row is not None
        row.last_read_seq = 5
        row.last_delivered_seq = 3
        s.add(row)
        s.commit()
    return appended


# ---------------------------------------------------------------------------
# The mutation machinery — importlib over a mutated SOURCE copy
# ---------------------------------------------------------------------------


def _load_mutated_module(
    tmp_path: Path, module_name: str, source_path: Path, replacements: list
) -> Any:
    """Import a MUTATED copy of ``source_path`` under ``module_name``.

    ``replacements`` is a list of ``(old, new)`` source pairs; the
    first occurrence of each ``old`` is replaced. An anchor that is not
    present is a FAILURE (a silent no-op replacement would make the
    mutation leg vacuous — the very thing the mutation rule forbids).
    """
    source = source_path.read_text()
    for old, new in replacements:
        assert old in source, (
            f"mutation anchor missing in {source_path.name}: {old!r}"
        )
        source = source.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(source)
    spec = importlib.util.spec_from_file_location(module_name, target)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ===========================================================================
# I1 — the liveness vocabulary + the pure classifier
# ===========================================================================


def _assert_classify_member_pin(mod) -> None:
    """The classifier pin body (run against the REAL and the MUTATED module)."""
    # terminal + age <= window ⇒ SLEEPING (the seat can be woken)
    assert (
        mod.classify_member(status="completed", age_seconds=CONTRACT_WINDOW_SECONDS)
        == mod.LIVENESS_SLEEPING
    ), "a terminal seat whose last turn is inside the window must be SLEEPING"
    # terminal + age > window ⇒ GONE (too old to wake)
    assert (
        mod.classify_member(
            status="completed", age_seconds=CONTRACT_WINDOW_SECONDS + 1
        )
        == mod.LIVENESS_GONE
    ), "a terminal seat older than the window must be GONE"
    # terminal + UNKNOWN age ⇒ GONE (fail-closed on evidence)
    assert (
        mod.classify_member(status="completed", age_seconds=None)
        == mod.LIVENESS_GONE
    ), "a terminal seat with an UNKNOWN age must be GONE (fail-closed)"
    # every terminal spelling ⇒ the same verdict
    for terminal in ("completed", "error", "terminated", "failed"):
        assert (
            mod.classify_member(status=terminal, age_seconds=60)
            == mod.LIVENESS_SLEEPING
        ), f"{terminal} must classify as SLEEPING when recent"
    # non-terminal ⇒ LIVE
    for live in ("running", "waiting", "idle", "queued", "waiting_children"):
        assert (
            mod.classify_member(status=live, age_seconds=None)
            == mod.LIVENESS_LIVE
        ), f"{live} must classify as LIVE"
    # paused ⇒ SLEEPING (not live, not gone)
    assert (
        mod.classify_member(status="paused", age_seconds=None)
        == mod.LIVENESS_SLEEPING
    ), "a paused seat is SLEEPING"
    # no row ⇒ GONE (fail-closed)
    assert (
        mod.classify_member(status=None, age_seconds=10) == mod.LIVENESS_GONE
    ), "a missing instance row must classify as GONE"
    # the CONTRACT values (the implementation's own constants are not
    # the oracle — that is what makes the mutation leg discriminate)
    assert mod.ROOM_REVIVE_WINDOW_SECONDS == CONTRACT_WINDOW_SECONDS
    assert mod.classify_member(status="completed", age_seconds=60) == (
        mod.LIVENESS_SLEEPING
    )


def test_pin_i1_classify_member_window_and_vocabulary():
    """I1 — the classifier's four rules + the liveness vocabulary."""
    _assert_classify_member_pin(room_revive)


def test_mutation_i1_classify_pin_goes_red_under_a_flipped_window(tmp_path):
    """MUTATION — the window flipped to 2h ⇒ the SAME pin body is RED.

    The pin body is written against the CONTRACT window (21600), not
    against the module's own constant, so a flipped constant really
    moves the classifier's verdict.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_revive_window_mutated",
        Path(room_revive.__file__),
        [
            (
                "ROOM_REVIVE_WINDOW_SECONDS: int = 21600",
                "ROOM_REVIVE_WINDOW_SECONDS: int = 7200",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_classify_member_pin(mutated)


# ===========================================================================
# I2 — the revive window constant + the per-seat rolling-hour budget
# ===========================================================================


def _assert_revive_budget_pin(mod) -> None:
    """The budget pin body (run against the REAL and the MUTATED module)."""
    budget = mod.ReviveBudget()
    # the first three revives of ONE seat are allowed
    assert budget.consume("seat-a", now=1000.0) is True
    assert budget.consume("seat-a", now=1001.0) is True
    assert budget.consume("seat-a", now=1002.0) is True
    # the FOURTH inside the rolling hour is refused
    assert budget.consume("seat-a", now=1003.0) is False, (
        "the 4th revive inside the rolling hour must be refused"
    )
    # peek is read-only — it must not spend the budget
    assert budget.peek("seat-a", now=1004.0) is False
    assert budget.consume("seat-a", now=1005.0) is False
    # the budget frees again after the hour
    assert budget.consume("seat-a", now=1000.0 + 3601.0) is True, (
        "the budget must free again after the rolling hour"
    )
    # a DIFFERENT seat has its own budget
    other = mod.ReviveBudget()
    assert other.consume("seat-b", now=1000.0) is True
    assert other.consume("seat-b", now=1001.0) is True
    assert other.consume("seat-b", now=1002.0) is True
    assert other.consume("seat-b", now=1003.0) is False
    # ... and seat-a's spent budget did not spend seat-b's
    assert other.peek("seat-b", now=1004.0) is False
    # the CONTRACT budget
    assert mod.ROOM_REVIVE_BUDGET_PER_HOUR == CONTRACT_BUDGET_PER_HOUR


def test_pin_i2_revive_budget_is_per_seat_rolling_hour():
    """I2 — the per-seat rolling-hour revive budget."""
    _assert_revive_budget_pin(room_revive)


def test_mutation_i2_budget_pin_goes_red_under_a_flipped_budget(tmp_path):
    """MUTATION — the budget flipped to 4 ⇒ the SAME pin body is RED."""
    mutated = _load_mutated_module(
        tmp_path,
        "room_revive_budget_mutated",
        Path(room_revive.__file__),
        [
            (
                "ROOM_REVIVE_BUDGET_PER_HOUR: int = 3",
                "ROOM_REVIVE_BUDGET_PER_HOUR: int = 4",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_revive_budget_pin(mutated)


def test_pin_i2_budget_is_in_memory_and_resets_per_instance():
    """I2 — two budget ledgers are independent (the ledger is per-instance RAM)."""
    first = ReviveBudget()
    second = ReviveBudget()
    assert first.consume("seat-a", now=0.0) is True
    assert second.consume("seat-a", now=0.0) is True
    assert second.peek("seat-a", now=0.0) is True


# ===========================================================================
# I3 — the kill-switch (env, default ON)
# ===========================================================================


def _assert_kill_switch_pin(mod, monkeypatch) -> None:
    """The kill-switch pin body (run against the REAL and the MUTATED module)."""
    monkeypatch.delenv(CONTRACT_KILL_SWITCH_ENV, raising=False)
    assert mod.resolve_room_revive_enabled() is True, (
        "the revive behaviour is ON by default"
    )
    for off in ("0", "false", "no", "off", "disabled", "OFF", "Disabled"):
        monkeypatch.setenv(CONTRACT_KILL_SWITCH_ENV, off)
        assert mod.resolve_room_revive_enabled() is False, (
            f"{off!r} must switch the revive behaviour OFF"
        )
    # an unknown value leaves the feature ON (the house env-flag policy)
    monkeypatch.setenv(CONTRACT_KILL_SWITCH_ENV, "maybe")
    assert mod.resolve_room_revive_enabled() is True
    # the CONTRACT env var name
    assert mod.ROOM_REVIVE_ENABLED_ENV == CONTRACT_KILL_SWITCH_ENV


def test_pin_i3_revive_kill_switch(monkeypatch):
    """I3 — the env kill-switch: off ⇒ False, unset ⇒ True."""
    _assert_kill_switch_pin(room_revive, monkeypatch)


def test_mutation_i3_kill_switch_pin_goes_red_under_a_renamed_env(
    tmp_path, monkeypatch
):
    """MUTATION — the kill-switch reads ANOTHER env var ⇒ the pin is RED.

    The pin body writes the CONTRACT env var, so a renamed variable
    leaves the feature ON and the behavioural assertion fails.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_revive_env_mutated",
        Path(room_revive.__file__),
        [
            (
                'ROOM_REVIVE_ENABLED_ENV = "ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED"',
                'ROOM_REVIVE_ENABLED_ENV = "ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLE"',
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_kill_switch_pin(mutated, monkeypatch)


# ===========================================================================
# I4 — the durable "waiting for me" derivation
# ===========================================================================


def _assert_pending_derivation_pin(repo, room_id: str, appended: dict) -> None:
    """The pending-derivation pin body (real + mutated repository)."""
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    seqs = [r["seq"] for r in rows]
    assert seqs == [8, 9], (
        f"the pending set must be exactly the two rows above BOTH cursors "
        f"that name this member — got {seqs}"
    )
    # the TAGGED row is an INTERRUPT; the ADDRESSED-only row is a route
    assert rows[0]["is_interrupt"] is True
    assert rows[1]["is_interrupt"] is False
    # the row identity is the durable message id
    assert rows[0]["id"] == appended["pending_interrupt"]["id"]
    assert rows[1]["id"] == appended["pending_route"]["id"]
    assert rows[0]["author_instance_id"] == OTHER
    assert rows[0]["author_name"] == "worker-b"
    assert rows[0]["kind"] == "message"
    # the text is capped at 200 chars
    assert rows[1]["text"] == LONG_TEXT[:200]
    assert len(rows[1]["text"]) == 200
    # the member's OWN post never counts
    assert all(r["author_instance_id"] != MEMBER for r in rows)
    # another member's row never counts
    assert appended["other_member_above"]["seq"] not in seqs
    # a row at/below the cursor pair never counts
    for below in (
        "tagged_below",
        "addressed_below",
        "other_member_below",
        "cursor_sensitive",
        "other_member_at_cursor",
    ):
        assert appended[below]["seq"] not in seqs


def test_pin_i4_derive_pending_for_member(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """I4 — the durable waiting-for-me derivation."""
    _assert_pending_derivation_pin(repo, room_id, pending_room)


def test_mutation_i4a_pending_pin_goes_red_without_the_own_post_exclusion(
    tmp_path, engine: Engine, room_id: str, pending_room: dict
):
    """MUTATION — the own-post conjunct dropped ⇒ the pin is RED."""
    mutated = _load_mutated_module(
        tmp_path,
        "room_repository_own_post_mutated",
        _REPOSITORY_SOURCE,
        [
            (
                '    "  AND msg.author_instance_id != :instance_id"\n'
                '    " ORDER BY msg.seq ASC"',
                '    " ORDER BY msg.seq ASC"',
            )
        ],
    )
    mutated_repo = mutated.RoomRepository(engine)
    with pytest.raises(AssertionError):
        _assert_pending_derivation_pin(mutated_repo, room_id, pending_room)


def test_mutation_i4b_pending_pin_goes_red_under_an_or_ed_cursor_pair(
    tmp_path, engine: Engine, room_id: str, pending_room: dict
):
    """MUTATION — the cursor pair OR-ed ⇒ the pin is RED.

    Exceeding BOTH cursors = exceeding the MAX; an ``OR`` degrades the
    predicate to exceed-the-MIN and resurrects already-delivered rows.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_repository_cursor_mutated",
        _REPOSITORY_SOURCE,
        [
            (
                "    \"  AND (msg.seq > m.last_read_seq AND msg.seq > "
                "m.last_delivered_seq)\"",
                "    \"  AND (msg.seq > m.last_read_seq OR msg.seq > "
                "m.last_delivered_seq)\"",
            )
        ],
    )
    mutated_repo = mutated.RoomRepository(engine)
    with pytest.raises(AssertionError):
        _assert_pending_derivation_pin(mutated_repo, room_id, pending_room)


def test_mutation_i4c_pending_pin_goes_red_without_the_containment_filter(
    tmp_path, engine: Engine, room_id: str, pending_room: dict
):
    """MUTATION — the tagged/addressed containment filter removed ⇒ RED."""
    mutated = _load_mutated_module(
        tmp_path,
        "room_repository_containment_mutated",
        _REPOSITORY_SOURCE,
        [
            (
                "                if not is_interrupt and member_name not in "
                "addressed:\n                    continue",
                "                if False:  # MUTATION: containment removed\n"
                "                    continue",
            )
        ],
    )
    mutated_repo = mutated.RoomRepository(engine)
    with pytest.raises(AssertionError):
        _assert_pending_derivation_pin(mutated_repo, room_id, pending_room)


def test_pin_i4_pending_read_actually_queries(
    repo: RoomRepository,
    room_id: str,
    pending_room: dict,
    select_counter: dict,
):
    """I4 — the empty pending set is a REAL result, not a vacuous one.

    The INTERCEPTION COUNTER: the read must have issued its SELECT
    (a projection that silently stopped querying would make every
    "nothing pending" assertion vacuous).
    """
    select_counter["selects"] = 0
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    assert select_counter["selects"] >= 1, "the derivation must query the substrate"
    assert rows, "the fixture's pending rows must be visible"
    # a member who was never named has NOTHING pending (and the read
    # still queried — the empty result is a real one)
    select_counter["selects"] = 0
    empty = repo.derive_pending_for_member(
        room_id, instance_id=STRANGER, member_name="worker-c"
    )
    assert select_counter["selects"] >= 1
    assert empty == []


def test_pin_i4_pending_limit_keeps_the_newest(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """I4 — over the limit, the NEWEST rows are kept (still seq-ascending)."""
    rows = repo.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a", limit=1
    )
    assert [r["seq"] for r in rows] == [9]


# ===========================================================================
# I5 — the own-post exclusion (the unread count)
# ===========================================================================


def _assert_unread_excluding_self_pin(repo, room_id: str) -> None:
    """The own-post-free unread count pin body (real + mutated repository)."""
    # the member's cursor is last_read_seq=5 ⇒ rows 6..9 are unread
    without_self = repo.unread_count_excluding_self(
        room_id, instance_id=MEMBER
    )
    assert without_self == 3, (
        "the unread count must exclude the member's OWN post — rows 6 "
        f"(own), 7, 8, 9 are above the cursor, so 3 remain; got "
        f"{without_self}"
    )
    # the EXISTING unread count DOES count the member's own post — the
    # pin is only meaningful if the two really differ
    with_self = repo.unread_count(room_id, caller_instance_id=MEMBER)
    assert with_self == 4, (
        f"the baseline unread count must still count the own post; got "
        f"{with_self}"
    )
    assert without_self == with_self - 1


def test_pin_i5_unread_count_excludes_own_posts(
    repo: RoomRepository, room_id: str, pending_room: dict
):
    """I5 — the member's own posts never count as unread work."""
    _assert_unread_excluding_self_pin(repo, room_id)


def test_mutation_i5_unread_pin_goes_red_without_the_own_post_exclusion(
    tmp_path, engine: Engine, room_id: str, pending_room: dict
):
    """MUTATION — the own-post conjunct dropped from the count ⇒ RED."""
    mutated = _load_mutated_module(
        tmp_path,
        "room_repository_unread_mutated",
        _REPOSITORY_SOURCE,
        [
            (
                '    "  AND msg.seq > m.last_read_seq"\n'
                '    "  AND msg.author_instance_id != :instance_id"',
                '    "  AND msg.seq > m.last_read_seq"',
            )
        ],
    )
    mutated_repo = mutated.RoomRepository(engine)
    with pytest.raises(AssertionError):
        _assert_unread_excluding_self_pin(mutated_repo, room_id)


# ===========================================================================
# I6 + I7 — the bulk liveness read + the superseded flag
# ===========================================================================


def _assert_liveness_superseded_pin(repo, engine: Engine) -> None:
    """The superseded-flag pin body (real + mutated repository)."""
    _write_supersession(engine, predecessor_instance_id=MEMBER, successor_instance_id=OTHER)
    out = repo.list_instance_liveness([MEMBER, OTHER])
    assert out[MEMBER]["superseded"] is True, (
        "a seat with a supersession row must come back superseded=True"
    )
    assert out[OTHER]["superseded"] is False, (
        "the SUCCESSOR is not the superseded seat — only the predecessor "
        "is fenced"
    )
    # a seat without a supersession row is not superseded
    assert out[MEMBER]["status"] == "completed"
    assert out[MEMBER]["instance_id"] == MEMBER
    assert out[MEMBER]["age_seconds"] is None or out[MEMBER]["age_seconds"] >= 0
    assert "last_turn_at" in out[MEMBER]


def test_pin_i6_bulk_liveness_reports_the_superseded_flag(
    repo: RoomRepository, engine: Engine, room_id: str
):
    """I6 — a seat with a supersession row comes back superseded=True."""
    _assert_liveness_superseded_pin(repo, engine)


def test_mutation_i6_liveness_pin_goes_red_without_the_supersession_predicate(
    tmp_path, engine: Engine, room_id: str
):
    """MUTATION — the supersession predicate dropped ⇒ the pin is RED."""
    mutated = _load_mutated_module(
        tmp_path,
        "room_repository_supersession_mutated",
        _REPOSITORY_SOURCE,
        [
            (
                '    " EXISTS (SELECT 1 FROM instance_supersessions s"\n'
                '    "  WHERE s.predecessor_instance_id = i.instance_id) '
                'AS superseded"',
                '    " 0 AS superseded"',
            )
        ],
    )
    mutated_repo = mutated.RoomRepository(engine)
    with pytest.raises(AssertionError):
        _assert_liveness_superseded_pin(mutated_repo, engine)


def test_pin_i7_bulk_liveness_is_one_query_for_n_ids(
    repo: RoomRepository,
    engine: Engine,
    room_id: str,
    select_counter: dict,
):
    """I7 — the block-safe bulk read: ONE statement for N ids.

    The ``[TEAM ROOM]`` block must never issue N queries (an existing
    pin bounds the block's query count), so the roster-wide liveness
    read is ONE round trip.
    """
    select_counter["selects"] = 0
    out = repo.list_instance_liveness([OWNER, MEMBER, OTHER, STRANGER])
    assert select_counter["selects"] == 1, (
        f"the bulk liveness read must be ONE query for N ids; got "
        f"{select_counter['selects']} statements"
    )
    assert set(out) == {OWNER, MEMBER, OTHER, STRANGER}
    # an empty id list reads nothing at all
    select_counter["selects"] = 0
    assert repo.list_instance_liveness([]) == {}
    assert select_counter["selects"] == 0


def test_pin_i6_single_liveness_row_and_missing_row(
    repo: RoomRepository, engine: Engine, room_id: str
):
    """I6 — the single-seat read; a missing row is ``None`` (unproven)."""
    row = repo.get_instance_liveness(MEMBER)
    assert row is not None
    assert row["instance_id"] == MEMBER
    assert row["status"] == "completed"
    assert row["superseded"] is False
    assert repo.get_instance_liveness("no-such-instance") is None


def test_pin_i6_liveness_age_is_measured_from_the_last_turn(
    repo: RoomRepository, engine: Engine, room_id: str
):
    """I6 — ``age_seconds`` is measured from ``instances.last_activity_at``."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    recent = now - timedelta(seconds=120)
    with Session(engine) as s:
        row = s.get(Instance, MEMBER)
        assert row is not None
        row.last_activity_at = recent.replace(tzinfo=None)
        s.add(row)
        s.commit()
    liveness = repo.get_instance_liveness(MEMBER)
    assert liveness is not None
    assert liveness["age_seconds"] is not None
    assert 115 <= liveness["age_seconds"] <= 125
    assert liveness["last_turn_at"] is not None
    # the READ and the CLASSIFIER agree about the seat
    assert (
        room_revive.classify_member(
            status=liveness["status"],
            age_seconds=liveness["age_seconds"],
        )
        == room_revive.LIVENESS_SLEEPING
    )


def test_pin_i6_liveness_without_a_last_turn_has_no_age(
    repo: RoomRepository, engine: Engine, room_id: str
):
    """I6 — a seat that never ran a turn has an UNKNOWN age (⇒ GONE)."""
    liveness = repo.get_instance_liveness(MEMBER)
    assert liveness is not None
    assert liveness["last_turn_at"] is None
    assert liveness["age_seconds"] is None
    assert (
        room_revive.classify_member(
            status=liveness["status"], age_seconds=liveness["age_seconds"]
        )
        == room_revive.LIVENESS_GONE
    )


# ===========================================================================
# The service facade — the off-loop wrappers the sibling lanes import
# ===========================================================================


async def test_service_wrappers_delegate_off_loop(
    engine: Engine, room_id: str, pending_room: dict
):
    """The async facade exposes the SAME four reads (off-loop)."""
    from daemon.repositories.room.service import RoomChatService

    service = RoomChatService(engine)
    live = await service.get_instance_liveness(MEMBER)
    assert live is not None and live["instance_id"] == MEMBER
    bulk = await service.list_instance_liveness([MEMBER, OTHER])
    assert set(bulk) == {MEMBER, OTHER}
    pending = await service.derive_pending_for_member(
        room_id, instance_id=MEMBER, member_name="worker-a"
    )
    assert [r["seq"] for r in pending] == [8, 9]
    unread = await service.unread_count_excluding_self(
        room_id, instance_id=MEMBER
    )
    assert unread == 3


def test_kill_switch_env_is_not_leaked_into_the_process(
    monkeypatch,
):
    """The kill-switch reads the env at CALL time (never cached at import)."""
    monkeypatch.setenv(CONTRACT_KILL_SWITCH_ENV, "off")
    assert room_revive.resolve_room_revive_enabled() is False
    monkeypatch.setenv(CONTRACT_KILL_SWITCH_ENV, "on")
    assert room_revive.resolve_room_revive_enabled() is True
    os.environ.pop(CONTRACT_KILL_SWITCH_ENV, None)
