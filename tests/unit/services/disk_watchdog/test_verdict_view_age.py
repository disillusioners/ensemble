"""THE VERDICT VIEW MUST CARRY THE READING'S AGE (B).

``_verdict_view`` printed ``used_ratio``/``avail_bytes`` BARE and DROPPED
the verdict's own ``sampled_at`` — a reader of that view ALONE could not
tell a stale reading from a current one.  The view now carries the
reading's ABSOLUTE stamp, its age in SECONDS and its STALENESS, and the
view's ``reason`` says HOW OLD the reading is (the alerter's own
vocabulary — one truth about one reading).

THE PINS
--------
* **(a)** a FRESH verdict's view and a STALE verdict's view DIFFER in
  ``measurement_stale`` AND in ``measurement_age_s`` — a reader of the
  view ALONE can tell stale from current;
* **(b)** the view's ``reason`` carries the RENDER-TIME age fragment
  (the FRESH and the STALE shapes, matched by a regex defined HERE);
* **(c)** a verdict with NO measurement -> ``measurement_age_s is None``
  and ``measurement_stale is True`` (unknown => fail-closed);
* **(d)** ADDITIVE: every key the view carried BEFORE is still present
  with the SAME value — nothing removed, nothing renamed;
* **(e)** the age is derived AT RENDER TIME (the SAME stamp at two
  different "now"s gives two different ages);
* **(f)** the PUBLIC age helper exists and RIDES the private parse
  (one parse, one answer) — probed with ``getattr``, never a
  module-level import of a symbol the pre-fix code lacks.

STRONG-RED: every pin is BEHAVIOURAL — the view is read through the
PUBLIC surface with ``.get()`` probes, and NO module-level import
reaches for a symbol the pre-fix code lacks.  So on the pre-fix code
this file fails with an ASSERTION, never with an ImportError (a pin
that can only fail because a CONSTANT is missing does not pin the
BEHAVIOUR).

HERMETIC: an in-memory SQLite engine (the shared fixture), a PINNED
clock, no network, no filesystem write, no live disk.
"""

from __future__ import annotations

import dataclasses
import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog.alerts import Alerter
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
    ReclaimVerdict,
)
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.sampler import DiskSampler
from daemon.services.disk_watchdog.service import DiskWatchdogService

from .conftest import FakeManager, watchdog_config

#: The pinned "now" — the service's own clock is pinned to it, so the
#: age derived from a reading's ABSOLUTE stamp is deterministic.
NOW = 1_800_000_000.0

#: The pinned ages (seconds) — the historical house numbers.
FRESH_AGE_S = 37.0
STALE_AGE_S = 4210.0

#: THE STRICT SHAPES (defined HERE, not imported): the fresh form
#: ``(sampled 37s ago)``, the stale form
#: ``(STALE — sampled 4210s ago)`` and the unknown form
#: ``(STALE — sampled age unknown)``.  N is an INTEGER >= 0 — the STALE
#: MARKER (not the number) is what distinguishes stale from current.
_FRESH_SHAPE_RE = re.compile(r"\(sampled \d+s ago\)")
_STALE_SHAPE_RE = re.compile(r"\(STALE — sampled \d+s ago\)")
_UNKNOWN_SHAPE_RE = re.compile(r"\(STALE — sampled age unknown\)")

#: THE PRE-CHANGE KEY SET — the keys the verdict view carried BEFORE
#: this module.  Rebuilt from the historical shape (never copied from
#: today's output), and probed as a SUBSET: the view may carry MORE
#: keys (another module adds keys to it) — never an equality.
PRE_CHANGE_KEYS = frozenset(
    {
        "sustained",
        "ratio_breach",
        "avail_breach",
        "relay",
        "used_ratio",
        "avail_bytes",
        "reason",
        "config_valid",
        "authorised",
        "issued_at_epoch",
        "level",
        "critical",
        "authorised_by",
        "work_due",
    }
)

#: The keys this module ADDS to the view.
NEW_KEYS = frozenset({"sampled_at", "measurement_age_s", "measurement_stale"})

#: Does the verdict dataclass carry the ``sampled_at`` field?  The
#: PRE-FIX dataclass does NOT (the stamp arrived with the age wave):
#: the pin then rides a verdict-SHAPED stand-in that carries the stamp
#: as an ATTRIBUTE — the view reads ATTRIBUTES, never the class — so
#: the pin fails with an ASSERTION on that code, never with a
#: constructor TypeError.
_HAS_SAMPLED_AT = "sampled_at" in {
    f.name for f in dataclasses.fields(ReclaimVerdict)
}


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


