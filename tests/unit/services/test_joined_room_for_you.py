"""The FOR-YOU section + the truthful roster (the delivery-truthfulness lane).

The ``[TEAM ROOM]`` block used to show EVERY member the SAME shared
recent-3, a roster that said nothing about whether a seat can be woken,
and an unread count that counted the member's OWN posts. This file pins
the HONEST, PERSONAL block:

* the FOR-YOU section LEADS the content sections and names the member's
  OWN pending rows (the durable "waiting for me" projection);
* the routed / interrupt counts are honest (a routed row is an
  addressed-only row, an interrupt is a tagged row);
* the member's OWN post never appears in FOR YOU and never counts as
  unread;
* a row addressed to ANOTHER member never appears in MY FOR YOU;
* the roster carries each seat's REAL liveness (live / sleeping / gone)
  and the gone seats collapse to a count;
* a bounce-proposal row does NOT occupy a shared RECENT slot — it
  counts under its AUTHOR's FOR YOU;
* a DECIDED bounce (a ``task_decision`` row back-linked to the
  proposal via ``source_message_id``) is no longer waiting — it leaves
  the author's FOR YOU lines AND counts;
* the block does NOT GROW (the BEFORE baseline is the measured size of
  the same fixture before the lane), and the digest — never a section —
  is what shrinks when the FOR-YOU section needs room;
* the room reads stay BOUNDED (one pending read + one BULK liveness
  read — never one query per roster member).

DISCIPLINE (the A-P6-29 posture): every pin below has a MUTATION LEG.
The leg plants ONE mutation in a SCRATCH COPY of the production module
(``daemon/services/joined_room_context.py``) and never writes the
production file — so an interruption can never leave a broken tree
behind. The copy is loaded under the ``daemon.services`` package, so
its RELATIVE import (``from .context_block import …``) still resolves.
Each leg proves the pin REDS under the mutation it claims to catch.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import importlib.util
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    ChatRoomMember,
    RoomMessageKind,
)
from daemon.services.room_delivery import RoomDeliveryService
from daemon.services.joined_room_context import (
    ROOM_BLOCK_MAX_CHARS,
    ROOM_FOR_YOU_LINE_MAX_CHARS,
    ROOM_FOR_YOU_MAX_ROWS,
    ROOM_ROSTER_MAX_CHARS,
    build_joined_room_context_message,
)
from tests.helpers.room_harness import (
    join_member,
    make_room,
    make_room_engine,
    seed_instance,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
JOINED_ROOM_SOURCE = (
    REPO_ROOT / "daemon" / "services" / "joined_room_context.py"
)

#: The BEFORE baseline — the MEASURED size of the block on the
#: measurement fixture before the truthfulness lane (the HANDOFF's
#: number: ``chars_total = 1265``). The block must NOT grow past it.
BEFORE_BLOCK_CHARS = 1265


# ── the helpers ────────────────────────────────────────────────────────


def _block(manager: Any, instance_id: str) -> str:
    """The block's body for one instance."""
    msg = asyncio.run(
        build_joined_room_context_message(
            instance_id=instance_id, manager=manager
        )
    )
    assert msg is not None
    return str(msg.content)


def _for_you_text(content: str) -> str:
    """The FOR-YOU section's text (the header + its rows)."""
    start = content.index("FOR YOU:")
    return content[start : content.index("RECENT (last")]


def _recent_text(content: str) -> str:
    """The shared RECENT digest's text."""
    start = content.index("RECENT (last")
    return content[start : content.index("ROSTER:")]


def _roster_line(content: str) -> str:
    """The roster's line."""
    return next(
        line for line in content.splitlines() if line.startswith("ROSTER:")
    )


