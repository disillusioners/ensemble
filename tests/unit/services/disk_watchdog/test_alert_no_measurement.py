"""NO MEASUREMENT IS A FIRST-CLASS STATE — on the ALERT surface and on
the VERDICT. Neither may ever read as a healthy zero.

House rule: a ``0.0000``/``0B`` pair is an EMPTY read, NEVER a healthy
volume — 0.0 is the SHAPE of a clean reading (the fail-closed
precedent: a degraded path stores NULL/absent, never 0.0).

The pins here:
  1. a no-measurement notice renders NO number (no "used_ratio=", no
     "0.0000" — and no digit at all on the Observed line);
  2. a no-measurement notice stores the EXPLICIT sentinel
     (ratio == -1.0, avail == -1) plus the payload marker
     "measurement": "none" — never a fake 0.0/0 pair;
  3. a measurement-bearing notice carries the sampler's REAL reading AND
     its AGE — the expected line is REBUILT from the formula, never
     copied from today's output (the age rides the reading: a bare
     number could be seconds or hours old);
  4. a no-measurement VERDICT carries None, never 0.0, and says so
     LOUDLY;
  5. the config-degraded branch with no samples ALSO carries None;
  6. FAIL-CLOSED: no samples ⇒ no breach ⇒ no token ⇒ no dispatch
     authorisation;
  7. the OPERATOR OVERRIDE (a MEASURED authorisation) refuses a missing
     measurement instead of minting a fake-zero authorisation;
  8. the WORK-DUE mint never launders an absent measurement into a
     0.0/0 authorisation — the absence rides the verdict as None.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogAlert
from daemon.services.disk_watchdog.alerts import (
    NO_MEASUREMENT_AVAIL,
    NO_MEASUREMENT_LINE,
    NO_MEASUREMENT_RATIO,
    Alerter,
)
from daemon.services.disk_watchdog.evaluator import Evaluator

from .conftest import make_sample, watchdog_config


#: The pinned "now" (the Alerter's clock is pinned to it).
NOW = 1_800_000_000.0


def _cfg(**overrides):
    return watchdog_config(**overrides)


def _stamp(age_s: float) -> str:
    """The naive-UTC ISO-8601 stamp of a reading taken ``age_s`` ago."""
    return (
        datetime.fromtimestamp(NOW - age_s, tz=timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )


def _alerter(engine, *, now: float = NOW) -> Alerter:
    """An Alerter with every SURFACE stubbed out — these pins read the
    rendered body and the persisted row, not the room/anomaly/watcher
    fan-out (unchanged by this module).  The clock is PINNED so the
    rendered age is deterministic."""
    async def _noop(*_a, **_k):
        return {"ok": True}

    return Alerter(
        engine,
        anomaly_reporter_provider=lambda: None,
        room_message_provider=lambda: None,
        enqueue_message_provider=_noop,
        clock=lambda: now,
    )


# ── PIN 1 — the no-measurement body carries NO number ──────────────────


def test_no_measurement_notice_renders_no_number(engine):
    """A blind notice renders the explicit line — and NOT a reading."""
    alerter = _alerter(engine)
    body = alerter._render_body("sampler blind", None, None, _cfg(), {})
    assert "no disk measurement" in body
    assert "used_ratio=" not in body
    assert "0.0000" not in body
    assert NO_MEASUREMENT_LINE in body
    observed = [
        line for line in body.splitlines() if line.startswith("Observed:")
    ]
    assert len(observed) == 1
    # NO digit on the Observed line — a reading would carry one.
    assert not any(ch.isdigit() for ch in observed[0])


# ── PIN 2 — the row stores the EXPLICIT sentinel ───────────────────────


def test_no_measurement_notice_stores_the_sentinel(engine):
    """The NOT NULL columns store -1.0 / -1 — the explicit "no reading"
    marker, never a fake 0.0/0 pair that would read as a clean volume."""
    alerter = _alerter(engine)
    body = alerter._render_body("sampler blind", None, None, _cfg(), {})
    row_id = alerter._persist_row(
        "caution",
        "firing",
        None,
        None,
        body,
        _cfg(),
        {"reason": "statvfs failed"},
    )
    assert row_id is not None
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, row_id)
        assert row.ratio == pytest.approx(-1.0)
        assert row.avail == -1
        assert row.ratio == pytest.approx(NO_MEASUREMENT_RATIO)
        assert row.avail == NO_MEASUREMENT_AVAIL
        # The sentinel is OUTSIDE the legal domains — no query can read
        # it as a measurement.
        assert not (0.0 <= row.ratio <= 1.0)
        assert row.avail < 0
        assert row.payload["measurement"] == "none"
        # Every other payload key is untouched.
        assert row.payload["reason"] == "statvfs failed"
        assert row.payload["message"] == body


@pytest.mark.asyncio
async def test_emit_without_measurement_persists_the_sentinel(engine):
    """The EMIT path itself is pinned (an unpinned emit yields 0 red
    when the alert path is silenced): the row carries the sentinel and
    the body says no measurement."""
    alerter = _alerter(engine)
    outcome = await alerter.emit(
        severity="caution",
        state="firing",
        text="sampler blind — no disk reading",
        used_ratio=None,
        avail_bytes=None,
        cfg=_cfg(),
    )
    assert outcome.alert_row_id is not None
    assert "no disk measurement" in outcome.text
    assert "used_ratio=" not in outcome.text
    assert "0.0000" not in outcome.text
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, outcome.alert_row_id)
        assert row.ratio == pytest.approx(-1.0)
        assert row.avail == -1
        assert row.payload["measurement"] == "none"


# ── PIN 3 — the MEASURED path carries the reading AND its age ─────────


@pytest.mark.asyncio
async def test_measured_notice_keeps_the_byte_identical_format(engine):
    """A measured notice carries the sampler's REAL reading — and its
    AGE, so a bare number never reaches a surface.  The expected line
    is rebuilt from the formula, not copied from today's output."""
    ratio, avail = 0.6423, 88298385408
    stamp = _stamp(37.0)
    expected_line = (
        f"Observed: used_ratio={ratio:.4f}, avail={avail}B "
        "(sampled 37s ago)."
    )
    alerter = _alerter(engine)
    body = alerter._render_body(
        "cap breach", ratio, avail, _cfg(), {}, stamp
    )
    assert "used_ratio=0.6423" in body
    assert "avail=88298385408B" in body
    assert expected_line in body
    assert "no disk measurement" not in body

    outcome = await alerter.emit(
        severity="caution",
        state="firing",
        text="cap breach",
        used_ratio=ratio,
        avail_bytes=avail,
        sampled_at=stamp,
        cfg=_cfg(),
    )
    assert outcome.alert_row_id is not None
    assert expected_line in outcome.text
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, outcome.alert_row_id)
        assert row.ratio == pytest.approx(0.6423)
        assert row.avail == 88298385408
        assert row.payload["measurement"] == "ok"
        # The row carries the ABSOLUTE stamp (never a snapshot age).
        assert row.payload["sampled_at"] == stamp


