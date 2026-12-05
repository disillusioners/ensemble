#!/usr/bin/env python3
"""VELOCITY / BAND MATH for the disk detector — PURE FUNCTIONS, NO I/O.

WHY THIS EXISTS
---------------
On 2026-12-05 the filesystem holding the project home fell from 71.15 GiB free
to 52.57 GiB free inside 34 minutes, peaking at 13.9 GiB/h — and the driver
ENDED before 90% was reached.  The EXISTING trigger is a LEVEL trigger
(``sustained_pct >= threshold``), so it never fired: a level trigger is
STRUCTURALLY BLIND to a burst that starts AND finishes between two samples.
A detector that only sees the level cannot see the burst that is the actual
hazard.

This module is the VELOCITY half of that fix.  It is deliberately PURE: it
performs no I/O, opens no database, deletes nothing, and reads no environment.
It takes samples and events as arguments and returns a verdict.  Everything
that touches the world lives in ``scripts/maintenance/disk_inflight_detector.py``.

THE THREE LAWS (a violation of any of them is a defect, not a style)
--------------------------------------------------------------------
1. **A BAND, NEVER A POINT.**  ``df`` sawtooths: the same event read over a
   short window looks like 7.63 GiB/h and read over a long window looks like
   1.26 GiB/h, and one 209-second window moved -143 KB net.  A single number
   presented as "the rate" is a guess wearing a decimal point.  Every rate
   this module produces is a ``low..high`` band, and the band ALWAYS travels
   with the WINDOW it was measured over and the SAMPLE COUNT it rests on.
2. **NO RATE FROM ONE INTERVAL.**  A rate computed from a single interval is
   FORBIDDEN: one interval is one df sawtooth tooth.  A rate needs at least
   ``VELOCITY_MIN_SUSTAINED_INTERVALS`` (2) adjacent intervals, and a window
   needs at least ``VELOCITY_MIN_SAMPLES`` (4) samples before ANY rate is
   quoted at all.  Below the floor the answer is ``None`` — unknown, never a
   guess.
3. **THE ACTION SELECTS ON BYTES.**  Percentages are a CEILING (a display
   convenience); the trigger threshold is derived in BYTES and the selection
   is made in BYTES.  A percentage is never quoted as a ratio.

POLLING CADENCE CONTRACT
------------------------
The detector runs on the house's hourly disk-threshold schedule.  That cadence
is a MEASUREMENT cadence, not a watch: the periodic check exists ONLY to
IMPROVE THE SYSTEM, it is NOT the mechanism.  The mechanism is the system's
own detector, which drives the action itself (the cleanup lane is dispatched
by the verdict, not by a human noticing a number).  Nothing here may become
another manual periodic-check pattern, and the skill must not depend on a
HUMAN WATCH: no human is required to notice anything, and no human is
required to run the check.  If the cadence is what makes this work, the
cadence is the wrong mechanism — the trigger has to fire from the samples the
detector already takes.

THE CONSTANTS (each with its rationale, because an unstated constant is a
number somebody will "fix" by accident)
------------------------------------------------
``VELOCITY_WINDOW_S`` (6 h)
    The span of samples a band may rest on.  Rationale: a 24 h window
    reports the DILUTION (the net average of a whole day of unrelated churn)
    and hides the event; a window shorter than the sampling cadence holds
    too few samples for a band.  6 h spans the burst AND the samples on both
    sides of it at an hourly cadence.
``VELOCITY_MIN_SAMPLES`` (4)
    The sample-count floor.  Rationale: 4 samples = 3 intervals, which is the
    smallest set that can hold BOTH a net average and a shorter sustained
    peak — a band needs two different windows to be a band.  With 3 samples
    the net and the peak are the same window and the "band" degenerates to a
    point.
``VELOCITY_MIN_SUSTAINED_INTERVALS`` (2)
    The interval floor for the PEAK leg.  Rationale: one interval is one
    sawtooth tooth; a rate that must hold across two intervals is a rate the
    filesystem actually sustained.
``VELOCITY_SAMPLING_CADENCE_S`` (1 h)
    The detector's own firing cadence (the hourly disk-threshold schedule).
    It is the reason the window is 6 h: 6 h holds up to 7 samples.
``VELOCITY_REFERENCE_PEAK_GIB_PER_H`` (13.9)
    The measured peak sustained depletion rate of the 2026-12-05 event that
    the level trigger missed.  It is the yardstick the trigger is derived
    from — NOT a live measurement, and never re-quoted as one.
``VELOCITY_TRIGGER_HEADROOM_FACTOR`` (0.5)
    The stated headroom.  The trigger fires at HALF the reference peak
    (6.95 GiB/h).  Rationale: the reference peak is the WORST burst observed
    so far, so a trigger pinned AT it would miss an equally large burst with
    a different sawtooth shape; and the level trigger (90%) is blind to a
    burst that ENDS below 90%.  Half the observed peak still sits far above
    the ~1.3 GiB/h net average of ordinary churn, so it does not fire on the
    sawtooth's own noise.
``VELOCITY_TRIGGER_HORIZON_S`` (6 h)
    The projection horizon: the fastest admissible sustained rate must reach
    the 90% threshold within this horizon for the projection leg to fire.

THE EVENT INPUTS (the event-driven half)
-----------------------------------------
A sampled rate is blind to a burst that starts AND finishes between samples;
that is exactly what the level trigger missed.  The system's own actors are
therefore an INPUT SURFACE: they report what they did, and the trigger
consumes those reports deterministically.  Four inputs are recognised:

``stage-tree-cut``
    A lane cut a new stage tree: ~1.16 GiB, and it happens on EVERY promote.
``run-residue``
    A run completed leaving residue: ~9.5-10 GiB that stays forever (the
    ari-room harness runner contains NO cleanup code at all — no rm, no
    rmtree, no unlink, no trap, no driver, no manifest).
``test-leak``
    A test leaking faster than the recency floor: ~0.4 GiB/h
    (tests/unit/test_instance_read_shakedown_defects.py:777 uses
    tempfile.mkdtemp with NO teardown).  The 48 h recency floor OUTRUNS the
    leak, so the floor NEVER clears it — a leak is a RATE, not a residue.
``stage-tree-superseded``
    A stage tree superseded by a successful promote: reclaimable bytes
    RETURNED, so it REDUCES the consumption.

An unknown event kind is EXCLUDED, never coerced into a known kind.  An event
observed at or before the newest PERSISTED free-bytes sample is SUPERSEDED
(an earlier run has already counted it) and an event older than the
analysis window is SUPERSEDED too — the two rules that keep the event
channel idempotent and bounded.

READ-ONLY BY CONSTRUCTION: this module deletes nothing, proposes no
deletion, and touches no path.  It is an instrument.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "CADENCE_CONTRACT",
    "DiskEvent",
    "EventContribution",
    "GIB",
    "KNOWN_EVENT_KINDS",
    "ProjectionBand",
    "RateBand",
    "Sample",
    "VELOCITY_CONTRACT_VERSION",
    "VELOCITY_EVENT_DEFAULTS",
    "VELOCITY_MIN_SAMPLES",
    "VELOCITY_MIN_SUSTAINED_INTERVALS",
    "VELOCITY_REFERENCE_PEAK_GIB_PER_H",
    "VELOCITY_SAMPLING_CADENCE_S",
    "VELOCITY_TRIGGER_BYTES",
    "VELOCITY_TRIGGER_HEADROOM_FACTOR",
    "VELOCITY_TRIGGER_HORIZON_S",
    "VELOCITY_TRIGGER_RATE_GIB_PER_H",
    "VELOCITY_WINDOW_S",
    "VelocityVerdict",
    "bytes_to_threshold",
    "compute_rate_band",
    "evaluate_velocity",
    "parse_event",
    "parse_events",
    "parse_sample",
    "parse_samples",
    "project_to_threshold",
    "window_samples",
]

#: The contract version.  The detector refuses a sibling module whose
#: version differs, so a stale installed copy can never be silently mixed
#: with a newer detector.
VELOCITY_CONTRACT_VERSION = "disk-velocity/v1"

#: 1 GiB in bytes (the unit every rate is computed in).
GIB = 1024 ** 3

# ─────────────────────────────────────────────────────────────────────────────
# The named constants (rationale in the module docstring)
# ─────────────────────────────────────────────────────────────────────────────

#: The WINDOW a band may rest on (6 h).  See the docstring.
VELOCITY_WINDOW_S = 6 * 3600
#: The SAMPLE-COUNT FLOOR (4 samples = 3 intervals).
VELOCITY_MIN_SAMPLES = 4
#: The INTERVAL FLOOR for the peak leg (2 adjacent intervals).
VELOCITY_MIN_SUSTAINED_INTERVALS = 2
#: The detector's own firing cadence (hourly).
VELOCITY_SAMPLING_CADENCE_S = 3600
#: The measured reference peak (2026-12-05) the trigger is derived from.
VELOCITY_REFERENCE_PEAK_GIB_PER_H = 13.9
#: The stated headroom: the trigger fires at half the reference peak.
VELOCITY_TRIGGER_HEADROOM_FACTOR = 0.5
#: The derived trigger RATE (6.95 GiB/h).
VELOCITY_TRIGGER_RATE_GIB_PER_H = (
    VELOCITY_REFERENCE_PEAK_GIB_PER_H * VELOCITY_TRIGGER_HEADROOM_FACTOR
)
#: The derived trigger BYTES: one hour at the trigger rate.
VELOCITY_TRIGGER_BYTES = int(VELOCITY_TRIGGER_RATE_GIB_PER_H * GIB)
#: The projection horizon (6 h).
VELOCITY_TRIGGER_HORIZON_S = 6 * 3600

#: The cadence contract, stated ONCE so the docstring and the emitted output
#: cannot drift apart.
CADENCE_CONTRACT = (
    "the periodic check IMPROVES the system; it is NOT the mechanism — the "
    "system's own detector drives the action. The cadence is a MEASUREMENT "
    "cadence, not a human watch: no human is required to notice anything and "
    "no human is required to run the check."
)

# ─────────────────────────────────────────────────────────────────────────────
# The event inputs
# ─────────────────────────────────────────────────────────────────────────────

EVENT_KIND_STAGE_TREE_CUT = "stage-tree-cut"
EVENT_KIND_RUN_RESIDUE = "run-residue"
EVENT_KIND_TEST_LEAK = "test-leak"
EVENT_KIND_STAGE_TREE_SUPERSEDED = "stage-tree-superseded"

#: Every recognised event kind.  Anything else is EXCLUDED, never coerced.
KNOWN_EVENT_KINDS = (
    EVENT_KIND_STAGE_TREE_CUT,
    EVENT_KIND_RUN_RESIDUE,
    EVENT_KIND_TEST_LEAK,
    EVENT_KIND_STAGE_TREE_SUPERSEDED,
)

#: The DEFAULT byte cost / rate of each event kind, used when the record
#: does not state one.  The numbers are the measured ones from the brief:
#:   stage-tree-cut        ~1.16 GiB (EVERY promote)
#:   run-residue           ~9.5-10 GiB that stays forever
#:   stage-tree-superseded the same tree, but RECLAIMABLE (negative)
#:   test-leak             ~0.4 GiB/h (the recency floor never clears it)
VELOCITY_EVENT_DEFAULTS: dict[str, dict[str, float]] = {
    EVENT_KIND_STAGE_TREE_CUT: {"bytes_total": 1.16 * GIB},
    EVENT_KIND_RUN_RESIDUE: {"bytes_total": 10.0 * GIB},
    EVENT_KIND_TEST_LEAK: {"bytes_per_hour": 0.4 * GIB},
    EVENT_KIND_STAGE_TREE_SUPERSEDED: {"bytes_total": -1.16 * GIB},
}

#: The event kinds that CONSUME free bytes (one-shot) and the kind that
#: RETURNS them.  The leak is neither: it is a rate.
_EVENT_CONSUMES = (EVENT_KIND_STAGE_TREE_CUT, EVENT_KIND_RUN_RESIDUE)
_EVENT_RECLAIMS = (EVENT_KIND_STAGE_TREE_SUPERSEDED,)


# ─────────────────────────────────────────────────────────────────────────────
# Samples
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Sample:
    """ONE free-bytes sample, carrying the sample's OWN timestamp.

    ``free_bytes`` is the filesystem's AVAILABLE bytes (statvfs ``f_bavail``),
    in BYTES — never a percentage.  ``sampled_at`` is the instant the sample
    was taken; a byte count is always cited with its own timestamp, never
    with a human-readable "last read" label.
    """

    sampled_at: datetime
    free_bytes: int
    disk_pct: float | None = None


def _parse_iso(value: Any) -> datetime | None:
    """Parse an ISO-8601 instant into an aware UTC datetime (or None)."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_sample(raw: Mapping[str, Any]) -> Sample | None:
    """Build a :class:`Sample` from a state record, or None when unusable.

    A record without a usable timestamp or without a free-bytes count is
    NOT evidence and is dropped (never guessed at).
    """
    if not isinstance(raw, Mapping):
        return None
    sampled_at = _parse_iso(raw.get("sampled_at"))
    if sampled_at is None:
        return None
    raw_free = raw.get("free_bytes")
    if raw_free is None:
        return None
    try:
        free_bytes = int(raw_free)
    except (TypeError, ValueError):
        return None
    if free_bytes < 0:
        return None
    raw_pct = raw.get("disk_pct")
    disk_pct: float | None
    try:
        disk_pct = None if raw_pct is None else float(raw_pct)
    except (TypeError, ValueError):
        disk_pct = None
    return Sample(sampled_at=sampled_at, free_bytes=free_bytes, disk_pct=disk_pct)


