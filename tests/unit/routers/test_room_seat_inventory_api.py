"""The operator's seat census — ``GET /api/rooms/ari-seat-inventory``.

The ari-room rebuild, defect B-iii (D-ARR-4): "a missing row is
invisible from every seat except the one that lacks it" — the operator
needs the census. The route reads the substrate's RAW census (M1's
``RoomChatService.ari_seat_inventory``: the default channel's payload,
EVERY membership row — active AND left — and EVERY Ari instance row) and
applies the delivery lane's ONE liveness classifier
(``daemon.services.room_revive.classify_member``), so the inventory and
the delivery can never disagree about a seat.

What the pins cover (every assertion names the mutant it kills —
``decisions.md`` §7):

* the route is REGISTERED on the rooms router AND on the production
  app, under the family's EXISTING ``instances:read`` scope, and the
  scope dependency is LIVE (auth-ON: no scope ⇒ ``403
  SCOPE_INSUFFICIENT``; the scope ⇒ ``200``) — kills **M13** (the
  route removed) and a scope-drop mutant;
* every seat carries its ``liveness`` — ``live`` / ``sleeping`` /
  ``gone`` — through the ONE classifier, including the fail-closed
  readings (a seat with NO instance row is ``gone``; a terminal seat
  with an UNKNOWN age is ``gone``) — kills a "re-derive liveness here"
  mutant;
* ``live_ari_without_seat`` is exactly the live Aris with NO ACTIVE
  membership row (a LEFT row is NOT a seat; a ``gone`` Ari is NOT live;
  a non-Ari instance is nowhere) and the counts agree — kills a
  "roster-membership-as-liveness" mutant;
* the route is NOT gated on the room feature switch (an OPERATOR read
  keeps answering with the feature OFF) — kills an "obey the switch"
  mutant;
* the house error shape: an absent room service, an older service
  without the census accessor and a FAULTING census all answer the
  family's typed ``503 room_service_unavailable`` — never a raw 500,
  never fault text in the body — kills an "escape the fault" mutant.
"""

from __future__ import annotations

import types
import warnings
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.room.models import (
    DEFAULT_CHANNEL_NAME,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)
from daemon.repositories.room.repository import RoomRepository
from daemon.repositories.room.service import RoomChatService
from daemon.routers import rooms as rooms_module
from daemon.routers.rooms import router as rooms_router
from daemon.services.room_feature import resolve_room_feature_enabled
from daemon.services.room_revive import (
    LIVENESS_GONE,
    LIVENESS_LIVE,
    LIVENESS_SLEEPING,
    ROOM_REVIVE_WINDOW_SECONDS,
)
from tests.helpers.room_harness import join_member, make_room_engine

#: The route's path (the family mounts under ``/api``).
PATH = "/api/rooms/ari-seat-inventory"

#: The EXACT field sets of the response (the operator contract).
TOP_FIELDS = {"room", "seats", "live_ari_without_seat", "counts"}
SEAT_FIELDS = {
    "instance_id",
    "member_name",
    "role",
    "state",
    "joined_at",
    "last_read_seq",
    "status",
    "liveness",
}
LIVE_ARI_FIELDS = {"instance_id", "status", "last_activity_at", "age_seconds"}
COUNT_FIELDS = {
    "seats",
    "active_seats",
    "left_seats",
    "live_ari",
    "live_ari_without_seat",
}


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_seat_inventory.db")
    yield eng
    eng.dispose()


@pytest.fixture
def repo(engine) -> RoomRepository:
    return RoomRepository(engine)


@pytest.fixture
def svc(engine) -> RoomChatService:
    return RoomChatService(engine)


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


def _seed(
    engine: Engine,
    instance_id: str,
    *,
    agent_id: str = "ari",
    status: str = "idle",
    last_activity_at: datetime | None = None,
) -> None:
    """Insert one Instance row (the agent id and the last turn are the caller's)."""
    with Session(engine) as s:
        s.add(
            Instance(
                instance_id=instance_id,
                agent_id=agent_id,
                agent_dir=f"/agents/{agent_id}",
                status=status,
                last_activity_at=last_activity_at,
            )
        )
        s.commit()


