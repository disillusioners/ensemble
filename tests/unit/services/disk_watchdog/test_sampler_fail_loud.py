"""The sampler FAILS LOUD on a degenerate statvfs geometry.

HOUSE RULE (``watchdog-01-zero-sample-is-no-sample``): a 0.0000/0B
pair is an EMPTY read, NEVER a healthy volume.

Before this lane ``statvfs_sample`` turned a zeroed statvfs into
size=0 / used=0 / avail=0 / used_ratio=0.0 — indistinguishable from a
PERFECTLY healthy volume.  The watchdog could never fire on it and the
operator saw NOTHING: a silent blindness.

THE CONTRACT pinned here:

* (a) a degenerate statvfs RAISES a TYPED, BOUNDED error naming the
      mount and the OFFENDING FIELD — it NEVER returns a 0.0 sample;
* (b) the tick CONTAINS that raise through its EXISTING error path:
      ``tick()`` returns ``None``, ``_last_error`` is set, the ring
      stays EMPTY, the DB persist is never reached and NO exception
      escapes — so the EXISTING no-samples alert fires ("the watchdog
      is BLIND");
* (c) a HEALTHY statvfs still yields the SAME numbers as before — the
      expectations are REBUILT from the historical formula (never
      copied from today's output), so a drifted formula goes RED.

The REAL host disk is NEVER consulted here (the autouse refusal
fixture below) — every reading is a stand-in.
"""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog.sampler import (
    DegenerateStatvfsError,
    DiskSampler,
    Sample,
    statvfs_sample,
)

#: The healthy geometry — the numbers the historical formula is
#: rebuilt from in pin (c).
HEALTHY_BLOCKS = 1_000_000
HEALTHY_FRSIZE = 4096
HEALTHY_BFREE = 900_000
HEALTHY_BAVAIL = 800_000

#: A healthy statvfs result stand-in (the fields the sampler reads).
HEALTHY_STATVFS = {
    "f_blocks": HEALTHY_BLOCKS,
    "f_frsize": HEALTHY_FRSIZE,
    "f_bfree": HEALTHY_BFREE,
    "f_bavail": HEALTHY_BAVAIL,
}

#: The DEGENERATE geometries and the field each one must blame.  The
#: guards are ordered MOST-SPECIFIC FIRST, so an all-zero statvfs
#: blames the block size (f_frsize) — the field that actually broke.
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
    (
        "negative_blocks",
        {"f_blocks": -1, "f_frsize": 4096, "f_bfree": 0, "f_bavail": 0},
        "f_blocks",
    ),
    (
        "negative_frsize",
        {"f_blocks": 1_000_000, "f_frsize": -4096, "f_bfree": 900_000,
         "f_bavail": 800_000},
        "f_frsize",
    ),
)

#: The same geometries as pytest parameters (the ids name the case).
DEGENERATE_CASES = tuple(
    pytest.param(fields, expected_field, id=case_id)
    for case_id, fields, expected_field in DEGENERATE_GEOMETRIES
)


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


# ── (a) the degenerate statvfs RAISES — never a healthy-looking zero ──


@pytest.mark.parametrize("fields,expected_field", DEGENERATE_CASES)
def test_degenerate_statvfs_raises_naming_mount_and_field(
    monkeypatch, fields, expected_field
):
    """A degenerate statvfs RAISES; it NEVER returns a 0.0 sample.

    The error is TYPED (``DegenerateStatvfsError``), it names the MOUNT
    and the OFFENDING FIELD, and it is BOUNDED (a single line — no
    unbounded repr).
    """
    _stub_statvfs(monkeypatch, fields)
    mount = "/mnt/zero-geom"

    with pytest.raises(DegenerateStatvfsError) as excinfo:
        statvfs_sample(mount)

    exc = excinfo.value
    # The mount is named — bounded, but present.
    assert mount in str(exc)
    assert exc.mount == mount
    # The offending field is named.
    assert expected_field in str(exc)
    assert exc.field == expected_field
    # The observed value is named (an int, rendered boundedly).
    assert isinstance(exc.value, int)
    # The message is a SINGLE bounded line.
    assert "\n" not in str(exc)
    assert len(str(exc)) < 512
    # The typed error is a RuntimeError — the tick's `except Exception`
    # catches it without any new handling.
    assert isinstance(exc, RuntimeError)


def test_degenerate_statvfs_never_returns_the_fake_zero_shape(monkeypatch):
    """The house-rule shape (size=0/used=0/avail=0/ratio=0.0) is
    UNREACHABLE — every degenerate geometry raises instead.

    Before the lane the sampler answered a zeroed statvfs with exactly
    that tuple; the watchdog could then never fire on a volume it was
    blind to.
    """
    for _case_id, fields, expected_field in DEGENERATE_GEOMETRIES:
        _stub_statvfs(monkeypatch, fields)
        with pytest.raises(DegenerateStatvfsError) as excinfo:
            statvfs_sample("/mnt/zero-geom")
        assert expected_field in str(excinfo.value)