def parse_samples(raw_rows: Iterable[Any]) -> list[Sample]:
    """Parse a list of state records into samples, oldest first.

    Unusable records are dropped silently HERE; the caller reports the count
    it actually used, so a dropped record can never masquerade as evidence.
    """
    out: list[Sample] = []
    for raw in raw_rows or ():
        sample = parse_sample(raw)
        if sample is not None:
            out.append(sample)
    out.sort(key=lambda item: item.sampled_at)
    return out


def window_samples(
    samples: Sequence[Sample],
    *,
    window_s: int = VELOCITY_WINDOW_S,
) -> list[Sample]:
    """The samples that fall inside the WINDOW, oldest first.

    The window is anchored on the NEWEST sample (not on "now"), so the
    result does not depend on the clock the caller happens to hold: the
    newest sample IS the most recent evidence, whatever its age.
    """
    ordered = sorted(samples, key=lambda item: item.sampled_at)
    if not ordered:
        return []
    newest = ordered[-1].sampled_at
    keep = [
        item for item in ordered
        if (newest - item.sampled_at).total_seconds() <= window_s
    ]
    return keep


# ─────────────────────────────────────────────────────────────────────────────
# The band
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RateBand:
    """A RATE BAND: ``low..high``, never a point.

    ``low_bytes_per_hour`` is the NET average over the whole window (the
    conservative end — the dilution df gives you when you ask over a long
    span).  ``high_bytes_per_hour`` is the PEAK SUSTAINED rate: the fastest
    depletion that held across at least
    :data:`VELOCITY_MIN_SUSTAINED_INTERVALS` adjacent intervals (the end a
    single-interval quote would have given, minus the tooth that makes it
    noise).  The two ends are different WINDOWS over the same samples —
    that difference IS the sawtooth, and reporting only one of them is the
    defect this band exists to close.
    """

    low_bytes_per_hour: float
    high_bytes_per_hour: float
    window_s: float
    sample_count: int
    interval_count: int
    net_bytes: int
    net_bytes_per_hour: float
    peak_bytes_per_hour: float
    peak_window_s: float
    peak_sample_span: tuple[int, int]

    @property
    def is_point(self) -> bool:
        """True when the band collapsed to a point (a DEFECT, not a result)."""
        return self.high_bytes_per_hour <= self.low_bytes_per_hour

    def as_dict(self) -> dict[str, Any]:
        """The machine-readable form.  The window and the sample count travel
        with every band — a rate without them is not a claim."""
        return {
            "low_bytes_per_hour": round(self.low_bytes_per_hour, 3),
            "high_bytes_per_hour": round(self.high_bytes_per_hour, 3),
            "low_gib_per_hour": round(self.low_bytes_per_hour / GIB, 4),
            "high_gib_per_hour": round(self.high_bytes_per_hour / GIB, 4),
            "window_s": self.window_s,
            "window_hours": round(self.window_s / 3600.0, 3),
            "sample_count": self.sample_count,
            "interval_count": self.interval_count,
            "net_bytes": self.net_bytes,
            "net_gib_per_hour": round(self.net_bytes_per_hour / GIB, 4),
            "peak_gib_per_hour": round(self.peak_bytes_per_hour / GIB, 4),
            "peak_window_s": self.peak_window_s,
            "peak_sample_span": list(self.peak_sample_span),
            "is_point": self.is_point,
        }


