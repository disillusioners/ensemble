"""The sampler's DEAD ``else 0.0`` branch is GONE — the ratio is UNCONDITIONAL.

THE FINDING THIS FILE PINS
---------------------------
``statvfs_sample`` computed the ratio as::

    used_ratio = used_bytes / size_bytes if size_bytes > 0 else 0.0

The three guards IMMEDIATELY above it already fail loud — ``f_frsize
<= 0`` raises, ``f_blocks <= 0`` raises, ``size_bytes <= 0`` raises
(all three the SAME typed ``DegenerateStatvfsError``) — so by the time
the ratio is computed ``size_bytes > 0`` is GUARANTEED and the
``else 0.0`` arm was UNREACHABLE.

That is exactly why the dead arm is not harmless: the day somebody
makes it live (a guard is reordered, a guard is deleted, a new caller
bypasses the guards), the sampler answers a DEGENERATE geometry with
``used_ratio = 0.0`` — and the notice LOOKS HEALTHY.  The watchdog is
blind again while the operator sees a perfect volume.  The house rule
``watchdog-01-zero-sample-is-no-sample`` says a 0.0000 pair is an EMPTY
read, NEVER a healthy volume; the dead arm was a dormant copy of the
very failure the guards exist to prevent.

THE CONTRACT pinned here
------------------------
* (a) a degenerate statvfs STILL raises the typed
      ``DegenerateStatvfsError`` and NEVER returns a ``Sample`` — three
      geometries (f_frsize=0, f_blocks=0, zero-size);
* (b) the DEAD BRANCH IS GONE — a SOURCE-LITERAL pin: the string
      ``else 0.0`` appears NOWHERE in ``sampler.py`` and the ratio
      assignment IS the unconditional ``used_ratio = used_bytes /
      size_bytes``.  This pin goes RED if anybody re-introduces the
      forbidden shape — that is its PURPOSE;
* (c) the healthy math is UNCHANGED — the expectation is REBUILT from
      the historical FORMULA (never copied from today's output);
* (d) the tick still CONTAINS the raise through its EXISTING error
      path: ``tick()`` returns ``None``, ``_last_error`` is non-empty,
      the ring stays EMPTY and NO exception escapes.

The REAL host disk is NEVER consulted here (the autouse refusal
fixture below) — every reading is a stand-in.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from daemon.services.disk_watchdog import sampler as sampler_module
from daemon.services.disk_watchdog.sampler import (
    DegenerateStatvfsError,
    DiskSampler,
    Sample,
    statvfs_sample,
)

#: The source file under test — resolved from the IMPORTED module, so
#: the literal pin always reads the file the suite actually runs
#: against (never a stale copy, never another worktree's file).
SAMPLER_SOURCE_PATH = Path(sampler_module.__file__).resolve()
SAMPLER_SOURCE = SAMPLER_SOURCE_PATH.read_text(encoding="utf-8")

#: The source of the ratio computation itself (the function under test).
STATVFS_SAMPLE_SOURCE = inspect.getsource(sampler_module.statvfs_sample)

#: The FORBIDDEN literal — the dead arm's shape.  It must not appear
#: anywhere in ``sampler.py`` (not in code, not in a comment).
FORBIDDEN_LITERAL = "else 0.0"

#: The FORBIDDEN conditional shape, spelled out — a re-introduction
#: that hides the arm behind another spelling still trips the pin.
FORBIDDEN_SHAPE = "used_bytes / size_bytes if size_bytes > 0"

#: The REQUIRED assignment — the unconditional ratio.
REQUIRED_ASSIGNMENT = "used_ratio = used_bytes / size_bytes"

#: A fixed stamp — the clock is injected so the assertion never reads
#: a wall-clock literal (the sibling-drift hazard: a fixture stamped
#: with a frozen literal goes stale and reads as a drift).
FIXED_TS = "2026-12-29T00:00:00"


class _StatvfsResult:
    """A statvfs RESULT stand-in — the fields the sampler reads."""

    def __init__(self, **fields: int) -> None:
        self.f_blocks = fields["f_blocks"]
        self.f_frsize = fields["f_frsize"]
        self.f_bfree = fields["f_bfree"]
        self.f_bavail = fields["f_bavail"]
        # The remaining statvfs fields — never read by the sampler, but
        # a faithful stand-in keeps the shape honest.
        self.f_bsize = fields["f_frsize"]
        self.f_fsid = (0, 0)
        self.f_namemax = 255
        self.f_flag = 0
        self.f_files = 0
        self.f_ffree = 0
        self.f_favail = 0


@pytest.fixture(autouse=True)
def _no_live_disk(monkeypatch):
    """The REAL host disk is NEVER consulted in this file.

    Every test that reads a geometry stubs ``os.statvfs`` explicitly;
    a test that forgets is a REFUSAL, not a live read.
    """

    def _refuse(*_a, **_k):
        raise AssertionError("REAL DISK CONSULTED — hermeticity violated")

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.os.statvfs", _refuse
    )
    yield


def _stub_statvfs(monkeypatch, fields: dict) -> None:
    """Install a statvfs result stand-in (over the refusal fixture)."""
    result = _StatvfsResult(**fields)
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.os.statvfs",
        lambda _mount: result,
    )


#: The three degenerate geometries the brief names, each with the
#: field the guards must blame.  The guards are ordered
#: MOST-SPECIFIC FIRST, so the all-zero geometry blames the block size
#: (f_frsize) — the field that actually broke.
DEGENERATE_GEOMETRIES = (
    (
        "f_frsize_zero",
        {"f_blocks": 1_000_000, "f_frsize": 0, "f_bfree": 900_000,
         "f_bavail": 800_000},
        "f_frsize",
    ),
    (
        "f_blocks_zero",
        {"f_blocks": 0, "f_frsize": 4096, "f_bfree": 0, "f_bavail": 0},
        "f_blocks",
    ),
    (
        "zero_size_geometry",
        {"f_blocks": 0, "f_frsize": 0, "f_bfree": 0, "f_bavail": 0},
        "f_frsize",
    ),
)

DEGENERATE_CASES = tuple(
    pytest.param(fields, expected_field, id=case_id)
    for case_id, fields, expected_field in DEGENERATE_GEOMETRIES
)

#: The healthy geometries — the numbers pin (c) rebuilds the
#: expectation from.  The second one is deliberately NOT round, so a
#: ratio that drifts toward a "nice" number goes RED.
HEALTHY_GEOMETRIES = (
    (
        "round_ratio",
        {"f_blocks": 1_000_000, "f_frsize": 4096, "f_bfree": 900_000,
         "f_bavail": 800_000},
    ),
    (
        "odd_ratio",
        {"f_blocks": 3, "f_frsize": 4096, "f_bfree": 1, "f_bavail": 1},
    ),
)

HEALTHY_CASES = tuple(
    pytest.param(fields, id=case_id)
    for case_id, fields in HEALTHY_GEOMETRIES
)


# ── (a) the degenerate statvfs STILL RAISES — never a Sample ─────────


@pytest.mark.parametrize("fields,expected_field", DEGENERATE_CASES)
def test_degenerate_statvfs_still_raises_and_never_returns_a_sample(
    monkeypatch, fields, expected_field
):
    """A degenerate statvfs RAISES the typed error — it returns NOTHING.

    Deleting the dead arm must NOT soften the guards: the typed
    ``DegenerateStatvfsError`` still propagates out of
    ``statvfs_sample`` and NO ``Sample`` is ever handed back for a
    zeroed geometry.
    """
    _stub_statvfs(monkeypatch, fields)
    mount = "/mnt/zero-geom"

    with pytest.raises(DegenerateStatvfsError) as excinfo:
        statvfs_sample(mount, clock=lambda: FIXED_TS)

    exc = excinfo.value
    assert exc.field == expected_field
    assert exc.mount == mount
    # The message is a SINGLE bounded line — no unbounded repr.
    assert "\n" not in str(exc)
    assert len(str(exc)) < 512
    # The typed error is a RuntimeError — the tick's `except Exception`
    # contains it without any new handling.
    assert isinstance(exc, RuntimeError)


def test_degenerate_statvfs_never_returns_a_sample_object(monkeypatch):
    """The house-rule shape (size=0/used=0/avail=0/ratio=0.0) stays
    UNREACHABLE — every degenerate geometry raises instead.

    This is the failure the dead arm was a dormant copy of: a
    healthy-looking zero sample.  It must never come back.
    """
    for _case_id, fields, expected_field in DEGENERATE_GEOMETRIES:
        _stub_statvfs(monkeypatch, fields)
        with pytest.raises(DegenerateStatvfsError) as excinfo:
            statvfs_sample("/mnt/zero-geom", clock=lambda: FIXED_TS)
        assert expected_field in str(excinfo.value)


# ── (b) the DEAD BRANCH IS GONE — the source-literal pin ────────────


def test_sampler_source_path_is_the_module_under_test():
    """The literal pin reads the file the suite actually imports."""
    assert SAMPLER_SOURCE_PATH.name == "sampler.py"
    assert SAMPLER_SOURCE_PATH.parent.name == "disk_watchdog"
    assert SAMPLER_SOURCE_PATH.parent.parent.name == "services"


def test_dead_else_zero_literal_is_gone_from_sampler_source():
    """``else 0.0`` appears NOWHERE in ``sampler.py``.

    A STATIC literal pin over a source file forbids that literal in
    the file's own COMMENT too — so the arm cannot come back as a
    comment either.  This is the pin that goes RED if anybody
    re-introduces the forbidden shape.
    """
    assert FORBIDDEN_LITERAL not in SAMPLER_SOURCE


def test_forbidden_conditional_shape_is_gone_from_sampler_source():
    """The conditional SHAPE is gone, not just its spelling."""
    assert FORBIDDEN_SHAPE not in SAMPLER_SOURCE


def test_used_ratio_assignment_is_the_unconditional_form():
    """The ratio assignment IS ``used_ratio = used_bytes / size_bytes``.

    Checked against the FUNCTION's own source, so a second (hidden)
    assignment elsewhere in the file cannot slip past: the function
    must carry EXACTLY ONE ratio assignment and it must be the
    unconditional one.
    """
    assignments = [
        line.strip()
        for line in STATVFS_SAMPLE_SOURCE.splitlines()
        if line.strip().startswith("used_ratio =")
    ]
    assert assignments == [REQUIRED_ASSIGNMENT]


def test_the_guards_still_sit_immediately_above_the_ratio():
    """The three guards stay WHERE they are — BEFORE the ratio, in the
    same order, raising the SAME typed error.

    The unconditional division is safe ONLY because the guards run
    first; if the ratio moved above them, the division could hit a
    zero size.  The ORDER is the safety argument, so it is pinned.
    """
    lines = [line.strip() for line in STATVFS_SAMPLE_SOURCE.splitlines()]
    guard_fields = ("f_frsize", "f_blocks", "size_bytes")
    raise_indexes = []
    for field in guard_fields:
        index = next(
            i
            for i, line in enumerate(lines)
            if line.startswith("raise DegenerateStatvfsError(")
            and f'"{field}"' in line
        )
        raise_indexes.append(index)
    # Ordered most-specific first, and all BEFORE the ratio.
    assert raise_indexes == sorted(raise_indexes)
    ratio_index = next(
        i
        for i, line in enumerate(lines)
        if line.startswith("used_ratio =")
    )
    assert max(raise_indexes) < ratio_index


# ── (c) the healthy math is UNCHANGED — rebuilt from the formula ────


@pytest.mark.parametrize("fields", HEALTHY_CASES)
def test_healthy_math_is_unchanged_rebuilt_from_the_formula(
    monkeypatch, fields
):
    """The healthy math is UNCHANGED — the expectation is REBUILT from
    the historical formula (never copied from today's output).

    size = f_blocks * f_frsize, used = (f_blocks - f_bfree) * f_frsize,
    avail = f_bavail * f_frsize, used_ratio = used / size.
    """
    _stub_statvfs(monkeypatch, fields)

    sample = statvfs_sample("/", clock=lambda: FIXED_TS)

    f_blocks = fields["f_blocks"]
    f_frsize = fields["f_frsize"]
    f_bfree = fields["f_bfree"]
    f_bavail = fields["f_bavail"]
    expected_size = f_blocks * f_frsize
    expected_used = (f_blocks - f_bfree) * f_frsize
    expected_avail = f_bavail * f_frsize
    expected_ratio = expected_used / expected_size

    assert isinstance(sample, Sample)
    assert sample.size_bytes == expected_size
    assert sample.used_bytes == expected_used
    assert sample.avail_bytes == expected_avail
    assert sample.used_ratio == pytest.approx(expected_ratio)
    # The ratio is the TRUE used/size — NOT df's ceiling.
    assert sample.used_ratio == pytest.approx(expected_used / expected_size)
    # The sample carries its mount and its stamp.
    assert sample.mount == "/"
    assert sample.ts == FIXED_TS


def test_healthy_sample_still_uses_the_default_clock(monkeypatch):
    """The default stamp path (``storage.now_iso()``) is untouched.

    The ratio change must not have disturbed the stamp: the default
    clock still produces a non-empty ISO-8601 stamp.
    """
    _stub_statvfs(
        monkeypatch,
        {"f_blocks": 1_000_000, "f_frsize": 4096, "f_bfree": 900_000,
         "f_bavail": 800_000},
    )

    sample = statvfs_sample("/")

    assert isinstance(sample, Sample)
    assert isinstance(sample.ts, str)
    assert sample.ts != ""


# ── (d) the tick still CONTAINS the raise — the EXISTING path ───────


def test_tick_still_contains_the_raise(engine, monkeypatch):
    """The tick CONTAINS the raise through its EXISTING error path.

    ``tick()`` returns ``None`` (no sample), ``_last_error`` is
    non-empty, the ring stays EMPTY and NO exception escapes — the
    EXISTING no-samples alert ("the watchdog is BLIND") then fires.
    """
    _stub_statvfs(
        monkeypatch,
        {"f_blocks": 0, "f_frsize": 4096, "f_bfree": 0, "f_bavail": 0},
    )
    ticks: list[Sample | None] = []
    mount = "/mnt/zero-geom"
    sampler = DiskSampler(
        engine=engine,
        mount=mount,
        interval_s=60.0,
        on_tick=ticks.append,
    )

    sample = sampler.tick()  # MUST NOT RAISE

    assert sample is None
    # _last_error carries the typed error — the operator surface.
    assert sampler.last_error != ""
    assert "DegenerateStatvfsError" in sampler.last_error
    assert "f_blocks" in sampler.last_error
    assert mount in sampler.last_error
    # The ring stays EMPTY and no sample was recorded.
    assert sampler.ring_snapshot() == []
    assert sampler.last_sample is None
    # The tick itself survived and counted.
    assert sampler.tick_count == 1
    # The EXISTING consumer hook fired with NO sample — that is the
    # no-samples alert path ("the watchdog is BLIND").
    assert ticks == [None]
