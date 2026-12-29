"""M3 — the VERDICT CONSUMERS carry the ABSENCE of a measurement.

The verdict's ``used_ratio`` / ``avail_bytes`` become ``float | None`` /
``int | None`` (the alerter module owns the evaluator + the dataclass).
EVERY consumer of the verdict must carry that ``None`` through instead
of laundering it into 0.0: a 0.0/0 pair is the SHAPE of a clean
reading, never a failed one (house rule watchdog-01).

PINS
----
* **P1** — the commission builder does NOT crash on a no-measurement
  verdict and NEVER prints ``used_ratio=0.0000`` nor ``avail_bytes=0``;
  the MEASURED commission stays BYTE-IDENTICAL to the historical
  formula (rebuilt here from that formula — never copied from today's
  output).
* **P2** — the two receipt payloads carry ``None``, never ``0.0``.
* **P3** — the human alert + the owner tap render NO ``0.0% used`` for
  a no-measurement verdict and do not crash; a measured verdict renders
  the SAME number as today.

HERMETIC: an in-memory SQLite engine (the shared fixture), no network,
no filesystem write, no live DB.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import human_alert, owner_tap
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
    ReclaimVerdict,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService, make_sample, watchdog_config


#: The pinned "now" — a reading's age is derived AT RENDER TIME, so the
#: pins that assert the age need a frozen clock.
NOW = 1_800_000_000.0


def _stamp(age_s: float) -> str:
    """The naive-UTC ISO-8601 stamp of a reading taken ``age_s`` ago."""
    return (
        datetime.fromtimestamp(NOW - age_s, tz=timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )


@pytest.fixture()
def frozen_clock(monkeypatch):
    """Freeze every renderer's clock (the age is derived at render time)."""
    from daemon.services.disk_watchdog import actuation

    monkeypatch.setattr(actuation, "_now_epoch", lambda: NOW)
    monkeypatch.setattr(human_alert, "_now_epoch", lambda: NOW)
    monkeypatch.setattr(owner_tap, "_now_epoch", lambda: NOW)
    return NOW


# ── the fixtures (the verdict + the actuator) ───────────────────────────


def _measured_verdict(**overrides) -> ReclaimVerdict:
    """A MEASURED verdict (the historical shape).

    It carries the reading's ABSOLUTE stamp (37 s before the pinned
    NOW) — a measurement's age is part of the fact, so the readers say
    how old the reading is.
    """
    base = dict(
        issued_at_epoch=0.0,
        kind=KIND_DISK_CLEANUP,
        population="host:/",
        sustained=True,
        ratio_breach=True,
        avail_breach=False,
        relay=False,
        used_ratio=0.93,
        avail_bytes=1 << 30,
        cap_ratio=0.91,
        relay_ratio=0.95,
        caution_bytes=100,
        sustain_s=300,
        config_valid=True,
        reason="sustained cap breach",
        token="t",
        level="critical",
        sampled_at=_stamp(37.0),
    )
    base.update(overrides)
    return ReclaimVerdict(**base)


def _no_measurement_verdict() -> ReclaimVerdict:
    """The verdict with NO measurement (the evaluator could not read)."""
    return replace(
        _measured_verdict(),
        used_ratio=None,
        avail_bytes=None,
        sampled_at=None,
    )


def _actuator(engine, *, evaluator=None, alert_emitter=None, jobs=None):
    from daemon.services.disk_watchdog.actuation import Actuator

    cfg = watchdog_config()
    return Actuator(
        engine,
        cfg,
        evaluator=evaluator,
        fences=Fences(engine, cfg),
        job_queue_service_provider=lambda: jobs,
        agent_exists=lambda _a: True,
        alert_emitter=alert_emitter,
        skill_head_guard_required=False,
    )


def _emitter_recorder():
    """The alert-emitter stand-in (records the kwargs it received)."""
    calls: list[dict] = []

    async def _emit(**kwargs):
        calls.append(kwargs)

    return calls, _emit


def _service_stub(engine=None):
    """The minimal service stand-in for the alert content builder."""
    return SimpleNamespace(
        engine=engine,
        manager=None,
        fences=None,
        config=watchdog_config(),
    )


# ── P1: the commission builder ──────────────────────────────────────────