def compute_rate_band(
    samples: Sequence[Sample],
    *,
    window_s: int = VELOCITY_WINDOW_S,
    min_samples: int = VELOCITY_MIN_SAMPLES,
    min_sustained_intervals: int = VELOCITY_MIN_SUSTAINED_INTERVALS,
) -> RateBand | None:
    """The RATE BAND over the window, or ``None`` when the floor is not met.

    ``None`` is the honest answer when the window does not yet hold
    ``min_samples`` samples: the rate is UNKNOWN, and an unknown rate is
    never replaced by a guess.
    """
    windowed = window_samples(samples, window_s=window_s)
    if len(windowed) < max(2, min_samples):
        return None
    intervals = len(windowed) - 1
    if intervals < min_sustained_intervals:
        return None

    peak_rate: float | None = None
    peak_span: tuple[int, int] = (0, len(windowed) - 1)
    peak_window_s = 0.0
    for first in range(len(windowed)):
        for last in range(first + min_sustained_intervals, len(windowed)):
            span_s = (windowed[last].sampled_at - windowed[first].sampled_at).total_seconds()
            if span_s <= 0:
                continue
            drop = windowed[first].free_bytes - windowed[last].free_bytes
            rate = drop / span_s * 3600.0
            if peak_rate is None or rate > peak_rate:
                peak_rate = rate
                peak_span = (first, last)
                peak_window_s = span_s

    total_s = (windowed[-1].sampled_at - windowed[0].sampled_at).total_seconds()
    if total_s <= 0:
        return None
    net_bytes = windowed[0].free_bytes - windowed[-1].free_bytes
    net_rate = net_bytes / total_s * 3600.0

    low = max(0.0, net_rate)
    high = max(0.0, peak_rate if peak_rate is not None else 0.0)
    if high < low:
        high = low
    return RateBand(
        low_bytes_per_hour=low,
        high_bytes_per_hour=high,
        window_s=float(window_s),
        sample_count=len(windowed),
        interval_count=intervals,
        net_bytes=net_bytes,
        net_bytes_per_hour=net_rate,
        peak_bytes_per_hour=peak_rate if peak_rate is not None else 0.0,
        peak_window_s=peak_window_s,
        peak_sample_span=peak_span,
    )


