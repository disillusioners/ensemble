"""A MEASUREMENT'S AGE IS PART OF THE FACT — the age travels with the
reading, and a BARE NUMBER never reaches a surface.

House rule (the disk-watchdog vocabulary): a reading's AGE is part of
the fact.  A bare ``used_ratio=0.6419`` could be seconds old or hours
old — the reader cannot tell.  So the notice says HOW OLD the reading
is, derived AT RENDER TIME from the reading's ABSOLUTE stamp, and an
unknown age is SAID (never read as current).

The pins here:
  (a) a measured notice carries the age (fresh, pinned clock);
  (b) a STALE reading renders the STALE marker WITH its age;
  (c) the age is DERIVED AT RENDER TIME — the SAME stamp at two
      different "now"s gives two different ages (the age is not baked
      into the sample);
  (d) a measured notice with NO stamp renders the STALE/unknown-age
      fragment — never a bare number;
  (e) the no-measurement body is UNCHANGED (no number) and still stores
      ratio=-1.0 / avail=-1 with "measurement":"none";
  (f) the persisted row's payload carries the ABSOLUTE stamp plus the
      measurement marker (never a snapshot age);
  (g) the verdict carries the sample's stamp (no-sample verdict → None;
      the config-degraded branch too);
  (h) the mints carry the stamp onto the minted verdict;
  (i) a MEASURED mint's token is byte-identical to the historical
      digest (rebuilt by hand — the stamp is NOT in the digest).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import pytest
from sqlmodel import Session

from daemon.models.disk_watchdog import DiskWatchdogAlert
from daemon.services.disk_watchdog.alerts import (
    AGE_FRAGMENT_FRESH,
    AGE_FRAGMENT_STALE,
    AGE_FRAGMENT_UNKNOWN,
    NO_MEASUREMENT_LINE,
    STALE_GAP_FACTOR,
    Alerter,
    derive_measurement_age,
)
from daemon.services.disk_watchdog.evaluator import Evaluator

from .conftest import make_sample, watchdog_config


#: The pinned "now" — a fixed epoch (the Alerter's clock is pinned to
#: it, so the derived age is deterministic).
NOW = 1_800_000_000.0

#: The pinned reading (the historical house numbers).
RATIO = 0.6419
AVAIL = 88408952832


def _cfg(**overrides):
    return watchdog_config(**overrides)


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


def _alerter(engine, *, now: float = NOW) -> Alerter:
    """An Alerter with every SURFACE stubbed out and a PINNED clock.

    These pins read the rendered body and the persisted row, not the
    room/anomaly/watcher fan-out (unchanged by this module).
    """

    async def _noop(*_a, **_k):
        return {"ok": True}

    return Alerter(
        engine,
        anomaly_reporter_provider=lambda: None,
        room_message_provider=lambda: None,
        enqueue_message_provider=_noop,
        clock=lambda: now,
    )


def _observed(body: str) -> str:
    """The ONE Observed line of a body."""
    lines = [ln for ln in body.splitlines() if ln.startswith("Observed:")]
    assert len(lines) == 1, body
    return lines[0]


# ── PIN (a) — a measured notice carries the age ───────────────────────


def test_a_measured_notice_carries_its_age(engine):
    """A FRESH measured reading says how old it is — the expected line
    is rebuilt from the formula, not copied from today's output."""
    stamp = _stamp(37.0)
    alerter = _alerter(engine)
    body = alerter._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
    )
    expected = (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
        "(sampled 37s ago)."
    )
    assert _observed(body) == expected
    assert "sampled 37s ago" in body
    # The staleness bound is the house's factor × the sample interval.
    assert STALE_GAP_FACTOR == 3.0
    assert STALE_GAP_FACTOR * float(_cfg().sample_interval_s) == 180.0


@pytest.mark.asyncio
async def test_a2_the_emit_path_carries_the_age_and_the_stamp(engine):
    """The EMIT helper itself is pinned (an unpinned emit yields 0 red
    when the alert path is silenced): the rendered body carries the age
    and the persisted row carries the ABSOLUTE stamp."""
    stamp = _stamp(37.0)
    alerter = _alerter(engine)
    outcome = await alerter.emit(
        severity="caution",
        state="firing",
        text="cap breach",
        used_ratio=RATIO,
        avail_bytes=AVAIL,
        sampled_at=stamp,
        cfg=_cfg(),
    )
    assert outcome.alert_row_id is not None
    assert _observed(outcome.text) == (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
        "(sampled 37s ago)."
    )
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, outcome.alert_row_id)
        assert row.payload["sampled_at"] == stamp
        assert row.payload["measurement"] == "ok"


# ── PIN (b) — a STALE reading says STALE + its age ────────────────────


