"""Unit surface for ``daemon/services/rag_health_delivery.py``.

WHAT THIS FILE PROVES
---------------------
* the CAPTURE SEAM — ``capture_only=True`` (and the env var) NEVER
  sends: it records ONE JSON line per surface and returns
  ``delivered=False`` / ``captured=True``;
* the captured message is BYTE-IDENTICAL to what a live send carries
  (the REST body is asserted against the capture line);
* the ari-seat leg — the house notify gates are honoured (kill-switch,
  size gate, the D1 binding resolution, the source gates, the
  commit-before-count hourly cap, the >=60s interval proxy) and the
  transport is the Discord REST API over the SAME ``source_configs`` row;
* the CREDENTIAL SHAPE — the PRODUCTION shape (a Fernet blob keyed by
  ``SYSTEM_ENCRYPTION_KEY``) is decrypted and reaches the bot token; the
  keyless daemon's plain-JSON row still delivers; a Fernet blob with NO
  key degrades to a typed outcome (never a raise, never a pretend
  success);
* the GATE ORDER — the N4 orphan sweep runs BEFORE the source gates,
  exactly as ``notify_user`` runs it;
* the ari-room leg — ONE post lands in the system ari room with the
  house's system-author identity; a missing room degrades to a typed
  outcome;
* the module NEVER raises — a missing engine, a broken engine, a dead
  Discord and a missing room are all typed outcomes.

THE LEDGER IS REAL
------------------
The budget tests run against a REAL ``NotifyAuditRepository`` over a
temp-file SQLite engine (the house pattern) — the budget semantics under
test are SQL semantics, not mock semantics. The HTTP transport is the one
fake: ``_http_request`` is the transport seam and is monkeypatched, so
the URL, the headers and the body are asserted without a network call.

ENV FENCE
---------
The notify bounds resolve from the environment at CALL time and the
capture seam has its own env knobs, so every test scrubs the
``ENSEMBLE_NOTIFY_USER_*`` / ``RAG_HEALTH_*`` variables ONE BY ONE (the
house per-variable scrub rule — a glob-style scrub is a silent NO-OP).
"""

from __future__ import annotations

import json
import os

import pytest
from sqlmodel import Session, select

from daemon.repositories.instance.models import Instance
from daemon.repositories.notify_audit.models import NotifyAudit
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    RoomMessage,
)
from daemon.repositories.room.repository import RoomRepository
from daemon.repositories.source.models import InstanceMapping, SourceConfig
from daemon.services import rag_health_delivery as delivery
from daemon.tools import notify_user
from tests.helpers.room_harness import make_room_engine

# ── the fixtures' vocabulary ────────────────────────────────────────────

CHAT_SOURCE_ID = "discord-main"
CHAT_GUILD_ID = "111111111111111111"
CHAT_CHANNEL_ID = "222222222222222222"
CHAT_EXTERNAL_ID = f"{CHAT_GUILD_ID}:{CHAT_CHANNEL_ID}"
SEAT_INSTANCE_ID = "ari-seat-0001"
MESSAGE = "RAG dependency DOWN — the RAG host did not answer in 5s."


def _seed_seat(engine) -> None:
    """The ari seat instance — the chat binding (``original_source``)."""
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=SEAT_INSTANCE_ID,
                agent_id="ari",
                agent_dir="/agents/ari",
                status="running",
                instance_metadata={
                    "original_source": f"{CHAT_SOURCE_ID}:{CHAT_EXTERNAL_ID}",
                    "source_type": "discord",
                },
            )
        )
        session.commit()