def _leave(engine: Engine, room_id: str, instance_id: str) -> None:
    with Session(engine) as s:
        from daemon.repositories.room.models import ChatRoomMember

        row = s.get(ChatRoomMember, (room_id, instance_id))
        assert row is not None
        row.state = "left"
        s.commit()


class _Manager:
    """A manager stub carrying the seam the route touches."""

    def __init__(self, room_service: Any) -> None:
        self._room_chat_service = room_service


class _BareManager:
    """A manager WITHOUT a room service (an older / partial daemon)."""


def _app(manager: Any, *, auth_on: bool = False, scopes: tuple[str, ...] = ()) -> FastAPI:
    """The house router-test shape: the router mounted under ``/api``.

    ``auth_on=True`` sets ``app.state.auth_config`` (its PRESENCE is the
    authoritative auth-ON signal — ``daemon/auth/decorators.py``) and
    attaches an ``AuthContext`` with the granted scopes exactly as the
    auth middleware does in production.
    """
    app = FastAPI()
    app.include_router(rooms_router, prefix="/api")
    app.state.manager = manager
    if auth_on:
        from daemon.auth.context import AuthContext

        @app.middleware("http")
        async def _attach_auth_context(request, call_next):
            request.state.auth_context = AuthContext(
                subject="test-operator",
                scopes=set(scopes),
                auth_method="session",
                expires_at="2099-01-01T00:00:00Z",
            )
            return await call_next(request)

        app.state.auth_config = object()
    return app


def _client(manager: Any, **kwargs: Any) -> TestClient:
    return TestClient(_app(manager, **kwargs), raise_server_exceptions=False)


@pytest.fixture
def client(svc) -> Iterator[TestClient]:
    with TestClient(_app(_Manager(svc))) as test_client:
        yield test_client


def _liveness_of(body: dict[str, Any], instance_id: str) -> str:
    return next(
        seat["liveness"]
        for seat in body["seats"]
        if seat["instance_id"] == instance_id
    )


# ── the breadth knob (F2) ───────────────────────────────────────────


@pytest.fixture(autouse=True)
def _pin_knob_default():
    """Pin the F-3 breadth knob to its SHIPPED wide default for every leg.

    The knob's default is env-resolved at IMPORT time
    (``ENSEMBLE_ALLOW_ANCHORLESS_GLOBAL_LIST``), so an operator who
    tightens it would otherwise flip this whole suite's ambient posture
    — the census would start 404ing for a reason that has nothing to do
    with what it tests. The suite pins the knob to the shipped default;
    the knob's OFF behaviour is pinned by the flip leg below.
    """
    original = rooms_module._ALLOW_ANCHORLESS_GLOBAL_LIST
    rooms_module._ALLOW_ANCHORLESS_GLOBAL_LIST = (
        rooms_module._ALLOW_ANCHORLESS_GLOBAL_LIST_DEFAULT
    )
    try:
        yield
    finally:
        rooms_module._ALLOW_ANCHORLESS_GLOBAL_LIST = original


@pytest.mark.no_xdist
def test_the_census_obeys_the_same_breadth_knob_as_the_room_list(
    client, engine, repo, monkeypatch
):
    """F2: the census is anchor-less breadth ⇒ the SAME knob, the SAME
    refusal shape.

    The census answers a NEST-WIDE, CROSS-TREE breadth (every Ari
    instance id in the daemon) — exactly the breadth the knob exists to
    gate — so it consults ``_ALLOW_ANCHORLESS_GLOBAL_LIST`` and answers
    the room list's knob-OFF shape (``404 instance_not_found``). With
    the knob ON the census still answers.
    """
    room_id = _default_channel(repo)
    _seed(engine, "ari-1", status="idle")
    join_member(engine, room_id, "ari-1", "ari-1")

    # Knob ON: the census answers.
    allowed = client.get(PATH)
    assert allowed.status_code == 200, allowed.text
    assert set(allowed.json()) == TOP_FIELDS

    # Knob OFF: the SAME refusal the room list's anchor-less path gives.
    monkeypatch.setattr(rooms_module, "_ALLOW_ANCHORLESS_GLOBAL_LIST", False)
    refused = client.get(PATH)
    assert refused.status_code == 404, refused.text
    detail = refused.json()["detail"]
    assert detail["error"] == "instance_not_found"
    assert detail["message"] == "Instance not found"