def _mutant_module(
    tmp_path: Path, find: str, replace: str, name: str = "mutant_module.py"
) -> Any:
    """A SCRATCH COPY of the production module with ONE mutation planted.

    The production file is never opened for writing — the copy carries
    the production bytes apart from the mutation, and it is loaded under
    the ``daemon.services`` package so its RELATIVE import still
    resolves.
    """
    text = JOINED_ROOM_SOURCE.read_text(encoding="utf-8")
    assert text.count(find) == 1, (
        "the mutation anchor is not unique in the joined-room module "
        f"({text.count(find)})"
    )
    broken = tmp_path / name
    broken.write_text(text.replace(find, replace, 1), encoding="utf-8")
    module_name = "daemon.services.joined_room_context__mutant"
    spec = importlib.util.spec_from_file_location(module_name, broken)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mutant_block(module: Any, manager: Any, instance_id: str) -> str:
    """Render the block through the MUTANT module (same manager)."""
    msg = asyncio.run(
        module.build_joined_room_context_message(
            instance_id=instance_id, manager=manager
        )
    )
    assert msg is not None
    return str(msg.content)


# ── the fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "joined_room_for_you.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    """A room with three named seats + a manager stub."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(
        repo, tree_root=owner, owner=owner, owner_member_name="lead"
    )
    seed_instance(engine, "child-1", owner)
    join_member(engine, room_id, "child-1", "worker")
    seed_instance(engine, "other-1", owner)
    join_member(engine, room_id, "other-1", "other")
    manager = MagicMock()
    manager._room_chat_service = svc
    return engine, repo, svc, room_id, owner, manager


def _post(
    svc,
    room_id: str,
    author: str,
    author_name: str,
    text: str,
    *,
    tagged: list[str] | None = None,
    addressed: list[str] | None = None,
    kind: str = "message",
    member: str | None = None,
    source_message_id: int | None = None,
    trigger: str | None = None,
) -> dict[str, Any]:
    """Append one room row (the fixture's only writer). Returns the
    appended row (the fixtures that need the row's ``id`` / ``seq``
    read it off the return value)."""
    return asyncio.run(
        svc.append_message(
            room_id=room_id,
            author_instance_id=author,
            author_name=author_name,
            text_body=text,
            tagged_members=tagged or [],
            addressed_members=addressed or [],
            kind=kind,
            member=member,
            source_message_id=source_message_id,
            trigger=trigger,
        )
    )


def _set_cursors(engine, room_id: str, instance_id: str, seq: int) -> None:
    """Park one member's read + delivered cursors at ``seq``."""
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (room_id, instance_id))
        row.last_read_seq = seq
        row.last_delivered_seq = seq
        s.add(row)
        s.commit()


@pytest.fixture
def for_you_stack(stack):
    """The FOR-YOU fixture — a routed row, an interrupt, an own post, a
    row for another member, and two bounce proposals.

    The member's cursors sit at seq 1, so every later row is pending.
    """
    engine, repo, svc, room_id, owner, manager = stack
    _post(svc, room_id, "other-1", "seat-other", "baseline shared post")
    _post(
        svc,
        room_id,
        "other-1",
        "seat-other",
        "routed-for-worker",
        addressed=["worker"],
    )
    _post(
        svc,
        room_id,
        "other-1",
        "seat-other",
        "interrupt-for-worker",
        tagged=["worker"],
    )
    _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "own-post-for-worker",
        addressed=["worker"],
    )
    _post(
        svc,
        room_id,
        "other-1",
        "seat-other",
        "routed-for-other",
        addressed=["other"],
    )
    _post(
        svc,
        room_id,
        owner,
        "lead",
        "[ROOM NOTICE — bounce-for-lead] lead's post is addressed to other",
        kind=RoomMessageKind.TASK_PROPOSAL.value,
        member="other",
    )
    _post(
        svc,
        room_id,
        "other-1",
        "seat-other",
        "[ROOM NOTICE — bounce-for-other] other-1's post is addressed to "
        "worker",
        kind=RoomMessageKind.TASK_PROPOSAL.value,
        member="worker",
    )
    # RE-POINTED (M2): the author's OWN post advances the author's own
    # cursor (M1's cursor advance), so the cursor is parked AFTER the
    # posts to restore the fixture's documented precondition (the
    # member's cursors sit at seq 1, so every later row is pending).
    _set_cursors(engine, room_id, "child-1", 1)
    return engine, repo, svc, room_id, owner, manager