# ─────────────────────────────────────────────────────────────────────────────
# The projection to the threshold (a band, too)
# ─────────────────────────────────────────────────────────────────────────────

def bytes_to_threshold(
    used_bytes: int | None,
    free_bytes: int | None,
    threshold_pct: float,
) -> int | None:
    """The BYTES that must still be consumed to reach ``threshold_pct``.

    The detector's percentage is ``100 * used / (used + avail)`` (statvfs
    semantics), so at the threshold ``avail' = used * (1/t - 1)``.  The
    selection is made in BYTES; the percentage is only the ceiling.
    """
    if used_bytes is None or free_bytes is None:
        return None
    if threshold_pct <= 0 or threshold_pct >= 100:
        return None
    # ``threshold_pct`` is a PERCENTAGE (90.0); the metric is a fraction.
    fraction = threshold_pct / 100.0
    avail_at_threshold = used_bytes * ((1.0 / fraction) - 1.0)
    remaining = int(free_bytes - avail_at_threshold)
    return remaining if remaining > 0 else 0


@dataclass(frozen=True)
class ProjectionBand:
    """The PROJECTED time-to-threshold, as a BAND.

    ``low_s`` is the soonest the threshold can be reached (at the fastest
    admissible sustained rate) and ``high_s`` the latest (at the net rate).
    A single projected instant would be a point estimate dressed as a
    forecast.
    """

    bytes_to_threshold: int
    threshold_pct: float
    low_s: float | None
    high_s: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "bytes_to_threshold": self.bytes_to_threshold,
            "threshold_pct": self.threshold_pct,
            "low_s": None if self.low_s is None else round(self.low_s, 1),
            "high_s": None if self.high_s is None else round(self.high_s, 1),
            "low_hours": None if self.low_s is None else round(self.low_s / 3600.0, 3),
            "high_hours": None if self.high_s is None else round(self.high_s / 3600.0, 3),
            "is_point": (
                self.low_s is not None and self.high_s is not None
                and self.high_s <= self.low_s
            ),
        }


