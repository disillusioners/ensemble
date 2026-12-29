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

THE PINS ARE STRONG-RED (this file was rewritten for exactly that)
---------------------------------------------------------------------
This file used to import the vocabulary's age constants at MODULE level,
so on the pre-fix code it died at COLLECTION with an ImportError — a red
that says nothing about the behaviour.  Now:

* the vocabulary constants are imported TOLERANTLY (no module-level
  import can fail ⇒ a red here is always an ASSERTION).  They survive as
  the SECONDARY "the shared vocabulary agrees with what was rendered"
  check;
* every behavioural pin asserts the RENDERED SHAPE through the PUBLIC
  surface — the rendered commission, the human-alert body, the owner-tap
  board body — with a regex DEFINED IN THE TEST (never imported);
* the production SIGNATURES and the verdict's own FIELD LIST are
  PROBED, never asserted, so a surface that cannot carry the stamp yet
  fails on the ABSENT AGE (an assertion), never with a TypeError or an
  AttributeError.

The verdict view is read with SUBSET probes (``.get()``) only: another
leg adds keys to it, and a pin on the exact key set would be a pin on
the wrong thing.

HERMETIC: an in-memory SQLite engine (the shared fixture), no network,
no filesystem write, no live DB.  The clocks are FROZEN (the age is
derived at render time, so the pin needs a pinned "now").
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import actuation, human_alert, owner_tap
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
    ReclaimVerdict,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService, make_sample, watchdog_config


#: THE RENDERED SHAPES — DEFINED IN THE TEST (never imported).
#:
#: The pin is the SHAPE THE SURFACE RENDERS.  Importing the shape from
#: the module that renders it would make the pin a tautology (and, on
#: the pre-fix code, a collection error).
RE_AGE_FRESH = re.compile(r"\(sampled \d+s ago\)")
RE_AGE_STALE = re.compile(r"\(STALE — sampled \d+s ago\)")
RE_AGE_UNKNOWN = re.compile(r"\(STALE — sampled age unknown\)")

#: The vocabulary's own constants — imported TOLERANTLY.  They do not
#: exist on the pre-fix code, and a module-level ImportError would make
#: this whole file fail at COLLECTION (which pins the CONSTANT, not the
#: BEHAVIOUR).  They are the secondary "the shared vocabulary agrees
#: with the rendering" check only.
try:  # pragma: no cover — the except leg is the pre-fix code path
    from daemon.services.disk_watchdog.alerts import (
        AGE_FRAGMENT_FRESH,
        AGE_FRAGMENT_STALE,
        AGE_FRAGMENT_UNKNOWN,
    )
except ImportError:  # pragma: no cover — the pre-fix code path
    AGE_FRAGMENT_FRESH = None
    AGE_FRAGMENT_STALE = None
    AGE_FRAGMENT_UNKNOWN = None


#: The pinned "now" — a fixed epoch.  The age is derived at RENDER TIME
#: from the stamp, so every pin needs a pinned clock.
NOW = 1_800_000_000.0

#: The pinned ages (seconds).
FRESH_AGE_S = 37.0
STALE_AGE_S = 4210.0


def _call(fn, **kwargs):
    """Call ``fn`` with ``kwargs`` — dropping the ones it does NOT take.

    A pin must not die with a TypeError because a production helper's
    SIGNATURE grew a parameter: the signature is PROBED here, never
    asserted.  On the fixed code every argument is passed; on the
    pre-fix code the absent one is dropped and the BEHAVIOURAL
    assertion that follows is what fails (an ASSERTION, never an error).
    """
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):  # pragma: no cover — exotic callables
        return fn(**kwargs)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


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


class _VerdictProxy:
    """A verdict-shaped stand-in for the PRE-FIX code (no stamp field).

    It carries the SAME fields as ``ReclaimVerdict`` (the dataclass'
    own defaults included) and the SAME ``authorised`` rule, so the
    RENDERED result on the pre-fix code is the rendered result the
    fixed code produces — the pin measures the RENDERING, never the
    verdict's class.
    """

    def __init__(self, fields: dict, *, sampled_at):
        for name, value in fields.items():
            setattr(self, name, value)
        self.sampled_at = sampled_at

    @property
    def authorised(self) -> bool:
        """The evaluator's own rule (the dataclass' property)."""
        return bool(
            (
                self.sustained
                or self.critical
                or self.authorised_by == "operator-override"
                or self.work_due
            )
            and self.token
        )


