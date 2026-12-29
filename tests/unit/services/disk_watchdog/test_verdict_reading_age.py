"""A VERDICT'S READING NEVER TRAVELS WITHOUT ITS AGE (R3 — the readers).

The verdict's ABSOLUTE stamp (``sampled_at``) is the FACT; the age is
derived FROM it, at RENDER TIME, on every surface that prints the
reading.  A bare ``used_ratio=0.9300`` could be seconds old or hours
old — the reader cannot tell, so the reading must SAY how old it is.

THE PINS
--------
* **(a)** a verdict whose stamp is OLD renders the STALE marker WITH its
  age;
* **(b)** a FRESH verdict renders its age;
* **(c)** a verdict with NO stamp renders STALE/unknown-age — never a
  bare number, never as current;
* **(d)** the two receipt payloads pass the stamp to the emitter (the
  kwargs the emitter received are asserted);
* **(e)** the human-alert line and the owner-tap board line carry the
  age;
* **(f)** the measured commission still carries the ratio, the cap, the
  avail, the caution and the sustain window AND the age;
* **(g)** the dispatched job's metadata carries the stamp (the age is
  derived from the STAMP — never snapshotted into the metadata).

The expected fragments are the SHARED vocabulary
(``disk_watchdog.alerts`` — the module that owns the measurement
language): the renderers must say the SAME thing about the SAME
reading.  The literals are pinned by the vocabulary module's own test;
here the pin is that every reader RIDES that vocabulary.

HERMETIC: an in-memory SQLite engine (the shared fixture), no network,
no filesystem write, no live DB.  The clocks are FROZEN (the age is
derived at render time, so the pin needs a pinned "now").
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import actuation, human_alert, owner_tap
from daemon.services.disk_watchdog.alerts import (
    AGE_FRAGMENT_FRESH,
    AGE_FRAGMENT_STALE,
    AGE_FRAGMENT_UNKNOWN,
)
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
    ReclaimVerdict,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService, make_sample, watchdog_config


#: The pinned "now" — a fixed epoch.  The age is derived at RENDER TIME
#: from the stamp, so every pin needs a pinned clock.
NOW = 1_800_000_000.0

#: The pinned ages (seconds).
FRESH_AGE_S = 37.0
STALE_AGE_S = 4210.0


def _stamp(age_s: float) -> str:
    """The naive-UTC ISO-8601 stamp of a reading taken ``age_s`` ago.

    The shape mirrors the sampler's own stamp
    (``datetime.now(timezone.utc).replace(tzinfo=None).isoformat()``).
    """
    return (
        datetime.fromtimestamp(NOW - age_s, tz=timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )


def _verdict(**overrides) -> ReclaimVerdict:
    """A MEASURED verdict (the historical shape) + a stamp override."""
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
    )
    base.update(overrides)
    return ReclaimVerdict(**base)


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


def _service_stub(engine=None):
    """The minimal service stand-in for the alert content builder."""
    return SimpleNamespace(
        engine=engine,
        manager=None,
        fences=None,
        config=watchdog_config(),
    )


def _emitter_recorder():
    """The alert-emitter stand-in (records the kwargs it received)."""
    calls: list[dict] = []

    async def _emit(**kwargs):
        calls.append(kwargs)

    return calls, _emit


def _fieldless_verdict() -> SimpleNamespace:
    """A verdict-shaped object with NO ``sampled_at`` FIELD at all.

    It carries every field the renderers read EXCEPT the stamp — the
    shape a pre-field stub has.  Its age is UNKNOWN (there is no stamp
    to derive it from), and an unknown age must be SAID.
    """
    return SimpleNamespace(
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
    )


def _observed_line(text: str) -> str:
    """The ONE Observed line of a commission."""
    lines = [ln for ln in text.splitlines() if ln.startswith("Observed:")]
    assert len(lines) == 1, text
    return lines[0]


@pytest.fixture()
def frozen_clock(monkeypatch):
    """Freeze every renderer's clock (the age is derived at render time)."""
    monkeypatch.setattr(actuation, "_now_epoch", lambda: NOW)
    monkeypatch.setattr(human_alert, "_now_epoch", lambda: NOW)
    monkeypatch.setattr(owner_tap, "_now_epoch", lambda: NOW)
    return NOW


# ── PIN (a) — an OLD stamp renders STALE WITH its age ─────────────────


