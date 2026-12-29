"""NO FAKE ZERO at BOOT — the two ``daemon/api.py`` boot-failure notices
carry NO disk measurement.

HOUSE RULE (watchdog-01-zero-sample-is-no-sample): a ``0.0000``/``0B``
pair is an EMPTY read, NEVER a healthy volume — ``0.0`` is the SHAPE of
a clean reading (the fail-closed precedent: a degraded path stores
NULL/absent, never 0.0).

At BOOT there is no sampler instance and NO reading at all, so the two
boot-failure notices

  * ``_report_disk_watchdog_arming_failure``     — the arming failure;
  * ``_report_disk_watchdog_registration_failure`` — the JobSpec
    registration failure;

must pass ``used_ratio=None, avail_bytes=None``.  The pre-fix pair
(``used_ratio=0.0, avail_bytes=0``) rendered "Observed: used_ratio=
0.0000, avail=0B." on a notice that carries NO measurement — a
healthy-looking zero on a blind notice.

THE PINS:

  1. the arming-failure notice carries NO fake zero — the emit carries
     None/None, the RENDERED body states the no-measurement line, and
     the persisted row stores the -1.0/-1 sentinel plus the payload
     marker ``"measurement": "none"`` (never a 0.0/0 pair).  Its
     SEMANTICS are UNCHANGED: still severity critical, still says the
     reclaim pipeline is NOT running, still publishes up=0.
  2. the registration-failure notice likewise carries NO fake zero
     (still severity caution, still says the watchdog mechanism still
     runs, still a single ``error`` payload key).
  3. STATIC: ``daemon/api.py`` contains no ``used_ratio=0.0`` /
     ``avail_bytes=0`` literal pair any more.
  4. the try/except FAIL-OPEN shape is unchanged: a broken alerter is
     contained, the return value stays None, and the up gauge is still
     published 0 on the arming path.

The body is read from the OPERATOR SURFACES (the anomaly ledger, the
room post) and from the persisted row — never by copying today's
output: the expected no-measurement line is spelled out here (and
cross-checked against the alerter's own constant), so a wording drift
on either side trips the pin.
"""

from __future__ import annotations

import pathlib
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.models.disk_watchdog import DiskWatchdogAlert
from daemon.services.disk_watchdog.alerts import (
    NO_MEASUREMENT_AVAIL,
    NO_MEASUREMENT_LINE,
    NO_MEASUREMENT_RATIO,
)

from .conftest import FakeAnomalyReporter, FakeRoomService

#: THE expected no-measurement line (spelled out here, NOT copied from
#: a rendered body) — and the alerter's own constant must agree with
#: it, so a wording drift on EITHER side trips the pin.
EXPECTED_NO_MEASUREMENT_LINE = (
    "Observed: (no disk measurement — this notice carries no disk reading)."
)

#: The FAKE-ZERO shapes that must never appear on a blind notice.
FAKE_ZERO_MARKERS = ("used_ratio=0.0000", "avail=0B")


# ── the stub manager + the recording alerter ───────────────────────────


def _stub_manager(engine):
    """A stub manager: the engine plus the surfaces the alerter reads.

    ``_job_service`` stands in for the late-bound anomaly service (the
    alerter's job-service walk) — it captures the RENDERED BODY on the
    anomaly surface.  ``_room_chat_service`` captures it on the room
    surface.  ``_instance_repository`` is absent (the busy-guard read
    degrades to "not busy").  No watcher rows exist in a fresh
    in-memory DB, so the watcher fan-out is a no-op.
    """
    anomaly = FakeAnomalyReporter()
    room = FakeRoomService()

    async def _enqueue_message_job(**_kwargs):
        return {"status": "queued"}

    manager = SimpleNamespace(
        engine=engine,
        _job_service=anomaly,
        _room_chat_service=room,
        _instance_repository=None,
        enqueue_message_job=_enqueue_message_job,
    )
    return manager, anomaly, room