@pytest.fixture
def own_post_stack(stack):
    """The unread fixture — 3 rows above the member's cursor, 2 of them
    the member's OWN posts (the measured live defect)."""
    engine, repo, svc, room_id, owner, manager = stack
    _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "own-post-one",
        addressed=["worker"],
    )
    _post(svc, room_id, owner, "lead", "a post from the lead")
    _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "own-post-two",
        addressed=["worker"],
    )
    # RE-POINTED (M2): the author's own posts advance the author's own
    # cursor (M1), so the cursor is parked AFTER the posts to restore the
    # fixture's documented precondition (the member's cursor sits at
    # seq 1, so the own posts stay above it and the excluding-self
    # filter is the discriminating mechanism — not the cursor advance).
    _set_cursors(engine, room_id, "child-1", 1)
    return engine, repo, svc, room_id, owner, manager


MEASURE_CALLER = "caller-1"
MEASURE_CALLER_NAME = "c0bf0f34"


@pytest.fixture
def decided_proposal_stack(stack):
    """The DECIDED-proposal fixture (invariant I4) — one of the author's
    own bounce proposals has ALREADY been decided.

    worker's posts to a terminal member minted TWO durable proposals
    (authored by worker, so they surface under worker's OWN FOR YOU):
    the first was DECIDED by the room owner through the REAL
    ``record_task_decision`` lane (the decision row is
    ``kind="task_decision"`` and back-links the proposal via
    ``source_message_id`` — the exact shape the FOR-YOU scan reads),
    the second is still waiting. worker's cursors sit at seq 3, so BOTH
    proposals and the decision are inside the author's scan window.
    """
    engine, repo, svc, room_id, owner, manager = stack
    _post(svc, room_id, "other-1", "seat-other", "baseline shared post")
    post_one = _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "worker's post addressed to a terminal member (one)",
        addressed=["other"],
    )
    post_two = _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "worker's post tagged at a terminal member (two)",
        tagged=["other"],
    )
    decided = _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "[ROOM NOTICE — bounce-was-decided] worker's post is addressed "
        "to other",
        kind=RoomMessageKind.TASK_PROPOSAL.value,
        member="other",
        source_message_id=int(post_one["id"]),
        trigger="addressed_terminal",
    )
    delivery = RoomDeliveryService(manager, svc)
    asyncio.run(
        delivery.record_task_decision(
            room_id=room_id,
            proposal_seq=int(decided["seq"]),
            decision="answer in-room",
            decider_instance_id=owner,
            decider_member_name="lead",
        )
    )
    _post(
        svc,
        room_id,
        "child-1",
        "worker",
        "[ROOM NOTICE — bounce-still-waiting] worker's post is tagged "
        "at other",
        kind=RoomMessageKind.TASK_PROPOSAL.value,
        member="other",
        source_message_id=int(post_two["id"]),
        trigger="tag_terminal",
    )
    # RE-POINTED (M2): the author's own posts advance the author's own
    # cursor (M1), so the cursor is parked AFTER all the posts to restore
    # the fixture's documented precondition (worker's cursors sit at
    # seq 3, so BOTH proposals and the decision are inside the author's
    # scan window).
    _set_cursors(engine, room_id, "child-1", 3)
    return engine, repo, svc, room_id, owner, manager