# ── PIN 4 — the no-sample VERDICT carries None, never 0.0 ─────────────


def test_no_sample_verdict_carries_none_never_zero():
    """A no-sample verdict says NOT MEASURED — loudly — and never wears
    a healthy 0.0."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate([])
    assert verdict.used_ratio is None
    assert verdict.avail_bytes is None
    assert verdict.used_ratio != 0.0
    assert verdict.avail_bytes != 0
    reason = verdict.reason.lower()
    assert "no measurement" in reason
    assert "blind" in reason
    assert "no samples yet" not in reason
    assert "0.0" not in verdict.reason


# ── PIN 5 — the config-degraded branch ALSO carries None ───────────────


def test_config_degraded_no_samples_also_carry_none():
    """The config-degraded placeholder branch carries None too — and
    the MEASURED config-degraded path is unchanged."""
    ev = Evaluator(_cfg(valid=False, invalid_reason="relay <= cap"))
    blind = ev.evaluate([])
    assert blind.used_ratio is None
    assert blind.avail_bytes is None
    assert blind.config_valid is False
    assert "no measurement" in blind.reason.lower()
    # The degraded posture itself is unchanged (fail-closed).
    assert blind.sustained is False
    assert blind.token == ""
    assert blind.authorised is False

    measured = ev.evaluate(
        [make_sample(used_ratio=0.99, avail_bytes=1, offset_s=0.0)]
    )
    assert measured.used_ratio == pytest.approx(0.99)
    assert measured.avail_bytes == 1


# ── PIN 6 — FAIL-CLOSED: no samples ⇒ no breach ⇒ no dispatch ──────────


def test_no_samples_never_authorise_a_dispatch():
    """The fail-closed dispatch posture survives the change."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate([])
    assert verdict.sustained is False
    assert verdict.critical is False
    assert verdict.ratio_breach is False
    assert verdict.avail_breach is False
    assert verdict.token == ""
    assert verdict.authorised is False


