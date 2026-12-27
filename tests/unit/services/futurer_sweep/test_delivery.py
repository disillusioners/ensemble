"""Delivery tests (re-derived)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, AsyncMock

import pytest
from sqlmodel import SQLModel

from tests.helpers.room_harness import make_room_engine

from daemon.repositories.instance.models import Instance
from daemon.repositories.project.repository import SQLModelProjectRepository
from daemon.services.futurer_sweep.delivery import (
    DELIVERED,
    DELIVERY_APPEND_REFUSED,
    DELIVERY_NO_LIVE_ARI,
    DELIVERY_NO_ROOM,
    resolve_live_ari,
    deliver_to_room,
)


def _engine(tmp_path):
    eng = make_room_engine(tmp_path, "del.db")
    SQLModel.metadata.create_all(eng)
    proj_repo = SQLModelProjectRepository(eng)
    sid = proj_repo.ensure_system_default_project()
    import daemon.constants as dc
    dc.SYSTEM_DEFAULT_PROJECT_ID = sid
    return eng


def test_resolve_live_ari_picks_running_recent(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i1", agent_id="ari", agent_dir="agents/ari", status="completed", last_activity_at=now))
        session.add(Instance(instance_id="i2", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now - timedelta(seconds=10)))
        session.commit()
    # completed with newer activity is NOT chosen
    assert resolve_live_ari(eng, now=now) == "i2"


def test_resolve_live_ari_none_when_no_live(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i1", agent_id="ari", agent_dir="agents/ari", status="completed", last_activity_at=now))
        session.commit()
    assert resolve_live_ari(eng, now=now) is None


@pytest.mark.asyncio
async def test_deliver_to_room_no_live_ari(tmp_path):
    eng = _engine(tmp_path)
    outcome = await deliver_to_room(engine=eng, message="hi")
    assert outcome.status == DELIVERY_NO_LIVE_ARI


@pytest.mark.asyncio
async def test_deliver_to_room_patched_service_calls_tagged_members(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i-live", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now))
        session.commit()

    # fake room service
    fake_service = MagicMock()
    fake_repo = MagicMock()
    fake_repo.find_active_system_room_by_kind.return_value = {"room_id": "room-1"}
    fake_service._repo = fake_repo
    fake_service.append_message = AsyncMock(return_value={"seq": 1})

    outcome = await deliver_to_room(engine=eng, message="hello", room_service=fake_service, now=now)
    assert outcome.status == DELIVERED
    assert outcome.delivered is True
    call = fake_service.append_message.call_args
    assert call is not None
    kwargs = call.kwargs
    assert kwargs.get("tagged_members") == ["i-live"]
    assert kwargs.get("room_id") == "room-1"


@pytest.mark.asyncio
async def test_deliver_to_room_raising_service_returns_typed_failure(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i-live", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now))
        session.commit()

    fake_service = MagicMock()
    fake_repo = MagicMock()
    fake_repo.find_active_system_room_by_kind.return_value = {"room_id": "room-1"}
    fake_service._repo = fake_repo

    async def _raise(*a, **k):
        raise RuntimeError("boom")
    fake_service.append_message = _raise

    outcome = await deliver_to_room(engine=eng, message="hello", room_service=fake_service, now=now)
    assert outcome.status == DELIVERY_APPEND_REFUSED
    assert outcome.delivered is False


# ── the WAKE (ari-room rebuild, D-ARR-9) ─────────────────────────────
#
# The measured finding (design §0.6): the service-level append only
# WRITES the row — ``route_post`` is called from exactly one place, the
# ``room_post`` tool — so the sweep's tag reached nobody. The delivery
# leg now calls the delivery lane's system-producer seam DUCK-TYPED;
# these tests pin the wiring, the strictly-additive fallback and the
# unchanged status vocabulary.

import inspect as _inspect
import types as _types

from daemon.services.futurer_sweep import delivery as _delivery_module
from daemon.services.futurer_sweep.delivery import (
    DELIVERY_STATUSES,
    ROOM_AUTHOR_INSTANCE_ID,
    ROOM_AUTHOR_NAME,
    SYSTEM_TAGGED_POST_SEAM,
    TAG_REACHED_OUTCOMES,
    DeliveryOutcome,
)


def _live_ari_engine(tmp_path, now):
    eng = _engine(tmp_path)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(
            Instance(
                instance_id="i-live",
                agent_id="ari",
                agent_dir="agents/ari",
                status="running",
                last_activity_at=now,
            )
        )
        session.commit()
    return eng


def _room_service():
    """A room service double: the default channel resolves, the append is recorded."""
    fake_service = MagicMock()
    fake_repo = MagicMock()
    fake_repo.find_active_system_room_by_kind.return_value = {"room_id": "room-1"}
    fake_service._repo = fake_repo
    fake_service.append_message = AsyncMock(return_value={"seq": 1})
    return fake_service


def _delivery_service(summary=None, *, fault: Exception | None = None):
    """A delivery service double carrying the system-producer seam."""
    delivery = MagicMock()
    if fault is not None:
        delivery.deliver_system_tagged_post = AsyncMock(side_effect=fault)
    else:
        delivery.deliver_system_tagged_post = AsyncMock(
            return_value=summary
            if summary is not None
            else {
                "tag_outcomes": [
                    {
                        "member_name": "i-li",
                        "instance_id": "i-live",
                        "outcome": "injected",
                    }
                ],
                "addressed_outcomes": [],
                "warnings": [],
            }
        )
    return delivery


@pytest.mark.asyncio
async def test_the_seam_is_the_one_post_when_a_delivery_service_carries_it(tmp_path):
    """M12 (the wiring): with a delivery service the seam IS called — the
    tag is ROUTED (``routed`` True) and the service-level append is NOT
    also made (the seam appends the row itself — one post, not two)."""
    now = datetime.now(timezone.utc)
    eng = _live_ari_engine(tmp_path, now)
    svc = _room_service()
    delivery = _delivery_service()

    outcome = await deliver_to_room(
        engine=eng,
        message="hello",
        room_service=svc,
        delivery_service=delivery,
        now=now,
    )

    assert outcome.status == DELIVERED
    assert outcome.delivered is True
    assert outcome.routed is True
    assert outcome.recipient_instance_id == "i-live"
    assert outcome.room_id == "room-1"
    assert "tag routed (injected)" in outcome.reason

    delivery.deliver_system_tagged_post.assert_awaited_once()
    kwargs = delivery.deliver_system_tagged_post.await_args.kwargs
    assert kwargs["room_id"] == "room-1"
    assert kwargs["tagged_instance_ids"] == ["i-live"]
    assert kwargs["author_instance_id"] == ROOM_AUTHOR_INSTANCE_ID
    assert kwargs["author_name"] == ROOM_AUTHOR_NAME
    assert kwargs["text_body"] == "hello"
    # ONE post: the legacy append is not duplicated beside the seam's.
    svc.append_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_append_only_path_is_unchanged_without_a_seam(tmp_path):
    """No delivery service, or one WITHOUT the seam ⇒ today's behaviour
    byte-identically: the service-level append is made, nobody is woken,
    ``routed`` stays ``None`` (not attempted)."""
    now = datetime.now(timezone.utc)
    eng = _live_ari_engine(tmp_path, now)

    # (a) no delivery service at all
    svc = _room_service()
    outcome = await deliver_to_room(
        engine=eng, message="hello", room_service=svc, now=now
    )
    assert outcome.status == DELIVERED
    assert outcome.routed is None
    assert "append only" in outcome.reason
    svc.append_message.assert_awaited_once()
    assert svc.append_message.await_args.kwargs["tagged_members"] == ["i-live"]

    # (b) a delivery service that lacks the seam (an older service)
    svc = _room_service()
    older = _types.SimpleNamespace()  # no deliver_system_tagged_post
    outcome = await deliver_to_room(
        engine=eng,
        message="hello",
        room_service=svc,
        delivery_service=older,
        now=now,
    )
    assert outcome.status == DELIVERED
    assert outcome.routed is None
    svc.append_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_faulting_seam_falls_back_to_the_append_and_never_raises(tmp_path):
    """Fail-closed, never-raise: a seam FAULT degrades to the append-only
    path — the durable row is still written, ``routed`` is False and the
    reason names the fault TYPE."""
    now = datetime.now(timezone.utc)
    eng = _live_ari_engine(tmp_path, now)
    svc = _room_service()
    delivery = _delivery_service(fault=RuntimeError("boom secret-text"))

    outcome = await deliver_to_room(
        engine=eng,
        message="hello",
        room_service=svc,
        delivery_service=delivery,
        now=now,
    )

    assert outcome.status == DELIVERED
    assert outcome.delivered is True
    assert outcome.routed is False
    assert "RuntimeError" in outcome.reason
    assert "secret-text" not in outcome.reason  # type only — safe logging
    svc.append_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_seam_bounce_reports_not_routed(tmp_path):
    """The seam ran but the lane BOUNCED (the seat is gone): the row is
    written (delivered) and ``routed`` is False with the outcome named."""
    now = datetime.now(timezone.utc)
    eng = _live_ari_engine(tmp_path, now)
    svc = _room_service()
    delivery = _delivery_service(
        {
            "tag_outcomes": [
                {
                    "member_name": "i-li",
                    "instance_id": "i-live",
                    "outcome": "proposal",
                    "reason": "revive-window",
                }
            ],
            "addressed_outcomes": [],
            "warnings": [],
        }
    )

    outcome = await deliver_to_room(
        engine=eng,
        message="hello",
        room_service=svc,
        delivery_service=delivery,
        now=now,
    )
    assert outcome.status == DELIVERED
    assert outcome.routed is False
    assert "NOT routed (proposal [revive-window])" in outcome.reason
    svc.append_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_early_statuses_never_attempt_the_seam(tmp_path):
    """No live Ari / no room ⇒ the typed status is returned BEFORE the
    seam is consulted (nothing to route, nothing to wake)."""
    eng = _engine(tmp_path)  # no live Ari
    delivery = _delivery_service()
    outcome = await deliver_to_room(
        engine=eng, message="hello", delivery_service=delivery
    )
    assert outcome.status == DELIVERY_NO_LIVE_ARI
    assert outcome.routed is None
    delivery.deliver_system_tagged_post.assert_not_awaited()


def test_the_status_vocabulary_and_the_outcome_shape_are_unchanged():
    """The fence: the FOUR statuses are pinned; ``routed`` is ADDITIVE
    (a defaulted last field — every pre-existing construction works)."""
    assert DELIVERY_STATUSES == (
        DELIVERED,
        DELIVERY_NO_LIVE_ARI,
        DELIVERY_NO_ROOM,
        DELIVERY_APPEND_REFUSED,
    )
    assert list(DeliveryOutcome.__dataclass_fields__) == [
        "delivered",
        "status",
        "reason",
        "recipient_instance_id",
        "room_id",
        "message",
        "routed",
    ]
    assert DeliveryOutcome().routed is None
    assert DeliveryOutcome(delivered=True, status=DELIVERED).routed is None
    # The seam is looked up by NAME and the module never IMPORTS the
    # delivery module (an absent M3 must not break the import); the
    # check is on the AST's import statements, not on prose mentions.
    assert SYSTEM_TAGGED_POST_SEAM == "deliver_system_tagged_post"
    import ast as _ast

    tree = _ast.parse(_inspect.getsource(_delivery_module))
    imported: set[str] = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, _ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not any(name.startswith("daemon.services.room_delivery") for name in imported)
    assert TAG_REACHED_OUTCOMES == frozenset({"injected", "enqueued", "revived"})
