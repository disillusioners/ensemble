"""HA1-HA3 — the critical human alert (R4).

Pins the three legs of the critical alert:

* **HA1** — the FIRST crossing reaches the bound chat (the notify
  pipeline is called with the bound instance id and the authorised
  agent), and the durable notice row is written.
* **HA2** — the alert is RATE LIMITED for six hours (the second call
  sends nothing and names the next eligible instant); after the window
  it sends again.
* **HA3** — with NO chat binding the alert falls back to the board
  card; a failing chat send falls back to the board too.

The alert NEVER writes the alert row (the service records it from the
dict this module returns) and NEVER raises.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import human_alert, storage
from daemon.services.disk_watchdog.human_alert import (
    ALERT_INTERVAL_S,
    ALERT_KIND,
)

from .conftest import watchdog_config


# ── the fakes ───────────────────────────────────────────────────────────


class FakeInstanceRepository:
    """The instance repository stand-in (list + get)."""

    def __init__(self, rows=()):
        self.rows = list(rows)

    def list(self, **kwargs):
        return (list(self.rows), len(self.rows), False)

    def get(self, instance_id):
        for row in self.rows:
            if getattr(row, "instance_id", "") == instance_id:
                return row
        return None


class FakeSourceRepository:
    """The source-config repository stand-in."""

    def __init__(self, rows=None):
        self.rows = dict(rows or {})

    def get_source_config(self, source_id):
        return self.rows.get(source_id)


class FakeRegistry:
    """The source registry stand-in (adapter lookup)."""

    def __init__(self, adapters=None):
        self.adapters = dict(adapters or {})

    def get(self, source_id):
        return self.adapters.get(source_id)


class FakeBoard:
    """The board service stand-in (open-item read + card create)."""

    def __init__(self):
        self.items: list[dict] = []

    def list_items(self, **kwargs):
        tag = kwargs.get("tag")
        items = [
            item
            for item in self.items
            if tag is None or tag in item.get("tags", [])
        ]
        return {"items": items, "count": len(items)}

    def create_item(self, **kwargs):
        item = {
            "id": f"board-{len(self.items) + 1}",
            "title": kwargs.get("title", ""),
            "body_md": kwargs.get("body_md", ""),
            "tags": list(kwargs.get("tags") or []),
            "status": "todo",
            "created_by_instance": kwargs.get("created_by_instance", ""),
        }
        self.items.append(item)
        return item


class FakeFences:
    """The fences stand-in (population + the read-only pre-dispatch)."""

    def __init__(self, population="host:/", admissible=True, reason=""):
        self._population = population
        self._admissible = admissible
        self._reason = reason
        self.calls: list[tuple] = []

    def population(self):
        return self._population

    def pre_dispatch(self, kind, *, mode="auto", live_probe=None):
        self.calls.append((kind, mode))
        return SimpleNamespace(
            admissible=self._admissible,
            reasons=(self._reason,) if self._reason else (),
            reason_text=self._reason,
            mode=mode,
        )


class FakeManager:
    """The manager stand-in (repositories + the board)."""

    def __init__(self, *, instances=None, sources=None, adapters=None):
        self.engine = None
        self._instance_repository = FakeInstanceRepository(instances or [])
        self._source_repository = FakeSourceRepository(sources or {})
        self.source_registry = FakeRegistry(adapters or {})
        self._board_service = FakeBoard()

    @property
    def board_service(self):
        return self._board_service


class FakeService:
    """The service stand-in (engine + manager + config + fences)."""

    def __init__(self, *, engine, manager, fences=None, config=None):
        self.engine = engine
        self.manager = manager
        self.config = config or watchdog_config()
        self.fences = fences or FakeFences()
        self.evaluator = None


def _chat_row(instance_id="inst-chat-1", source="telegram:user-42"):
    return SimpleNamespace(
        instance_id=instance_id,
        instance_metadata={"original_source": source},
        status="running",
    )


def _chat_manager():
    from daemon.sources.base import SourceStatus

    manager = FakeManager(
        instances=[_chat_row()],
        sources={
            "telegram": SimpleNamespace(
                source_type="telegram", enabled=True
            )
        },
        adapters={"telegram": SimpleNamespace(status=SourceStatus.RUNNING)},
    )
    return manager


def _verdict(**overrides):
    base = dict(
        used_ratio=0.953,
        avail_bytes=12_000_000_000,
        kind="disk-cleanup",
        reason="critical leg fired",
        critical=True,
        level="critical",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture()
def chat_recorder(monkeypatch):
    """The notify pipeline stand-in (an async recorder)."""
    from daemon.tools import notify_user

    calls: list[dict] = []

    async def _impl(*, manager, audit_repo, current_instance_id, agent_id, message):
        calls.append(
            {
                "manager": manager,
                "audit_repo": audit_repo,
                "current_instance_id": current_instance_id,
                "agent_id": agent_id,
                "message": message,
            }
        )
        return {"ok": True, "delivered": True}

    monkeypatch.setattr(notify_user, "_notify_user_impl", _impl)
    return calls


@pytest.fixture()
def board_only_manager():
    """A manager with NO chat instance rows (the board fallback)."""
    return FakeManager(instances=[])


# ── HA1: the first crossing reaches the chat ───────────────────────────


@pytest.mark.asyncio
async def test_ha1_first_crossing_reaches_the_bound_chat(
    engine, chat_recorder
):
    manager = _chat_manager()
    service = FakeService(engine=engine, manager=manager)

    result = await human_alert.emit_critical_alert(service, _verdict())

    assert result["sent"] is True
    assert result["channel"] == "chat"
    assert result["notified_at"]
    assert result["next_eligible_at"]
    assert len(chat_recorder) == 1
    call = chat_recorder[0]
    assert call["current_instance_id"] == "inst-chat-1"
    assert call["agent_id"] == "ari"
    assert "disk CRITICAL" in call["message"]
    # The durable notice row IS the six-hour rate limit's ledger.
    notice = storage.latest_notice(
        engine, kind=ALERT_KIND, population="host:/"
    )
    assert notice is not None
    assert notice.outcome == "chat"
    assert notice.subject == "telegram"
    # No board card on the chat path.
    assert manager.board_service.items == []


@pytest.mark.asyncio
async def test_ha1_content_carries_level_rate_action_and_ask(
    engine, chat_recorder
):
    manager = _chat_manager()
    fences = FakeFences(admissible=True)
    service = FakeService(engine=engine, manager=manager, fences=fences)

    await human_alert.emit_critical_alert(service, _verdict())

    message = chat_recorder[0]["message"]
    assert "critical" in message
    assert "95.3% used" in message
    assert "dispatching a reclaim lane now" in message
    assert "disk_watchdog_run_now" in message
    # The read-only fence derivation uses the critical mode.
    assert fences.calls == [("disk-cleanup", "auto-critical")]


# ── HA2: the six-hour rate limit ───────────────────────────────────────


@pytest.mark.asyncio
async def test_ha2_second_call_within_six_hours_is_rate_limited(
    engine, chat_recorder
):
    manager = _chat_manager()
    service = FakeService(engine=engine, manager=manager)

    first = await human_alert.emit_critical_alert(service, _verdict())
    assert first["sent"] is True

    second = await human_alert.emit_critical_alert(service, _verdict())
    assert second["sent"] is False
    assert second["channel"] == "none"
    assert "rate-limited" in second["reason"]
    assert second["next_eligible_at"]
    # The recorder saw ONE send — the second call sent nothing.
    assert len(chat_recorder) == 1


@pytest.mark.asyncio
async def test_ha2_sends_again_after_the_six_hour_window(
    engine, chat_recorder, monkeypatch
):
    manager = _chat_manager()
    service = FakeService(engine=engine, manager=manager)
    await human_alert.emit_critical_alert(service, _verdict())

    later = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        seconds=ALERT_INTERVAL_S + 60
    )
    monkeypatch.setattr(
        human_alert, "_now_dt", lambda: later, raising=True
    )

    again = await human_alert.emit_critical_alert(service, _verdict())
    assert again["sent"] is True
    assert again["channel"] == "chat"
    assert len(chat_recorder) == 2


# ── HA3: the board fallback ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ha3_no_binding_falls_back_to_a_board_card(
    engine, chat_recorder, board_only_manager
):
    service = FakeService(engine=engine, manager=board_only_manager)

    result = await human_alert.emit_critical_alert(service, _verdict())

    assert result["sent"] is True
    assert result["channel"] == "board"
    assert chat_recorder == []
    cards = board_only_manager.board_service.items
    assert len(cards) == 1
    assert human_alert.BOARD_TAG in cards[0]["tags"]
    body = cards[0]["body_md"]
    assert "disk CRITICAL" in body
    assert "95.3% used" in body
    assert "disk_watchdog_run_now" in body
    notice = storage.latest_notice(
        engine, kind=ALERT_KIND, population="host:/"
    )
    assert notice is not None
    assert notice.outcome == "board"


@pytest.mark.asyncio
async def test_ha3_board_card_reports_the_refusal(
    engine, chat_recorder, board_only_manager
):
    fences = FakeFences(admissible=False, reason="rule 3: a lane is in flight")
    service = FakeService(
        engine=engine, manager=board_only_manager, fences=fences
    )

    await human_alert.emit_critical_alert(service, _verdict())

    body = board_only_manager.board_service.items[0]["body_md"]
    assert "refused: rule 3: a lane is in flight" in body


@pytest.mark.asyncio
async def test_ha3_a_failing_chat_send_falls_through_to_the_board(
    engine, monkeypatch
):
    from daemon.tools import notify_user

    calls: list[dict] = []

    async def _failing(*, manager, audit_repo, current_instance_id, agent_id, message):
        calls.append({"instance_id": current_instance_id})
        raise RuntimeError("adapter exploded")

    monkeypatch.setattr(notify_user, "_notify_user_impl", _failing)
    manager = _chat_manager()
    service = FakeService(engine=engine, manager=manager)

    result = await human_alert.emit_critical_alert(service, _verdict())

    assert len(calls) == 1
    assert result["sent"] is True
    assert result["channel"] == "board"
    assert len(manager.board_service.items) == 1


@pytest.mark.asyncio
async def test_ha3_a_refused_chat_send_falls_through_to_the_board(
    engine, monkeypatch
):
    from daemon.tools import notify_user

    async def _refusing(*, manager, audit_repo, current_instance_id, agent_id, message):
        return "Error: notify_user REFUSED — reason=notify_source_disabled"

    monkeypatch.setattr(notify_user, "_notify_user_impl", _refusing)
    manager = _chat_manager()
    service = FakeService(engine=engine, manager=manager)

    result = await human_alert.emit_critical_alert(service, _verdict())
    assert result["channel"] == "board"
    assert len(manager.board_service.items) == 1


@pytest.mark.asyncio
async def test_ha3_the_board_card_is_deduped_against_open_items(
    engine, chat_recorder, board_only_manager
):
    service = FakeService(engine=engine, manager=board_only_manager)
    first = await human_alert.emit_critical_alert(service, _verdict())
    assert first["channel"] == "board"
    assert len(board_only_manager.board_service.items) == 1

    later = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        seconds=ALERT_INTERVAL_S + 60
    )
    import daemon.services.disk_watchdog.human_alert as ha

    original = ha._now_dt
    ha._now_dt = lambda: later
    try:
        second = await ha.emit_critical_alert(service, _verdict())
    finally:
        ha._now_dt = original

    assert second["channel"] == "board"
    # The dedupe: ONE card, not two.
    assert len(board_only_manager.board_service.items) == 1


# ── the never-raise + binding-resolution contracts ─────────────────────


@pytest.mark.asyncio
async def test_emit_never_raises_on_a_broken_service(engine):
    class Broken:
        engine = None
        manager = None
        config = None
        fences = None

    result = await human_alert.emit_critical_alert(Broken(), _verdict())
    assert result["sent"] is False
    assert result["channel"] == "none"
    assert result["reason"]


def test_resolve_binding_returns_none_without_a_chat_row():
    manager = FakeManager(instances=[])
    assert human_alert.resolve_user_chat_binding(manager) is None


def test_resolve_binding_skips_a_disabled_source():
    from daemon.sources.base import SourceStatus

    manager = FakeManager(
        instances=[_chat_row()],
        sources={
            "telegram": SimpleNamespace(
                source_type="telegram", enabled=False
            )
        },
        adapters={"telegram": SimpleNamespace(status=SourceStatus.RUNNING)},
    )
    assert human_alert.resolve_user_chat_binding(manager) is None


def test_resolve_binding_skips_a_stopped_adapter():
    from daemon.sources.base import SourceStatus

    manager = FakeManager(
        instances=[_chat_row()],
        sources={
            "telegram": SimpleNamespace(
                source_type="telegram", enabled=True
            )
        },
        adapters={"telegram": SimpleNamespace(status=SourceStatus.STOPPED)},
    )
    assert human_alert.resolve_user_chat_binding(manager) is None


def test_resolve_binding_skips_a_non_chat_source():
    from daemon.sources.base import SourceStatus

    manager = FakeManager(
        instances=[_chat_row(source="email:user-42")],
        sources={
            "email": SimpleNamespace(source_type="email", enabled=True)
        },
        adapters={"email": SimpleNamespace(status=SourceStatus.RUNNING)},
    )
    assert human_alert.resolve_user_chat_binding(manager) is None


def test_resolve_binding_returns_the_target_hash():
    from daemon.sources.base import SourceStatus
    from daemon.tools import notify_user

    manager = _chat_manager()
    binding = human_alert.resolve_user_chat_binding(manager)
    assert binding is not None
    assert binding["instance_id"] == "inst-chat-1"
    assert binding["source_id"] == "telegram"
    assert binding["external_user_id"] == "user-42"
    assert binding["target_hash"] == notify_user._target_hash(
        "telegram", "user-42"
    )
    assert SourceStatus.RUNNING.value == "running"
