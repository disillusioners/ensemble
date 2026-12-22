"""The room_post DELIVERY SUMMARY — what ACTUALLY happened, for the AUTHOR.

The measured problem (LIVE nest, 2026-12-21, read-only): ``room_post``
answered with a bare outcome list (``member_name`` / ``instance_id`` /
``outcome``). An author whose ``@`` bounced could not tell a SLEEPING
seat from a GONE one, so it waited ~50 minutes and ran its OWN
claim-guarded lane on the addressee's files — duplicate work the room
already knows how to avoid. The tool now answers with ONE ADDITIVE
top-level key, ``delivery``: what happened to each target, in the
author's own words.

THE SEAM CONTRACT (why a STUB and not the real router)
-----------------------------------------------------
The lanes module (the real delivery router) is merged IN PARALLEL with
this one, so this module drives the tool with a STUBBED delivery
service whose ``route_post`` answers in the NEW shape (the additive
fields: ``liveness`` / ``last_turn_at`` / ``age_seconds`` / ``reason``).
The real router is proven on the merged tree; HERE the contract is the
SEAM — what the tool does with the fields it is handed.

The rendering must ALSO tolerate the OLD shape (no additive fields):
every field is read with ``.get()``, so a missing field degrades to
``None`` — it never raises and never crashes the tool.

The pins (one discriminating case each; mutation-proven — each one goes
RED under a mutated copy of the source):

1. a BOUNCE is reported AT ONCE (liveness + age + the options);
2. a REVIVE is reported as a revive (NOT a bounce) and says the seat
   was woken;
3. a ROUTE to a sleeping/gone seat produces a WARNING naming the seat
   and its age — and the response is NOT an Error refusal;
4. a route NEVER wakes anybody (the tool itself never enqueues);
5. the OLD outcome shape does not crash the tool and still answers with
   a well-formed response (the ``.get()`` degradation);
6. the tool's model-facing schema text states the new truth (``@``
   interrupts AND may revive; ``to:`` routes and never wakes);
7. the existing bounce-shaped pins in ``test_room_tools.py`` (the three
   tagged-terminal sites) still hold — a target with NO last-turn age is
   GONE (fail-closed) and still bounces.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.engine import Engine

from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.tools.room import (
    CATEGORY_DOC,
    RoomPostInput,
    create_room_tools,
)
from tests.helpers.room_harness import (
    join_member,
    make_room,
    make_room_engine,
    seed_instance,
)


# ── the STUBBED delivery service (the NEW-shape seam) ─────────────────


class _StubDeliveryService:
    """A delivery-service stub whose ``route_post`` answers in a shape.

    The stub answers EXACTLY what the test hands it — the point of the
    stub is that the tool's rendering is proven against a KNOWN
    contract, not against a router's internals. The router's own
    behaviour is proven by the lanes module and by the reviewer's fresh
    leg on the merged tree.
    """

    def __init__(
        self,
        *,
        tag_outcomes: list[dict[str, Any]] | None = None,
        addressed_outcomes: list[dict[str, Any]] | None = None,
    ) -> None:
        self._tag_outcomes = list(tag_outcomes or [])
        self._addressed_outcomes = list(addressed_outcomes or [])
        self.calls: list[dict[str, Any]] = []

    async def route_post(
        self, *, room_id: str, post: dict[str, Any]
    ) -> dict[str, Any]:
        self.calls.append({"room_id": room_id, "post": post})
        return {
            "tag_outcomes": [dict(o) for o in self._tag_outcomes],
            "addressed_outcomes": [dict(o) for o in self._addressed_outcomes],
        }


def _manager(engine: Engine, svc: RoomChatService, delivery: Any):
    """A manager stub carrying the room seams the tools touch."""
    manager = MagicMock()
    manager.has_live_graph_task = MagicMock(return_value=False)
    manager.set_injection = MagicMock()
    manager.enqueue_message = AsyncMock(return_value=MagicMock(queued=True))
    manager.get_queue_stats = AsyncMock(
        return_value={"pending_count": 0, "processing_count": 0}
    )
    manager._room_chat_service = svc
    manager._room_delivery_service = delivery
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(return_value="tree-1")
    return manager


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_post_feedback.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    """A room with an owner ("lead") and a child member ("worker")."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None, "idle")
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner, "idle")
    join_member(engine, room_id, "child-1", "worker")
    return engine, repo, svc, room_id, owner