def _seed_source(
    engine,
    *,
    source_type: str = "discord",
    enabled: bool = True,
    credentials: dict | None = None,
    credentials_raw: str | None = None,
) -> None:
    """The ``source_configs`` row (the bot token lives here).

    ``credentials_raw`` writes the credential column VERBATIM — that is
    how the PRODUCTION shape (a Fernet blob keyed by
    ``SYSTEM_ENCRYPTION_KEY``) is seeded.
    """
    if credentials_raw is not None:
        blob = credentials_raw
    else:
        blob = json.dumps(
            credentials
            if credentials is not None
            else {"bot_token": "fake-token"}
        )
    with Session(engine) as session:
        session.add(
            SourceConfig(
                source_id=CHAT_SOURCE_ID,
                source_type=source_type,
                name="discord-main",
                config={},
                credentials=blob,
                enabled=enabled,
            )
        )
        session.commit()


def _fernet_blob(credentials: dict, key: bytes) -> str:
    """The PRODUCTION credential shape — a Fernet blob."""
    from cryptography.fernet import Fernet

    return Fernet(key).encrypt(json.dumps(credentials).encode()).decode()


@pytest.fixture()
def encryption_key(monkeypatch) -> bytes:
    """A TEST encryption key in the env (never the live one)."""
    from cryptography.fernet import Fernet

    key = Fernet.generate_key()
    monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", key.decode())
    return key


def _seed_mapping(engine) -> None:
    """The ``instance_mappings`` row (the channel target)."""
    with Session(engine) as session:
        session.add(
            InstanceMapping(
                source_id=CHAT_SOURCE_ID,
                external_user_id=CHAT_EXTERNAL_ID,
                agent_instance_id=SEAT_INSTANCE_ID,
                agent_id="ari",
                agent_dir="/agents/ari",
                mapping_metadata={
                    "discord": {
                        "guild_id": CHAT_GUILD_ID,
                        "channel_id": CHAT_CHANNEL_ID,
                    }
                },
            )
        )
        session.commit()


def _seed_system_room(engine) -> str:
    """The ONE active global system room (the house's ari room)."""
    repo = RoomRepository(engine)
    created = repo.create_room(
        name="ari",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )
    return str(created["room"]["room_id"])


class _HttpRecorder:
    """The transport seam double — records the calls, replays answers."""

    def __init__(self, answers: list[tuple[int, str]] | None = None) -> None:
        self.answers = list(answers or [(200, "{}")])
        self.calls: list[dict] = []

    async def __call__(self, *, method, url, headers, json_body, timeout_s):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers or {}),
                "json": json_body,
                "timeout_s": timeout_s,
            }
        )
        if len(self.answers) == 1:
            return self.answers[0]
        return self.answers.pop(0)

    @property
    def last_body(self) -> dict:
        return self.calls[-1]["json"] or {}


@pytest.fixture(autouse=True)
def _scrub_env(monkeypatch):
    """Per-variable env scrub (the house rule — no glob scrubbing)."""
    for key in (
        "ENSEMBLE_NOTIFY_USER_ENABLED",
        "ENSEMBLE_NOTIFY_USER_MAX_PER_HOUR",
        "ENSEMBLE_NOTIFY_USER_MIN_INTERVAL_SECONDS",
        "ENSEMBLE_NOTIFY_USER_TIMEOUT_SECONDS",
        "ENSEMBLE_NOTIFY_USER_MAX_CHARS",
        "RAG_HEALTH_CAPTURE_ONLY",
        "RAG_HEALTH_CAPTURE_FILE",
        "RAG_HEALTH_ALLOW_PROD_ROOM",
        "RAG_HEALTH_TEST_ROOM_ID",
        # The credential key (and its deprecated alias) — a test must
        # never read the AMBIENT key; the Fernet tests set their OWN
        # test key explicitly.
        "SYSTEM_ENCRYPTION_KEY",
        "SOURCE_CREDENTIAL_KEY",
    ):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture()
def engine(tmp_path):
    eng = make_room_engine(tmp_path, "rag_health.db")
    yield eng
    eng.dispose()


@pytest.fixture()
def http(monkeypatch):
    """The transport seam (the ONE fake in this file)."""
    recorder = _HttpRecorder()
    monkeypatch.setattr(delivery, "_http_request", recorder)
    return recorder


def _outcomes_by_surface(outcomes) -> dict:
    return {outcome.surface: outcome for outcome in outcomes}