def _verdict_carries_stamp() -> bool:
    """Does the verdict class carry the ``sampled_at`` field?

    Probed, never asserted: the verdict grew that field with the R3
    wave, and a pin must not die with a TypeError because of it.
    """
    return "sampled_at" in {
        f.name for f in dataclasses.fields(ReclaimVerdict)
    }


def _verdict(**overrides):
    """A MEASURED verdict (the historical shape) + a stamp override.

    The stamp rides the verdict as ``sampled_at``.  On the fixed code
    that is a real field of ``ReclaimVerdict``; on the pre-fix code the
    field does not exist, so the helper carries the verdict's own fields
    in a light proxy that ALSO carries the stamp.  Either way the
    renderers read the stamp the same way (``getattr(verdict,
    "sampled_at", None)``) — so the pin measures the RENDERED result,
    never the verdict's field list.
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
    if _verdict_carries_stamp():
        return ReclaimVerdict(**base)
    # The PRE-FIX shape: the dataclass has NO stamp field.  The proxy
    # carries the same fields (plus the dataclass' own defaults) AND
    # the stamp, so the RENDERED result is what the pin measures.
    stamp = base.get("sampled_at")
    base.pop("sampled_at", None)
    base.setdefault("authorised_by", "evaluator")
    base.setdefault("critical", False)
    base.setdefault("work_due", False)
    base.setdefault("samples_considered", ())
    return _VerdictProxy(base, sampled_at=stamp)


def _with_stamp(verdict, sampled_at):
    """A copy of ``verdict`` carrying ``sampled_at`` (or ``None``).

    ``dataclasses.replace`` refuses an unknown field, so on the pre-fix
    code the copy is built by hand — the verdict's own fields plus the
    stamp.  The dispatch leg reads the stamp through ``getattr``, so the
    pin measures the DISPATCHED METADATA either way.
    """
    if _verdict_carries_stamp():
        return replace(verdict, sampled_at=sampled_at)
    fields = {
        f.name: getattr(verdict, f.name)
        for f in dataclasses.fields(verdict)
    }
    return _VerdictProxy(fields, sampled_at=sampled_at)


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


def _no_age(rendered: str) -> str:
    """The failure message for a rendered surface with NO age fragment.

    The message SAYS THE FACT (the age is ABSENT from the rendered
    body) — a pin that dies with a bare "assert None" leaves the
    reader guessing which of the two shapes was missing.
    """
    return f"the rendered surface carries NO age fragment: {rendered!r}"


def _observed_line(text: str) -> str:
    """The ONE Observed line of a commission."""
    lines = [ln for ln in text.splitlines() if ln.startswith("Observed:")]
    assert len(lines) == 1, text
    return lines[0]


@pytest.fixture()
def frozen_clock(monkeypatch):
    """Freeze every renderer's clock (the age is derived at render time).

    ``raising=False`` on purpose: on the pre-fix code some renderers
    have no ``_now_epoch`` hook at all, and a monkeypatch that RAISES
    there would kill the test with an AttributeError instead of the
    pin's own assertion (the ABSENT age).
    """
    monkeypatch.setattr(actuation, "_now_epoch", lambda: NOW, raising=False)
    monkeypatch.setattr(
        human_alert, "_now_epoch", lambda: NOW, raising=False
    )
    monkeypatch.setattr(owner_tap, "_now_epoch", lambda: NOW, raising=False)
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

    assert RE_AGE_STALE.search(line), _no_age(line)
    # The literal shape is pinned here too (a wrong age or a missing
    # marker fails even if the shared constant were re-worded).
    assert "STALE" in line
    assert "4210s ago" in line
    # The shared vocabulary must AGREE with what was rendered
    # (secondary — the constant does not exist on the pre-fix code).
    if AGE_FRAGMENT_STALE is not None:
        assert AGE_FRAGMENT_STALE.format(age=STALE_AGE_S) in line


# ── PIN (b) — a FRESH verdict renders its age ──────────────────────────


def test_b_a_fresh_verdict_renders_its_age(engine, frozen_clock):
    """A reading inside the bound says how old it is — and it does NOT
    claim to be stale."""
    verdict = _verdict(sampled_at=_stamp(FRESH_AGE_S))
    act = _actuator(engine)

    line = _observed_line(
        act.build_commission(verdict, KIND_DISK_CLEANUP, reason="a sweep")
    )

    assert RE_AGE_FRESH.search(line), _no_age(line)
    assert "37s ago" in line
    assert "STALE" not in line
    if AGE_FRAGMENT_FRESH is not None:
        assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in line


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

    assert RE_AGE_UNKNOWN.search(line), _no_age(line)
    assert "age unknown" in line
    # The PRE-R3 shape (the reading with NO age beside it) is GONE.
    assert "(caution 100B)," not in line
    assert "(caution 100B) " in line
    if AGE_FRAGMENT_UNKNOWN is not None:
        assert AGE_FRAGMENT_UNKNOWN in line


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

    assert RE_AGE_UNKNOWN.search(line), _no_age(line)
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

    assert RE_AGE_UNKNOWN.search(content), _no_age(content)
    assert "93.0% used" in content
    assert "age unknown" in content


def test_c5_the_owner_tap_board_says_the_age_is_unknown_for_a_fieldless_verdict(
    engine, frozen_clock
):
    """The owner-tap board line says the age is UNKNOWN — it never prints
    a bare percentage that could be hours old."""
    verdict = _fieldless_verdict()

    body = _call(
        owner_tap._board_body,
        result={},
        verdict=verdict,
        cfg=watchdog_config(),
    )

    assert RE_AGE_UNKNOWN.search(body), _no_age(body)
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
        assert call.get("sampled_at") == stamp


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
    assert calls[0].get("sampled_at") is None


# ── PIN (e) — the human alert + the owner tap carry the age ───────────


def test_e_the_human_alert_line_carries_the_age(engine, frozen_clock):
    """The human-alert level line says how old the reading is."""
    service = _service_stub(engine)

    content = human_alert._build_content(
        service, _verdict(sampled_at=_stamp(FRESH_AGE_S)), {"dispatched": True}
    )

    assert RE_AGE_FRESH.search(content), _no_age(content)
    assert "37s ago" in content
    # The measured values are still there.
    assert "93.0% used" in content
    assert "1.0 GiB free" in content
    if AGE_FRAGMENT_FRESH is not None:
        assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in content


def test_e2_the_owner_tap_board_line_carries_the_age(engine, frozen_clock):
    """The owner-tap board line says how old the reading is."""
    body = _call(
        owner_tap._board_body,
        result={},
        verdict=_verdict(sampled_at=_stamp(FRESH_AGE_S)),
        cfg=watchdog_config(),
    )

    assert RE_AGE_FRESH.search(body), _no_age(body)
    assert "37s ago" in body
    assert "93.0% used" in body
    if AGE_FRAGMENT_FRESH is not None:
        assert AGE_FRAGMENT_FRESH.format(age=FRESH_AGE_S) in body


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
    body = _call(
        owner_tap._board_body,
        result={},
        verdict=verdict,
        cfg=watchdog_config(),
    )

    for rendered in (content, body):
        assert RE_AGE_STALE.search(rendered), _no_age(rendered)
        assert "STALE" in rendered
        assert "4210s ago" in rendered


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
        "(sampled 37s ago)",
    ):
        assert needle in line, needle
    assert RE_AGE_FRESH.search(line), _no_age(line)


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
    assert getattr(minted, "sampled_at", None) is not None

    result = await act.dispatch_reclaim_lane(minted)

    assert result.dispatched is True
    assert len(jobs.calls) == 1
    metadata = jobs.calls[0]["metadata"]["disk_watchdog"]
    assert metadata.get("sampled_at") == getattr(
        minted, "sampled_at", None
    )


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
    verdict = _with_stamp(minted, None)

    result = await act.dispatch_reclaim_lane(verdict)

    assert result.dispatched is True
    metadata = jobs.calls[0]["metadata"]["disk_watchdog"]
    assert metadata.get("sampled_at") is None