def project_to_threshold(
    band: RateBand | None,
    *,
    bytes_to_threshold_bytes: int | None,
    threshold_pct: float,
) -> ProjectionBand | None:
    """Project the band to the threshold — as a band, or None without a band."""
    if band is None or bytes_to_threshold_bytes is None:
        return None
    remaining = max(0, int(bytes_to_threshold_bytes))
    low_s: float | None = None
    high_s: float | None = None
    if band.high_bytes_per_hour > 0:
        low_s = remaining / band.high_bytes_per_hour * 3600.0
    if band.low_bytes_per_hour > 0:
        high_s = remaining / band.low_bytes_per_hour * 3600.0
    if low_s is None and high_s is None:
        return None
    if low_s is not None and high_s is not None and high_s < low_s:
        low_s, high_s = high_s, low_s
    return ProjectionBand(
        bytes_to_threshold=remaining,
        threshold_pct=threshold_pct,
        low_s=low_s,
        high_s=high_s,
    )


# ─────────────────────────────────────────────────────────────────────────────
# The event inputs
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DiskEvent:
    """ONE event input: something the system's own actors did to the disk.

    ``bytes_total`` is a ONE-SHOT consumption (or, negative, a reclamation).
    ``bytes_per_hour`` is a CONTINUOUS consumption (a leak).  ``observed_at``
    is the event's own timestamp and is what decides whether the event is
    still NEW evidence or already carried by a sample.
    """

    kind: str
    bytes_total: int = 0
    bytes_per_hour: float = 0.0
    observed_at: datetime | None = None
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "bytes_total": self.bytes_total,
            "bytes_per_hour": round(self.bytes_per_hour, 3),
            "observed_at": None if self.observed_at is None else self.observed_at.isoformat(),
            "detail": self.detail,
        }