@pytest.fixture()
def recorded_emits(monkeypatch):
    """Capture the alerter's emit CALL (the kwargs the api.py site
    passes) without the fan-out."""
    import daemon.services.disk_watchdog.alerts as alerts_mod

    calls: list[dict] = []

    class _RecordingAlerter:
        def __init__(self, *_args, **_kwargs):
            pass

        async def emit(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(alert_row_id=None, errors=())

    monkeypatch.setattr(alerts_mod, "Alerter", _RecordingAlerter)
    return calls


@pytest.fixture()
def liveness_sink(monkeypatch):
    """Capture the liveness publish (the arming path publishes up=0)."""
    from daemon.services.disk_watchdog import liveness as liveness_mod

    publishes: list[dict] = []
    monkeypatch.setattr(
        liveness_mod, "publish", lambda **kwargs: publishes.append(kwargs)
    )
    return publishes


def _assert_no_fake_zero(body: str) -> None:
    """The blind notice states the no-measurement line and carries NO
    reading — a 0.0000/0B pair would read as a healthy volume."""
    assert EXPECTED_NO_MEASUREMENT_LINE in body, body
    assert NO_MEASUREMENT_LINE in body, body
    assert NO_MEASUREMENT_LINE == EXPECTED_NO_MEASUREMENT_LINE
    for marker in FAKE_ZERO_MARKERS:
        assert marker not in body, body
    # The Observed line carries NO digit at all — a reading would.
    observed = [
        line for line in body.splitlines() if line.startswith("Observed:")
    ]
    assert len(observed) == 1, body
    assert not any(char.isdigit() for char in observed[0]), observed[0]


def _assert_sentinel_row(engine) -> DiskWatchdogAlert:
    """The persisted row carries the EXPLICIT sentinel (ratio -1.0 /
    avail -1) and the "measurement": "none" marker — never a fake
    0.0/0 pair."""
    with Session(engine) as session:
        rows = list(session.exec(select(DiskWatchdogAlert)).all())
    assert len(rows) == 1, f"expected exactly ONE alert row, got {len(rows)}"
    row = rows[0]
    assert row.ratio == pytest.approx(NO_MEASUREMENT_RATIO)
    assert row.avail == NO_MEASUREMENT_AVAIL
    assert not (0.0 <= row.ratio <= 1.0)
    assert row.avail < 0
    assert row.payload["measurement"] == "none"
    return row


# ── PIN 1 — the arming-failure notice carries NO fake zero ─────────────


@pytest.mark.asyncio
async def test_arming_failure_notice_carries_no_measurement(
    engine, recorded_emits, liveness_sink
):
    """The arming-failure notice passes NO measurement (None/None) — its
    semantics are otherwise UNCHANGED."""
    import daemon.api as api_mod

    manager = SimpleNamespace(engine=engine)
    result = await api_mod._report_disk_watchdog_arming_failure(
        RuntimeError("boom"), manager
    )

    # The return value is UNCHANGED (None).
    assert result is None
    assert len(recorded_emits) == 1, (
        f"the report must be AWAITED exactly once (got {len(recorded_emits)})"
    )
    call = recorded_emits[0]
    # NO fake zero — the notice carries NO disk reading at all.
    assert call["used_ratio"] is None, call
    assert call["avail_bytes"] is None, call
    # SEMANTICS UNCHANGED.
    assert call["severity"] == "critical", call
    assert call["state"] == "firing", call
    assert "NOT running" in call["text"], call
    assert "reclaim" in call["text"], call
    assert "RuntimeError: boom" in call["text"], call
    assert set(call["payload"]) == {"error", "armed"}, call
    assert call["payload"]["armed"] is False, call
    # The up gauge is still published 0.
    assert any(p.get("up") is False for p in liveness_sink), liveness_sink


@pytest.mark.asyncio
async def test_arming_failure_body_states_no_measurement(engine, liveness_sink):
    """The RENDERED body of the arming-failure notice says there is NO
    measurement — on the operator surfaces AND in the persisted row."""
    import daemon.api as api_mod

    manager, anomaly, room = _stub_manager(engine)
    await api_mod._report_disk_watchdog_arming_failure(
        RuntimeError("boom"), manager
    )

    assert anomaly.reports, "the notice never reached the anomaly ledger"
    _assert_no_fake_zero(anomaly.reports[0]["description"])
    assert room.posts, "the notice never reached the room"
    _assert_no_fake_zero(room.posts[0]["text_body"])

    row = _assert_sentinel_row(engine)
    _assert_no_fake_zero(row.payload["message"])
    # The row's own numbers are the sentinel, never a reading.
    assert row.payload["measurement"] == "none"
    assert row.payload["error"] == "RuntimeError: boom"


# ── PIN 2 — the registration-failure notice carries NO fake zero ───────


@pytest.mark.asyncio
async def test_registration_failure_notice_carries_no_measurement(
    engine, recorded_emits
):
    """The JobSpec-registration-failure notice passes NO measurement
    (None/None) — its semantics are otherwise UNCHANGED."""
    import daemon.api as api_mod

    manager = SimpleNamespace(engine=engine)
    result = await api_mod._report_disk_watchdog_registration_failure(
        RuntimeError("boom"), manager
    )

    # The return value is UNCHANGED (None).
    assert result is None
    assert len(recorded_emits) == 1, (
        f"the report must be AWAITED exactly once (got {len(recorded_emits)})"
    )
    call = recorded_emits[0]
    # NO fake zero — the notice carries NO disk reading at all.
    assert call["used_ratio"] is None, call
    assert call["avail_bytes"] is None, call
    # SEMANTICS UNCHANGED.
    assert call["severity"] == "caution", call
    assert call["state"] == "firing", call
    assert "REGISTRATION failed" in call["text"], call
    assert "still runs" in call["text"], call
    assert "RuntimeError: boom" in call["text"], call
    assert set(call["payload"]) == {"error"}, call
    assert call["payload"]["error"] == "RuntimeError: boom"


@pytest.mark.asyncio
async def test_registration_failure_body_states_no_measurement(engine):
    """The RENDERED body of the registration-failure notice says there
    is NO measurement — on the operator surfaces AND in the row."""
    import daemon.api as api_mod

    manager, anomaly, room = _stub_manager(engine)
    await api_mod._report_disk_watchdog_registration_failure(
        RuntimeError("boom"), manager
    )

    assert anomaly.reports, "the notice never reached the anomaly ledger"
    _assert_no_fake_zero(anomaly.reports[0]["description"])
    assert room.posts, "the notice never reached the room"
    _assert_no_fake_zero(room.posts[0]["text_body"])

    row = _assert_sentinel_row(engine)
    _assert_no_fake_zero(row.payload["message"])
    assert row.payload["error"] == "RuntimeError: boom"


# ── PIN 4 — the fail-open shape is UNCHANGED ───────────────────────────


@pytest.mark.asyncio
async def test_boot_failure_notices_stay_fail_open(engine, monkeypatch, liveness_sink):
    """A broken alerter is CONTAINED: the boot-failure notice path never
    breaks the boot (the try/except fail-open shape is unchanged)."""
    import daemon.api as api_mod
    import daemon.services.disk_watchdog.alerts as alerts_mod

    class _RaisingAlerter:
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("alerter unavailable")

    monkeypatch.setattr(alerts_mod, "Alerter", _RaisingAlerter)

    manager = SimpleNamespace(engine=engine)
    assert (
        await api_mod._report_disk_watchdog_arming_failure(
            RuntimeError("boom"), manager
        )
        is None
    )
    assert (
        await api_mod._report_disk_watchdog_registration_failure(
            RuntimeError("boom"), manager
        )
        is None
    )
    # The up gauge is still published 0 on the arming path (the notice
    # path failed, the metric path did not).
    assert any(p.get("up") is False for p in liveness_sink), liveness_sink


# ── PIN 3 — STATIC: no fake-zero literal pair left in api.py ───────────


def test_api_has_no_fake_zero_literal_pair():
    """``daemon/api.py`` carries no ``used_ratio=0.0`` / ``avail_bytes=0``
    placeholder pair any more (the whole file, not just the two sites)."""
    src = (
        pathlib.Path(__file__).parents[4] / "daemon" / "api.py"
    ).read_text(encoding="utf-8")
    assert "used_ratio=0.0" not in src
    assert "avail_bytes=0" not in src