def test_p1a_a_no_measurement_verdict_does_not_crash_the_commission(engine):
    """P1a — the commission builder SURVIVES a no-measurement verdict.

    Before this module the header formatted ``None`` and the builder
    raised; a failed statvfs must reach the operator, not the traceback.
    """
    act = _actuator(engine)

    text = act.build_commission(
        _no_measurement_verdict(), KIND_DISK_CLEANUP, reason="a sweep"
    )

    # NO fake zero — a 0.0/0 pair is the SHAPE of a clean reading.
    assert "used_ratio=0.0000" not in text
    assert "avail_bytes=0" not in text
    # The absence is stated EXPLICITLY.
    assert "not-measured" in text
    assert "no measurement" in text.lower()
    # The commission's own grammar is untouched.
    assert text.rstrip().splitlines()[-1] == f"kind={KIND_DISK_CLEANUP}"


def test_p1b_the_measured_commission_keeps_every_value_and_the_age(
    engine, frozen_clock
):
    """P1b — the MEASURED commission keeps the historical VALUES and now
    says HOW OLD the reading is.

    The expected text is rebuilt from the HISTORICAL FORMULA (the
    header + the body + the fence text VERBATIM + the bare typed
    token) — never copied from today's output, so a drift in the
    renderer breaks this pin. The age fragment is NEW by design (R3 — a
    measurement's age is part of the fact): it rides beside the values,
    it never replaces one.
    """
    from daemon.services.disk_watchdog import fences as fences_mod

    act = _actuator(engine)
    verdict = _measured_verdict()
    expected = (
        f"DISK RECLAIM LANE — {KIND_DISK_CLEANUP}\n"
        f"Population: {act._fences.population()}\n"
        f"Observed: used_ratio={verdict.used_ratio:.4f} "
        f"(cap {verdict.cap_ratio:.4f}), "
        f"avail_bytes={verdict.avail_bytes} "
        f"(caution {verdict.caution_bytes}B) (sampled 37s ago), "
        f"sustain window {verdict.sustain_s}s "
        "(two-sample rule satisfied).\n"
        "Trigger context: a sweep\n"
        "\n"
        "Investigate and reclaim disk space on the fenced population "
        "above. Honor every class-admissibility line below; report "
        "what you reclaimed and what you refused.\n\n"
        f"{fences_mod.FENCE_TEXT}\n"
        f"kind={KIND_DISK_CLEANUP}"
    )

    message = act.build_commission(
        verdict, KIND_DISK_CLEANUP, reason="a sweep"
    )

    assert message == expected
    # Every historical VALUE is still present — beside the age.
    observed = [
        line
        for line in message.splitlines()
        if line.startswith("Observed:")
    ]
    assert len(observed) == 1, message
    for needle in (
        "used_ratio=0.9300",
        "(cap 0.9100)",
        "avail_bytes=1073741824",
        "(caution 100B)",
        "sustain window 300s",
        "(sampled 37s ago)",
    ):
        assert needle in observed[0], needle


# ── P2: the two receipt payloads ────────────────────────────────────────


@pytest.mark.asyncio
async def test_p2a_the_fallback_receipt_carries_none_not_zero(engine):
    """P2a — the fallback announce carries the ABSENCE through.

    ``float(getattr(verdict, "used_ratio", 0.0) or 0.0)`` laundered a
    missing measurement into 0.0 — the operator surface would read a
    failed reading as a CLEAN one.
    """
    calls, emit = _emitter_recorder()
    act = _actuator(engine, alert_emitter=emit)

    await act._announce_fallback(
        "ari",
        KIND_DISK_CLEANUP,
        "the primary target is not registered",
        _no_measurement_verdict(),
        primary="maintenancer",
    )

    assert len(calls) == 1
    assert calls[0]["used_ratio"] is None
    assert calls[0]["avail_bytes"] is None


@pytest.mark.asyncio
async def test_p2b_the_dispatched_receipt_carries_none_not_zero(engine):
    """P2b — the dispatched-lane announce carries the ABSENCE through."""
    calls, emit = _emitter_recorder()
    act = _actuator(engine, alert_emitter=emit)

    await act._announce_dispatched(
        SimpleNamespace(job_id="job-0001"),
        _no_measurement_verdict(),
        kind=KIND_DISK_CLEANUP,
        reason="a sweep",
        agent_id="maintenancer",
        requester=None,
    )

    assert len(calls) == 1
    assert calls[0]["used_ratio"] is None
    assert calls[0]["avail_bytes"] is None