def _tools(manager, instance_id: str, agent_id: str = "ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


def _call(coro):
    return asyncio.run(coro)


def _post(stack, delivery, *, tagged=None, addressed_to=None):
    """Post through the tool with the STUBBED delivery service."""
    engine, _repo, svc, room_id, owner = stack
    manager = _manager(engine, svc, delivery)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke(
            {
                "room_id": room_id,
                "text": "scene 3 needs a decision now",
                "tagged": list(tagged or []),
                "addressed_to": list(addressed_to or []),
            }
        )
    )
    return raw, manager


# ── the NEW-shape outcome dicts (the seam the lanes module produces) ───


def _new_outcome(
    member: str,
    instance_id: str,
    outcome: str,
    *,
    liveness: str | None = None,
    age_seconds: int | None = None,
    last_turn_at: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """One outcome dict in the NEW shape (the additive fields included)."""
    return {
        "member_name": member,
        "instance_id": instance_id,
        "outcome": outcome,
        "liveness": liveness,
        "last_turn_at": last_turn_at,
        "age_seconds": age_seconds,
        "reason": reason,
    }


# ── PIN 1 — a BOUNCE is reported to the author AT ONCE ────────────────


def test_a_bounce_reports_the_liveness_the_age_and_the_options(stack):
    """PIN 1 — the bounce list is the ACTIONABLE list.

    The measured cost was an author that could not tell a sleeping seat
    from a gone one. The bounce entry therefore carries the seat's
    liveness, how long ago its last turn ended, and the OPTIONS the
    author can take (revive / reroute / answer-in-room).
    """
    delivery = _StubDeliveryService(
        tag_outcomes=[
            _new_outcome(
                "worker",
                "child-1",
                "proposal",
                liveness="gone",
                age_seconds=1020,
                last_turn_at="2026-12-21T00:00:00+00:00",
                reason="no-age",
            )
        ]
    )
    raw, _manager = _post(stack, delivery, tagged=["worker"])
    payload = json.loads(raw)

    assert payload["routing_error"] is False, payload
    delivery_block = payload["delivery"]
    assert len(delivery_block["bounces"]) == 1, delivery_block
    bounce = delivery_block["bounces"][0]
    assert bounce["member"] == "worker", bounce
    assert bounce["liveness"] == "gone", bounce
    assert bounce["age_seconds"] == 1020, bounce
    assert bounce["reason"] == "no-age", bounce
    assert bounce["options"] == ["revive", "reroute", "answer-in-room"], bounce
    # The AGE is readable by the author too (the machine int stays
    # beside the human duration).
    assert "17 minutes ago" in delivery_block["interrupts"][0]["detail"], (
        delivery_block
    )
    # The EXISTING keys stay byte-identical — the summary is ADDITIVE.
    assert payload["tag_outcomes"] == delivery._tag_outcomes, payload
    assert payload["seq"] == 1, payload


# ── PIN 2 — a REVIVE is reported as a revive, not as a bounce ─────────


def test_a_revive_is_reported_as_a_revive_and_says_the_seat_was_woken(stack):
    """PIN 2 — "revived" must not read as "bounced".

    A revive is the seat being WOKEN: the author must see that, and
    must NOT see a bounce (there is nothing to fix).
    """
    delivery = _StubDeliveryService(
        tag_outcomes=[
            _new_outcome(
                "worker",
                "child-1",
                "revived",
                liveness="sleeping",
                age_seconds=1020,
                last_turn_at="2026-12-21T00:00:00+00:00",
            )
        ]
    )
    raw, _manager = _post(stack, delivery, tagged=["worker"])
    payload = json.loads(raw)

    delivery_block = payload["delivery"]
    interrupt = delivery_block["interrupts"][0]
    assert interrupt["outcome"] == "revived", interrupt
    assert interrupt["liveness"] == "sleeping", interrupt
    assert "revived" in interrupt["detail"], interrupt
    assert "woke" in interrupt["detail"], interrupt
    # NOT a bounce — a revive has nothing for the author to fix.
    assert delivery_block["bounces"] == [], delivery_block


# ── PIN 3 — a ROUTE to a sleeping/gone seat WARNS (and is no error) ───


def test_a_route_to_a_gone_seat_warns_and_is_not_a_refusal(stack):
    """PIN 3 — a route is a WARNING, never an error.

    A ``to:`` route NEVER wakes anybody, so a route to a seat that is
    asleep or gone must be reported as a warning INSIDE the normal
    successful response — naming the seat and how long ago its last
    turn ended — and the post must still be a success.
    """
    delivery = _StubDeliveryService(
        addressed_outcomes=[
            _new_outcome(
                "worker",
                "child-1",
                "routed",
                liveness="gone",
                age_seconds=950400,  # 11 days
                last_turn_at="2026-12-10T00:00:00+00:00",
                reason="route-held",
            )
        ]
    )
    raw, _manager = _post(stack, delivery, addressed_to=["worker"])

    assert not raw.startswith("Error:"), raw
    payload = json.loads(raw)
    assert payload["routing_error"] is False, payload
    route = payload["delivery"]["routes"][0]
    assert route["member"] == "worker", route
    assert route["liveness"] == "gone", route
    assert route["age_seconds"] == 950400, route
    assert "worker" in route["warning"], route
    assert "11 days ago" in route["warning"], route
    # The post LANDED (it is a warning, not a failure).
    assert payload["seq"] == 1, payload


# ── PIN 4 — a route NEVER wakes anybody ───────────────────────────────


def test_a_route_never_wakes_anybody(stack):
    """PIN 4 — the TOOL never enqueues for an addressed target.

    The delivery service owns the wake (and only a tagged ``@`` may
    ever cause one). The tool itself must not wake a seat for a
    ``to:`` route — that is the whole difference between the two lanes.
    """
    delivery = _StubDeliveryService(
        addressed_outcomes=[
            _new_outcome(
                "worker",
                "child-1",
                "routed",
                liveness="sleeping",
                age_seconds=1020,
            )
        ]
    )
    raw, manager = _post(stack, delivery, addressed_to=["worker"])
    payload = json.loads(raw)

    assert payload["seq"] == 1, payload
    manager.enqueue_message.assert_not_called()
    manager.set_injection.assert_not_called()


# ── PIN 5 — the OLD shape degrades gracefully ─────────────────────────


def test_the_old_outcome_shape_degrades_without_crashing_the_tool(stack):
    """PIN 5 — the OLD shape (no additive fields) must not crash.

    The router's OLD outcome dict carries only ``member_name`` /
    ``instance_id`` / ``outcome``. The rendering reads every new field
    with ``.get()``: a missing field degrades to ``None`` — it never
    raises, and the response stays well-formed.
    """
    delivery = _StubDeliveryService(
        tag_outcomes=[
            {"member_name": "worker", "instance_id": "child-1", "outcome": "injected"}
        ],
        addressed_outcomes=[
            {"member_name": "worker", "instance_id": "child-1", "outcome": "proposal"}
        ],
    )
    raw, _manager = _post(stack, delivery, tagged=["worker"], addressed_to=["worker"])
    assert not raw.startswith("Error:"), raw
    payload = json.loads(raw)

    delivery_block = payload["delivery"]
    interrupt = delivery_block["interrupts"][0]
    assert interrupt["member"] == "worker", interrupt
    assert interrupt["outcome"] == "injected", interrupt
    assert interrupt["liveness"] is None, interrupt
    assert interrupt["last_turn_at"] is None, interrupt
    assert interrupt["age_seconds"] is None, interrupt
    assert interrupt["detail"], interrupt
    # A bounce in the OLD shape still carries the OPTIONS — the choice
    # the author has does not depend on the router's field set.
    bounce = delivery_block["bounces"][0]
    assert bounce["member"] == "worker", bounce
    assert bounce["liveness"] is None, bounce
    assert bounce["age_seconds"] is None, bounce
    assert bounce["options"] == ["revive", "reroute", "answer-in-room"], bounce


# ── the absent-router path (the summary is absent, not invented) ──────


def test_no_delivery_service_carries_no_summary(stack):
    """The router never ran → NO summary (the error keys carry that).

    A summary there would be a lie: nothing was delivered, so there is
    nothing to report. The existing ``routing_error`` /
    ``routing_reason`` keys keep carrying the gap.
    """
    raw, _manager = _post(stack, None, tagged=["worker"])
    payload = json.loads(raw)
    assert payload["routing_error"] is True, payload
    assert payload["routing_reason"] == "delivery-service-unavailable", payload
    assert "delivery" not in payload, payload


# ── PIN 6 — the tool's model-facing contract text tells the truth ─────


def test_the_schema_text_states_that_at_may_revive_and_to_never_wakes():
    """PIN 6 — the contract lives in the tool's OWN schema now.

    The room's contract text is CODE: the ``tagged`` / ``addressed_to``
    descriptions (what the model reads in the tool schema) and the
    category doc. They must state the truth: ``@`` INTERRUPTS and may
    REVIVE; ``to:`` ROUTES and never wakes.
    """
    tagged = RoomPostInput.model_fields["tagged"].description or ""
    addressed = RoomPostInput.model_fields["addressed_to"].description or ""

    # ``@`` — interrupts, may revive, and reports a gone seat's state.
    assert "INTERRUPT" in tagged, tagged
    assert "REVIVED" in tagged, tagged
    assert "notice" in tagged, tagged
    # ``to:`` — routes, never interrupts, never wakes, and a route to a
    # sleeping/gone seat is NOT an error.
    assert "ROUTE" in addressed, addressed
    assert "NEVER interrupts" in addressed, addressed
    assert "NEVER wakes" in addressed, addressed
    assert "not an error" in addressed, addressed

    # The category doc keeps the house wording and tells the same truth.
    assert '"this needs you now"' in CATEGORY_DOC, CATEGORY_DOC
    assert '"this is for your attention"' in CATEGORY_DOC, CATEGORY_DOC
    at_line = next(
        line for line in CATEGORY_DOC.splitlines() if '"this needs you now"' in line
    )
    to_line = next(
        line for line in CATEGORY_DOC.splitlines() if '"this is for your attention"' in line
    )
    assert "revives" in at_line, at_line
    assert "never wakes" in to_line, to_line


# ── PIN 7 — the existing bounce-shaped pins still hold ───────────────


def test_a_terminal_target_without_a_last_turn_age_still_bounces(stack):
    """PIN 7 — a target with NO last-turn age is GONE (fail-closed).

    The three tagged-terminal sites in ``test_room_tools.py`` mint a
    durable ``task_proposal`` (a bounce) for a terminal target. With
    the liveness policy in place, a target whose last turn is UNKNOWN
    is GONE (fail-closed on evidence) — so it still BOUNCES. This pin
    states the same fact at the tool level, on the tool's own answer:
    the outcome is the bounce spelling and the bounce options are
    there.
    """
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session

    engine, _repo, _svc, room_id, owner = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()

    delivery = _StubDeliveryService(
        tag_outcomes=[
            _new_outcome(
                "worker",
                "child-1",
                "proposal",
                liveness="gone",
                age_seconds=None,
                reason="no-age",
            )
        ]
    )
    raw, _manager = _post(stack, delivery, tagged=["worker"])
    payload = json.loads(raw)
    assert payload["tag_outcomes"][0]["outcome"] == "proposal", payload
    bounce = payload["delivery"]["bounces"][0]
    assert bounce["member"] == "worker", bounce
    assert bounce["options"], bounce
    # The age is UNKNOWN here — the rendering says so instead of
    # inventing a number.
    assert bounce["age_seconds"] is None, bounce
    assert "no last turn on record" in payload["delivery"]["interrupts"][0]["detail"], (
        payload["delivery"]
    )