# ── registration, scope, the production mount ──────────────────────


def test_the_route_is_registered_under_the_rooms_family_with_the_read_scope(
    client,
):
    """M13: the route EXISTS on the router, answers GET, and declares the
    family's EXISTING ``instances:read`` scope (no new auth model) —
    read off the route's own dependency, not a sibling's."""
    route = next(
        (r for r in client.app.routes if getattr(r, "path", None) == PATH),
        None,
    )
    assert route is not None, f"GET {PATH} must be registered"
    assert "GET" in route.methods
    declared = {
        scope
        for dep in getattr(getattr(route, "dependant", None), "dependencies", []) or []
        for scope in (getattr(dep.call, "required_scopes", None) or ())
    }
    assert declared == {"instances:read"}


def test_the_scope_dependency_is_live_in_auth_on(svc):
    """The declared scope is not decorative: auth-ON without the scope ⇒
    ``403 SCOPE_INSUFFICIENT`` in the house body; with it ⇒ ``200``."""
    manager = _Manager(svc)
    denied = _client(manager, auth_on=True, scopes=()).get(PATH)
    assert denied.status_code == 403, denied.text
    detail = denied.json().get("detail", denied.json())
    assert detail.get("error") == "SCOPE_INSUFFICIENT"

    allowed = _client(manager, auth_on=True, scopes=("instances:read",)).get(PATH)
    assert allowed.status_code == 200, allowed.text
    assert set(allowed.json()) == TOP_FIELDS


def test_the_route_is_registered_on_the_real_app():
    """M13 (the production mount, not a self-built app): deleting the
    family mount from ``daemon/api.py`` must fail THIS leg — the real
    ``create_app()`` carries the route."""
    from daemon.api import create_app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        app = create_app()
    paths = {getattr(r, "path", None) for r in app.routes}
    assert PATH in paths


# ── the census ──────────────────────────────────────────────────────


