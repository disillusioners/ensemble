"""Pins for the room INTERRUPT LANES — the 2026-12-21 delivery truthfulness.

WHAT THIS FILE PINS
-------------------
The router stopped being honest about WHO a message reaches. Two lanes
changed, and this file pins both:

* the TAGGED lane (an ``@`` — an INTERRUPT): the terminal branch became
  a CLASSIFICATION. A SLEEPING seat (terminal, its last turn ended
  inside the revive window, not superseded, budget available, the
  kill-switch on) is REVIVED and the row is delivered to it; a GONE
  seat keeps today's bounce (the durable ``task_proposal`` row + the
  parent notice) and the outcome now carries the seat's state and age;
* the ADDRESSED lane (a ``to:`` — a ROUTE): a route NEVER wakes anybody
  and NEVER mints a proposal row. It is HELD for the addressee and
  REPORTED (the state + the age), so the author can be warned.

THE INVARIANTS THE PIN NAMES CARRY
-----------------------------------
* ``P1``  — an ``@`` to a LIVE seat reaches it (no bounce, no wake);
* ``P2``  — an ``@`` to a SLEEPING seat WAKES it (the seat is enqueued,
  the delivered cursor advances, NO proposal row);
* ``P3``  — an ``@`` to a GONE seat keeps the bounce (the proposal row
  is minted; the outcome carries the liveness + the age + the options);
* ``P4``  — the 4th revive of one seat inside the rolling hour is
  REFUSED (the row bounces; the reason is ``revive-budget``);
* ``P5``  — the kill-switch OFF means NO revive (the row bounces; the
  reason is ``revive-disabled``);
* ``P6``  — a SUPERSEDED seat is never woken (the row bounces; the
  reason is ``superseded``);
* ``P7``  — a ``to:`` to a SLEEPING seat is a ROUTE (no proposal row,
  NO wake; the outcome carries the state + the age);
* ``P8``  — a ``to:`` to a LIVE seat is a ROUTE (no wake) — a route
  NEVER wakes anybody;
* ``P9``  — a revived row ADVANCES the delivered cursor, so the
  completion gate cannot re-derive it (no wake loop);
* ``P10`` — BOOT never revives (the terminal branch stays MINT-ONLY —
  pinned pair #2);
* ``P11`` — tag + addressed to the SAME member still resolves as
  tag-dominates (one fire, not two);
* ``P12`` — a FAILED wake never drops the row (it falls back to the
  bounce — the notification is never silently lost).

MUTATION-PROOF (the "a pin that withholds the CALL discriminates
nothing" rule)
-------------------------------------------------------------------------
Every pin is proven to discriminate by MUTATING THE IMPLEMENTATION: a
COPY of ``daemon/services/room_delivery.py`` is rewritten (one anchor
per pin) and re-imported with ``importlib`` — the pin body is the SAME
body that runs against the real module, and the mutation leg shows it
going RED for the intended reason.

Harness: real file-backed SQLite (the F9-parity harness of
``test_room_delivery.py``), a real ``RoomChatService``, and a MagicMock
manager whose lifecycle seams (``has_live_graph_task`` /
``set_injection`` / ``enqueue_message`` / ``get_queue_stats``) are
controlled per test. No daemon, no network, no live database.
"""

from __future__ import annotations

import asyncio
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
import sqlmodel
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401 — register events
import daemon.repositories.instance.models  # noqa: F401 — register instances
import daemon.repositories.supersession.models  # noqa: F401 — register supersessions
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import RoomMessage
from daemon.repositories.supersession.models import InstanceSupersession
from daemon.services import room_delivery as room_delivery_module
from tests.helpers.room_harness import join_member, make_room, make_room_engine

#: The SOURCE of the delivery router — the mutation legs rewrite a COPY
#: of it and re-import it (never the repo bytes).
_DELIVERY_SOURCE = Path(room_delivery_module.__file__)


# ---------------------------------------------------------------------------
# The FROZEN contract values — the pins are written against THESE, never
# against the implementation's own constants (that is what makes a mutated
# constant go RED).
# ---------------------------------------------------------------------------