def test_a_an_old_stamp_renders_the_stale_marker_with_its_age(
    engine, frozen_clock
):
    """A reading older than the bound is STALE — and the age rides along
    WITH the marker (a bare number is never enough)."""
    verdict = _verdict(sampled_at=_stamp(STALE_AGE_S))
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert AGE_FRAGMENT_STALE.format(age=STALE_AGE_S) in line
    # The literal shape is pinned here too (a wrong age or a missing
    # marker fails even if the shared constant were re-worded).
    assert "STALE" in line
    assert "4210s ago" in line


# ── PIN (b) — a FRESH verdict renders its age ──────────────────────────


def test_b_a_fresh_verdict_renders_its_age(engine, frozen_clock):
    """A reading inside the bound says how old it is — and it does NOT
    claim to be stale."""
    verdict = _verdict(sampled_at=_stamp(FRESH_AGE_S))
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in line
    assert "37s ago" in line
    assert "STALE" not in line


# ── PIN (c) — NO stamp ⇒ STALE/unknown-age, never a bare number ───────


def test_c_a_verdict_without_a_stamp_never_reads_as_current(
    engine, frozen_clock
):
    """A verdict with NO stamp cannot certify its reading's freshness —
    the age is SAID (never a bare number, never "current")."""
    verdict = _verdict()  # sampled_at=None
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert AGE_FRAGMENT_UNKNOWN in line
    assert "age unknown" in line
    # The PRE-R3 shape (the reading with NO age beside it) is GONE.
    assert "(caution 100B)," not in line
    assert "(caution 100B) " in line


def test_c2_the_no_measurement_commission_prints_no_number_at_all(
    engine, frozen_clock
):
    """A verdict with NO measurement prints NO number — so there is no
    reading to age (and nothing that could read as a healthy zero)."""
    verdict = _verdict(used_ratio=None, avail_bytes=None, sampled_at=None)
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert "used_ratio=not-measured" in line
    assert "avail_bytes=not-measured" in line
    assert "used_ratio=0.0000" not in line
    assert "avail_bytes=0" not in line


# ── PIN (c3) — a verdict with NO stamp FIELD renders the UNKNOWN age ──


def test_c3_a_verdict_without_the_stamp_field_renders_the_unknown_age(
    engine, frozen_clock
):
    """A verdict object with NO ``sampled_at`` ATTRIBUTE at all has an
    UNKNOWN age — it renders the loud unknown-age fragment, NEVER a bare
    number and NEVER "current".

    This is the fail-closed direction: there is no stamp, so the age
    cannot be certified.  A renderer that printed the reading without
    the age would let a number that could be minutes or hours old read
    as current.
    """
    verdict = _fieldless_verdict()
    assert not hasattr(verdict, "sampled_at")
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert AGE_FRAGMENT_UNKNOWN in line
    assert "age unknown" in line
    # NEVER a bare number beside the reading.
    assert "(caution 100B)," not in line
    assert "(caution 100B) " in line


def test_c4_the_human_alert_says_the_age_is_unknown_for_a_fieldless_verdict(
    engine, frozen_clock
):
    """The human-alert line says the age is UNKNOWN — it never prints a
    bare percentage that could be hours old."""
    service = _service_stub(engine)
    verdict = _fieldless_verdict()

    content = human_alert._build_content(
        service, verdict, {"dispatched": True}
    )

    assert AGE_FRAGMENT_UNKNOWN in content
    assert "93.0% used" in content
    assert "age unknown" in content


def test_c5_the_owner_tap_board_says_the_age_is_unknown_for_a_fieldless_verdict(
    engine, frozen_clock
):
    """The owner-tap board line says the age is UNKNOWN — it never prints
    a bare percentage that could be hours old."""
    verdict = _fieldless_verdict()

    body = owner_tap._board_body({}, verdict, cfg=watchdog_config())

    assert AGE_FRAGMENT_UNKNOWN in body
    assert "93.0% used" in body
    assert "age unknown" in body


# ── PIN (d) — the two receipts pass the STAMP to the emitter ──────────


@pytest.mark.asyncio
async def test_d_the_two_receipts_pass_the_stamp_to_the_emitter(engine):
    """The receipts hand the ABSOLUTE stamp to the emitter, so the
    ALERTER renders the age (the emitter's kwargs are asserted)."""
    calls, emit = _emitter_recorder()
    act = _actuator(engine, alert_emitter=emit)
    stamp = _stamp(FRESH_AGE_S)
    verdict = _verdict(sampled_at=stamp)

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
        assert call["sampled_at"] == stamp