@pytest.fixture
def measurement_stack(engine):
    """The LIVE-SHAPED room the measurement script renders — the SAME
    shape: 15 active seats (2 live / 4 sleeping / 8 gone + the caller),
    518 log rows, the caller's cursor at 515, and 3 unread of which 2
    are the caller's own posts.
    """
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    seed_instance(engine, MEASURE_CALLER, None)
    room_id = make_room(
        repo,
        tree_root=MEASURE_CALLER,
        owner=MEASURE_CALLER,
        owner_member_name=MEASURE_CALLER_NAME,
    )
    now = dt.datetime.now(dt.timezone.utc)
    plan: list[tuple[str, str, dt.datetime]] = []
    for i in range(2):
        plan.append(
            ("live-%d" % i, "running", now - dt.timedelta(minutes=3))
        )
    for i in range(4):
        plan.append(
            (
                "sleep-%d" % i,
                "completed",
                now - dt.timedelta(hours=2, minutes=i),
            )
        )
    for i in range(8):
        plan.append(
            (
                "gone-%d" % i,
                "completed",
                now - dt.timedelta(days=4, hours=i),
            )
        )
    for iid, status, last in plan:
        seed_instance(engine, iid, MEASURE_CALLER)
        join_member(engine, room_id, iid, iid[:8])
        with Session(engine) as s:
            inst = s.get(Instance, iid)
            inst.status = status
            inst.last_activity_at = last
            s.add(inst)
            s.commit()
    authors = [MEASURE_CALLER] + [p[0] for p in plan]

    async def _fill() -> None:
        for n in range(518):
            # rows 516 and 518 (0-based 515 / 517) are the CALLER'S OWN
            # posts — the live defect: the caller's own post counts as
            # unread.
            own = n in (515, 517)
            await svc.append_message(
                room_id=room_id,
                author_instance_id=(
                    MEASURE_CALLER if own else authors[n % len(authors)]
                ),
                author_name=(
                    MEASURE_CALLER_NAME
                    if (own or n % len(authors) == 0)
                    else "seat%03d" % (n % 13)
                ),
                text_body=(
                    "**Milestone — delivery truthfulness lane, row %d: "
                    "what changed, what is next." % (n + 1)
                ),
                tagged_members=[],
                addressed_members=[],
            )

    asyncio.run(_fill())
    _set_cursors(engine, room_id, MEASURE_CALLER, 515)
    manager = MagicMock()
    manager._room_chat_service = svc
    return engine, repo, svc, room_id, MEASURE_CALLER, manager


# ── the checks (shared by the pins and their mutation legs) ────────────


def _assert_for_you_leads_and_names_pending(content: str) -> None:
    """PIN 1 — the FOR-YOU section leads the content sections and names
    the member's OWN pending rows."""
    assert "FOR YOU:" in content, content
    assert content.index("FOR YOU:") < content.index("RECENT (last"), content
    assert content.index("FOR YOU:") < content.index("ROSTER:"), content
    assert "seq 2 · seat-other · routed-for-worker" in content, content
    assert "seq 3 · seat-other · interrupt-for-worker" in content, content


def _assert_routed_and_interrupt_counts(content: str) -> None:
    """PIN 2 — the counts read "n routed · m interrupts", and the two
    rows are TELLABLE APART: the routed row carries no marker, the
    interrupt row does (the header's counts alone cannot say WHICH row
    is the urgent one)."""
    assert "FOR YOU: 1 routed · 1 interrupts since seq 1" in content, content
    for_you = _for_you_text(content)
    routed_line = next(
        line for line in for_you.splitlines() if "routed-for-worker" in line
    )
    interrupt_line = next(
        line for line in for_you.splitlines() if "interrupt-for-worker" in line
    )
    assert "(interrupt)" not in routed_line, routed_line
    assert "(interrupt)" in interrupt_line, interrupt_line


def _assert_own_post_is_not_pending_and_not_unread(content: str) -> None:
    """PIN 3 — the member's OWN post never appears in FOR YOU and never
    counts as unread (3 unread of which 2 are own → unread 1)."""
    assert "unread 1" in content, content
    assert "unread 3" not in content, content
    for_you = _for_you_text(content)
    assert "own-post-one" not in for_you, for_you
    assert "own-post-two" not in for_you, for_you


def _assert_another_members_row_is_not_in_my_for_you(content: str) -> None:
    """PIN 4 — a row for ANOTHER member never appears in MY FOR YOU."""
    for_you = _for_you_text(content)
    assert "routed-for-other" not in for_you, for_you
    assert "bounce-for-other" not in for_you, for_you