@pytest.mark.asyncio
async def test_p2c_the_measured_receipts_carry_the_real_telemetry(engine):
    """P2c — the MEASURED receipts are untouched (the real numbers)."""
    calls, emit = _emitter_recorder()
    act = _actuator(engine, alert_emitter=emit)
    verdict = _measured_verdict()

    await act._announce_fallback(
        "ari",
        KIND_DISK_CLEANUP,
        "the primary target is not registered",
        verdict,
        primary="maintenancer",
    )
    await act._announce_dispatched(
        SimpleNamespace(job_id="job-0001"),
        verdict,
        kind=KIND_DISK_CLEANUP,
        reason="a sweep",
        agent_id="maintenancer",
        requester=None,
    )

    assert len(calls) == 2
    for call in calls:
        assert call["used_ratio"] == 0.93
        assert call["avail_bytes"] == 1 << 30


@pytest.mark.asyncio
async def test_p2d_the_job_metadata_carries_the_absence_through(
    engine, monkeypatch
):
    """P2d — the dispatch METADATA carries None (never a laundered 0.0).

    The end-to-end leg: a real evaluator-minted verdict with its
    measurement stripped still dispatches (the token is intact) and
    the enqueued job's metadata says "no measurement", not 0.0.
    """
    from daemon.services.disk_watchdog import fences as fences_mod

    # The host-facts gate is environmental (this host's protected set
    # is not resolvable here) — the leg under test is the METADATA.
    monkeypatch.setattr(
        fences_mod, "resolve_host_facts", lambda host_key=None: (False, "ok")
    )
    jobs = FakeJobQueueService()
    ev = Evaluator(watchdog_config())
    act = _actuator(engine, evaluator=ev, jobs=jobs)
    minted = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    verdict = replace(minted, used_ratio=None, avail_bytes=None)

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is True
    assert len(jobs.calls) == 1
    metadata = jobs.calls[0]["metadata"]["disk_watchdog"]
    assert metadata["used_ratio"] is None
    assert metadata["avail_bytes"] is None
    # The commission the lane carries says so too.
    message = jobs.calls[0]["message"]
    assert "used_ratio=0.0000" not in message
    assert "avail_bytes=0" not in message
    assert "not-measured" in message


# ── P3: the human alert + the owner tap ─────────────────────────────────


def test_p3a_the_human_alert_never_prints_a_zero_percent(engine):
    """P3a — a no-measurement verdict renders NOT MEASURED."""
    service = _service_stub(engine)

    content = human_alert._build_content(
        service, _no_measurement_verdict(), {"dispatched": True}
    )

    # NO fake zero — neither the rate nor the free bytes.
    assert "0.0% used" not in content
    assert "0.0 B free" not in content
    # The absence is stated EXPLICITLY.
    assert "NOT MEASURED" in content


def test_p3b_the_measured_human_alert_line_carries_the_age(
    engine, frozen_clock
):
    """P3b — the MEASURED alert line keeps its values AND says how old
    the reading is."""
    service = _service_stub(engine)

    content = human_alert._build_content(
        service, _measured_verdict(), {"dispatched": True}
    )

    assert (
        "level: critical — 93.0% used (1.0 GiB free) (sampled 37s ago)."
        in content
    ), content


def test_p3c_the_owner_tap_never_prints_a_zero_percent(engine):
    """P3c — a no-measurement verdict renders NOT MEASURED."""
    body = owner_tap._board_body({}, _no_measurement_verdict())

    assert "0.0% used" not in body
    assert "NOT MEASURED" in body
    # The card's own shape is untouched.
    assert body.startswith(
        "disk owner tap — temporary artefacts at or above the size floor.\n"
    )


def test_p3d_the_measured_owner_tap_line_carries_the_age(
    engine, frozen_clock
):
    """P3d — the MEASURED board body keeps its values AND says how old
    the reading is."""
    body = owner_tap._board_body(
        {}, _measured_verdict(), cfg=watchdog_config()
    )

    assert body.startswith(
        "disk owner tap — temporary artefacts at or above the size floor.\n"
        "verdict: critical — 93.0% used (sampled 37s ago)."
    ), body