def parse_event(raw: Any) -> tuple[DiskEvent | None, str | None]:
    """Parse one event record.  Returns ``(event, warning)``.

    An UNKNOWN kind is EXCLUDED (never coerced into a known kind) and the
    warning names the record.  A record whose kind is missing is excluded
    the same way.
    """
    if not isinstance(raw, Mapping):
        return None, "event record is not an object -> EXCLUDED"
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in KNOWN_EVENT_KINDS:
        return None, f"event kind {kind!r} is not a known disk event -> EXCLUDED"
    defaults = VELOCITY_EVENT_DEFAULTS.get(kind, {})

    raw_bytes = raw.get("bytes_total")
    if raw_bytes is None:
        bytes_total = int(defaults.get("bytes_total", 0))
    else:
        try:
            bytes_total = int(raw_bytes)
        except (TypeError, ValueError):
            return None, f"event {kind!r} has an unreadable bytes_total -> EXCLUDED"

    raw_rate = raw.get("bytes_per_hour")
    if raw_rate is None:
        bytes_per_hour = float(defaults.get("bytes_per_hour", 0.0))
    else:
        try:
            bytes_per_hour = float(raw_rate)
        except (TypeError, ValueError):
            return None, f"event {kind!r} has an unreadable bytes_per_hour -> EXCLUDED"

    observed_at = _parse_iso(raw.get("observed_at"))
    detail = raw.get("detail")
    return DiskEvent(
        kind=kind,
        bytes_total=bytes_total,
        bytes_per_hour=bytes_per_hour,
        observed_at=observed_at,
        detail="" if detail is None else str(detail),
    ), None


def parse_events(raw: Any) -> tuple[list[DiskEvent], list[str]]:
    """Parse a whole event file body into events + warnings.

    Accepts either ``{"events": [...]}`` or a bare list.  Unknown kinds are
    EXCLUDED and reported; they are never coerced.
    """
    rows: Any = raw
    if isinstance(raw, Mapping):
        rows = raw.get("events", [])
    if not isinstance(rows, (list, tuple)):
        return [], ["the event file does not carry an event list -> IGNORED"]
    events: list[DiskEvent] = []
    warnings: list[str] = []
    for entry in rows:
        event, warning = parse_event(entry)
        if event is not None:
            events.append(event)
        elif warning:
            warnings.append(warning)
    return events, warnings


@dataclass(frozen=True)
class EventContribution:
    """The DETERMINISTIC contribution of the event inputs to the trigger.

    ``consumed_bytes`` and ``reclaimed_bytes`` are the one-shot effects;
    ``rate_bytes_per_hour`` is the continuous effect (a leak).  ``applied``
    and ``superseded`` name the records on both sides of the line, so an
    operator can see WHICH events counted and WHICH the samples already
    carry.
    """

    applied: tuple[dict[str, Any], ...]
    superseded: tuple[dict[str, Any], ...]
    consumed_bytes: int
    reclaimed_bytes: int
    rate_bytes_per_hour: float

    @property
    def net_bytes(self) -> int:
        return self.consumed_bytes - self.reclaimed_bytes

    def as_dict(self) -> dict[str, Any]:
        return {
            "count": len(self.applied) + len(self.superseded),
            "applied_count": len(self.applied),
            "superseded_count": len(self.superseded),
            "consumed_bytes": self.consumed_bytes,
            "reclaimed_bytes": self.reclaimed_bytes,
            "net_bytes": self.net_bytes,
            "rate_bytes_per_hour": round(self.rate_bytes_per_hour, 3),
            "rate_gib_per_hour": round(self.rate_bytes_per_hour / GIB, 4),
            "applied": list(self.applied),
            "superseded": list(self.superseded),
        }