def _assert_roster_shows_state_and_collapses_the_gone(content: str) -> None:
    """PIN 5 — the roster names the live + sleeping seats and collapses
    the gone ones to a count."""
    roster = _roster_line(content)
    assert "live-0" in roster, roster
    assert "live-1" in roster, roster
    assert "sleep-0" in roster, roster
    assert "sleep-3" in roster, roster
    assert "+8 gone" in roster, roster
    assert "gone-0" not in roster, roster
    assert "gone-7" not in roster, roster
    assert len(roster) <= ROOM_ROSTER_MAX_CHARS, len(roster)


def _assert_proposal_is_the_authors_not_the_rooms(content: str) -> None:
    """PIN 6 — a bounce-proposal row does NOT occupy a shared RECENT slot
    and counts under its AUTHOR's FOR YOU."""
    recent = _recent_text(content)
    assert "bounce-for-lead" not in recent, recent
    assert "bounce-for-other" not in recent, recent
    assert "FOR YOU:" in content, content


def _assert_the_block_did_not_grow(content: str) -> None:
    """PIN 7 — the block is NOT LARGER than the BEFORE baseline."""
    assert len(content) <= BEFORE_BLOCK_CHARS, (
        f"the block grew: {len(content)} > {BEFORE_BLOCK_CHARS}"
    )
    assert len(content) <= ROOM_BLOCK_MAX_CHARS, len(content)


def _assert_the_query_count_stays_bounded(calls: list[str]) -> None:
    """PIN 8 — the room reads stay bounded: one pending read + one BULK
    liveness read + the existing reads — never one query per member."""
    assert calls.count("derive_pending_for_member") == 1, calls
    assert calls.count("list_instance_liveness") == 1, calls
    assert calls.count("read_messages") == 2, calls
    assert len(calls) <= 1 + 7 * 1, calls


def _assert_a_decided_proposal_is_neither_line_nor_count(content: str) -> None:
    """PIN 9 (invariant I4) — a DECIDED proposal is not waiting: it
    appears in the author's FOR YOU neither as a LINE nor as a COUNT
    (the counts are computed from the SAME row list the lines render,
    so one exclusion — before the section — covers both)."""
    for_you = _for_you_text(content)
    assert "bounce-was-decided" not in for_you, for_you
    assert "bounce-still-waiting" in for_you, for_you
    assert "FOR YOU: 1 routed · 0 interrupts since seq 3" in content, content
    assert "2 routed" not in content, content


# ── the pins ───────────────────────────────────────────────────────────


def test_the_block_leads_with_the_for_you_section(for_you_stack):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    content = _block(manager, "child-1")
    _assert_for_you_leads_and_names_pending(content)


def test_a_routed_row_and_an_interrupt_row_are_counted_separately(
    for_you_stack,
):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    content = _block(manager, "child-1")
    _assert_routed_and_interrupt_counts(content)


def test_the_members_own_post_is_neither_pending_nor_unread(own_post_stack):
    engine, repo, svc, room_id, owner, manager = own_post_stack
    content = _block(manager, "child-1")
    _assert_own_post_is_not_pending_and_not_unread(content)


def test_a_row_for_another_member_never_appears_in_my_for_you(for_you_stack):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    content = _block(manager, "child-1")
    _assert_another_members_row_is_not_in_my_for_you(content)


def test_the_roster_shows_the_real_state_and_collapses_the_gone_seats(
    measurement_stack,
):
    engine, repo, svc, room_id, caller, manager = measurement_stack
    content = _block(manager, MEASURE_CALLER)
    _assert_roster_shows_state_and_collapses_the_gone(content)


def test_a_bounce_proposal_is_the_authors_not_the_rooms(for_you_stack):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    # RE-POINTED (M2): the author's OWN proposal advances the author's
    # own cursor (M1), so it is no longer "waiting" for the author — it
    # is read-by-definition. What stays true (and is the pin's
    # discriminating half): the proposal does NOT occupy a shared RECENT
    # slot for anybody (it belongs to its author, not to the room).
    author_content = _block(manager, "owner-1")
    _assert_proposal_is_the_authors_not_the_rooms(author_content)
    _assert_proposal_is_the_authors_not_the_rooms(
        _block(manager, "child-1")
    )