def test_measured_verdict_is_unchanged():
    """The MEASURED verdict path (two-sample rule, token mint) is
    untouched by the no-measurement change."""
    ev = Evaluator(_cfg(sustain_s=300))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=0.0),
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=300.0),
        ]
    )
    assert verdict.used_ratio == pytest.approx(0.93)
    assert verdict.avail_bytes == 1
    assert verdict.sustained is True
    assert verdict.token != ""
    assert verdict.authorised is True


# ── the operator override needs a MEASUREMENT (fail-closed) ────────────


def test_operator_override_without_a_measurement_refuses():
    """The override mint is a MEASURED authorisation: with NO reading it
    REFUSES (no token, not authorised, loud reason) — it never mints a
    fake-zero authorisation and never crashes the caller.

    (The None arguments are a DELIBERATE contract violation — the
    callers in the sibling modules must pass a real reading.)
    """
    ev = Evaluator(_cfg())
    verdict = ev.mint_operator_override(used_ratio=None, avail_bytes=None)
    assert verdict.token == ""
    assert verdict.authorised is False
    assert verdict.used_ratio is None
    assert verdict.avail_bytes is None
    assert "no measurement" in verdict.reason.lower()
    assert ev.live_token_count() == 0
    # The MEASURED override path is unchanged.
    ok = ev.mint_operator_override(used_ratio=0.5, avail_bytes=1 << 40)
    assert ok.token != ""
    assert ok.authorised is True
    assert ok.used_ratio == pytest.approx(0.5)
    assert ok.avail_bytes == 1 << 40



# ── the work-due mint must NOT launder an absent measurement ───────────


def test_work_due_mint_never_fabricates_a_zero():
    """``mint_work_due`` must NOT launder an ABSENT measurement into a
    0.0/0 authorisation.

    The fallback takes the last verdict's reading ONLY when it IS a real
    measurement; a no-sample verdict carries None, so the ABSENCE stays
    ABSENT (the verdict carries None — never a fabricated zero).  The
    work-due authorisation itself rests on its OWN measured fact (the
    aged stage trees), exactly as before.
    """
    ev = Evaluator(_cfg())

    # NO evaluation at all -> no last verdict -> no measurement.
    blind = ev.mint_work_due(kind="stage-tree", aged_trees=3)
    assert blind is not None
    assert blind.used_ratio is None
    assert blind.avail_bytes is None
    assert blind.used_ratio != 0.0
    assert blind.avail_bytes != 0
    assert blind.token != ""  # the authorisation is the census fact
    assert blind.authorised is True
    assert blind.level == "work-due"
    assert blind.authorised_by == "work-due"
    assert "not measured" in blind.reason.lower()

    # A verdict with NO sample carries None -> the mint must NOT
    # fabricate a 0.0/0 reading on top of it.
    ev.evaluate([])
    still_blind = ev.mint_work_due(kind="stage-tree", aged_trees=3)
    assert still_blind is not None
    assert still_blind.used_ratio is None
    assert still_blind.avail_bytes is None
    assert still_blind.used_ratio != 0.0
    assert still_blind.avail_bytes != 0
    assert "not measured" in still_blind.reason.lower()

    # A REAL measurement is still recovered from the last verdict and
    # carried verbatim — the MEASURED mint is unchanged (same verdict
    # shape, same token, same kind/population binding).
    ev2 = Evaluator(_cfg())
    ev2.evaluate(
        [make_sample(used_ratio=0.42, avail_bytes=123, offset_s=0.0)]
    )
    measured = ev2.mint_work_due(kind="stage-tree", aged_trees=2)
    assert measured is not None
    assert measured.used_ratio == pytest.approx(0.42)
    assert measured.avail_bytes == 123
    assert measured.token != ""
    assert measured.authorised is True
    assert measured.level == "work-due"
    assert measured.authorised_by == "work-due"
    assert measured.work_due is True
    assert "2 aged stage tree" in measured.reason
    assert "not measured" not in measured.reason.lower()
    assert ev2.verify_token(
        measured.token,
        kind=measured.kind,
        population=measured.population,
    ) is True