CONTRACT_WINDOW_SECONDS = 21600      # 6h — the revive window
CONTRACT_BUDGET_PER_HOUR = 3          # revives per seat per rolling hour
CONTRACT_KILL_SWITCH_ENV = "ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED"

#: The seat ids used by the fixture.
OWNER = "owner-1"
MEMBER = "child-1"                    # the member under test (name "worker")
MEMBER_NAME = "worker"

#: The bounce options the outcome carries.
CONTRACT_BOUNCE_OPTIONS = ["revive", "reroute", "answer-in-room"]


# ---------------------------------------------------------------------------
# Harness — file-backed SQLite (F9-parity), the mocked manager
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_interrupt_lanes.db")
    yield eng
    eng.dispose()


def _seed_instance(
    eng: Engine, iid: str, parent: str | None = None, status: str = "idle"
) -> None:
    with Session(eng) as s:
        s.add(
            Instance(
                instance_id=iid,
                agent_id="ari",
                agent_dir="/agents/ari",
                parent_id=parent,
                status=status,
            )
        )
        s.commit()


@pytest.fixture
def stack(engine):
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    _seed_instance(engine, OWNER, None, "idle")
    room_id = make_room(
        repo, tree_root=OWNER, owner=OWNER, owner_member_name="lead"
    )
    _seed_instance(engine, MEMBER, OWNER, "idle")
    join_member(engine, room_id, MEMBER, MEMBER_NAME)
    return engine, repo, svc, room_id, OWNER


def _set_seat(
    eng: Engine,
    iid: str,
    *,
    status: str | None = None,
    last_turn_age_seconds: int | None = None,
) -> None:
    """Set the seat's status and/or the age of its LAST TURN.

    ``last_turn_age_seconds`` writes ``instances.last_activity_at`` — the
    only measured "last turn ended" field, and the one the classifier
    reads. ``None`` leaves the field alone (an UNKNOWN age).
    """
    with Session(eng) as s:
        inst = s.get(Instance, iid)
        if status is not None:
            inst.status = status
        if last_turn_age_seconds is not None:
            inst.last_activity_at = datetime.now(timezone.utc) - timedelta(
                seconds=last_turn_age_seconds
            )
        s.commit()


def _supersede(eng: Engine, predecessor: str, successor: str = "child-2") -> None:
    """Write the supersession record that FENCES the predecessor seat."""
    with Session(eng) as s:
        s.add(
            InstanceSupersession(
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
                binding_source_id="binding-1",
                binding_external_user_id="ext-1",
                status="committed",
            )
        )
        s.commit()


def _make_manager(
    *, live_graph: bool = True, enqueue_ok: bool = True
) -> MagicMock:
    manager = MagicMock()
    manager.has_live_graph_task = MagicMock(return_value=live_graph)

    async def fake_enqueue(iid, msg, **kw):
        if not enqueue_ok:
            raise RuntimeError("enqueue boom")
        return MagicMock(queued=True, message_id="m-1")

    manager.enqueue_message = AsyncMock(side_effect=fake_enqueue)
    manager.set_injection = MagicMock()
    manager.get_queue_stats = AsyncMock(
        return_value={"pending_count": 0, "processing_count": 0}
    )
    return manager


def _proposal_rows(engine, room_id):
    with Session(engine) as s:
        return (
            s.exec(
                sqlmodel.select(RoomMessage).where(
                    RoomMessage.room_id == room_id,
                    RoomMessage.kind == "task_proposal",
                )
            )
            .all()
        )


def _member_row(engine, room_id, instance_id: str = MEMBER):
    from daemon.repositories.room.models import ChatRoomMember

    with Session(engine) as s:
        return s.get(ChatRoomMember, (room_id, instance_id))


def _enqueued_to(manager, instance_id: str) -> list:
    """Every enqueue the manager was asked to make for ONE instance."""
    return [
        c
        for c in manager.enqueue_message.await_args_list
        if c.args and c.args[0] == instance_id
    ]


async def _post_and_route(
    svc: RoomChatService,
    delivery,
    room_id: str,
    caller: str,
    *,
    tagged: list[str] | None = None,
    addressed: list[str] | None = None,
    text: str = "please look at this",
):
    """Append ONE post and route it — the router's public entry."""
    post = await svc.append_message(
        room_id=room_id,
        author_instance_id=caller,
        author_name="lead",
        text_body=text,
        tagged_members=list(tagged or []),
        addressed_members=list(addressed or []),
    )
    res = await delivery.route_post(room_id=room_id, post=post)
    return post, res