def event_contribution(
    events: Sequence[DiskEvent],
    *,
    after: datetime | None = None,
    now: datetime | None = None,
    window_s: int = VELOCITY_WINDOW_S,
) -> EventContribution:
    """Fold the event inputs into their deterministic contribution.

    THE EVENT LINE: an event is counted when it was observed AFTER the
    newest PERSISTED free-bytes sample (``after``) — that is, after the
    previous run's measurement, so the previous run has not already counted
    it.  An event observed at or before that line is SUPERSEDED: it has
    been counted once already, and counting it again would make the trigger
    fire on the same report for ever.

    THE WINDOW: an event observed before ``now - window_s`` is SUPERSEDED
    too — it is outside the analysis window, and an event file that
    accumulates for ever must not keep a stale report alive.

    With no persisted sample at all (``after`` is None) every event INSIDE
    the window counts: there is no earlier run that could have counted it,
    and an event nobody has seen is evidence, not noise.
    """
    applied: list[dict[str, Any]] = []
    superseded: list[dict[str, Any]] = []
    consumed = 0
    reclaimed = 0
    rate = 0.0
    for event in events:
        record = event.as_dict()
        if (
            now is not None
            and event.observed_at is not None
            and (now - event.observed_at).total_seconds() > window_s
        ):
            record["reason"] = "outside the analysis window -> SUPERSEDED"
            superseded.append(record)
            continue
        if (
            after is not None
            and event.observed_at is not None
            and event.observed_at <= after
        ):
            record["reason"] = "already counted by an earlier run -> SUPERSEDED"
            superseded.append(record)
            continue
        if event.kind in _EVENT_RECLAIMS:
            reclaimed += abs(event.bytes_total)
        elif event.kind in _EVENT_CONSUMES:
            consumed += abs(event.bytes_total)
        else:
            rate += abs(event.bytes_per_hour)
        record["reason"] = "counted"
        applied.append(record)
    return EventContribution(
        applied=tuple(applied),
        superseded=tuple(superseded),
        consumed_bytes=consumed,
        reclaimed_bytes=reclaimed,
        rate_bytes_per_hour=rate,
    )


# ─────────────────────────────────────────────────────────────────────────────
# The verdict
# ─────────────────────────────────────────────────────────────────────────────

TRIGGER_REASON_RATE_FLOOR = "rate_floor"
TRIGGER_REASON_PROJECTION_HORIZON = "projection_horizon"
TRIGGER_REASON_EVENT_BYTES_FLOOR = "event_bytes_floor"

STATUS_MEASURED = "measured"
STATUS_INSUFFICIENT_SAMPLES = "insufficient_samples"
STATUS_NO_SAMPLES = "no_free_byte_samples"


@dataclass(frozen=True)
class VelocityVerdict:
    """The VELOCITY verdict: a band, a projection, a trigger, and the
    evidence (window + sample count) that both rest on."""

    status: str
    band: RateBand | None
    projection: ProjectionBand | None
    trigger_fired: bool
    trigger_reasons: tuple[str, ...]
    events: EventContribution
    window_s: int
    min_samples: int
    min_sustained_intervals: int
    sample_count: int
    sampling_cadence_s: int
    threshold_pct: float
    trigger_rate_bytes_per_hour: float
    trigger_bytes: int
    horizon_s: int
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """The machine-readable form.  The window and the sample count are
        ALWAYS present — a rate without them is not a claim."""
        return {
            "status": self.status,
            "band": None if self.band is None else self.band.as_dict(),
            "projection": None if self.projection is None else self.projection.as_dict(),
            "trigger": {
                "fired": self.trigger_fired,
                "reasons": list(self.trigger_reasons),
                "trigger_rate_bytes_per_hour": round(self.trigger_rate_bytes_per_hour, 3),
                "trigger_rate_gib_per_hour": round(self.trigger_rate_bytes_per_hour / GIB, 4),
                "trigger_bytes": self.trigger_bytes,
                "horizon_s": self.horizon_s,
                "threshold_pct": self.threshold_pct,
            },
            "events": self.events.as_dict(),
            "window_s": self.window_s,
            "window_hours": round(self.window_s / 3600.0, 3),
            "min_samples_required": self.min_samples,
            "min_sustained_intervals": self.min_sustained_intervals,
            "sample_count": self.sample_count,
            "sampling_cadence_s": self.sampling_cadence_s,
            "sampling_interval_hours": round(self.sampling_cadence_s / 3600.0, 3),
            "cadence_contract": CADENCE_CONTRACT,
            "human_watch_required": False,
            "notes": list(self.notes),
        }