def test_every_seat_carries_its_liveness_through_the_one_classifier(
    client, engine, repo
):
    """The seats' ``liveness`` IS the delivery lane's classification of
    (status, age): running/idle ⇒ live; a terminal seat inside the 6 h
    window ⇒ sleeping; outside it ⇒ gone; an UNKNOWN age ⇒ gone; paused
    ⇒ sleeping; a seat with NO instance row ⇒ gone (fail-closed). A
    second classifier would disagree with the delivery about a seat."""
    room_id = _default_channel(repo)
    now = datetime.now(timezone.utc)
    _seed(engine, "ari-idle", status="idle")
    _seed(engine, "ari-running", status="running", last_activity_at=now)
    _seed(
        engine,
        "ari-recent",
        status="completed",
        last_activity_at=now - timedelta(seconds=60),
    )
    _seed(
        engine,
        "ari-old",
        status="completed",
        last_activity_at=now - timedelta(seconds=ROOM_REVIVE_WINDOW_SECONDS + 60),
    )
    _seed(engine, "ari-unknown", status="completed", last_activity_at=None)
    _seed(engine, "ari-paused", status="paused")
    for iid in (
        "ari-idle",
        "ari-running",
        "ari-recent",
        "ari-old",
        "ari-unknown",
        "ari-paused",
        "ghost-1",
    ):
        join_member(engine, room_id, iid, iid)

    response = client.get(PATH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == TOP_FIELDS
    assert body["room"]["room_id"] == room_id
    assert body["room"]["system_kind"] == SYSTEM_ROOM_KIND_ARI

    for seat in body["seats"]:
        assert set(seat) == SEAT_FIELDS, seat
    assert _liveness_of(body, "ari-idle") == LIVENESS_LIVE
    assert _liveness_of(body, "ari-running") == LIVENESS_LIVE
    assert _liveness_of(body, "ari-recent") == LIVENESS_SLEEPING
    assert _liveness_of(body, "ari-old") == LIVENESS_GONE
    assert _liveness_of(body, "ari-unknown") == LIVENESS_GONE
    assert _liveness_of(body, "ari-paused") == LIVENESS_SLEEPING
    ghost = next(s for s in body["seats"] if s["instance_id"] == "ghost-1")
    assert ghost["status"] is None
    assert ghost["liveness"] == LIVENESS_GONE

    # The seat facts ride through unchanged (the census is the substrate's).
    recent = next(s for s in body["seats"] if s["instance_id"] == "ari-recent")
    assert recent["state"] == "active"
    assert recent["status"] == "completed"
    assert recent["member_name"] == "ari-recent"
    assert recent["last_read_seq"] == 0

    # The machinery's OWN seat (the sentinel owner, ``system``) is in the
    # census like any other row — it has no instance row, so it reads
    # ``gone``; the operator sees it and can discount it.
    owner = next(s for s in body["seats"] if s["member_name"] == "system")
    assert owner["instance_id"] == SYSTEM_ROOM_TREE_SCOPE_ID
    assert owner["role"] == "owner"
    assert owner["liveness"] == LIVENESS_GONE

    # 7 seeded seats + the owner seat.
    assert body["counts"]["seats"] == 8
    assert body["counts"]["active_seats"] == 8
    assert body["counts"]["left_seats"] == 0


def test_live_ari_without_seat_and_the_counts(client, engine, repo):
    """The defect state made visible: ``live_ari_without_seat`` is the
    live Aris (liveness != gone) with NO ACTIVE membership row — a LEFT
    row is NOT a seat, a ``gone`` Ari is NOT live, a non-Ari is nowhere
    — and every count agrees with the lists it counts."""
    room_id = _default_channel(repo)
    now = datetime.now(timezone.utc)
    # seated, active, live
    _seed(engine, "ari-1", status="idle")
    # seated, LEFT, live ⇒ a live Ari WITHOUT a seat
    _seed(engine, "ari-2", status="idle")
    # no seat, running ⇒ live, without seat
    _seed(engine, "ari-3", status="running", last_activity_at=now)
    # no seat, completed long ago ⇒ gone ⇒ NOT live
    _seed(
        engine,
        "ari-4",
        status="completed",
        last_activity_at=now - timedelta(seconds=ROOM_REVIVE_WINDOW_SECONDS + 1),
    )
    # no seat, paused ⇒ sleeping ⇒ live (not gone), without seat
    _seed(engine, "ari-5", status="paused")
    # a non-Ari instance is never in the census
    _seed(engine, "leader-1", agent_id="leader", status="running")
    # a seat whose instance row is gone ⇒ gone, not a live Ari
    join_member(engine, room_id, "ari-1", "ari-1")
    join_member(engine, room_id, "ari-2", "ari-2")
    join_member(engine, room_id, "ghost-1", "ghost-1")
    _leave(engine, room_id, "ari-2")

    body = client.get(PATH).json()

    without = {row["instance_id"]: row for row in body["live_ari_without_seat"]}
    assert set(without) == {"ari-2", "ari-3", "ari-5"}
    for row in without.values():
        assert set(row) == LIVE_ARI_FIELDS, row
    assert isinstance(without["ari-3"]["age_seconds"], int)
    assert without["ari-3"]["last_activity_at"] is not None
    assert without["ari-5"]["age_seconds"] is None  # never ran a turn

    counts = body["counts"]
    assert set(counts) == COUNT_FIELDS
    # ari-1 (active) + ari-2 (LEFT) + ghost-1 (active) + the owner seat.
    assert counts["seats"] == 4
    assert counts["active_seats"] == 3
    assert counts["left_seats"] == 1
    assert counts["live_ari"] == 4  # ari-1, ari-2, ari-3, ari-5
    assert counts["live_ari_without_seat"] == 3
    # The invariants an operator reads the census by.
    assert counts["seats"] == counts["active_seats"] + counts["left_seats"]
    assert counts["live_ari_without_seat"] == len(body["live_ari_without_seat"])
    active_ids = {s["instance_id"] for s in body["seats"] if s["state"] == "active"}
    assert not (active_ids & set(without))
    assert "leader-1" not in {s["instance_id"] for s in body["seats"]}
    assert "leader-1" not in without


def test_no_default_channel_degrades_to_an_empty_inventory(client, engine):
    """Fail-closed: no default channel ⇒ ``room`` null, no seats, zero
    counts — and the Ari census STILL reports (it is about the Aris, not
    about the room's existence)."""
    _seed(engine, "ari-1", status="running")

    body = client.get(PATH).json()

    assert body["room"] is None
    assert body["seats"] == []
    assert [row["instance_id"] for row in body["live_ari_without_seat"]] == ["ari-1"]
    assert body["counts"] == {
        "seats": 0,
        "active_seats": 0,
        "left_seats": 0,
        "live_ari": 1,
        "live_ari_without_seat": 1,
    }


def test_the_route_is_not_gated_on_the_room_feature_switch(
    client, engine, repo, monkeypatch
):
    """An OPERATOR read: with the whole room feature OFF the census
    STILL answers — an operator who disabled the rooms needs the seats
    more, not less. (Sanity: the switch really is off in this env.)"""
    room_id = _default_channel(repo)
    _seed(engine, "ari-1", status="idle")
    join_member(engine, room_id, "ari-1", "ari-1")
    monkeypatch.setenv("ENSEMBLE_ROOM_FEATURE_ENABLED", "0")
    assert resolve_room_feature_enabled() is False

    response = client.get(PATH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["room"]["room_id"] == room_id
    # ari-1 + the machinery's own owner seat.
    assert body["counts"]["active_seats"] == 2
    assert {s["instance_id"] for s in body["seats"]} == {
        "ari-1",
        SYSTEM_ROOM_TREE_SCOPE_ID,
    }


# ── the house error shape ───────────────────────────────────────────


def test_an_absent_room_service_answers_the_typed_503():
    """The family's ``503 room_service_unavailable`` in the house
    ``{error, message}`` body — never a raw AttributeError escape."""
    response = _client(_BareManager()).get(PATH)
    assert response.status_code == 503, response.text
    detail = response.json()["detail"]
    assert set(detail) == {"error", "message"}
    assert detail["error"] == "room_service_unavailable"


def test_an_older_service_without_the_census_answers_the_typed_503():
    """The census accessor is looked up duck-typed: a room service that
    does not carry it answers the typed 503, not a 500."""
    response = _client(_Manager(types.SimpleNamespace())).get(PATH)
    assert response.status_code == 503, response.text
    assert response.json()["detail"]["error"] == "room_service_unavailable"


def test_a_faulting_census_answers_the_typed_503_never_a_raw_500(svc, monkeypatch):
    """INFRA-FAULT WRAP (A-P6-25): the service is PRESENT but faulted ⇒
    ``503`` (retryable), a GENERIC message, and the fault text goes to
    the server log — never into the response body."""

    async def _boom() -> dict[str, Any]:
        raise RuntimeError("secret-fault-text")

    monkeypatch.setattr(svc, "ari_seat_inventory", _boom, raising=False)
    response = _client(_Manager(svc)).get(PATH)
    assert response.status_code == 503, response.text
    text = response.text
    assert "room_service_unavailable" in text
    assert "secret-fault-text" not in text
    assert "RuntimeError" not in text