# ── the capture seam ────────────────────────────────────────────────────


async def test_capture_seam_records_both_surfaces_and_never_sends(
    tmp_path, http
):
    """``capture_only=True`` records both surfaces and sends nothing."""
    capture_file = tmp_path / "capture.jsonl"
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE,
        notice_kind="alert",
        engine=None,
        capture_only=True,
    )
    # The capture file path is the env var — set it for this call.
    assert len(outcomes) == 2
    assert [outcome.surface for outcome in outcomes] == [
        "ari-seat",
        "ari-room",
    ]
    for outcome in outcomes:
        assert outcome.delivered is False
        assert outcome.captured is True
        assert outcome.message == MESSAGE
    assert http.calls == []  # NOTHING was sent


async def test_capture_seam_writes_one_json_line_per_surface(
    tmp_path, monkeypatch
):
    """The capture file carries ONE line per surface, verbatim."""
    capture_file = tmp_path / "capture.jsonl"
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_FILE", str(capture_file))
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE,
        notice_kind="recovery",
        engine=None,
        capture_only=True,
    )
    lines = [
        json.loads(line)
        for line in capture_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) == 2
    assert [line["surface"] for line in lines] == ["ari-seat", "ari-room"]
    for line in lines:
        assert line["notice_kind"] == "recovery"
        assert line["message"] == MESSAGE
        assert line["captured_at"]
        assert set(line) == {
            "surface",
            "notice_kind",
            "message",
            "captured_at",
        }
    assert all(outcome.captured for outcome in outcomes)


async def test_capture_env_seam_never_sends(tmp_path, monkeypatch, http):
    """The env var arms the same seam (and the module still sends nothing)."""
    capture_file = tmp_path / "capture.jsonl"
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_ONLY", "1")
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_FILE", str(capture_file))
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE,
        notice_kind="alert",
        engine=None,
    )
    assert all(outcome.captured for outcome in outcomes)
    assert all(outcome.delivered is False for outcome in outcomes)
    assert http.calls == []
    assert capture_file.exists()


async def test_captured_message_is_byte_identical_to_the_live_send(
    tmp_path, monkeypatch, engine, http
):
    """The captured bytes ARE the delivered bytes (the transport posts
    the message verbatim)."""
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)
    capture_file = tmp_path / "capture.jsonl"
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_FILE", str(capture_file))

    await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=None, capture_only=True
    )
    captured = json.loads(
        capture_file.read_text(encoding="utf-8").splitlines()[0]
    )["message"]

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    sent = http.last_body["content"]
    assert captured == sent == MESSAGE
    assert _outcomes_by_surface(outcomes)["ari-seat"].delivered is True


# ── the degradation paths (never raise) ─────────────────────────────────


async def test_engine_none_degrades_both_surfaces(http):
    """No engine → both DB-backed surfaces degrade (typed outcomes)."""
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=None
    )
    by_surface = _outcomes_by_surface(outcomes)
    assert by_surface["ari-seat"].delivered is False
    assert by_surface["ari-room"].delivered is False
    assert "unavailable" in by_surface["ari-seat"].detail
    assert "unavailable" in by_surface["ari-room"].detail
    assert http.calls == []


async def test_broken_engine_never_raises(monkeypatch):
    """A broken engine is a typed outcome, never an exception."""
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=object()
    )
    assert len(outcomes) == 2
    assert all(outcome.delivered is False for outcome in outcomes)
    assert all(outcome.detail for outcome in outcomes)


# ── the ari room leg ────────────────────────────────────────────────────


async def test_ari_room_post_lands_in_the_system_room(engine, http, monkeypatch):
    """ONE post lands in the system ari room (the house identity)."""
    monkeypatch.setenv("RAG_HEALTH_ALLOW_PROD_ROOM", "1")
    room_id = _seed_system_room(engine)
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    room_outcome = _outcomes_by_surface(outcomes)["ari-room"]
    assert room_outcome.delivered is True
    with Session(engine) as session:
        rows = session.exec(
            select(RoomMessage).where(RoomMessage.room_id == room_id)
        ).all()
    assert len(rows) == 1
    assert rows[0].text == MESSAGE
    assert rows[0].author_name == delivery.ROOM_AUTHOR_NAME
    assert rows[0].author_instance_id == delivery.ROOM_AUTHOR_INSTANCE_ID
    assert rows[0].kind == "message"