def test_b_a_stale_reading_renders_the_stale_marker_with_its_age(engine):
    """A reading older than the bound is STALE — and the age rides
    WITH the marker (a bare number is never enough)."""
    stamp = _stamp(4210.0)
    alerter = _alerter(engine)
    body = alerter._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
    )
    expected = (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
        "(STALE — sampled 4210s ago)."
    )
    assert _observed(body) == expected
    assert "STALE" in _observed(body)
    assert "4210s ago" in _observed(body)


def test_b2_the_staleness_bound_is_the_house_factor_times_the_interval():
    """The bound is ``STALE_GAP_FACTOR × sample_interval_s`` — the
    house's EXISTING factor, never a second invented threshold."""
    cfg = _cfg(sample_interval_s=60)
    assert derive_measurement_age(
        _stamp(181.0), now_epoch=NOW, cfg=cfg
    ) == (AGE_FRAGMENT_STALE.format(age=181), True)
    assert derive_measurement_age(
        _stamp(180.0), now_epoch=NOW, cfg=cfg
    ) == (AGE_FRAGMENT_FRESH.format(age=180), False)


# ── PIN (c) — the age is DERIVED AT RENDER TIME ───────────────────────


def test_c_the_age_is_derived_at_render_time(engine):
    """The SAME stamp rendered at two different "now"s gives two
    different ages — the age is computed at render time, never baked
    into the sample."""
    stamp = _stamp(37.0)
    early = _alerter(engine, now=NOW)
    late = _alerter(engine, now=NOW + 100.0)
    early_body = early._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
    )
    late_body = late._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
    )
    assert "(sampled 37s ago)" in early_body
    assert "(sampled 137s ago)" in late_body
    assert early_body != late_body


# ── PIN (d) — no stamp ⇒ the unknown-age fragment, never a bare number


def test_d_a_measured_notice_without_a_stamp_never_prints_a_bare_number(
    engine,
):
    """A measured reading with NO stamp renders the STALE/unknown-age
    fragment — the age cannot be certified, so it is SAID."""
    alerter = _alerter(engine)
    body = alerter._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, None
    )
    expected = (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
        "(STALE — sampled age unknown)."
    )
    assert _observed(body) == expected
    assert "age unknown" in _observed(body)
    # The bare historical line (no age) is GONE.
    assert (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B."
    ) not in body


def test_d2_an_unparseable_or_future_stamp_is_an_unknown_age(engine):
    """An unparseable stamp (and a stamp from the FUTURE) leaves the
    age UNKNOWN — fail-closed, never read as current."""
    alerter = _alerter(engine)
    for stamp in ("not-a-stamp", "", _stamp(-30.0)):
        body = alerter._render_body(
            "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
        )
        assert "age unknown" in _observed(body), stamp


def test_d3_without_a_config_the_bound_is_unknown_and_the_reading_is_stale():
    """NO config ⇒ NO bound ⇒ the freshness cannot be certified ⇒ the
    reading is STALE (fail-closed) — and the age still rides along."""
    fragment, stale = derive_measurement_age(
        _stamp(37.0), now_epoch=NOW, cfg=None
    )
    assert stale is True
    assert fragment == AGE_FRAGMENT_STALE.format(age=37)


# ── PIN (e) — the no-measurement body is UNCHANGED ────────────────────


def test_e_the_no_measurement_body_is_unchanged(engine):
    """The no-measurement line is byte-identical (no number at all) and
    the row still stores the EXPLICIT sentinel."""
    alerter = _alerter(engine)
    body = alerter._render_body(
        "sampler blind", None, None, _cfg(), {}, None
    )
    assert _observed(body) == NO_MEASUREMENT_LINE
    assert "used_ratio=" not in body
    assert not any(ch.isdigit() for ch in _observed(body))

    row_id = alerter._persist_row(
        "caution",
        "firing",
        None,
        None,
        body,
        _cfg(),
        {"reason": "statvfs failed"},
        None,
    )
    assert row_id is not None
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, row_id)
        assert row.ratio == pytest.approx(-1.0)
        assert row.avail == -1
        assert row.payload["measurement"] == "none"
        # A row with NO reading carries NO stamp.
        assert row.payload["sampled_at"] is None


# ── PIN (f) — the row carries the ABSOLUTE stamp ─────────────────────


def test_f_the_row_payload_carries_the_absolute_stamp(engine):
    """The row's payload carries the ABSOLUTE stamp (plus the
    measurement marker) — NEVER a snapshot age (an age is stale by
    definition: it describes the moment it was taken)."""
    stamp = _stamp(37.0)
    alerter = _alerter(engine)
    body = alerter._render_body(
        "cap breach", RATIO, AVAIL, _cfg(), {}, stamp
    )
    row_id = alerter._persist_row(
        "caution", "firing", RATIO, AVAIL, body, _cfg(), {}, stamp
    )
    assert row_id is not None
    with Session(engine) as session:
        row = session.get(DiskWatchdogAlert, row_id)
        assert row.payload["sampled_at"] == stamp
        assert row.payload["measurement"] == "ok"
        # The stamp is the STAMP — not a number of seconds.
        assert isinstance(row.payload["sampled_at"], str)
        assert row.payload["sampled_at"] == stamp
        # No snapshot age rides the row.
        for key in ("age", "age_s", "sample_age_s"):
            assert key not in row.payload


