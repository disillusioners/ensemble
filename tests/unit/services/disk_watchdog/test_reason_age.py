"""THE REASON NAMES ITS READING'S STAMP; THE REFUSAL NAMES ITS AGE (B2).

A measurement's AGE is part of the fact: a bare ``true ratio 0.6609``
reads as CURRENT, and it is not — the reading could be seconds old or
hours old.  TWO surfaces carry that reading, and BOTH must say how old
it is:

* the EVALUATOR's reason — the durable fact it can carry is the
  sample's ABSOLUTE stamp.  An AGE is time-dependent: it is derived at
  RENDER time, and an age is stale by definition (it describes the
  moment the reading was taken, not the moment it is read).  So a
  reason that carries a READING names THE STAMP it was taken at;
* the ACTUATION's refusal — it embeds the verdict's reason, so it
  embeds the reading too, and it appends the RENDER-TIME age fragment
  (the shared vocabulary: ``(sampled 37s ago)`` /
  ``(STALE — sampled 4210s ago)``).

THE PINS
--------
* **(a)** the measured reason carries the reading's ABSOLUTE stamp — and
  it is the SAMPLE's own stamp, never a re-derived value;
* **(b)** the sustained/critical reason carries that stamp too (the
  stamp of the reading the verdict carries — the newest sample);
* **(c)** the reason NEVER pre-computes an age (the age belongs to the
  consumer, derived at render time);
* **(d)** the "verdict not authorised" refusal carries the RENDER-TIME
  age fragment — for a FRESH verdict AND for a STALE one;
* **(e)** the "config degraded" refusal carries it too;
* **(f)** a NO-MEASUREMENT verdict keeps its loud wording and carries
  NO bare reading — and its refusal carries NO age fragment (there is
  no reading to age).

THE PINS ARE BEHAVIOURAL: they assert the RENDERED text through the
PUBLIC surface (the evaluator's ``evaluate`` and the actuator's
``dispatch_reclaim_lane``) with substring probes and with regexes
DEFINED IN THIS FILE.  Nothing is imported at module level that the
pre-fix tree (328524e1b) lacks, so on that tree the pins fail with an
ASSERTION — never with an ImportError.

HERMETIC: an in-memory SQLite engine (the shared fixture), no network,
no filesystem write, no live DB.  The clocks are FROZEN (the age is
derived at render time, so the pin needs a pinned "now").
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from daemon.services.disk_watchdog import actuation
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences

from .conftest import make_sample, watchdog_config

#: The pinned "now" — a fixed epoch.  The age is derived at RENDER TIME
#: from the stamp, so every pin needs a pinned clock.
NOW = 1_800_000_000.0

#: The pinned ages (seconds).
FRESH_AGE_S = 37.0
STALE_AGE_S = 4210.0

#: The staleness bound of the canonical test config is
#: ``STALE_GAP_FACTOR (3) × sample_interval_s (60) = 180 s`` — so 37 s
#: is FRESH and 4210 s is STALE.

#: THE RENDERED AGE SHAPES — defined HERE, not imported: the pin must
#: assert the RENDERED text, and it must not depend on a constant the
#: pre-fix tree lacks.
_FRESH_AGE_RE = re.compile(r"\(sampled \d+s ago\)")
_STALE_AGE_RE = re.compile(r"\(STALE — sampled \d+s ago\)")

#: A pre-computed age inside a reason ("37s ago") — the shape the
#: evaluator must NEVER render.
_AGE_IN_TEXT_RE = re.compile(r"\d+\s*s ago")

#: The operator DRY-RUN env — deleted for every pin so an ambient
#: value can never swallow the refusal under test.
_DRY_RUN_ENV = "ENSEMBLE_DISK_WATCHDOG_DRY_RUN"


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


def _sample(stamp: str, *, used_ratio: float = 0.66, avail_bytes: int = 1 << 36):
    """One Sample stamped at ``stamp`` (the sampler's own shape)."""
    return replace(
        make_sample(used_ratio=used_ratio, avail_bytes=avail_bytes), ts=stamp
    )


def _actuator(engine, *, evaluator=None, jobs=None):
    cfg = watchdog_config()
    return Actuator(
        engine,
        cfg,
        evaluator=evaluator,
        fences=Fences(engine, cfg),
        job_queue_service_provider=lambda: jobs,
        agent_exists=lambda _a: True,
        alert_emitter=None,
        skill_head_guard_required=False,
    )


def _pin_the_environment(monkeypatch):
    """Make the dispatch path reach the refusal under test.

    * the host-facts gate is ENVIRONMENTAL (this host's protected set
      is not resolvable here) — the leg under test is the refusal's
      TEXT, so the gate is answered "resolved";
    * the actuator's clock is FROZEN — the age is derived at render
      time, so the pin needs a pinned "now";
    * the operator DRY-RUN env is removed — an ambient value would
      swallow the refusal under test.
    """
    from daemon.services.disk_watchdog import fences as fences_mod

    monkeypatch.setattr(
        fences_mod, "resolve_host_facts", lambda host_key=None: (False, "ok"),
        raising=False,
    )
    monkeypatch.setattr(actuation, "_now_epoch", lambda: NOW, raising=False)
    monkeypatch.delenv(_DRY_RUN_ENV, raising=False)


# ── PIN (a) — the measured reason carries the reading's ABSOLUTE stamp ─


def test_pin_a_the_measured_reason_carries_the_readings_absolute_stamp():
    """The reason that quotes the reading also names WHEN it was taken.

    A bare ``true ratio 0.6609`` reads as current; the stamp is what
    makes it a FACT about a moment.
    """
    ev = Evaluator(watchdog_config())
    stamp = _stamp(FRESH_AGE_S)
    verdict = ev.evaluate([_sample(stamp)])

    assert stamp in verdict.reason, (
        "the measured reason must carry the reading's ABSOLUTE stamp "
        f"(expected {stamp!r} in {verdict.reason!r})"
    )
    # ... and the stamp is the SAMPLE's own, never a re-derived value.
    assert getattr(verdict, "sampled_at", None) == stamp


def test_pin_a2_the_reason_names_the_samples_own_stamp():
    """Two samples, two stamps, two reasons — each reason names ITS OWN.

    A reason that carried a re-derived (wall-clock) stamp would show the
    SAME stamp twice; one that carried the wrong sample's stamp would
    show the other's.
    """
    ev = Evaluator(watchdog_config())
    first = _stamp(FRESH_AGE_S)
    second = _stamp(STALE_AGE_S)

    reason_first = ev.evaluate([_sample(first)]).reason
    reason_second = ev.evaluate([_sample(second)]).reason

    assert first in reason_first
    assert second not in reason_first
    assert second in reason_second
    assert first not in reason_second


# ── PIN (b) — the sustained / critical reason carries the stamp too ────


def test_pin_b_the_sustained_breach_reason_carries_the_readings_stamp():
    """The breach reason names the stamp of the reading it carries.

    The verdict carries the NEWEST sample's reading, so the reason
    names the newest sample's stamp — not the older one's.
    """
    ev = Evaluator(watchdog_config())
    older = _stamp(STALE_AGE_S)
    newest = _stamp(STALE_AGE_S - 300.0)
    verdict = ev.evaluate(
        [
            _sample(older, used_ratio=0.99),
            _sample(newest, used_ratio=0.99),
        ]
    )

    assert verdict.sustained is True
    assert "SUSTAINED BREACH" in verdict.reason
    assert newest in verdict.reason, (
        "the breach reason must carry the reading's ABSOLUTE stamp "
        f"(expected {newest!r} in {verdict.reason!r})"
    )
    assert older not in verdict.reason


# ── PIN (c) — the reason NEVER pre-computes an age ────────────────────


def test_pin_c_the_reason_never_pre_computes_an_age():
    """An age is stale by definition — the reason carries the STAMP.

    The age is derived by the CONSUMER, at render time, from that very
    stamp; a reason that baked an age in would describe the moment the
    reading was taken, not the moment the reason is read.
    """
    ev = Evaluator(watchdog_config())
    verdict = ev.evaluate([_sample(_stamp(FRESH_AGE_S))])

    assert _AGE_IN_TEXT_RE.search(verdict.reason) is None, (
        "the reason must carry the ABSOLUTE stamp, never a pre-computed "
        f"age ({verdict.reason!r})"
    )


# ── PIN (d) — the refusal carries the RENDER-TIME age ──────────────────


@pytest.mark.asyncio
async def test_pin_d_the_not_authorised_refusal_carries_the_fresh_age(
    engine, monkeypatch
):
    """A FRESH reading's refusal says how old the reading is.

    The refusal embeds the verdict's reason — which quotes the reading
    — so it must ALSO carry the reading's age, derived at render time
    from the ABSOLUTE stamp.
    """
    _pin_the_environment(monkeypatch)
    ev = Evaluator(watchdog_config())
    act = _actuator(engine, evaluator=ev)
    stamp = _stamp(FRESH_AGE_S)
    verdict = ev.evaluate([_sample(stamp)])

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is False
    assert "refused: verdict not authorised" in result.refused_reason
    # the ABSOLUTE stamp rides along (the durable fact) ...
    assert stamp in result.refused_reason
    # ... and so does the RENDER-TIME age.
    assert _FRESH_AGE_RE.search(result.refused_reason), (
        "the refusal must carry the reading's RENDER-TIME age: "
        f"{result.refused_reason!r}"
    )


@pytest.mark.asyncio
async def test_pin_d2_the_not_authorised_refusal_carries_the_stale_age(
    engine, monkeypatch
):
    """A STALE reading's refusal says so — the age is derived at render."""
    _pin_the_environment(monkeypatch)
    ev = Evaluator(watchdog_config())
    act = _actuator(engine, evaluator=ev)
    stamp = _stamp(STALE_AGE_S)
    verdict = ev.evaluate([_sample(stamp)])

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is False
    assert "refused: verdict not authorised" in result.refused_reason
    assert _STALE_AGE_RE.search(result.refused_reason), (
        "a stale reading's refusal must carry the STALE age marker: "
        f"{result.refused_reason!r}"
    )


# ── PIN (e) — the config-degraded refusal carries the age too ──────────


@pytest.mark.asyncio
async def test_pin_e_the_config_degraded_refusal_carries_the_render_time_age(
    engine, monkeypatch
):
    """The second refusal that embeds the reason carries the age too.

    The evaluator's own degraded verdict is never AUTHORISED, so this
    branch is reached with an authorised + config-invalid verdict — the
    shape the pin builds explicitly.
    """
    _pin_the_environment(monkeypatch)
    ev = Evaluator(watchdog_config())
    act = _actuator(engine, evaluator=ev)
    stamp = _stamp(FRESH_AGE_S)
    measured = ev.evaluate([_sample(stamp)])
    degraded = replace(
        measured,
        config_valid=False,
        sustained=True,
        token="t",
        reason=(
            "config degraded (NEUTRAL): destructive trigger fail-closed; "
            "alert fail-open — relay <= cap"
        ),
    )

    result = await act.dispatch_reclaim_lane(degraded)

    assert result.dispatched is False
    assert "refused: config degraded" in result.refused_reason
    assert _FRESH_AGE_RE.search(result.refused_reason), (
        "the refusal must carry the reading's RENDER-TIME age: "
        f"{result.refused_reason!r}"
    )


# ── PIN (f) — a NO-MEASUREMENT verdict carries NO bare reading ─────────


def test_pin_f_the_no_measurement_reason_keeps_its_loud_wording():
    """The blind reason stays loud — and carries NO bare reading.

    A blind watchdog has NO reading: there is nothing to date, and a
    number would be a lie (a zero reading is the SHAPE of a clean
    volume — house rule: a zero sample is NO sample).
    """
    ev = Evaluator(watchdog_config())
    verdict = ev.evaluate([])

    assert verdict.used_ratio is None
    assert verdict.avail_bytes is None
    reason = verdict.reason
    assert "NO MEASUREMENT" in reason
    assert "BLIND" in reason
    # NO bare reading rides the blind reason — not a single digit.
    assert not any(ch.isdigit() for ch in reason), reason


@pytest.mark.asyncio
async def test_pin_f2_the_no_measurement_refusal_keeps_the_loud_wording(
    engine, monkeypatch
):
    """A blind verdict's refusal keeps the loud wording and NO age.

    There is no reading to age, so no age fragment rides the refusal
    (a "sampled Ns ago" beside a blind verdict would be a lie).
    """
    _pin_the_environment(monkeypatch)
    ev = Evaluator(watchdog_config())
    act = _actuator(engine, evaluator=ev)
    verdict = ev.evaluate([])

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is False
    assert "NO MEASUREMENT" in result.refused_reason
    assert "BLIND" in result.refused_reason
    assert _FRESH_AGE_RE.search(result.refused_reason) is None
    assert _STALE_AGE_RE.search(result.refused_reason) is None
    # and no bare reading rides it either.
    assert not any(ch.isdigit() for ch in result.refused_reason), (
        result.refused_reason
    )