async def test_ari_room_without_a_system_room_degrades(engine, monkeypatch):
    """No active system room → a typed "unavailable" (no raise)."""
    monkeypatch.setenv("RAG_HEALTH_ALLOW_PROD_ROOM", "1")
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    room_outcome = _outcomes_by_surface(outcomes)["ari-room"]
    assert room_outcome.delivered is False
    assert "unavailable" in room_outcome.detail


async def test_the_prod_room_fence_refuses_without_the_allow_flag(engine):
    """The prod-room fence refuses (byte-identical) when the flag is unset."""
    room_id = _seed_system_room(engine)
    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    room_outcome = _outcomes_by_surface(outcomes)["ari-room"]
    assert room_outcome.delivered is False
    assert (
        room_outcome.detail
        == "refused: resolving to the production system ari room "
        "requires RAG_HEALTH_ALLOW_PROD_ROOM=1 (or capture mode)"
    )
    with Session(engine) as session:
        rows = session.exec(
            select(RoomMessage).where(RoomMessage.room_id == room_id)
        ).all()
    assert len(rows) == 0


# ── the ari seat leg ────────────────────────────────────────────────────


async def test_ari_seat_sends_over_rest_and_ledgers(
    engine, http, encryption_key
):
    """The happy path — in the PRODUCTION credential shape.

    The live ``source_configs.credentials`` is a FERNET blob keyed by
    ``SYSTEM_ENCRYPTION_KEY``. A plain-JSON-only test could never prove
    that the delivery path DECRYPTS that blob and reaches the bot token
    — so the production shape is the primary case here.
    """
    _seed_seat(engine)
    _seed_source(
        engine,
        credentials_raw=_fernet_blob(
            {"bot_token": "fake-token"}, encryption_key
        ),
    )
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is True
    assert seat.captured is False

    # The transport: the discord REST channel endpoint, the bot token,
    # and the message VERBATIM.
    assert len(http.calls) == 1
    call = http.calls[0]
    assert call["method"] == "POST"
    assert call["url"].endswith(f"/channels/{CHAT_CHANNEL_ID}/messages")
    assert call["headers"]["Authorization"] == "Bot fake-token"
    assert call["json"] == {"content": MESSAGE}

    # The ledger: a dispatched row, the house target hash, the body as a
    # digest (NEVER cleartext).
    with Session(engine) as session:
        rows = session.exec(select(NotifyAudit)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.outcome == "dispatched"
    assert row.agent_id == notify_user.NOTIFY_AUTHORIZED_AGENT
    assert row.instance_id == SEAT_INSTANCE_ID
    assert row.source_id == CHAT_SOURCE_ID
    assert row.target_hash == notify_user._target_hash(
        CHAT_SOURCE_ID, CHAT_EXTERNAL_ID
    )
    assert row.body_length == len(MESSAGE)
    assert MESSAGE not in (row.detail or "")
    assert row.body_sha256 == notify_user._body_digest(MESSAGE)[1]


async def test_ari_seat_sends_with_a_plain_json_credential_row(
    engine, http
):
    """A keyless daemon writes PLAIN JSON — that row still delivers.

    The plain-JSON shape is the fallback, not the production shape, but
    it must keep working (a daemon that never had an encryption key
    wrote its rows that way).
    """
    _seed_seat(engine)
    _seed_source(engine)  # the plain-JSON credential row
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is True
    assert http.calls[0]["headers"]["Authorization"] == "Bot fake-token"


async def test_ari_seat_fernet_blob_without_a_key_degrades(
    engine, http
):
    """WITHOUT the key, a Fernet blob degrades to a TYPED outcome.

    It must NOT raise, must NOT pretend to have delivered, and must NOT
    read the blob as an empty-but-valid credential object (the house
    registry raises in that case; this module degrades).
    """
    from cryptography.fernet import Fernet

    key = Fernet.generate_key()
    blob = Fernet(key).encrypt(
        json.dumps({"bot_token": "fake-token"}).encode()
    ).decode()
    # The autouse scrub left NO key in the environment.
    assert "SYSTEM_ENCRYPTION_KEY" not in os.environ
    assert "SOURCE_CREDENTIAL_KEY" not in os.environ

    _seed_seat(engine)
    _seed_source(engine, credentials_raw=blob)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert seat.captured is False
    assert "ENCRYPTED blob" in seat.detail
    assert http.calls == []
    # The ledger records the failure (the row never dispatched).
    with Session(engine) as session:
        rows = session.exec(select(NotifyAudit)).all()
    assert len(rows) == 1
    assert rows[0].outcome == "delivery_failed"
    assert rows[0].error_code == notify_user.NOTIFY_CODE_DISPATCH_FAILED


async def test_the_orphan_sweep_runs_before_the_source_gates(
    engine, http, monkeypatch
):
    """The N4 sweep runs BEFORE the source gates (notify_user's order).

    ``notify_user._resolve_gate_and_send`` runs the sweep as its FIRST
    statement — cheap and defensive, before the resolution and before
    the source gates. The copy keeps that position, so a crash orphan
    is swept before the source row is read.
    """
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    order: list[str] = []
    real_audit_repo = delivery._audit_repo
    real_source_repo = delivery._source_repo

    class _AuditProxy:
        """The ledger repository, with the sweep ORDER recorded."""

        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            attr = getattr(self._inner, name)
            if name != "sweep_stale_accepted":
                return attr

            def _sweep(*args, **kwargs):
                order.append("sweep")
                return attr(*args, **kwargs)

            return _sweep

    class _SourceProxy:
        """The source repository, with the gate ORDER recorded."""

        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            attr = getattr(self._inner, name)
            if name != "get_source_config":
                return attr

            def _get(*args, **kwargs):
                order.append("source")
                return attr(*args, **kwargs)

            return _get

    monkeypatch.setattr(
        delivery,
        "_audit_repo",
        lambda eng: _AuditProxy(real_audit_repo(eng)),
    )
    monkeypatch.setattr(
        delivery,
        "_source_repo",
        lambda eng: _SourceProxy(real_source_repo(eng)),
    )

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    assert _outcomes_by_surface(outcomes)["ari-seat"].delivered is True
    assert "sweep" in order
    assert "source" in order
    assert order.index("sweep") < order.index("source")


async def test_ari_seat_kill_switch_refuses(engine, http, monkeypatch):
    """The N9 kill-switch is honoured (nothing is sent)."""
    monkeypatch.setenv("ENSEMBLE_NOTIFY_USER_ENABLED", "false")
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_DISABLED in seat.detail
    assert http.calls == []
    with Session(engine) as session:
        rows = session.exec(select(NotifyAudit)).all()
    assert len(rows) == 1
    assert rows[0].outcome == "refused"
    assert rows[0].refusal_reason == notify_user.NOTIFY_CODE_DISABLED


async def test_ari_seat_size_gate_refuses(engine, http):
    """The D6 size gate refuses BEFORE any resolution or dispatch."""
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message="x" * 2001, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_SIZE_EXCEEDED in seat.detail
    assert http.calls == []


async def test_ari_seat_without_a_binding_refuses(engine, http):
    """No chat binding for the seat → the house refusal (no send)."""
    _seed_source(engine)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert (
        notify_user.NOTIFY_CODE_NO_BOUND_CHAT_SOURCE in seat.detail
    )
    assert http.calls == []


async def test_ari_seat_database_failure_is_not_read_as_no_binding(
    engine, monkeypatch, http
):
    """An unreadable database is NOT "no binding" — it fails closed on
    the gate-unreadable code (the honest direction)."""

    class _BrokenRepo:
        def list(self, **_kwargs):
            raise RuntimeError("the database is down")

        def get(self, _instance_id):
            raise RuntimeError("the database is down")

    monkeypatch.setattr(
        delivery, "_instance_repo", lambda _engine: _BrokenRepo()
    )

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_AUDIT_UNAVAILABLE in seat.detail
    assert notify_user.NOTIFY_CODE_NO_BOUND_CHAT_SOURCE not in seat.detail
    assert http.calls == []


async def test_the_notify_kill_switch_gates_the_chat_leg_only(
    engine, http, monkeypatch
):
    """The kill-switch is the CHAT voice's switch — the room (the house's
    ALWAYS surface) still records the notice (the documented scope)."""
    monkeypatch.setenv("ENSEMBLE_NOTIFY_USER_ENABLED", "false")
    monkeypatch.setenv("RAG_HEALTH_ALLOW_PROD_ROOM", "1")
    room_id = _seed_system_room(engine)
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    by_surface = _outcomes_by_surface(outcomes)
    assert by_surface["ari-seat"].delivered is False
    assert by_surface["ari-room"].delivered is True
    assert http.calls == []
    with Session(engine) as session:
        rows = session.exec(
            select(RoomMessage).where(RoomMessage.room_id == room_id)
        ).all()
    assert len(rows) == 1


async def test_ari_seat_disabled_source_refuses(engine, http):
    """A disabled source refuses (the house source gate)."""
    _seed_seat(engine)
    _seed_source(engine, enabled=False)
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_SOURCE_DISABLED in seat.detail
    assert http.calls == []


async def test_ari_seat_non_discord_source_degrades(engine, http):
    """Only discord has a headless transport (no new pattern invented)."""
    _seed_seat(engine)
    _seed_source(engine, source_type="telegram")
    _seed_mapping(engine)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert "telegram" in seat.detail
    assert http.calls == []


async def test_ari_seat_hourly_cap_refuses(engine, http):
    """The rolling-hour cap is honoured (read from the same ledger)."""
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    target_hash = notify_user._target_hash(CHAT_SOURCE_ID, CHAT_EXTERNAL_ID)
    from daemon.repositories.notify_audit.repository import (
        NotifyAuditRepository,
    )

    repo = NotifyAuditRepository(engine)
    for _ in range(6):
        repo.insert_accepted(
            agent_id=notify_user.NOTIFY_AUTHORIZED_AGENT,
            instance_id="other-instance",
            source_id=CHAT_SOURCE_ID,
            target_hash=target_hash,
            body_length=10,
            body_sha256="0" * 64,
        )

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_RATE_LIMITED in seat.detail
    assert http.calls == []
    # The over-budget attempt was flipped to rate_limited (it never
    # consumed a budget slot).
    with Session(engine) as session:
        rows = session.exec(select(NotifyAudit)).all()
    assert any(row.outcome == "rate_limited" for row in rows)


async def test_ari_seat_interval_gate_refuses(engine, http):
    """The >=60s per-instance interval proxy is honoured."""
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    from daemon.repositories.notify_audit.repository import (
        NotifyAuditRepository,
    )

    repo = NotifyAuditRepository(engine)
    repo.insert_accepted(
        agent_id=notify_user.NOTIFY_AUTHORIZED_AGENT,
        instance_id=SEAT_INSTANCE_ID,
        source_id=CHAT_SOURCE_ID,
        target_hash=notify_user._target_hash(
            CHAT_SOURCE_ID, CHAT_EXTERNAL_ID
        ),
        body_length=10,
        body_sha256="0" * 64,
    )

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert notify_user.NOTIFY_CODE_RATE_LIMITED in seat.detail
    assert http.calls == []


async def test_ari_seat_rest_failure_settles_delivery_failed(
    engine, monkeypatch
):
    """A definite REST failure settles the row as delivery_failed."""
    _seed_seat(engine)
    _seed_source(engine)
    _seed_mapping(engine)

    async def _fail(*, method, url, headers, json_body, timeout_s):
        return 403, '{"message":"Missing Access"}'

    monkeypatch.setattr(delivery, "_http_request", _fail)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is False
    assert "403" in seat.detail
    with Session(engine) as session:
        rows = session.exec(select(NotifyAudit)).all()
    assert len(rows) == 1
    assert rows[0].outcome == "delivery_failed"
    assert rows[0].error_code == notify_user.NOTIFY_CODE_DISPATCH_FAILED


async def test_ari_seat_dm_target_opens_a_dm_channel(engine, monkeypatch):
    """A DM destination opens its DM channel over REST (the adapter's
    DM route, headless)."""
    external_id = "dm:123456789012345678"
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=SEAT_INSTANCE_ID,
                agent_id="ari",
                agent_dir="/agents/ari",
                status="running",
                instance_metadata={
                    "original_source": f"{CHAT_SOURCE_ID}:{external_id}",
                    "source_type": "discord",
                },
            )
        )
        session.commit()
    _seed_source(engine)

    recorder = _HttpRecorder(
        answers=[(200, '{"id":"999999999999999999"}'), (200, "{}")]
    )
    monkeypatch.setattr(delivery, "_http_request", recorder)

    outcomes = await delivery.deliver_rag_health_notice(
        message=MESSAGE, notice_kind="alert", engine=engine
    )
    seat = _outcomes_by_surface(outcomes)["ari-seat"]
    assert seat.delivered is True
    assert len(recorder.calls) == 2
    assert recorder.calls[0]["url"].endswith("/users/@me/channels")
    assert recorder.calls[0]["json"] == {"recipient_id": "123456789012345678"}
    assert recorder.calls[1]["url"].endswith(
        "/channels/999999999999999999/messages"
    )
    assert recorder.calls[1]["json"] == {"content": MESSAGE}


