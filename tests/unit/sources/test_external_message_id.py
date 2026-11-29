"""Seam A5 — the source-aware external message id resolver (R2 / W-8).

Fakes + SQLite only. Covers AC-A5.1–A5.5, AC-A2.9 at the registry call
site, the additive Discord ``edited_at`` key pin and the slash-path
``message_id=None`` pin (M-A5-a/b/c are the mutation legs).
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, select
from sqlmodel import Session, SQLModel

from daemon.repositories.source.models import InstanceMapping, ProcessedMessage
from daemon.repositories.source.repository import SQLModelSourceRepository
from daemon.sources.adapters.discord.adapter import DiscordAdapter
from daemon.sources.base import IncomingMessage, SourceConfig
from daemon.sources.registry import SourceRegistry, resolve_external_message_id

SID = "discord-1"
EID = "123"


# ── pure resolver ──────────────────────────────────────────────────────


def test_a5_1_resolver_discord_nested_id():
    assert resolve_external_message_id({"discord": {"message_id": "123"}}) == (
        "123",
        None,
    )


def test_a5_2_resolver_top_level_and_telegram_unchanged():
    assert resolve_external_message_id({"message_id": "top"}) == ("top", None)
    assert resolve_external_message_id(
        {"telegram": {"message_id": 42, "edit_date": 1700000000}}
    ) == ("42", "1700000000")
    # Resolution order: top-level wins over both nested shapes.
    assert resolve_external_message_id(
        {"message_id": "top", "telegram": {"message_id": "nested"}})[0] == "top"


def test_a5_4_resolver_slash_none_is_none_not_a_sentinel():
    assert resolve_external_message_id({"discord": {"message_id": None}}) == (
        None,
        None,
    )
    assert resolve_external_message_id(None) == (None, None)


def test_resolver_edit_tokens_are_strings_and_falsy_stamps_are_not_edits():
    assert resolve_external_message_id(
        {"discord": {"message_id": EID, "edited_at": "2026-11-28T10:00:00+00:00"}}
    ) == (EID, "2026-11-28T10:00:00+00:00")
    assert resolve_external_message_id(
        {"telegram": {"message_id": EID, "edit_date": 0}}
    ) == (EID, None)


# ── registry harness (real SQLite spool, fake manager and adapter) ─────


class _FakeManager:
    def __init__(self):
        self.config = SimpleNamespace(agents=SimpleNamespace(directory="/agents"))
        self.enqueues: list[dict] = []
        self.mission_record_service = None

    def get_instance_info(self, _iid):
        return {"status": "idle"}

    def has_live_graph_task(self, _iid):
        return False

    async def enqueue_message_job(self, **kwargs):
        self.enqueues.append(kwargs)
        return SimpleNamespace(
            message_id=f"mq-{len(self.enqueues)}",
            idempotency_key=kwargs.get("idempotency_key"),
        )

    async def terminate_instance(self, _iid):
        return None


class _FakeAdapter:
    source_type = None

    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)
        return True


@pytest.fixture()
def harness(monkeypatch, tmp_path):
    # File-backed SQLite: the registry offloads spool writes with
    # asyncio.to_thread, and ``sqlite://`` is per-thread memory.
    engine = create_engine(f"sqlite:///{tmp_path / 'spool.db'}")
    SQLModel.metadata.create_all(
        engine, tables=[ProcessedMessage.__table__, InstanceMapping.__table__]
    )
    repo = SQLModelSourceRepository(engine)
    manager = _FakeManager()
    adapter = _FakeAdapter()
    mint = AsyncMock(return_value="inst-1")
    monkeypatch.setattr(
        "daemon.sources.registry.InstanceMapper.get_or_create_instance", mint
    )
    monkeypatch.setattr(
        "daemon.sources.registry.resolve_or_mint_fail_open", lambda *a, **k: None
    )
    monkeypatch.setattr(
        "daemon.sources.registry.attach_founding_message_fail_open",
        lambda *a, **k: None,
    )
    registry = SourceRegistry(repo, manager)
    registry.get = lambda _sid: adapter
    return SimpleNamespace(
        engine=engine,
        repo=repo,
        manager=manager,
        adapter=adapter,
        registry=registry,
        mint=mint,
    )


def _msg(metadata, content="hello world"):
    return IncomingMessage(
        external_user_id="u-1",
        content=content,
        source_id=SID,
        metadata=metadata,
    )


def _discord_msg(eid=EID, edited_at=None, command=None):
    meta = {"discord": {"message_id": eid, "edited_at": edited_at}}
    if command:
        meta.update({"force_new_instance": True, "command": command})
    return _msg(meta)


def _rows(harness):
    with Session(harness.engine) as session:
        return [row[0] for row in session.exec(select(ProcessedMessage)).all()]


def _stamp(harness):
    return harness.mint.await_args.kwargs["dispatch_intent"]


# ── AC-A5.1 — Discord nested id activates the spool ────────────────────


@pytest.mark.asyncio
async def test_a5_1_discord_inbound_spools_and_redelivery_dedups(harness):
    h = harness
    await h.registry._handle_message(SID, _discord_msg())
    assert len(h.manager.enqueues) == 1  # first delivery is PROCESSED
    assert h.manager.enqueues[0]["idempotency_key"] == f"inbound:{SID}:{EID}"
    rows = _rows(h)
    assert len(rows) == 1
    assert rows[0].state == "enqueued"  # mark_enqueued after the delivery commit
    assert rows[0].external_message_id == EID

    await h.registry._handle_message(SID, _discord_msg())
    assert len(h.manager.enqueues) == 1  # healthy redelivery is SKIPPED
    assert len(_rows(h)) == 1


# ── AC-A5.3 — typed /new dedupes and mints none-by-design/typed-new ────


@pytest.mark.asyncio
async def test_a5_3_typed_new_dedups_and_mints_typed_new(harness):
    h = harness
    msg = _discord_msg(command="/new")
    await h.registry._handle_message(SID, msg)
    stamp = _stamp(h)
    assert (stamp["kind"], stamp["reason"]) == ("none-by-design", "typed-new")
    assert h.manager.enqueues == []  # /new never queues to the agent
    assert len(h.adapter.sent) == 1
    rows = _rows(h)
    assert len(rows) == 1
    assert rows[0].state == "enqueued"  # marked at the /new commit point

    await h.registry._handle_message(SID, msg)
    assert h.mint.await_count == 1  # redelivery deduped BEFORE the mint
    assert len(h.adapter.sent) == 1  # no second confirmation
    assert h.manager.enqueues == []


# ── AC-A5.4 — slash None ⇒ no row, no dedupe, two /new both succeed ────


@pytest.mark.asyncio
async def test_a5_4_slash_new_never_spools_or_dedupes(harness):
    h = harness
    msg = _msg({"discord": {"message_id": None}, "force_new_instance": True, "command": "/new"})
    await h.registry._handle_message(SID, msg)
    await h.registry._handle_message(SID, msg)

    assert h.mint.await_count == 2  # both /new calls minted
    assert len(h.adapter.sent) == 2  # both confirmations sent
    assert h.manager.enqueues == []
    assert _rows(h) == []  # M-A5-b: a sentinel id would create a row here
    stamp = _stamp(h)
    assert (stamp["kind"], stamp["reason"]) == ("none-by-design", "slash-new")


# ── AC-A5.5 / AC-A2.9 — edits are dispatched, pinned both ways ─────────


@pytest.mark.asyncio
async def test_a5_5_edit_with_new_token_redrives_same_token_dedups(harness):
    h = harness
    await h.registry._handle_message(SID, _discord_msg(edited_at="t1"))
    assert len(h.manager.enqueues) == 1

    # Same token on an enqueued row ⇒ dedup.
    await h.registry._handle_message(SID, _discord_msg(edited_at="t1"))
    assert len(h.manager.enqueues) == 1

    # A NEW token on an enqueued row ⇒ redrive (the edit IS dispatched).
    await h.registry._handle_message(SID, _discord_msg(edited_at="t2"))
    assert len(h.manager.enqueues) == 2
    assert h.manager.enqueues[-1]["idempotency_key"] == f"inbound:{SID}:{EID}"
    row = _rows(h)[0]
    assert row.state == "enqueued"
    assert row.edit_token == "t2"


# ── additive adapter key pin ───────────────────────────────────────────


def _discord_adapter():
    return DiscordAdapter(
        SourceConfig(
            source_id=SID,
            source_type="discord",
            name="discord",
            config={"require_mention": False},
            credentials={"bot_token": "dummy-token"},
        ),
        AsyncMock(),
    )


def _discord_message(edited_at=None):
    return SimpleNamespace(
        id=int(EID),
        author=SimpleNamespace(id=7, name="u", display_name="u"),
        channel=SimpleNamespace(id=9, name="dm", parent_id=None),
        guild=None,
        content="hello world",
        attachments=[],
        edited_at=edited_at,
        reference=None,
    )


def test_discord_additive_edited_at_key_drives_spool_states(harness):
    h = harness
    adapter = _discord_adapter()
    first = adapter._normalize_incoming(_discord_message())
    assert first is not None
    assert first.metadata["discord"]["edited_at"] is None
    eid, token = resolve_external_message_id(first.metadata)
    assert (eid, token) == (EID, None)
    assert h.repo.spool_inbound(SID, eid, payload={}, edit_token=token) == "new"
    h.repo.mark_enqueued(SID, eid, instance_id="inst-1")
    assert h.repo.spool_inbound(SID, eid, payload={}, edit_token=token) == "dedup"

    stamp = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
    edited = adapter._normalize_incoming(_discord_message(edited_at=stamp))
    assert edited is not None
    assert edited.metadata["discord"]["edited_at"] == stamp.isoformat()
    eid2, token2 = resolve_external_message_id(edited.metadata)
    assert (eid2, token2) == (EID, stamp.isoformat())
    assert h.repo.spool_inbound(SID, eid2, payload={}, edit_token=token2) == "redrive"
    h.repo.mark_enqueued(SID, eid2, instance_id="inst-1")
    assert h.repo.spool_inbound(SID, eid2, payload={}, edit_token=token2) == "dedup"


@pytest.mark.asyncio
async def test_discord_slash_path_still_has_no_message_id():
    adapter = _discord_adapter()
    captured = []

    async def _capture(incoming):
        captured.append(incoming)

    adapter._emit_message = _capture
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        user=SimpleNamespace(id=7, name="u", display_name="u"),
        channel_id="9",
        guild_id=None,
        guild=None,
        channel=None,
    )
    await adapter._handle_new_slash(interaction)
    assert len(captured) == 1
    slash_meta = captured[0].metadata["discord"]
    assert slash_meta["message_id"] is None
    assert "edited_at" not in slash_meta
    assert resolve_external_message_id(captured[0].metadata)[0] is None