# ── PIN (g) — the verdict carries the reading's stamp ─────────────────


def test_g_the_verdict_carries_the_samples_stamp():
    """The verdict carries the ABSOLUTE stamp of the reading it
    carries — never a pre-computed age."""
    ev = Evaluator(_cfg())
    sample = make_sample(used_ratio=0.93, avail_bytes=1, offset_s=0.0)
    verdict = ev.evaluate([sample])
    assert verdict.sampled_at == sample.ts

    # No samples ⇒ no stamp.
    blind = ev.evaluate([])
    assert blind.sampled_at is None
    assert blind.used_ratio is None


def test_g2_the_config_degraded_verdict_carries_the_stamp_too():
    """The config-degraded branch carries the stamp as well (and None
    when there is no sample)."""
    sample = make_sample(used_ratio=0.99, avail_bytes=1, offset_s=0.0)
    ev = Evaluator(_cfg(valid=False, invalid_reason="relay <= cap"))
    degraded = ev.evaluate([sample])
    assert degraded.sampled_at == sample.ts
    blind = ev.evaluate([])
    assert blind.sampled_at is None


# ── PIN (h) — the mints carry the stamp ──────────────────────────────


def test_h_the_mints_carry_the_stamp_onto_the_minted_verdict():
    """Both mints carry the stamp onto the verdict they mint."""
    stamp = "2026-12-13T12:00:00"
    ev = Evaluator(_cfg())
    override = ev.mint_operator_override(
        used_ratio=0.5, avail_bytes=1 << 40, sampled_at=stamp
    )
    assert override.sampled_at == stamp
    assert override.authorised is True

    work = ev.mint_work_due(
        kind="stage-tree", aged_trees=2, sampled_at=stamp
    )
    assert work is not None
    assert work.sampled_at == stamp
    assert work.authorised is True

    # A mint WITHOUT a stamp carries None (the absence stays absent).
    plain = ev.mint_operator_override(
        used_ratio=0.5, avail_bytes=1 << 40
    )
    assert plain.sampled_at is None


# ── PIN (i) — a MEASURED mint's token is byte-identical ───────────────


def test_i_a_measured_mints_token_is_byte_identical_to_the_historical_digest():
    """The token stays byte-identical to the historical formula — the
    digest is REBUILT BY HAND here, and the stamp is NOT in it."""
    ev = Evaluator(_cfg())
    stamp = "2026-12-13T12:00:00"
    issued_at = 1234.5
    verdict = ev.mint_operator_override(
        used_ratio=0.5,
        avail_bytes=1 << 40,
        issued_at=issued_at,
        sampled_at=stamp,
    )
    expected = hashlib.sha256(
        f"{ev._secret}:disk-cleanup:host:/:{0.5:.6f}:{issued_at:.6f}".encode(
            "utf-8"
        )
    ).hexdigest()
    assert verdict.token == expected
    assert verdict.sampled_at == stamp
    # The stamp never enters the digest.
    assert stamp not in expected


def test_i2_the_work_due_mints_token_is_byte_identical_too():
    """The work-due mint's digest is unchanged as well (the same
    historical formula, rebuilt by hand)."""
    ev = Evaluator(_cfg())
    stamp = "2026-12-13T12:00:00"
    issued_at = 99.0
    verdict = ev.mint_work_due(
        kind="stage-tree",
        aged_trees=2,
        issued_at=issued_at,
        used_ratio=0.42,
        avail_bytes=123,
        sampled_at=stamp,
    )
    assert verdict is not None
    expected = hashlib.sha256(
        f"{ev._secret}:stage-tree:host:/:{0.42:.6f}:{issued_at:.6f}".encode(
            "utf-8"
        )
    ).hexdigest()
    assert verdict.token == expected
    assert verdict.sampled_at == stamp


def test_i3_the_sustained_breach_mints_token_is_byte_identical():
    """The evaluator's own breach mint keeps the historical digest."""
    ev = Evaluator(_cfg(sustain_s=300), clock=lambda: 5000.0)
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=0.0),
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=300.0),
        ]
    )
    expected = hashlib.sha256(
        f"{ev._secret}:disk-cleanup:host:/:{0.93:.6f}:{5000.0:.6f}".encode(
            "utf-8"
        )
    ).hexdigest()
    assert verdict.token == expected
    assert verdict.sampled_at is not None