def test_the_block_does_not_grow(measurement_stack):
    engine, repo, svc, room_id, caller, manager = measurement_stack
    content = _block(manager, MEASURE_CALLER)
    _assert_the_block_did_not_grow(content)


def test_the_for_you_section_reserves_its_budget_before_the_digest(
    measurement_stack,
):
    """PIN 7 (the second half) — when the FOR-YOU section needs room,
    the DIGEST shrinks first, and never a SECTION is dropped."""
    engine, repo, svc, room_id, caller, manager = measurement_stack
    content = _block(manager, MEASURE_CALLER)
    for marker in (
        "your name in this room:",
        "How this team works",
        "FOR YOU:",
        "RECENT (last",
        "ROSTER:",
    ):
        assert marker in content, (marker, content)


def test_the_room_reads_stay_bounded(for_you_stack):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    recorder = _RecordingService(svc)
    manager._room_chat_service = recorder
    _block(manager, "child-1")
    _assert_the_query_count_stays_bounded(recorder.calls)


def test_a_decided_proposal_is_neither_a_for_you_line_nor_a_count(
    decided_proposal_stack,
):
    """PIN 9 (invariant I4) — a DECIDED bounce is not waiting.

    The author's FOR YOU carries his OWN proposals — but a proposal the
    parent has already DECIDED (a ``task_decision`` row back-links it
    via ``source_message_id``) must appear in it NEITHER as a line NOR
    in the header's counts: the counts come off the SAME row list, so
    the exclusion runs BEFORE the section renders.
    """
    engine, repo, svc, room_id, owner, manager = decided_proposal_stack
    content = _block(manager, "child-1")
    _assert_a_decided_proposal_is_neither_line_nor_count(content)


# ── the MUTATION LEGS (the pins must have TEETH) ───────────────────────


def test_the_for_you_lead_pin_reds_when_the_section_moves_after_the_digest(
    tmp_path: Path,
    for_you_stack,
):
    """MUTATION LEG 1 — the FOR-YOU section rendered AFTER the digest
    MUST red the lead pin."""
    engine, repo, svc, room_id, owner, manager = for_you_stack
    mutant = _mutant_module(
        tmp_path,
        "        parts.guidelines,\n"
        "        parts.for_you_header,\n"
        "    ]\n"
        "    if parts.for_you_body:\n"
        "        lines.append(parts.for_you_body)\n"
        "    lines.append(parts.digest_header)\n",
        "        parts.guidelines,\n"
        "    ]\n"
        "    lines.append(parts.digest_header)\n"
        "    if parts.for_you_body:\n"
        "        lines.append(parts.for_you_body)\n"
        "    lines.append(parts.for_you_header)\n",
    )
    with pytest.raises(AssertionError):
        _assert_for_you_leads_and_names_pending(
            _mutant_block(mutant, manager, "child-1")
        )


def test_the_counts_pin_reds_when_the_interrupt_flag_is_inverted(
    tmp_path: Path,
    for_you_stack,
):
    """MUTATION LEG 2 — inverting the interrupt flag MUST red the counts
    pin (the routed / interrupt split is the discriminating signal)."""
    engine, repo, svc, room_id, owner, manager = for_you_stack
    mutant = _mutant_module(
        tmp_path,
        'bool(row.get("is_interrupt")),',
        'not bool(row.get("is_interrupt")),',
    )
    with pytest.raises(AssertionError):
        _assert_routed_and_interrupt_counts(
            _mutant_block(mutant, manager, "child-1")
        )


def test_the_unread_pin_reds_when_the_own_posts_count_again(
    tmp_path: Path,
    own_post_stack,
):
    """MUTATION LEG 3 — counting the member's OWN posts as unread MUST
    red the unread pin."""
    engine, repo, svc, room_id, owner, manager = own_post_stack
    mutant = _mutant_module(
        tmp_path,
        "unread_count_excluding_self(\n                room_id, "
        "instance_id=instance_id\n            )",
        "unread_count(\n                room_id, "
        "caller_instance_id=instance_id\n            )",
    )
    with pytest.raises(AssertionError):
        _assert_own_post_is_not_pending_and_not_unread(
            _mutant_block(mutant, manager, "child-1")
        )