def evaluate_velocity(
    *,
    samples: Sequence[Sample],
    events: Sequence[DiskEvent] = (),
    event_boundary: datetime | None = None,
    used_bytes: int | None = None,
    free_bytes: int | None = None,
    threshold_pct: float = 90.0,
    window_s: int = VELOCITY_WINDOW_S,
    min_samples: int = VELOCITY_MIN_SAMPLES,
    min_sustained_intervals: int = VELOCITY_MIN_SUSTAINED_INTERVALS,
    trigger_rate_bytes_per_hour: float | None = None,
    trigger_bytes: int | None = None,
    horizon_s: int = VELOCITY_TRIGGER_HORIZON_S,
    sampling_cadence_s: int = VELOCITY_SAMPLING_CADENCE_S,
    now: datetime | None = None,
) -> VelocityVerdict:
    """The whole velocity verdict, from samples + events.  PURE.

    The trigger has THREE legs, each derived from the measured evidence:

    * ``rate_floor`` — the effective sustained rate (the measured band plus
      the continuous event contributions) has reached the trigger rate.
    * ``projection_horizon`` — at the fastest admissible sustained rate the
      90% threshold is reached within the horizon.
    * ``event_bytes_floor`` — the events consumed enough bytes on their own.

    Any ONE of them fires the trigger.  A leg that cannot be evaluated
    (no band, no projection) simply does not fire; it is never assumed.
    """
    if trigger_rate_bytes_per_hour is None:
        trigger_rate_bytes_per_hour = VELOCITY_TRIGGER_RATE_GIB_PER_H * GIB
    if trigger_bytes is None:
        trigger_bytes = VELOCITY_TRIGGER_BYTES

    windowed = window_samples(samples, window_s=window_s)
    band = compute_rate_band(
        windowed,
        window_s=window_s,
        min_samples=min_samples,
        min_sustained_intervals=min_sustained_intervals,
    )

    # THE EVENT LINE is the newest PERSISTED sample (the previous run's
    # measurement) — NOT this run's sample: an event reported after the
    # previous run has not been counted yet, and a rate/level trigger is
    # blind to a STEP (a residue) and to a burst that was released before
    # the next sample.
    contribution = event_contribution(
        events, after=event_boundary, now=now, window_s=window_s
    )

    # The continuous event contribution rides ON TOP of the measured band:
    # a leak that started after the newest sample cannot be inside it.
    effective_band = band
    if band is not None and contribution.rate_bytes_per_hour:
        effective_band = RateBand(
            low_bytes_per_hour=band.low_bytes_per_hour + contribution.rate_bytes_per_hour,
            high_bytes_per_hour=band.high_bytes_per_hour + contribution.rate_bytes_per_hour,
            window_s=band.window_s,
            sample_count=band.sample_count,
            interval_count=band.interval_count,
            net_bytes=band.net_bytes,
            net_bytes_per_hour=band.net_bytes_per_hour,
            peak_bytes_per_hour=band.peak_bytes_per_hour,
            peak_window_s=band.peak_window_s,
            peak_sample_span=band.peak_sample_span,
        )

    if free_bytes is None and windowed:
        free_bytes = windowed[-1].free_bytes
    remaining = bytes_to_threshold(used_bytes, free_bytes, threshold_pct)
    projection = project_to_threshold(
        effective_band,
        bytes_to_threshold_bytes=remaining,
        threshold_pct=threshold_pct,
    )

    reasons: list[str] = []
    if effective_band is not None and effective_band.high_bytes_per_hour >= trigger_rate_bytes_per_hour:
        reasons.append(TRIGGER_REASON_RATE_FLOOR)
    if projection is not None and projection.low_s is not None and projection.low_s <= horizon_s:
        reasons.append(TRIGGER_REASON_PROJECTION_HORIZON)
    if contribution.net_bytes >= trigger_bytes:
        reasons.append(TRIGGER_REASON_EVENT_BYTES_FLOOR)

    if band is None:
        status = STATUS_NO_SAMPLES if not windowed else STATUS_INSUFFICIENT_SAMPLES
    else:
        status = STATUS_MEASURED

    notes: list[str] = []
    if band is None:
        notes.append(
            "no rate band: the window does not yet hold "
            f"{min_samples} free-bytes samples (it holds {len(windowed)}) — the rate is "
            "UNKNOWN, not zero"
        )
    if contribution.rate_bytes_per_hour:
        notes.append(
            "the effective band includes "
            f"{round(contribution.rate_bytes_per_hour / GIB, 4)} GiB/h of continuous "
            "event contribution (a leak the recency floor never clears)"
        )

    return VelocityVerdict(
        status=status,
        band=effective_band,
        projection=projection,
        trigger_fired=bool(reasons),
        trigger_reasons=tuple(reasons),
        events=contribution,
        window_s=window_s,
        min_samples=min_samples,
        min_sustained_intervals=min_sustained_intervals,
        sample_count=len(windowed),
        sampling_cadence_s=sampling_cadence_s,
        threshold_pct=threshold_pct,
        trigger_rate_bytes_per_hour=trigger_rate_bytes_per_hour,
        trigger_bytes=trigger_bytes,
        horizon_s=horizon_s,
        notes=tuple(notes),
    )