def _route(
    svc: RoomChatService,
    delivery,
    room_id: str,
    caller: str,
    *,
    tagged: list[str] | None = None,
    addressed: list[str] | None = None,
    text: str = "please look at this",
):
    return asyncio.run(
        _post_and_route(
            svc,
            delivery,
            room_id,
            caller,
            tagged=tagged,
            addressed=addressed,
            text=text,
        )
    )


# ---------------------------------------------------------------------------
# The mutation machinery — importlib over a mutated SOURCE copy
# ---------------------------------------------------------------------------


def _load_mutated_module(
    tmp_path: Path, module_name: str, replacements: list
) -> Any:
    """Import a MUTATED copy of the delivery router under ``module_name``.

    ``replacements`` is a list of ``(old, new)`` source pairs; the FIRST
    occurrence of each ``old`` is replaced. An anchor that is not present
    is a FAILURE (a silent no-op replacement would make the mutation leg
    vacuous — the very thing the mutation rule forbids).
    """
    source = _DELIVERY_SOURCE.read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in source, (
            f"mutation anchor missing in room_delivery.py: {old!r}"
        )
        source = source.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(module_name, target)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ===========================================================================
# P1 — an ``@`` to a LIVE seat reaches it
# ===========================================================================


def _assert_pin_live_seat(mod, stack) -> None:
    """P1 — a LIVE seat is injected into; no bounce, no wake."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(engine, MEMBER, status="running")
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "injected", res
    assert _proposal_rows(engine, room_id) == [], (
        "a live seat must NEVER be bounced into a proposal row"
    )
    assert _enqueued_to(manager, MEMBER) == [], (
        "a live seat is injected into — it is not enqueued (no wake)"
    )


def test_pin_p1_live_seat_is_injected_not_bounced(stack):
    """P1 — an ``@`` to a LIVE seat reaches it (no proposal, no wake)."""
    _assert_pin_live_seat(room_delivery_module, stack)


def test_mutation_p1_live_seat_enqueued_instead_of_injected(
    tmp_path, stack
):
    """MUTATION — the live seat is ENQUEUED instead of injected ⇒ RED.

    The intended reason: the live path woke the seat (an enqueue) —
    the pin's "no wake" claim is what discriminates.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p1_mutated",
        [
            (
                '                    self._manager.set_injection(member_iid, notif, source=source)\n'
                "                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)\n"
                '                    return "injected"',
                '                    await self._manager.enqueue_message(member_iid, notif, source=source, metadata={"room_id": room_id, "seq": seq})\n'
                "                    await self._room.advance_delivered_cursor(room_id, member_iid, seq)\n"
                '                    return "enqueued"',
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_live_seat(mutated, stack)


# ===========================================================================
# P2 — an ``@`` to a SLEEPING seat WAKES it
# ===========================================================================


def _assert_pin_sleeping_seat_revived(mod, stack) -> None:
    """P2 — a SLEEPING seat is woken and the row is delivered to it."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,  # 1 minute ago — inside the window
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    post, res = _route(
        svc,
        delivery,
        room_id,
        caller,
        tagged=[MEMBER_NAME],
        text="the build is red — can you take it?",
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "revived", res
    assert entry["revived"] is True, res
    assert entry["liveness"] == "sleeping", res
    # The seat WAS woken.
    wakes = _enqueued_to(manager, MEMBER)
    assert len(wakes) == 1, (
        f"the sleeping seat must be woken exactly once, got {wakes}"
    )
    # ... and the wake carries the ROW (seq + author + excerpt).
    wake_text = wakes[0].args[1]
    assert str(post["seq"]) in wake_text, wake_text
    assert "the build is red" in wake_text, wake_text
    # The delivered cursor advanced (the completion gate must not
    # re-derive this row).
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"]
    # No proposal row was minted (the row was DELIVERED, not bounced).
    assert _proposal_rows(engine, room_id) == []


def test_pin_p2_sleeping_seat_is_revived_and_delivered(stack):
    """P2 — an ``@`` to a SLEEPING seat wakes it (no proposal row)."""
    _assert_pin_sleeping_seat_revived(room_delivery_module, stack)


def test_mutation_p2_sleeping_seat_is_not_revived(tmp_path, stack):
    """MUTATION — the SLEEPING branch never revives ⇒ RED.

    The intended reason: the sleeping seat was NOT woken — the row
    bounced instead (the outcome is "proposal", not "revived").
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p2_mutated",
        [
            (
                "liveness == LIVENESS_SLEEPING",
                "liveness == LIVENESS_GONE",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_sleeping_seat_revived(mutated, stack)


# ===========================================================================
# P3 — an ``@`` to a GONE seat keeps the bounce (and says so)
# ===========================================================================


def _assert_pin_gone_seat_bounces(mod, stack) -> None:
    """P3 — a GONE seat keeps today's bounce, and the outcome says why."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=CONTRACT_WINDOW_SECONDS + 3600,  # 7h — gone
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "proposal", res
    # The durable proposal row IS minted (the bounce's carrier).
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, proposals
    assert proposals[0].trigger == "tag_terminal", proposals[0]
    # The outcome carries the seat's state and age + the options.
    assert entry["liveness"] == "gone", res
    assert entry["age_seconds"] is not None, res
    assert entry["age_seconds"] > CONTRACT_WINDOW_SECONDS, res
    assert entry["options"] == CONTRACT_BOUNCE_OPTIONS, res
    assert entry["warning"], res
    # A gone seat is NEVER woken.
    assert _enqueued_to(manager, MEMBER) == []


def test_pin_p3_gone_seat_keeps_the_bounce_and_reports_it(stack):
    """P3 — an ``@`` to a GONE seat bounces (and the outcome says so)."""
    _assert_pin_gone_seat_bounces(room_delivery_module, stack)


def test_mutation_p3_gone_seat_is_revived(tmp_path, stack):
    """MUTATION — the GONE seat joins the revive branch ⇒ RED.

    The intended reason: a gone seat was woken — no proposal row was
    minted (the pin's "the bounce is minted" claim is what discriminates).
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p3_mutated",
        [
            (
                "liveness == LIVENESS_SLEEPING",
                "liveness in (LIVENESS_SLEEPING, LIVENESS_GONE)",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_gone_seat_bounces(mutated, stack)


# ===========================================================================
# P4 — the per-seat rolling-hour revive BUDGET
# ===========================================================================


def _assert_pin_revive_budget(mod, stack) -> None:
    """P4 — the 4th revive of one seat inside the rolling hour bounces."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    # The budget is PER-DAEMON and PER-SEAT: spend the first three.
    for _ in range(CONTRACT_BUDGET_PER_HOUR):
        assert delivery._revive_budget.consume(MEMBER) is True

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "proposal", res
    assert entry["reason"] == "revive-budget", res
    assert entry["revived"] is False, res
    assert _enqueued_to(manager, MEMBER) == [], (
        "the budget refused the revive — the seat must NOT be woken"
    )
    assert len(_proposal_rows(engine, room_id)) == 1


def test_pin_p4_the_fourth_revive_in_the_hour_is_refused(stack):
    """P4 — the per-seat rolling-hour budget refuses the 4th revive."""
    _assert_pin_revive_budget(room_delivery_module, stack)


def test_mutation_p4_the_budget_never_refuses(tmp_path, stack):
    """MUTATION — the budget check is short-circuited ⇒ RED.

    The intended reason: the budget did not stop the 4th revive — the
    seat was woken (the outcome is "revived", not "proposal").
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p4_mutated",
        [
            (
                "if not self._revive_budget.consume(member_iid):",
                "if False:",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_revive_budget(mutated, stack)


# ===========================================================================
# P5 — the kill-switch
# ===========================================================================


def _assert_pin_kill_switch(mod, stack, monkeypatch) -> None:
    """P5 — the kill-switch off means NO revive (the row bounces)."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    monkeypatch.setenv(CONTRACT_KILL_SWITCH_ENV, "off")
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "proposal", res
    assert entry["reason"] == "revive-disabled", res
    assert _enqueued_to(manager, MEMBER) == [], (
        "the kill-switch is off — the seat must NOT be woken"
    )
    assert len(_proposal_rows(engine, room_id)) == 1


def test_pin_p5_the_kill_switch_off_refuses_the_revive(stack, monkeypatch):
    """P5 — ``ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED=off`` ⇒ no revive."""
    _assert_pin_kill_switch(room_delivery_module, stack, monkeypatch)


def test_mutation_p5_the_kill_switch_is_ignored(tmp_path, stack, monkeypatch):
    """MUTATION — the kill-switch check is short-circuited ⇒ RED.

    The intended reason: the switch did not stop the revive — the seat
    was woken (the outcome is "revived", not "proposal").
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p5_mutated",
        [
            (
                "if not resolve_room_revive_enabled():",
                "if False:",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_kill_switch(mutated, stack, monkeypatch)


# ===========================================================================
# P6 — the SUPERSEDED seat is never woken
# ===========================================================================


def _assert_pin_superseded(mod, stack) -> None:
    """P6 — a superseded seat is never woken (the row bounces)."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    _supersede(engine, MEMBER)
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "proposal", res
    assert entry["reason"] == "superseded", res
    assert _enqueued_to(manager, MEMBER) == [], (
        "a superseded seat must NEVER be woken"
    )
    assert len(_proposal_rows(engine, room_id)) == 1


def test_pin_p6_a_superseded_seat_is_never_woken(stack):
    """P6 — a superseded seat bounces (it is never revived)."""
    _assert_pin_superseded(room_delivery_module, stack)


def test_mutation_p6_the_supersession_check_is_dropped(tmp_path, stack):
    """MUTATION — the supersession check is short-circuited ⇒ RED.

    The intended reason: the superseded seat was woken (the outcome is
    "revived", not "proposal").
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p6_mutated",
        [
            (
                'if seat.get("superseded"):',
                "if False:",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_superseded(mutated, stack)


# ===========================================================================
# P7 — a ``to:`` to a SLEEPING seat is a ROUTE (never a wake)
# ===========================================================================


def _assert_pin_route_to_sleeping_seat(mod, stack) -> None:
    """P7 — a route to a sleeping seat is held, never delivered."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, addressed=[MEMBER_NAME]
    )

    entry = res["addressed_outcomes"][0]
    assert entry["outcome"] == "routed", res
    assert entry["liveness"] == "sleeping", res
    assert entry["age_seconds"] is not None, res
    assert entry["revived"] is False, res
    # NO proposal row (a route is not an error — it is not a bounce).
    assert _proposal_rows(engine, room_id) == []
    # NO wake — a route NEVER wakes anybody.
    assert _enqueued_to(manager, MEMBER) == [], (
        "a `to:` route must NEVER wake the addressee"
    )
    assert manager.set_injection.call_count == 0


def test_pin_p7_route_to_a_sleeping_seat_is_held_not_woken(stack):
    """P7 — a ``to:`` to a SLEEPING seat is a route (no wake, no row)."""
    _assert_pin_route_to_sleeping_seat(room_delivery_module, stack)


def test_mutation_p7_the_route_wakes_the_addressee(tmp_path, stack):
    """MUTATION — the addressed lane WAKES the addressee ⇒ RED.

    The intended reason: the route woke the seat — the pin's "a route
    never wakes anybody" claim is what discriminates.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p7_mutated",
        [
            (
                "        return _lane_outcome(\n            OUTCOME_ROUTED,",
                '        await self._manager.enqueue_message(member_iid, "route wake", source=f"internal_agent:{sender_instance_id}", metadata={"room_id": room_id, "seq": int(post["seq"])})\n'
                "        return _lane_outcome(\n            OUTCOME_ROUTED,",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_route_to_sleeping_seat(mutated, stack)


# ===========================================================================
# P8 — a ``to:`` to a LIVE seat is a ROUTE too
# ===========================================================================


def _assert_pin_route_to_live_seat(mod, stack) -> None:
    """P8 — a route to a live seat is reported, never delivered."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(engine, MEMBER, status="running")
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, addressed=[MEMBER_NAME]
    )

    entry = res["addressed_outcomes"][0]
    assert entry["outcome"] == "routed", res
    assert entry["liveness"] == "live", res
    assert _enqueued_to(manager, MEMBER) == [], (
        "a `to:` route must NEVER wake the addressee — not even a live one"
    )
    assert manager.set_injection.call_count == 0
    assert _proposal_rows(engine, room_id) == []


def test_pin_p8_route_to_a_live_seat_never_wakes(stack):
    """P8 — a ``to:`` to a LIVE seat is a route (no wake)."""
    _assert_pin_route_to_live_seat(room_delivery_module, stack)


def test_mutation_p8_the_route_reports_a_bounce(tmp_path, stack):
    """MUTATION — the route's outcome label flipped to the bounce ⇒ RED.

    The intended reason: the route was reported as a bounce — the pin's
    "a route is reported as routed" claim is what discriminates.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p8_mutated",
        [
            (
                "            OUTCOME_ROUTED,",
                "            OUTCOME_BOUNCED,",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_route_to_live_seat(mutated, stack)


# ===========================================================================
# P9 — the revived row advances the DELIVERED cursor (no wake loop)
# ===========================================================================


def _assert_pin_revived_row_leaves_the_pending_set(mod, stack) -> None:
    """P9 — a revived row is no longer pending for the woken seat."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )
    assert res["tag_outcomes"][0]["outcome"] == "revived", res

    # The delivered cursor advanced …
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"]
    # … so the completion gate's re-derivation cannot pick the row up
    # again (the durable "waiting for me" projection is empty).
    pending = asyncio.run(
        svc.derive_pending_for_member(
            room_id, instance_id=MEMBER, member_name=MEMBER_NAME
        )
    )
    assert pending == [], (
        f"the revived row is still pending — the gate would wake it again: "
        f"{pending}"
    )
    snapshot = asyncio.run(svc.nudge_snapshot_for_instance(MEMBER))
    pending_tags = [
        row
        for room in snapshot
        for row in (room.get("pending_tags") or [])
    ]
    assert pending_tags == [], (
        f"the completion gate would re-derive the revived row: {pending_tags}"
    )


def test_pin_p9_the_revived_row_leaves_the_pending_set(stack):
    """P9 — the revived row advances the delivered cursor (no wake loop)."""
    _assert_pin_revived_row_leaves_the_pending_set(
        room_delivery_module, stack
    )


def test_mutation_p9_the_revive_does_not_advance_the_cursor(
    tmp_path, stack
):
    """MUTATION — the revive does NOT advance the delivered cursor ⇒ RED.

    The intended reason: the revived row is still pending — the
    completion gate would wake the seat again (the wake loop).
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p9_mutated",
        [
            (
                "            await self._room.advance_delivered_cursor(\n"
                "                room_id, member_iid, seq\n"
                "            )",
                "            pass  # mutated: the cursor is NOT advanced",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_revived_row_leaves_the_pending_set(mutated, stack)


# ===========================================================================
# P10 — BOOT never revives (pinned pair #2: mint-only)
# ===========================================================================


def _assert_pin_boot_never_revives(mod, stack) -> None:
    """P10 — at boot the terminal branch stays MINT-ONLY."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,  # a SLEEPING seat
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    post = asyncio.run(
        svc.append_message(
            room_id=room_id,
            author_instance_id=caller,
            author_name="lead",
            text_body="boot ping",
            tagged_members=[MEMBER_NAME],
            addressed_members=[],
        )
    )
    room = asyncio.run(svc.get_room(room_id))
    member = asyncio.run(svc.get_member(room_id, MEMBER))

    lane = asyncio.run(
        delivery._tagged_lane(
            room_id=room_id,
            post=post,
            member=member,
            sender_instance_id=caller,
            sender_member_name="lead",
            room=room,
            at_boot=True,
        )
    )
    assert lane["outcome"] == "proposal", lane
    # NO seat was woken at boot.
    assert _enqueued_to(manager, MEMBER) == [], (
        "BOOT MUST NOT REVIVE — a daemon restart must never wake a fleet "
        "of seats"
    )
    # The proposal row is durable (the mint-only half of pinned pair #2).
    assert len(_proposal_rows(engine, room_id)) == 1
    # ... and the parent is NEVER routed at boot (pinned pair #2).
    assert _enqueued_to(manager, OWNER) == [], (
        "at boot the parent must NEVER be routed (pinned pair #2)"
    )
    assert manager.set_injection.call_count == 0


def test_pin_p10_boot_never_revives(stack):
    """P10 — BOOT stays MINT-ONLY (no revive, no parent route)."""
    _assert_pin_boot_never_revives(room_delivery_module, stack)


def test_mutation_p10_boot_revives_the_sleeping_seat(tmp_path, stack):
    """MUTATION — the boot gate on the revive is dropped ⇒ RED.

    The intended reason: BOOT woke the seat — the pin's "boot never
    revives" claim is what discriminates.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p10_mutated",
        [
            (
                "and not at_boot",
                "and True",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_boot_never_revives(mutated, stack)


# ===========================================================================
# P12 — a FAILED wake never drops the row
# ===========================================================================


def _assert_pin_failed_wake_bounces(mod, stack) -> None:
    """P12 — a failed wake falls back to the bounce (the row is not lost)."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    manager = _make_manager(live_graph=True, enqueue_ok=False)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc, delivery, room_id, caller, tagged=[MEMBER_NAME]
    )

    entry = res["tag_outcomes"][0]
    assert entry["outcome"] == "proposal", res
    assert entry["revived"] is False, res
    assert entry["reason"] == "revive-failed", res
    # The durable proposal row IS minted — the notification is not lost.
    assert len(_proposal_rows(engine, room_id)) == 1


def test_pin_p12_a_failed_wake_bounces_instead_of_dropping_the_row(stack):
    """P12 — a failed wake falls back to the bounce (never a silent drop)."""
    _assert_pin_failed_wake_bounces(room_delivery_module, stack)


def test_mutation_p12_a_failed_wake_reports_success(tmp_path, stack):
    """MUTATION — the enqueue failure is reported as a SUCCESS ⇒ RED.

    The intended reason: the router claimed the revive succeeded while
    the wake FAILED — the row was dropped (no proposal row was minted).
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p12_mutated",
        [
            (
                "            return False, REASON_REVIVE_FAILED",
                "            return True, None",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_failed_wake_bounces(mutated, stack)


# ===========================================================================
# P11 — tag + addressed to the SAME member: tag dominates
# ===========================================================================


def _assert_pin_tag_dominates(mod, stack) -> None:
    """P11 — the co-presence case resolves ONCE (the tag dominates)."""
    engine, repo, svc, room_id, caller = stack
    _set_seat(
        engine,
        MEMBER,
        status="completed",
        last_turn_age_seconds=60,
    )
    manager = _make_manager(live_graph=True)
    delivery = mod.RoomDeliveryService(manager, svc)

    _post, res = _route(
        svc,
        delivery,
        room_id,
        caller,
        tagged=[MEMBER_NAME],
        addressed=[MEMBER_NAME],
    )

    assert len(res["tag_outcomes"]) == 1, res
    assert res["tag_outcomes"][0]["outcome"] == "revived", res
    assert len(res["addressed_outcomes"]) == 1, res
    assert res["addressed_outcomes"][0]["outcome"] == "tag_dominates", res
    # ONE fire — the seat is woken once, not twice.
    assert len(_enqueued_to(manager, MEMBER)) == 1, (
        "the co-presence case must fire ONCE"
    )


def test_pin_p11_tag_dominates_the_co_presence_case(stack):
    """P11 — tag + addressed to the same member ⇒ tag dominates."""
    _assert_pin_tag_dominates(room_delivery_module, stack)


def test_mutation_p11_the_co_presence_guard_is_dropped(tmp_path, stack):
    """MUTATION — the co-presence guard is dropped ⇒ RED.

    The intended reason: the member was routed TWICE (the addressed lane
    ran as well) — the "tag_dominates" claim is what discriminates.
    """
    mutated = _load_mutated_module(
        tmp_path,
        "room_delivery_p11_mutated",
        [
            (
                'if m["member_name"] in tagged_names or m["instance_id"] in tagged_iids:',
                "if False:",
            )
        ],
    )
    with pytest.raises(AssertionError):
        _assert_pin_tag_dominates(mutated, stack)