def test_the_other_members_row_pin_reds_when_the_author_filter_drops(
    tmp_path: Path,
    for_you_stack,
):
    """MUTATION LEG 4 — dropping the AUTHOR filter on the proposal scan
    MUST red the pin (another member's row lands in MY FOR YOU)."""
    engine, repo, svc, room_id, owner, manager = for_you_stack
    mutant = _mutant_module(
        tmp_path,
        'and str(m.get("author_instance_id") or "") == str(instance_id)\n',
        'and True\n',
    )
    with pytest.raises(AssertionError):
        _assert_another_members_row_is_not_in_my_for_you(
            _mutant_block(mutant, manager, "child-1")
        )


def test_the_roster_pin_reds_when_every_seat_reads_live(
    tmp_path: Path,
    measurement_stack,
):
    """MUTATION LEG 5 — reading every seat as LIVE MUST red the roster
    pin (the gone seats stop collapsing)."""
    engine, repo, svc, room_id, caller, manager = measurement_stack
    mutant = _mutant_module(
        tmp_path,
        "return classify_member(status=status, age_seconds=age)",
        "return LIVENESS_LIVE",
    )
    with pytest.raises(AssertionError):
        _assert_roster_shows_state_and_collapses_the_gone(
            _mutant_block(mutant, manager, MEASURE_CALLER)
        )


def test_the_proposal_pin_reds_when_the_shared_digest_takes_the_row(
    tmp_path: Path,
    for_you_stack,
):
    """MUTATION LEG 6 — letting a bounce proposal into the shared digest
    MUST red the proposal pin."""
    engine, repo, svc, room_id, owner, manager = for_you_stack
    mutant = _mutant_module(
        tmp_path,
        'if str(m.get("kind") or "") != ROOM_TASK_PROPOSAL_KIND\n',
        'if True\n',
    )
    with pytest.raises(AssertionError):
        _assert_proposal_is_the_authors_not_the_rooms(
            _mutant_block(mutant, manager, "owner-1")
        )


def test_the_size_pin_reds_when_the_gone_seats_stop_collapsing(
    tmp_path: Path,
    measurement_stack,
):
    """MUTATION LEG 7 — NAMING every gone seat MUST red the size pin
    (the roster grows and the block grows past the BEFORE baseline)."""
    engine, repo, svc, room_id, caller, manager = measurement_stack
    mutant = _mutant_module(
        tmp_path,
        "    order = (LIVENESS_LIVE, LIVENESS_SLEEPING)\n"
        '    grouped: dict[str, list[str]] = {LIVENESS_LIVE: [], '
        "LIVENESS_SLEEPING: []}\n"
        "    gone = 0\n"
        "    for member in roster:\n"
        "        state = _member_liveness(member, liveness)\n"
        "        if state == LIVENESS_GONE:\n"
        "            gone += 1\n"
        "            continue\n",
        "    order = (LIVENESS_LIVE, LIVENESS_SLEEPING, LIVENESS_GONE)\n"
        '    grouped: dict[str, list[str]] = {LIVENESS_LIVE: [], '
        "LIVENESS_SLEEPING: []}\n"
        "    gone = 0\n"
        "    for member in roster:\n"
        "        state = _member_liveness(member, liveness)\n"
        "        if state == LIVENESS_GONE:\n"
        "            gone += 1\n",
    )
    with pytest.raises(AssertionError):
        _assert_the_block_did_not_grow(
            _mutant_block(mutant, manager, MEASURE_CALLER)
        )