@pytest.mark.asyncio
async def test_d2_a_receipt_for_a_stampless_verdict_passes_none(engine):
    """NO stamp ⇒ the emitter is told ``None`` (the alerter renders the
    loud unknown-age wording — never a bare number)."""
    calls, emit = _emitter_recorder()
    act = _actuator(engine, alert_emitter=emit)
    verdict = _verdict()  # sampled_at=None

    await act._announce_dispatched(
        SimpleNamespace(job_id="job-0001"),
        verdict,
        kind=KIND_DISK_CLEANUP,
        reason="a sweep",
        agent_id="maintenancer",
        requester=None,
    )

    assert len(calls) == 1
    assert calls[0]["sampled_at"] is None


# ── PIN (e) — the human alert + the owner tap carry the age ───────────


def test_e_the_human_alert_line_carries_the_age(engine, frozen_clock):
    """The human-alert level line says how old the reading is."""
    service = _service_stub(engine)

    content = human_alert._build_content(
        service, _verdict(sampled_at=_stamp(FRESH_AGE_S)), {"dispatched": True}
    )

    assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in content
    # The measured values are still there.
    assert "93.0% used" in content
    assert "1.0 GiB free" in content


def test_e2_the_owner_tap_board_line_carries_the_age(engine, frozen_clock):
    """The owner-tap board line says how old the reading is."""
    body = owner_tap._board_body(
        {}, _verdict(sampled_at=_stamp(FRESH_AGE_S)), cfg=watchdog_config()
    )

    assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in body
    assert "93.0% used" in body


def test_e3_a_stale_reading_renders_stale_on_both_surfaces(
    engine, frozen_clock
):
    """Both surfaces say STALE for an OLD reading (the marker is not one
    surface's private wording)."""
    service = _service_stub(engine)
    verdict = _verdict(sampled_at=_stamp(STALE_AGE_S))

    content = human_alert._build_content(
        service, verdict, {"dispatched": True}
    )
    body = owner_tap._board_body({}, verdict, cfg=watchdog_config())

    for rendered in (content, body):
        assert AGE_FRAGMENT_STALE.format(age=STALE_AGE_S) in rendered
        assert "STALE" in rendered


# ── PIN (f) — the measured commission keeps EVERY value + the age ─────


def test_f_the_measured_commission_keeps_every_value_and_the_age(
    engine, frozen_clock
):
    """The age is ADDED to the commission — it never REPLACES a value:
    the ratio, the cap, the avail, the caution and the sustain window
    are all still there, and the age rides beside them."""
    verdict = _verdict(sampled_at=_stamp(FRESH_AGE_S))
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    for needle in (
        "used_ratio=0.9300",
        "(cap 0.9100)",
        "avail_bytes=1073741824",
        "(caution 100B)",
        "sustain window 300s",
        "(two-sample rule satisfied)",
        AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S),
    ):
        assert needle in line, needle


def test_f2_the_commission_grammar_is_untouched(engine, frozen_clock):
    """The commission's own contract is unchanged: the fence text rides
    VERBATIM and the bare typed token is the FINAL non-empty line."""
    from daemon.services.disk_watchdog import fences as fences_mod

    act = _actuator(engine)
    message = act.build_commission(
        _verdict(sampled_at=_stamp(FRESH_AGE_S)),
        KIND_DISK_CLEANUP,
        reason="a sweep",
    )

    assert fences_mod.FENCE_TEXT in message
    assert message.rstrip().splitlines()[-1] == f"kind={KIND_DISK_CLEANUP}"


# ── PIN (g) — the dispatched job's metadata carries the STAMP ─────────


@pytest.mark.asyncio
async def test_g_the_dispatched_job_metadata_carries_the_stamp(
    engine, monkeypatch
):
    """The lane's metadata carries the ABSOLUTE stamp (the age is
    derived from it downstream — a pre-computed age would be stale by
    definition)."""
    from daemon.services.disk_watchdog import fences as fences_mod

    # The host-facts gate is environmental (this host's protected set is
    # not resolvable here) — the leg under test is the METADATA.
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
    assert minted.sampled_at is not None

    result = await act.dispatch_reclaim_lane(minted)

    assert result.dispatched is True
    assert len(jobs.calls) == 1
    metadata = jobs.calls[0]["metadata"]["disk_watchdog"]
    assert metadata["sampled_at"] == minted.sampled_at


@pytest.mark.asyncio
async def test_g2_a_stampless_verdict_puts_none_in_the_metadata(
    engine, monkeypatch
):
    """NO stamp ⇒ the metadata says ``None`` (never a laundered age)."""
    from daemon.services.disk_watchdog import fences as fences_mod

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
    verdict = replace(minted, sampled_at=None)

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is True
    metadata = jobs.calls[0]["metadata"]["disk_watchdog"]
    assert metadata["sampled_at"] is None