# ── the honesty pin (the divergence is STATED, not hidden) ─────────────


def test_the_module_docstring_states_the_divergence():
    """The docstring must NAME the unavailable gates and the divergence."""
    assert delivery.__doc__ is not None
    text = delivery.__doc__
    for needle in (
        "circuit breaker",
        "RUNNING",
        "per-turn post",
        "REST",
        "Discord REST API",
        "STRUCTURALLY UNAVAILABLE",
    ):
        assert needle in text, needle


def test_the_module_docstring_pins_the_gate_copy_and_the_attribution():
    """The COPY and the ATTRIBUTION divergence must be STATED, not implicit.

    The gate sequence is a copy of ``notify_user``'s own order — the
    module says so plainly — and the ledger's attribution (a system send
    ledgered under the ari agent id) is named as an explicit divergence.
    """
    text = delivery.__doc__ or ""
    for needle in (
        "THE GATE SEQUENCE IS A FAITHFUL COPY",
        "REIMPLEMENTS the GATE SEQUENCE",
        "_notify_user_impl",
        "ATTRIBUTION: a system send is ledgered under the ari agent id",
        "FERNET blob",
    ):
        assert needle in text, needle


def test_the_public_contract_ships_verbatim():
    """The public contract names (the commission's frozen shape)."""
    import dataclasses

    assert dataclasses.is_dataclass(delivery.DeliveryOutcome)
    assert delivery.DeliveryOutcome.__dataclass_params__.frozen is True
    fields = [
        field.name for field in dataclasses.fields(delivery.DeliveryOutcome)
    ]
    assert fields == [
        "surface",
        "delivered",
        "captured",
        "detail",
        "message",
    ]
    import inspect

    signature = inspect.signature(
        delivery.deliver_rag_health_notice
    )
    assert list(signature.parameters) == [
        "message",
        "notice_kind",
        "engine",
        "capture_only",
    ]
    for name in ("message", "notice_kind", "engine", "capture_only"):
        assert (
            signature.parameters[name].kind
            is inspect.Parameter.KEYWORD_ONLY
        )
