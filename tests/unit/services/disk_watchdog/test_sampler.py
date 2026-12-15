"""Sampler acceptance: cost bound + ZERO subprocesses + the true-ratio math."""

from __future__ import annotations

import time

import pytest

from daemon.services.disk_watchdog.sampler import DiskSampler, statvfs_sample

from .conftest import make_sample


class _RefusingSubprocess:
    """Every subprocess entry point REFUSES — the sampler must never spawn."""

    def __getattr__(self, name):
        def _refuse(*a, **k):
            raise AssertionError(
                f"subprocess entry {name!r} called by the sampler"
            )

        return _refuse


@pytest.mark.parametrize(
    "attr",
    [
        "Popen",
        "spawnl", "spawnle", "spawnlp", "spawnlpe",
        "spawnv", "spawnve", "spawnvp", "spawnvpe",
        "posix_spawn", "posix_spawnp", "system",
    ],
)
def test_sampler_tick_zero_subprocesses(engine, monkeypatch, attr):
    """A full sampler tick (statvfs → ring → PG persist) spawns NOTHING.

    subprocess.Popen AND every os.spawn*/posix_spawn/system entry is
    patched to a REFUSING stub that fails the test on ANY call.
    """
    import os
    import subprocess

    refuser = _RefusingSubprocess()
    for name in [
        "Popen", "spawnl", "spawnle", "spawnlp", "spawnlpe",
        "spawnv", "spawnve", "spawnvp", "spawnvpe",
        "posix_spawn", "posix_spawnp", "system",
    ]:
        monkeypatch.setattr(subprocess, name, getattr(refuser, name), raising=False)
        monkeypatch.setattr(os, name, getattr(refuser, name), raising=False)

    sampler = DiskSampler(engine=engine, mount="/", interval_s=60.0)
    sample = sampler.tick()
    assert sample is not None
    assert sample.mount == "/"
    assert sampler.tick_count == 1
    assert sampler.last_error == ""


def test_sampler_cost_measured_and_bounded(engine, monkeypatch):
    """The per-sample cost is measured (perf_counter) and REPORTED.

    The bound is generous for CI (a statvfs + one SQLite insert over an
    in-memory engine) but REAL: a subprocess-shaped cost (>= 50 ms per
    sample — a shell census would be tens of ms at best) cannot fit.
    """
    sampler = DiskSampler(engine=engine, mount="/", interval_s=60.0)
    for _ in range(3):
        sampler.tick()
    avg_ms = sampler.avg_sample_cost_ms()
    last_ms = sampler.last_sample_cost_ms()
    assert avg_ms is not None and last_ms is not None
    assert avg_ms < 50.0, f"per-sample cost {avg_ms:.2f}ms exceeds the bound"
    assert last_ms < 50.0


def test_sampler_ring_bounded_and_persists(engine):
    """The ring is bounded at 64; every tick persists a row."""
    from daemon.services.disk_watchdog import storage

    sampler = DiskSampler(engine=engine, mount="/", interval_s=60.0)
    for i in range(70):
        sampler.tick()
    ring = sampler.ring_snapshot()
    assert len(ring) == 64  # the bounded RAM ring
    rows = storage.load_recent_samples(engine, "/", limit=200)
    assert len(rows) == 70  # every tick persisted (in-process, no subprocess)


def test_true_ratio_math_not_df_ceiling():
    """The sampler's math is used/size — root-reserved-INCLUSIVE.

    statvfs stub: f_blocks=1000000, f_bfree=900000 (used 100000 = 10%),
    f_bavail=800000 (avail 20% — the root reserve sits between bfree
    and bavail). The TRUE used/size is exactly 0.10 — NOT the df-style
    number (df would compute over bavail-shaped free space and round).
    """
    class _St:
        f_blocks = 1_000_000
        f_frsize = 4096
        f_bfree = 900_000
        f_bavail = 800_000
        f_fsid = (0, 0)
        f_namemax = 255
        f_flag = 0
        f_files = 0
        f_ffree = 0
        f_favail = 0
        f_bsize = 4096

    import os as _os

    real = _os.statvfs
    _os.statvfs = lambda _mount: _St()  # type: ignore[assignment]
    try:
        sample = statvfs_sample("/")
    finally:
        _os.statvfs = real  # type: ignore[assignment]
    assert sample.size_bytes == 1_000_000 * 4096
    assert sample.used_bytes == 100_000 * 4096  # root-reserved-INCLUSIVE
    assert sample.avail_bytes == 800_000 * 4096
    assert sample.used_ratio == pytest.approx(0.10)


def test_preload_seeds_ring_from_rows(engine):
    """The ring survives restarts via the persisted spine (preload)."""
    from daemon.services.disk_watchdog import storage
    from daemon.models.disk_watchdog import DiskWatchdogSample

    for i in range(5):
        storage.insert_sample(
            engine,
            DiskWatchdogSample(
                mount="/",
                ts=f"2026-12-13T12:00:{i:02d}",
                size_bytes=1000,
                used_bytes=500,
                avail_bytes=500,
                used_ratio=0.5,
            ),
        )
    sampler = DiskSampler(engine=engine, mount="/")
    seeded = sampler.preload(storage.load_recent_samples(engine, "/"))
    assert seeded == 5
    ring = sampler.ring_snapshot()
    assert len(ring) == 5
    assert ring[0].ts == "2026-12-13T12:00:00"
    assert sampler.last_sample.ts == "2026-12-13T12:00:04"


def test_stop_joins_bounded(engine):
    """stop() joins the thread within the bound (the MetricsSampler shape)."""
    sampler = DiskSampler(engine=engine, mount="/", interval_s=60.0)
    assert sampler.start() is True
    assert sampler.running is True
    thread = sampler.stop()
    assert thread is not None
    assert sampler.running is False
    # A restart is legal (stop sets the event, start clears it); prove
    # the lifecycle is reusable, then leave it stopped.
    assert sampler.start() is True
    sampler.stop()
    assert sampler.running is False


def test_sample_epoch_arithmetic():
    """The Sample.epoch property parses the naive-UTC stamp."""
    s = make_sample(used_ratio=0.95, offset_s=120.0)
    base = make_sample(used_ratio=0.95, offset_s=0.0)
    assert s.epoch - base.epoch == pytest.approx(120.0)


def test_sample_epoch_unparseable_is_none():
    """FIX-ROUND 1: an unparseable stamp is None, never 0.0 (the old
    degrade inflated the evaluator's span into a false breach)."""
    from dataclasses import replace

    s = make_sample()
    assert replace(s, ts="not-a-timestamp").epoch is None
    assert replace(s, ts="").epoch is None
    assert s.epoch is not None
