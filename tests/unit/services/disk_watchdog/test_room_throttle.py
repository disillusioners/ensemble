"""disk-watchdog v2.1 requirement C — the ROOM RELAY is throttled to STATE
CHANGES while the anomaly ledger, the watcher fan-out and the alert ROW
keep recording EVERY emission; requirement B's service side (a measured
deleted-open ZERO records nothing) and the verdict-level transition
emission (none → cap → critical → back).

The fakes are defined HERE (the shared conftest is frozen for this
module): a controllable clock (the Alerter's ``clock`` seam), a
recording fake room service (``room_message_provider``), a recording
anomaly reporter and a recording enqueue provider. The in-memory
``engine`` fixture is the shared one — it is the ROW store under test.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.models.disk_watchdog import DiskWatchdogAlert, DiskWatchdogWatcher
from daemon.services.disk_watchdog import deleted_open, human_alert, lane_state, owner_tap
from daemon.services.disk_watchdog.alerts import (
    ROOM_DIGEST_INTERVAL_S,
    ROOM_STATE_CAP,
    Alerter,
)
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import FenceDecision, Fences
from daemon.services.disk_watchdog.service import (
    REFUSAL_DEDUPE_S,
    ROOM_KEY_DELETED_OPEN,
    ROOM_KEY_OWNER_TAP,
    ROOM_KEY_VERDICT,
    DiskWatchdogService,
)

from .conftest import make_sample, watchdog_config

# ── the fakes (module-local — the shared conftest is frozen) ─────────────


class _Clock:
    """A controllable wall clock (the Alerter's ``clock`` seam)."""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


class _RoomRepo:
    def __init__(self, room_id: str) -> None:
        self.room_id = room_id

    def find_active_system_room_by_kind(self, kind):
        assert kind == "ari_room"
        return {"room_id": self.room_id} if self.room_id else None


class _RoomService:
    """The room append service stand-in — records every post."""

    def __init__(self, room_id: str = "room-global-1") -> None:
        self.posts: list[dict] = []
        self._repo = _RoomRepo(room_id)
        self.fail_with: BaseException | None = None

    async def append_message(self, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        self.posts.append(kwargs)
        return {"ok": True}


class _AnomalyReporter:
    def __init__(self) -> None:
        self.reports: list[dict] = []

    async def accept_report(self, **kwargs):
        self.reports.append(kwargs)
        return {"accepted": True}


class _Enqueue:
    def __init__(self) -> None:
        self.delivered: list[dict] = []

    async def __call__(self, instance_id, body):
        self.delivered.append({"instance_id": instance_id, "body": body})
        return {"ok": True}


class _Manager:
    """The manager surface the service reads (nothing wired)."""

    def __init__(self) -> None:
        self._job_queue_service = None
        self._room_chat_service = None
        self._source_repository = None


class _RefusingFences:
    """A fences stand-in whose ``pre_dispatch`` refuses with a settable reason."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.population_name = "host:/"

    def population(self) -> str:
        return self.population_name

    def pre_dispatch(self, kind, *, mode="auto", live_probe=None):
        return FenceDecision(admissible=False, reasons=(self.reason,), mode=mode)


class _StubActuator:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def dispatch_reclaim_lane(self, verdict, *, reason="", mode="auto"):
        self.calls.append({"reason": reason, "mode": mode})
        return SimpleNamespace(
            dispatched=False, refused_reason="stub: no queue", lane_ref="", agent_id=""
        )


class _StubSampler:
    """The sampler surface ``_on_sample`` reads — the ring is set by the test."""

    def __init__(self, samples=()) -> None:
        self._ring = list(samples)
        self.running = True
        self.interval_s = 60.0
        self.tick_count = 1
        self.last_tick_gap_s = None
        self._last_sample = self._ring[-1] if self._ring else None

    @property
    def last_sample(self):
        return self._last_sample

    def set(self, samples) -> None:
        self._ring = list(samples)
        self._last_sample = self._ring[-1] if self._ring else None

    def ring_snapshot(self):
        return list(self._ring)

    def last_sample_age_seconds(self):
        return 1.0


# ── the rig ──────────────────────────────────────────────────────────────

_UNSET = object()


class _Rig:
    """One Alerter wired to the recording fakes + the controllable clock."""

    def __init__(self, engine, *, room=_UNSET, clock=None) -> None:
        self.clock = clock or _Clock()
        self.room = _RoomService() if room is _UNSET else room
        self.anomaly = _AnomalyReporter()
        self.enqueue = _Enqueue()
        self.alerter = Alerter(
            engine,
            room_message_provider=lambda: self.room,
            anomaly_reporter_provider=lambda: self.anomaly.accept_report,
            enqueue_message_provider=self.enqueue,
            clock=self.clock,
        )

    async def emit(self, text="disk watchdog — the same line", **room_args):
        return await self.alerter.emit(
            severity="caution",
            state="firing",
            text=text,
            used_ratio=0.93,
            avail_bytes=10,
            payload={"reason": "test"},
            cfg=watchdog_config(),
            **room_args,
        )


def _rows(engine) -> list[DiskWatchdogAlert]:
    with Session(engine) as session:
        return list(
            session.exec(select(DiskWatchdogAlert).order_by(DiskWatchdogAlert.id))
        )


def _decisions(engine) -> list[str]:
    return [str(row.payload.get("room_decision")) for row in _rows(engine)]


def _room_texts(rig: _Rig) -> list[str]:
    return [str(post["text_body"]) for post in rig.room.posts]


def _add_watcher(engine, instance_id="watcher-1") -> None:
    with Session(engine) as session:
        session.add(
            DiskWatchdogWatcher(
                instance_id=instance_id,
                active=True,
                created_at="2026-12-20T12:00:00",
                updated_at="2026-12-20T12:00:00",
            )
        )
        session.commit()


def _service(engine, rig: _Rig, *, fences=None, sampler=None) -> DiskWatchdogService:
    cfg = watchdog_config()
    evaluator = Evaluator(cfg)
    return DiskWatchdogService(
        manager=_Manager(),
        engine=engine,
        config=cfg,
        sampler=sampler or _StubSampler(),
        evaluator=evaluator,
        fences=fences if fences is not None else Fences(engine, cfg),
        actuator=_StubActuator(),
        alerter=rig.alerter,
        ensure_backstop=False,
        skill_head_guard_required=False,
    )


def _pair(ratio: float, gap_s: float = 300.0) -> list:
    """Two breaching samples ``gap_s`` apart — the evaluator's two-sample rule."""
    return [
        make_sample(used_ratio=ratio, offset_s=0.0),
        make_sample(used_ratio=ratio, offset_s=gap_s),
    ]


def _cap_verdict(svc: DiskWatchdogService):
    """A sustained CAP verdict from the real evaluator (not critical)."""
    verdict = svc.evaluator.evaluate(_pair(0.92))
    assert verdict.sustained is True and verdict.critical is False
    return verdict


def _lapse_row_window(svc: DiskWatchdogService) -> None:
    """Simulate the ``REFUSAL_DEDUPE_S`` ROW window having lapsed — the
    room gate (not the row dedupe) is the thing under test."""
    svc._alert_last_at.clear()


# ══ the Alerter matrix ════════════════════════════════════════════════════


def test_room_digest_interval_is_a_module_constant_not_a_setting():
    """The digest window is a constant; the fourteen settings are untouched."""
    from daemon.services.disk_watchdog.config import KEYS

    assert ROOM_DIGEST_INTERVAL_S == 1800.0
    assert len(KEYS) == 15
    assert not any("room" in key or "digest" in key for key in KEYS)
    assert ROOM_STATE_CAP == 64


@pytest.mark.asyncio
async def test_first_emission_posts_to_the_room(engine):
    rig = _Rig(engine)
    outcome = await rig.emit(room_key="refusal", room_state="rule 6")
    assert outcome.room_decision == "posted"
    assert outcome.room_ok is True
    assert outcome.room_id == "room-global-1"
    assert len(rig.room.posts) == 1
    assert rig.room.posts[0]["author_name"] == "disk-watchdog"
    assert _decisions(engine) == ["posted"]


@pytest.mark.asyncio
async def test_identical_key_state_inside_the_window_is_skipped_but_every_other_surface_runs(
    engine,
):
    """The room stays quiet; the anomaly ledger, the watchers and the row
    still run — nothing is lost."""
    _add_watcher(engine)
    rig = _Rig(engine)
    first = await rig.emit(room_key="refusal", room_state="rule 6")
    rig.clock.advance(600.0)  # < ROOM_DIGEST_INTERVAL_S
    second = await rig.emit(room_key="refusal", room_state="rule 6")

    assert first.room_decision == "posted"
    assert second.room_decision == "skipped"
    assert second.room_ok is False
    assert second.room_id == ""
    assert len(rig.room.posts) == 1
    # surfaces 1, 3 and 4 ran on BOTH emissions
    assert len(rig.anomaly.reports) == 2
    assert len(rig.enqueue.delivered) == 2
    assert _decisions(engine) == ["posted", "skipped"]
    assert _rows(engine)[1].payload["reason"] == "test"  # the caller's payload rides along


@pytest.mark.asyncio
async def test_a_changed_state_posts_again(engine):
    rig = _Rig(engine)
    await rig.emit(room_key="refusal", room_state="rule 6")
    rig.clock.advance(60.0)
    changed = await rig.emit(room_key="refusal", room_state="rule 3")
    assert changed.room_decision == "posted"
    assert len(rig.room.posts) == 2
    assert _decisions(engine) == ["posted", "posted"]


@pytest.mark.asyncio
async def test_the_default_token_is_the_whitespace_collapsed_text(engine):
    rig = _Rig(engine)
    await rig.emit(text="disk watchdog   lane\n  stuck — 1 h")
    same = await rig.emit(text="disk watchdog lane stuck — 1 h")
    other = await rig.emit(text="disk watchdog lane stuck — 2 h")
    assert same.room_decision == "skipped"
    assert other.room_decision == "posted"
    assert len(rig.room.posts) == 2


@pytest.mark.asyncio
async def test_identical_state_past_the_window_yields_exactly_one_digest_line(engine):
    rig = _Rig(engine)
    await rig.emit(room_key="owner_tap", room_state="findings-a")
    rig.clock.advance(600.0)
    again = await rig.emit(room_key="owner_tap", room_state="findings-a")
    assert again.room_decision == "skipped"

    rig.clock.advance(ROOM_DIGEST_INTERVAL_S - 600.0)  # t = 1800 s
    digest = await rig.emit(room_key="owner_tap", room_state="findings-a")
    assert digest.room_decision == "digest"
    assert digest.room_ok is True
    assert len(rig.room.posts) == 2
    assert rig.room.posts[1]["text_body"].startswith("[digest] ")
    assert "[disk-watchdog]" in rig.room.posts[1]["text_body"]

    # … then skipped again until the next 1800 s
    rig.clock.advance(1799.0)
    quiet = await rig.emit(room_key="owner_tap", room_state="findings-a")
    assert quiet.room_decision == "skipped"
    rig.clock.advance(1.0)  # t = 3600 s
    second = await rig.emit(room_key="owner_tap", room_state="findings-a")
    assert second.room_decision == "digest"
    assert len(rig.room.posts) == 3
    assert sum(1 for t in _room_texts(rig) if t.startswith("[digest] ")) == 2
    assert _decisions(engine) == ["posted", "skipped", "digest", "skipped", "digest"]


@pytest.mark.asyncio
async def test_the_digest_clock_is_global_one_digest_per_window_across_keys(engine):
    """ONE digest line per 30 min — one clock per Alerter, not per key."""
    rig = _Rig(engine)
    await rig.emit(room_key="refusal", room_state="r")
    await rig.emit(room_key="owner_tap", room_state="o")
    rig.clock.advance(ROOM_DIGEST_INTERVAL_S)
    a = await rig.emit(room_key="refusal", room_state="r")
    b = await rig.emit(room_key="owner_tap", room_state="o")
    assert a.room_decision == "digest"
    assert b.room_decision == "skipped"  # the window was consumed by the digest
    assert len(rig.room.posts) == 3


@pytest.mark.asyncio
async def test_room_mute_silences_the_room_leg_only(engine):
    rig = _Rig(engine)
    _add_watcher(engine)
    muted = await rig.emit(room_key="deleted_open", room_state="x", room_mute=True)
    assert muted.room_decision == "muted"
    assert muted.room_ok is False
    assert rig.room.posts == []
    assert len(rig.anomaly.reports) == 1
    assert len(rig.enqueue.delivered) == 1
    assert _decisions(engine) == ["muted"]
    # The mute recorded nothing: the same emission unmuted posts.
    assert (await rig.emit(room_key="deleted_open", room_state="x")).room_decision == "posted"
    assert len(rig.room.posts) == 1


@pytest.mark.asyncio
async def test_a_raising_room_service_fails_and_the_next_identical_emission_retries(engine):
    rig = _Rig(engine)
    rig.room.fail_with = RuntimeError("room down")
    failed = await rig.emit(room_key="refusal", room_state="rule 6")
    assert failed.room_decision == "failed"
    assert failed.room_ok is False
    assert any(err.startswith("room: RuntimeError") for err in failed.errors)
    assert rig.room.posts == []
    assert failed.alert_row_id is not None  # the row survived

    rig.room.fail_with = None
    rig.clock.advance(60.0)
    retry = await rig.emit(room_key="refusal", room_state="rule 6")
    assert retry.room_decision == "posted"  # the token was NOT recorded by the failure
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["failed", "posted"]


@pytest.mark.asyncio
async def test_no_room_service_is_unavailable_and_the_token_is_not_recorded(engine):
    rig = _Rig(engine, room=None)
    first = await rig.emit(room_key="refusal", room_state="rule 6")
    assert first.room_decision == "unavailable"
    assert first.room_ok is False
    assert first.errors == ()  # an absent room is a quiet degradation, as before
    assert rig.alerter._room_last == {}
    # A room that appears later hears the state.
    rig.room = _RoomService()
    rig.clock.advance(60.0)
    assert (await rig.emit(room_key="refusal", room_state="rule 6")).room_decision == "posted"
    assert len(rig.room.posts) == 1


@pytest.mark.asyncio
async def test_a_room_service_without_a_room_id_is_unavailable(engine):
    rig = _Rig(engine, room=_RoomService(room_id=""))
    outcome = await rig.emit(room_key="health")
    assert outcome.room_decision == "unavailable"
    assert rig.room.posts == []


@pytest.mark.asyncio
async def test_per_key_independence(engine):
    """refusal vs owner_tap: one key's posted state never suppresses the other's."""
    rig = _Rig(engine)
    assert (await rig.emit(room_key="refusal", room_state="rule 6")).room_decision == "posted"
    rig.clock.advance(10.0)
    assert (await rig.emit(room_key="owner_tap", room_state="f1")).room_decision == "posted"
    assert (await rig.emit(room_key="refusal", room_state="rule 6")).room_decision == "skipped"
    assert (await rig.emit(room_key="owner_tap", room_state="f1")).room_decision == "skipped"
    assert len(rig.room.posts) == 2
    assert set(rig.alerter._room_last) == {"refusal", "owner_tap"}


@pytest.mark.asyncio
async def test_the_per_key_map_is_capped_at_64_oldest_dropped(engine):
    rig = _Rig(engine)
    for index in range(ROOM_STATE_CAP + 1):
        rig.clock.advance(1.0)
        outcome = await rig.emit(room_key=f"k{index:03d}", room_state="s")
        assert outcome.room_decision == "posted", index
    assert len(rig.room.posts) == ROOM_STATE_CAP + 1
    assert len(rig.alerter._room_last) == ROOM_STATE_CAP
    assert "k000" not in rig.alerter._room_last  # the oldest dropped
    assert "k064" in rig.alerter._room_last
    # The dropped key re-posts (its state is unknown again); a kept key is suppressed.
    rig.clock.advance(1.0)
    assert (await rig.emit(room_key="k000", room_state="s")).room_decision == "posted"
    assert (await rig.emit(room_key="k064", room_state="s")).room_decision == "skipped"
    assert len(rig.room.posts) == ROOM_STATE_CAP + 2


@pytest.mark.asyncio
async def test_the_row_payload_copy_never_mutates_the_callers_payload(engine):
    rig = _Rig(engine)
    payload = {"reason": "x", "nested": {"a": 1}}
    await rig.alerter.emit(
        severity="caution",
        state="firing",
        text="t",
        used_ratio=0.5,
        avail_bytes=1,
        payload=payload,
        cfg=watchdog_config(),
        room_key="k",
        room_state="s",
    )
    assert "room_decision" not in payload
    row = _rows(engine)[0]
    assert row.payload["reason"] == "x"
    assert row.payload["nested"] == {"a": 1}
    assert row.payload["room_decision"] == "posted"


@pytest.mark.asyncio
async def test_rows_grow_every_emission_while_the_room_stays_quiet(engine):
    rig = _Rig(engine)
    _add_watcher(engine)
    for _ in range(5):
        await rig.emit(room_key="health", room_state="stuck")
    assert len(rig.room.posts) == 1
    assert len(rig.anomaly.reports) == 5
    assert len(rig.enqueue.delivered) == 5
    assert _decisions(engine) == ["posted"] + ["skipped"] * 4


# ══ the SERVICE matrix ════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_refusal_same_reason_twice_is_one_room_line_a_changed_reason_a_second(engine):
    rig = _Rig(engine)
    fences = _RefusingFences("rule 6: fresh anchor")
    svc = _service(engine, rig, fences=fences)
    verdict = _cap_verdict(svc)

    await svc.follow_through(verdict, reason="tick", mode="auto")
    assert svc.actuator.calls == []  # refused before any dispatch
    _lapse_row_window(svc)
    await svc.follow_through(verdict, reason="tick", mode="auto")
    assert len(rig.room.posts) == 1
    assert "REFUSED by fences: rule 6: fresh anchor" in rig.room.posts[0]["text_body"]
    assert _decisions(engine) == ["posted", "skipped"]

    fences.reason = "rule 3: a live lane"
    _lapse_row_window(svc)
    await svc.follow_through(verdict, reason="tick", mode="auto")
    assert len(rig.room.posts) == 2
    assert "rule 3: a live lane" in rig.room.posts[1]["text_body"]
    assert _decisions(engine) == ["posted", "skipped", "posted"]
    assert svc._alert_last_at  # the ROW dedupe is untouched
    assert REFUSAL_DEDUPE_S == 1800.0


@pytest.mark.asyncio
async def test_dispatch_receipts_are_keyed_by_lane_ref(engine):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    for index in range(3):
        await svc._emit_dispatch_receipt(
            severity="caution",
            text=f"disk watchdog — reclaim lane DISPATCHED (receipt {index})",
            payload={
                "lane_ref": "lane-1",
                "alert_key": ("dispatched_lane", f"receipt-{index}"),
            },
        )
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["posted", "skipped", "skipped"]
    await svc._emit_dispatch_receipt(
        severity="caution",
        text="disk watchdog — reclaim lane DISPATCHED (receipt 3)",
        payload={"lane_ref": "lane-2", "alert_key": ("dispatched_lane", "receipt-3")},
    )
    assert len(rig.room.posts) == 2
    assert _decisions(engine)[-1] == "posted"


def test_lane_settled_is_keyed_by_lane_and_outcome(engine, monkeypatch):
    """SYNC on purpose: with no bound loop the hand-off runs the alert on a
    fresh loop of its own (``asyncio.run``), so the posts are in place
    when the call returns."""
    rig = _Rig(engine)
    svc = _service(engine, rig, fences=_RefusingFences("stub"))
    # A FRESH state per read: the per-lane idempotence is not under test here.
    monkeypatch.setattr(
        lane_state,
        "read_state",
        lambda eng, population: lane_state.LaneState(population=population),
    )
    svc._settle_lane_outcome("lane-a", "productive", 10)
    _lapse_row_window(svc)  # the ROW window lapsed — the room gate is under test
    svc._settle_lane_outcome("lane-a", "productive", 10)
    svc._settle_lane_outcome("lane-a", "no-op", 0)
    svc._settle_lane_outcome("lane-b", "productive", 10)
    texts = _room_texts(rig)
    assert len(texts) == 3
    assert "lane-a SETTLED as productive" in texts[0]
    assert "lane-a SETTLED as no-op" in texts[1]
    assert "lane-b SETTLED as productive" in texts[2]
    assert _decisions(engine) == ["posted", "skipped", "posted", "posted"]
    assert rig.alerter._room_last["settled"][0] == "lane-b:productive"


@pytest.mark.asyncio
async def test_owner_tap_identical_findings_are_one_room_line_a_changed_finding_a_second(
    engine, monkeypatch
):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    verdict = _cap_verdict(svc)
    scan_at = {"n": 0}

    async def _fake_run(service, v, **_kw):
        scan_at["n"] += 1
        entries = [
            {"path": "/tmp/a", "outcome": "unattributed", "size_bytes": 1},
            {"path": "/tmp/b", "outcome": "notified", "size_bytes": 2},
        ]
        return {
            "enabled": True,
            "scanned": True,
            "skipped_reason": "",
            "scan_at": f"2026-12-20T12:{scan_at['n']:02d}:00",
            "entries": entries,
            "notices_sent": ["inst-b"],
            "unattributed": ["/tmp/a"],
        }

    monkeypatch.setattr(owner_tap, "run_owner_tap", _fake_run)
    await svc._emit_owner_tap(verdict)
    await svc._emit_owner_tap(verdict)  # a NEW scan minute → a new ROW key
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["posted", "skipped"]

    async def _fake_run_changed(service, v, **_kw):
        scan_at["n"] += 1
        return {
            "enabled": True,
            "scanned": True,
            "skipped_reason": "",
            "scan_at": f"2026-12-20T12:{scan_at['n']:02d}:00",
            "entries": [
                {"path": "/tmp/a", "outcome": "unattributed", "size_bytes": 1},
                {"path": "/tmp/c", "outcome": "notified", "size_bytes": 3},  # a NEW entry
            ],
            "notices_sent": ["inst-c"],
            "unattributed": ["/tmp/a"],
        }

    monkeypatch.setattr(owner_tap, "run_owner_tap", _fake_run_changed)
    await svc._emit_owner_tap(verdict)
    assert len(rig.room.posts) == 2
    assert _decisions(engine) == ["posted", "skipped", "posted"]
    assert rig.alerter._room_last[ROOM_KEY_OWNER_TAP][0]  # the token is a hash


def _do_result(total, holders, *, lines=None, available=True, error=""):
    scan = {
        "available": available,
        "error": error,
        "deleted_open_bytes": total,
        "lower_bound": False,
        "sized_entries": len([h for h in holders if h.get("size_exact")]),
        "count_only_entries": 0,
        "top_holders": holders,
        "unattributed": [],
        "scan_ms": 1,
    }
    if lines is None:
        lines = [f"deleted-but-open: {total} B across {len(holders)} entries"]
    return {
        "scanned": True,
        "skipped_reason": "",
        "scan": scan,
        "lines": lines,
        "notices_sent": [],
    }


def _holder(pid, size):
    return {"pid": pid, "comm": "python", "unit": "", "path": f"/tmp/{pid}", "bytes": size,
            "size_exact": True, "instance_id": None, "evidence": ""}


@pytest.mark.asyncio
async def test_deleted_open_at_or_below_threshold_is_muted_above_is_posted_by_holders(
    engine, monkeypatch
):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    verdict = _cap_verdict(svc)
    assert svc.config.deleted_open_alert_bytes == 2 * 1024**3
    board_cards: list[dict] = []
    monkeypatch.setattr(
        owner_tap, "post_deleted_open_board",
        lambda s, scan, v: board_cards.append(scan),
    )
    queue: list[dict] = []

    async def _fake_run(service, v, **_kw):
        return queue.pop(0)

    monkeypatch.setattr(deleted_open, "run_deleted_open", _fake_run)

    # 1 GiB ≤ the 2 GiB threshold → the room is MUTED, the row still records.
    queue.append(_do_result(1024**3, [_holder(7, 1024**3)]))
    await svc._emit_deleted_open(verdict)
    assert rig.room.posts == []
    assert _decisions(engine) == ["muted"]
    assert svc._last_deleted_open["deleted_open_bytes"] == 1024**3
    assert len(board_cards) == 1  # the board card keeps recording

    # 3 GiB > threshold → POSTED, keyed by the holder pairs. (Each scan
    # below is a NEW scan minute in production — the ROW key is the scan
    # minute; the lapse stands in for the 600 s scan gate.)
    queue.append(_do_result(3 * 1024**3, [_holder(7, 2 * 1024**3), _holder(9, 1024**3)]))
    _lapse_row_window(svc)
    await svc._emit_deleted_open(verdict)
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["muted", "posted"]
    token = rig.alerter._room_last[ROOM_KEY_DELETED_OPEN][0]
    assert token.startswith("above:") and len(token) == len("above:") + 16

    # The same holders with the same sizes → suppressed (a new scan minute).
    queue.append(_do_result(3 * 1024**3, [_holder(9, 1024**3), _holder(7, 2 * 1024**3)]))
    _lapse_row_window(svc)
    await svc._emit_deleted_open(verdict)
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["muted", "posted", "skipped"]

    # A changed holder set → posted.
    queue.append(_do_result(3 * 1024**3, [_holder(8, 3 * 1024**3)]))
    _lapse_row_window(svc)
    await svc._emit_deleted_open(verdict)
    assert len(rig.room.posts) == 2
    assert _decisions(engine) == ["muted", "posted", "skipped", "posted"]
    assert len(board_cards) == 4
    assert len(_rows(engine)) == 4  # every scan recorded its row


@pytest.mark.asyncio
async def test_deleted_open_empty_lines_record_nothing(engine, monkeypatch):
    """Requirement B, service side: a measured ZERO (no lines) is not an alert."""
    rig = _Rig(engine)
    svc = _service(engine, rig)
    verdict = _cap_verdict(svc)
    board_cards: list[dict] = []
    monkeypatch.setattr(
        owner_tap, "post_deleted_open_board",
        lambda s, scan, v: board_cards.append(scan),
    )

    async def _fake_run(service, v, **_kw):
        return {
            "scanned": True,
            "skipped_reason": "",
            "scan": {
                "available": True, "error": "", "deleted_open_bytes": 0,
                "lower_bound": False, "sized_entries": 0, "count_only_entries": 0,
                "top_holders": [], "unattributed": [], "scan_ms": 0,
            },
            "lines": [],
            "notices_sent": [],
        }

    monkeypatch.setattr(deleted_open, "run_deleted_open", _fake_run)
    await svc._emit_deleted_open(verdict)
    assert rig.room.posts == []
    assert _rows(engine) == []
    assert rig.anomaly.reports == []
    assert svc._last_deleted_open["deleted_open_bytes"] == 0  # the status view still carries it
    assert board_cards == []


@pytest.mark.asyncio
async def test_deleted_open_unavailable_estimate_is_said_once_then_suppressed(
    engine, monkeypatch
):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    verdict = _cap_verdict(svc)
    result = _do_result(
        None, [], available=False, error="OSError: [Errno 2] no such directory",
        lines=["deleted-but-open estimate UNAVAILABLE: OSError: [Errno 2] no such directory"],
    )

    async def _fake_run(service, v, **_kw):
        return result

    monkeypatch.setattr(deleted_open, "run_deleted_open", _fake_run)
    await svc._emit_deleted_open(verdict)
    _lapse_row_window(svc)  # a new scan minute
    await svc._emit_deleted_open(verdict)
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["posted", "skipped"]


@pytest.mark.asyncio
async def test_critical_notice_is_keyed_by_the_notice_stamp(engine, monkeypatch):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    verdict = svc.evaluator.evaluate(_pair(0.99, gap_s=120.0))
    assert verdict.critical is True
    stamp = {"at": "2026-12-20T12:00:00"}

    async def _fake_alert(service, v, _x, **_kw):
        return {"sent": True, "channel": "discord", "reason": "", "notified_at": stamp["at"]}

    monkeypatch.setattr(human_alert, "emit_critical_alert", _fake_alert)
    await svc._emit_critical_human_alert(verdict)
    stamp["at"] = "2026-12-20T18:00:00"  # the durable 6 h limit elapsed — a NEW notice
    await svc._emit_critical_human_alert(verdict)
    assert len(rig.room.posts) == 2
    assert _decisions(engine) == ["posted", "posted"]
    # A skipped path (the 6 h limit holding) is its own state, said once.
    stamp["at"] = ""
    await svc._emit_critical_human_alert(verdict)
    _lapse_row_window(svc)
    await svc._emit_critical_human_alert(verdict)
    assert len(rig.room.posts) == 3
    assert _decisions(engine) == ["posted", "posted", "posted", "skipped"]


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_verdict_level_transitions_reach_the_room_on_the_change_only(engine):
    """none → cap (firing, posted); cap → cap (no emission); cap → critical
    (posted); critical → none (resolved, posted) — through ``_on_sample``."""
    rig = _Rig(engine)
    below, cap = _pair(0.50), _pair(0.92)
    critical = _pair(0.99, gap_s=120.0)
    sampler = _StubSampler(below)
    svc = _service(engine, rig, fences=_RefusingFences("stub"), sampler=sampler)
    assert svc.loop is None  # the hand-off runs on our own fresh loop
    assert svc._last_alert_level is None

    def _verdict_rows():
        return [r for r in _rows(engine) if "level_to" in r.payload]

    def _verdict_posts():
        return [t for t in _room_texts(rig) if "disk watchdog verdict" in t]

    # 1. the FIRST observation only records — no emission.
    svc._on_sample(make_sample(used_ratio=0.50, offset_s=600.0))
    assert svc._last_alert_level == "none"
    assert _verdict_rows() == [] and _verdict_posts() == []

    # 2. none → cap: caution / firing / posted.
    sampler.set(cap)
    svc._on_sample(make_sample(used_ratio=0.92, offset_s=600.0))
    rows = _verdict_rows()
    assert len(rows) == 1
    assert rows[0].severity == "caution" and rows[0].state == "firing"
    assert rows[0].payload["level_from"] == "none" and rows[0].payload["level_to"] == "cap"
    assert rows[0].payload["room_decision"] == "posted"
    assert len(_verdict_posts()) == 1
    assert "none → cap" in _verdict_posts()[0]
    assert "92.0% used" in _verdict_posts()[0]
    assert rig.alerter._room_last[ROOM_KEY_VERDICT][0] == "cap"

    # 3. cap → cap: NO emission (the follow-through alerts are a different key).
    svc._on_sample(make_sample(used_ratio=0.92, offset_s=900.0))
    assert len(_verdict_rows()) == 1 and len(_verdict_posts()) == 1

    # 4. cap → critical: critical / firing / posted.
    sampler.set(critical)
    svc._on_sample(make_sample(used_ratio=0.99, offset_s=600.0))
    rows = _verdict_rows()
    assert len(rows) == 2
    assert rows[1].severity == "critical" and rows[1].state == "firing"
    assert rows[1].payload["level_from"] == "cap" and rows[1].payload["level_to"] == "critical"
    assert rows[1].payload["room_decision"] == "posted"
    assert len(_verdict_posts()) == 2

    # 5. critical → none: caution / RESOLVED / posted.
    sampler.set(below)
    svc._on_sample(make_sample(used_ratio=0.50, offset_s=900.0))
    rows = _verdict_rows()
    assert len(rows) == 3
    assert rows[2].severity == "caution" and rows[2].state == "resolved"
    assert rows[2].payload["level_from"] == "critical" and rows[2].payload["level_to"] == "none"
    assert rows[2].payload["room_decision"] == "posted"
    assert len(_verdict_posts()) == 3
    assert svc._last_alert_level == "none"


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_a_flapping_level_is_heard_on_every_transition_a_hold_never(engine):
    """The ROW carries EVERY transition. The room state is the new LEVEL
    compared against the LAST POSTED state: a flap (cap → none → cap …)
    is a change every time and is heard; a HELD level emits nothing."""
    rig = _Rig(engine)
    sampler = _StubSampler()
    svc = _service(engine, rig, fences=_RefusingFences("stub"), sampler=sampler)
    cap, below = _pair(0.92), _pair(0.50)
    for _ in range(3):
        sampler.set(cap)
        svc._on_sample(make_sample(used_ratio=0.92, offset_s=600.0))
        # a HELD level (another tick at the same level) emits nothing
        svc._on_sample(make_sample(used_ratio=0.92, offset_s=660.0))
        sampler.set(below)
        svc._on_sample(make_sample(used_ratio=0.50, offset_s=600.0))
        svc._on_sample(make_sample(used_ratio=0.50, offset_s=660.0))
    rows = [r for r in _rows(engine) if "level_to" in r.payload]
    # The first observation (cap) only records; then cap→none, none→cap, …
    assert [r.payload["level_to"] for r in rows] == ["none", "cap", "none", "cap", "none"]
    assert [r.state for r in rows] == ["resolved", "firing"] * 2 + ["resolved"]
    assert [r.payload["room_decision"] for r in rows] == ["posted"] * 5
    assert len([t for t in _room_texts(rig) if "disk watchdog verdict" in t]) == 5
    assert svc._last_alert_level == "none"


@pytest.mark.asyncio
async def test_the_alert_row_count_grows_every_tick_through_the_service(engine):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    for tick in range(4):
        await svc._alert_once(
            key=("no_samples",),
            severity="critical",
            state="firing",
            text="disk watchdog produced NO sample (mount='/', last_error='x')",
            used_ratio=0.0,
            avail_bytes=0,
            payload={"mount": "/", "tick": tick},
            cfg=svc.config,
            room_key="health",
        )
        assert len(_rows(engine)) == tick + 1  # the row dedupe is untouched
        _lapse_row_window(svc)
    assert len(rig.room.posts) == 1  # identical text → one room line
    assert _decisions(engine) == ["posted", "skipped", "skipped", "skipped"]
    assert [r.payload["tick"] for r in _rows(engine)] == [0, 1, 2, 3]


@pytest.mark.asyncio
async def test_health_sites_share_one_key_and_the_text_is_the_token(engine):
    rig = _Rig(engine)
    svc = _service(engine, rig)
    text = "disk watchdog sampler STALLED — 400s since the previous sample"
    await svc._alert_once(
        key=("sample_stale",), severity="caution", state="firing", text=text,
        used_ratio=0.0, avail_bytes=0, payload={"gap_s": 400, "threshold_s": 180},
        cfg=svc.config, room_key="health",
    )
    _lapse_row_window(svc)
    await svc._alert_once(
        key=("no_samples",), severity="critical", state="firing", text=text,
        used_ratio=0.0, avail_bytes=0, payload={"mount": "/"},
        cfg=svc.config, room_key="health",
    )
    assert len(rig.room.posts) == 1
    assert _decisions(engine) == ["posted", "skipped"]


def test_the_service_pins_the_room_keys_for_every_site():
    """A static pin: every ``_alert_once`` call site carries a room argument
    (a site added without one would fall back to the text token silently)."""
    import ast
    import pathlib

    source = (
        pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog/service.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    sites = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_alert_once"
    ]
    assert len(sites) >= 20
    naked = [
        node.lineno
        for node in sites
        if not {"room_key", "room_state", "room_mute"} & {k.arg for k in node.keywords}
    ]
    assert naked == [], f"_alert_once sites without a room argument: {naked}"