def _verdict(**overrides):
    """A MEASURED verdict (the historical shape) + per-pin overrides.

    The REAL ``ReclaimVerdict`` whenever it can carry the stamp; on the
    PRE-FIX dataclass (no ``sampled_at`` field) the verdict-SHAPED
    stand-in carries it as an ATTRIBUTE.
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
    )
    base.update(overrides)
    if _HAS_SAMPLED_AT:
        return ReclaimVerdict(**base)
    stand_in = SimpleNamespace(**base)
    stand_in.authorised = bool(
        stand_in.sustained
        or stand_in.critical
        or stand_in.authorised_by == "operator-override"
        or stand_in.work_due
    )
    return stand_in


def _pre_change_values(verdict) -> dict:
    """The values the PRE-CHANGE view carried — rebuilt from the
    historical FORMULA (the verdict's own fields), never copied from
    today's output (the sibling-drift hazard)."""
    return {
        "sustained": verdict.sustained,
        "ratio_breach": verdict.ratio_breach,
        "avail_breach": verdict.avail_breach,
        "relay": verdict.relay,
        "used_ratio": verdict.used_ratio,
        "avail_bytes": verdict.avail_bytes,
        "reason": verdict.reason,
        "config_valid": verdict.config_valid,
        "authorised": verdict.authorised,
        "issued_at_epoch": verdict.issued_at_epoch,
        "level": str(getattr(verdict, "level", "none") or "none"),
        "critical": bool(getattr(verdict, "critical", False)),
        "authorised_by": str(
            getattr(verdict, "authorised_by", "evaluator") or "evaluator"
        ),
        "work_due": bool(getattr(verdict, "work_due", False)),
    }


def _service(engine, *, now: float = NOW) -> DiskWatchdogService:
    """A composed service with a PINNED clock (the age is derived at
    RENDER time, so the pin needs a pinned "now")."""
    from daemon.services.disk_watchdog.actuation import Actuator

    async def _noop(*_a, **_k):
        return {"ok": True}

    cfg = watchdog_config()
    evaluator = Evaluator(cfg)
    fences = Fences(engine, cfg)
    actuator = Actuator(
        engine,
        cfg,
        evaluator=evaluator,
        fences=fences,
        job_queue_service_provider=lambda: None,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )
    svc = DiskWatchdogService(
        manager=FakeManager(),
        engine=engine,
        config=cfg,
        sampler=DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=evaluator,
        fences=fences,
        actuator=actuator,
        alerter=Alerter(
            engine,
            anomaly_reporter_provider=lambda: None,
            room_message_provider=lambda: None,
            enqueue_message_provider=_noop,
            clock=lambda: now,
        ),
        ensure_backstop=False,
        skill_head_guard_required=False,
    )
    # The SERVICE's own clock is pinned to the same "now" the alerter
    # renders with (in production both are ``time.time``).
    svc._clock = lambda: now
    return svc


# ── PIN (a) — the view tells a stale reading from a current one ────────


def test_the_view_tells_a_stale_reading_from_a_current_one(engine):
    """TWO verdicts — one FRESH, one OLDER THAN THE BOUND — and their
    views DIFFER in the staleness flag and in the age: a reader of the
    view ALONE can tell stale from current."""
    svc = _service(engine)
    fresh = svc._verdict_view(_verdict(sampled_at=_stamp(FRESH_AGE_S)))
    stale = svc._verdict_view(_verdict(sampled_at=_stamp(STALE_AGE_S)))
    assert isinstance(fresh, dict)
    assert isinstance(stale, dict)

    # The reading's ABSOLUTE stamp travels (the source of the age).
    assert fresh.get("sampled_at") == _stamp(FRESH_AGE_S)
    assert stale.get("sampled_at") == _stamp(STALE_AGE_S)

    # The age travels — MACHINE-READABLE (a float in seconds).
    assert fresh.get("measurement_age_s") == pytest.approx(FRESH_AGE_S, abs=1.0)
    assert stale.get("measurement_age_s") == pytest.approx(STALE_AGE_S, abs=1.0)

    # The staleness flag travels (the bound is the house's
    # factor x sample interval: 3 x 60 s = 180 s).
    assert fresh.get("measurement_stale") is False
    assert stale.get("measurement_stale") is True

    # THE POINT: the two views DIFFER.
    assert fresh.get("measurement_stale") != stale.get("measurement_stale")
    assert fresh.get("measurement_age_s") != stale.get("measurement_age_s")


# ── PIN (b) — the view's reason carries the render-time age ────────────


def test_the_views_reason_carries_the_render_time_age(engine):
    """The view's ``reason`` never presents a reading as current: it
    carries the RENDER-TIME age fragment (the FRESH and the STALE
    shape).  The RAW verdict reason survives as the prefix."""
    svc = _service(engine)
    fresh = svc._verdict_view(
        _verdict(sampled_at=_stamp(FRESH_AGE_S), reason="sustained cap breach")
    )
    stale = svc._verdict_view(
        _verdict(sampled_at=_stamp(STALE_AGE_S), reason="sustained cap breach")
    )
    fresh_reason = str(fresh.get("reason"))
    stale_reason = str(stale.get("reason"))

    # The RAW reason survives (the verdict's own reason is untouched —
    # the APPEND happens at the view).
    assert fresh_reason.startswith("sustained cap breach")
    assert stale_reason.startswith("sustained cap breach")

    # The FRESH shape / the STALE shape (regexes defined HERE).
    assert _FRESH_SHAPE_RE.search(fresh_reason), fresh_reason
    assert _STALE_SHAPE_RE.search(stale_reason), stale_reason

    # The number is the reading's OWN age (rebuilt from the formula).
    assert "37s ago" in fresh_reason
    assert "4210s ago" in stale_reason


# ── PIN (c) — a no-measurement verdict is UNKNOWN and STALE ────────────


def test_a_no_measurement_verdict_is_unknown_and_stale(engine):
    """NO measurement => the age is UNKNOWN and the reading is STALE
    (fail-closed: unknown never reads as current)."""
    svc = _service(engine)
    view = svc._verdict_view(
        _verdict(
            used_ratio=None,
            avail_bytes=None,
            sampled_at=None,
            reason="no measurement",
        )
    )
    assert view.get("measurement_age_s") is None
    assert view.get("measurement_stale") is True
    assert view.get("sampled_at") is None
    # The unknown age is SAID (never read as current).
    reason = str(view.get("reason"))
    assert _UNKNOWN_SHAPE_RE.search(reason), reason


# ── PIN (d) — the view is ADDITIVE ─────────────────────────────────────


def test_the_view_is_additive(engine):
    """Every key the view carried BEFORE is still present with the SAME
    value — nothing removed, nothing renamed.  The ONE mandated value
    change is ``reason``: it now carries the RENDER-TIME age fragment,
    and the RAW verdict reason survives as its prefix."""
    svc = _service(engine)
    verdict = _verdict(sampled_at=_stamp(FRESH_AGE_S))
    view = svc._verdict_view(verdict)
    expected = _pre_change_values(verdict)

    # NOTHING removed, nothing renamed (a SUBSET probe — the view may
    # carry MORE keys; another module adds keys to it).
    assert PRE_CHANGE_KEYS.issubset(set(view))
    # The NEW keys are there.
    assert NEW_KEYS.issubset(set(view))

    for key, value in expected.items():
        if key == "reason":
            assert str(view[key]).startswith(str(value)), key
            continue
        assert view[key] == value, key


# ── PIN (e) — the age is derived AT RENDER TIME ────────────────────────


def test_the_age_is_derived_at_render_time(engine):
    """The SAME stamp read at TWO different "now"s gives TWO different
    ages — the age is derived when the view is rendered, never baked
    into the verdict."""
    svc = _service(engine, now=NOW)
    verdict = _verdict(sampled_at=_stamp(FRESH_AGE_S))
    first = svc._verdict_view(verdict)
    svc._clock = lambda: NOW + 60.0
    second = svc._verdict_view(verdict)

    assert first.get("measurement_age_s") == pytest.approx(FRESH_AGE_S, abs=1.0)
    assert second.get("measurement_age_s") == pytest.approx(
        FRESH_AGE_S + 60.0, abs=1.0
    )
    assert first.get("measurement_age_s") != second.get("measurement_age_s")


# ── PIN (f) — the PUBLIC age helper rides the private parse ────────────


def test_the_public_age_helper_rides_the_private_parse():
    """``alerts.measurement_age_seconds`` is the PUBLIC form of the
    stamp parse — it REUSES the private parse (one parse, one answer),
    so the number a surface SHOWS and the age the alerter RENDERS are
    the same age.  Probed with ``getattr`` — never a module-level
    import of a symbol the pre-fix code lacks."""
    from daemon.services.disk_watchdog import alerts

    helper = getattr(alerts, "measurement_age_seconds", None)
    assert callable(helper), "alerts.measurement_age_seconds is missing"
    private = getattr(alerts, "_sample_age_seconds", None)
    assert callable(private), "the private parse is missing"

    # The numbers (rebuilt from the formula, never copied).
    assert helper(_stamp(FRESH_AGE_S), now_epoch=NOW) == pytest.approx(
        FRESH_AGE_S
    )
    assert helper(_stamp(STALE_AGE_S), now_epoch=NOW) == pytest.approx(
        STALE_AGE_S
    )
    # The UNKNOWN cases (no stamp, an unparseable stamp, a stamp from
    # the future) — never a guess.
    assert helper(None, now_epoch=NOW) is None
    assert helper("not-a-stamp", now_epoch=NOW) is None
    assert helper(_stamp(-60.0), now_epoch=NOW) is None

    # ONE PARSE, ONE ANSWER: the public helper returns exactly what the
    # private parse returns.
    for stamp in (
        _stamp(FRESH_AGE_S),
        _stamp(STALE_AGE_S),
        None,
        "not-a-stamp",
        _stamp(-60.0),
    ):
        assert helper(stamp, now_epoch=NOW) == private(stamp, NOW)

    # ONE TRUTH: the vocabulary helper keeps its ``(fragment, stale)``
    # shape and describes the SAME reading the number describes.
    derive = getattr(alerts, "derive_measurement_age", None)
    assert callable(derive), "alerts.derive_measurement_age is missing"
    outcome = derive(_stamp(FRESH_AGE_S), now_epoch=NOW, cfg=watchdog_config())
    assert isinstance(outcome, tuple) and len(outcome) == 2
    fragment, stale = outcome
    assert stale is False
    assert f"{FRESH_AGE_S:.0f}s ago" in str(fragment)