def test_error_message_is_bounded(monkeypatch):
    """A LONG / hostile mount cannot blow the message up.

    The mount is operator-supplied: the error must stay a single
    bounded line (no unbounded repr, no embedded newline).
    """
    _stub_statvfs(
        monkeypatch,
        {"f_blocks": 1_000_000, "f_frsize": 0, "f_bfree": 0, "f_bavail": 0},
    )
    hostile = "/mnt/" + ("x" * 5000) + "\nforged-line"

    with pytest.raises(DegenerateStatvfsError) as excinfo:
        statvfs_sample(hostile)

    exc = excinfo.value
    assert "\n" not in str(exc)
    assert len(str(exc)) < 512
    assert len(exc.mount) <= 131  # the bounded label (128 + the marker)


def test_size_bytes_field_is_named_by_the_error():
    """The ``size_bytes`` backstop names ITSELF.

    The size guard is the last-resort backstop (a positive size follows
    from a positive f_frsize AND a positive f_blocks); the field name it
    raises with is pinned here so the naming cannot silently drift.
    """
    exc = DegenerateStatvfsError("/mnt/zero-geom", "size_bytes", 0)
    assert "size_bytes" in str(exc)
    assert exc.field == "size_bytes"
    assert exc.mount == "/mnt/zero-geom"


# ── (b) the tick CONTAINS the raise — the EXISTING error path ────────


def test_tick_contains_the_degenerate_raise(engine, monkeypatch):
    """The tick CONTAINS the raise through its EXISTING error path.

    ``tick()`` returns ``None`` (no sample), ``_last_error`` is set,
    the ring stays EMPTY, the DB persist is NEVER reached and NO
    exception escapes — the EXISTING no-samples alert ("the watchdog is
    BLIND") then fires.
    """
    from daemon.services.disk_watchdog import storage

    _stub_statvfs(
        monkeypatch,
        {"f_blocks": 0, "f_frsize": 4096, "f_bfree": 0, "f_bavail": 0},
    )
    persisted: list[object] = []

    def _spy_insert(_engine, row):
        persisted.append(row)
        raise AssertionError("the DB persist must not be reached")

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.storage.insert_sample",
        _spy_insert,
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
    # The DB persist was not reached — and nothing landed in the table.
    assert persisted == []
    assert storage.load_recent_samples(engine, mount) == []
    # The tick itself survived and counted.
    assert sampler.tick_count == 1
    # The EXISTING consumer hook fired with NO sample — that is the
    # no-samples alert path ("the watchdog is BLIND").
    assert ticks == [None]


def test_tick_still_succeeds_on_a_healthy_statvfs(engine, monkeypatch):
    """The fail-loud guard is SPECIFIC: a healthy geometry is untouched.

    The healthy tick still produces a sample, appends it to the ring
    and persists it — the degenerate path is the only changed one.
    """
    from daemon.services.disk_watchdog import storage

    _stub_statvfs(monkeypatch, HEALTHY_STATVFS)
    sampler = DiskSampler(engine=engine, mount="/", interval_s=60.0)

    sample = sampler.tick()

    assert sample is not None
    assert sampler.last_error == ""
    assert len(sampler.ring_snapshot()) == 1
    assert len(storage.load_recent_samples(engine, "/")) == 1


# ── (c) the healthy math is UNCHANGED (rebuilt from the formula) ─────


def test_healthy_statvfs_math_is_byte_identical(monkeypatch):
    """The healthy math is UNCHANGED — rebuilt from the formula.

    The expectations are REBUILT from the historical formula (never
    copied from today's output), so a drifted formula goes RED:
    size = f_blocks * f_frsize, used = (f_blocks - f_bfree) * f_frsize,
    avail = f_bavail * f_frsize, used_ratio = used / size.
    """
    _stub_statvfs(monkeypatch, HEALTHY_STATVFS)

    sample = statvfs_sample("/")

    expected_size = HEALTHY_BLOCKS * HEALTHY_FRSIZE
    expected_used = (HEALTHY_BLOCKS - HEALTHY_BFREE) * HEALTHY_FRSIZE
    expected_avail = HEALTHY_BAVAIL * HEALTHY_FRSIZE
    expected_ratio = expected_used / expected_size

    assert isinstance(sample, Sample)
    assert sample.size_bytes == expected_size
    assert sample.used_bytes == expected_used
    assert sample.avail_bytes == expected_avail
    assert sample.used_ratio == pytest.approx(expected_ratio)
    # The ratio is the TRUE used/size (0.10 here) — NOT df's ceiling.
    assert sample.used_ratio == pytest.approx(0.10)
    # The sample carries its stamp and its mount.
    assert sample.mount == "/"
    assert sample.ts