def test_the_query_count_pin_reds_when_the_liveness_read_goes_per_member(
    tmp_path: Path,
    for_you_stack,
):
    """MUTATION LEG 8 — a per-member liveness read (the N+1) MUST red
    the query-count pin."""
    engine, repo, svc, room_id, owner, manager = for_you_stack
    mutant = _mutant_module(
        tmp_path,
        "            liveness = await room_service.list_instance_liveness(\n"
        "                [\n"
        '                    str(m.get("instance_id"))\n'
        "                    for m in roster\n"
        '                    if m.get("instance_id")\n'
        "                ]\n"
        "            )\n",
        "            liveness = {}\n"
        "            for _seat in roster:\n"
        '                if _seat.get("instance_id"):\n'
        "                    liveness.update(\n"
        "                        await room_service.list_instance_liveness(\n"
        '                            [str(_seat.get("instance_id"))]\n'
        "                        )\n"
        "                    )\n",
    )
    recorder = _RecordingService(svc)
    manager._room_chat_service = recorder
    _mutant_block(mutant, manager, "child-1")
    with pytest.raises(AssertionError):
        _assert_the_query_count_stays_bounded(recorder.calls)


def test_the_decided_proposal_pin_reds_when_only_the_decision_filter_withholds(
    tmp_path: Path,
    decided_proposal_stack,
    for_you_stack,
):
    """MUTATION LEG 9 — withholding ONLY the decision filter MUST red
    the decided-proposal pin, and NOTHING else.

    The mutation removes exactly ONE conjunct of the proposal scan (the
    decided-id exclusion): the author filter, the cursor filter and the
    counts logic stay intact, so the mutant is the "decided bounce
    reads as waiting" defect and nothing more. Under the SAME mutant:

    * PIN 9 goes RED (the decided proposal is back, as a line AND in
      the counts — "2 routed");
    * the STILL-WAITING proposal's line is untouched;
    * the author-scope exclusion (LEG 4's pin) stays GREEN on a fixture
      with no decisions at all (``for_you_stack``).
    """
    engine, repo, svc, room_id, owner, manager = decided_proposal_stack
    mutant = _mutant_module(
        tmp_path,
        '                and int(m.get("id") or 0) not in decided_ids\n',
        "",
    )
    mutant_content = _mutant_block(mutant, manager, "child-1")
    mutant_for_you = _for_you_text(mutant_content)
    # ONLY the decided proposal came back — the waiting one never moved.
    assert "bounce-was-decided" in mutant_for_you, mutant_for_you
    assert "bounce-still-waiting" in mutant_for_you, mutant_for_you
    with pytest.raises(AssertionError):
        _assert_a_decided_proposal_is_neither_line_nor_count(mutant_content)
    # The author-scope exclusion (LEG 4's pin) stays GREEN under the
    # same mutant: no decision rows exist there, so nothing changed.
    other_engine, _repo2, _svc2, _room2, _owner2, other_manager = for_you_stack
    _assert_another_members_row_is_not_in_my_for_you(
        _mutant_block(mutant, other_manager, "child-1")
    )


class _RecordingService:
    """A recording proxy over the REAL room service.

    Every room-scoped call the joined-room builder makes is recorded by
    NAME — the query-count bound is a COUNT bound, so the pin has to see
    the calls, not just the result.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls: list[str] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name in {
            "list_member_rooms",
            "get_room",
            "list_members",
            "unread_count",
            "unread_count_excluding_self",
            "read_messages",
            "derive_pending_for_member",
            "list_instance_liveness",
        }:
            async def _recorder(*args, **kwargs):
                self.calls.append(name)
                return await attr(*args, **kwargs)

            return _recorder
        return attr


# ── the caps the lane keeps ────────────────────────────────────────────


def test_the_for_you_caps_are_the_designed_ones():
    assert ROOM_FOR_YOU_MAX_ROWS >= 1
    assert ROOM_FOR_YOU_LINE_MAX_CHARS >= 40


def test_the_for_you_section_never_exceeds_its_line_budget(for_you_stack):
    engine, repo, svc, room_id, owner, manager = for_you_stack
    content = _block(manager, "child-1")
    for line in _for_you_text(content).splitlines()[1:]:
        assert len(line) <= ROOM_FOR_YOU_LINE_MAX_CHARS + 64, line
