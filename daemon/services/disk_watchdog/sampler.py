"""``disk_watchdog.sampler`` — the in-process statvfs sampler thread.

Mirrors the ``MetricsSampler`` shape (daemon/services/metrics_query/
sampler.py): own daemon thread, ``start()`` / bounded-join ``stop()``,
a tick that can never kill the thread, and a bounded RAM ring.

THE MATH (pinned — the TRUE ratio, never df's ceiling):

* ``size  = f_blocks * f_frsize``            — total filesystem bytes
* ``used  = (f_blocks - f_bfree) * f_frsize`` — root-reserved-INCLUSIVE
* ``avail = f_bavail * f_frsize``            — unprivileged-available
* ``used_ratio = used / size``               — the TRUE ratio

This is byte-for-byte the same math as the w6 disk family
(daemon/services/metrics_query/wiring/w6.py). df's ``Use%`` divides by
``(size - avail)``-shaped numbers INCLUDING the root reserve and then
rounds UP to a whole percent — a df-style ceiling can read 92% where
the true used/size is 90.8%. The evaluator decides on THIS ratio only.

INDEPENDENCE: the sampler runs regardless of ``ENSEMBLE_METRICS_ENABLED``
— this service is critical. There is no gate on that flag anywhere in
this module.

PER-SAMPLE COST is measured with ``time.perf_counter`` (the statvfs
read + ring append + DB persist are timed separately and rolled into
a bounded recent-window average, reported in ``status()``).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from . import storage

logger = logging.getLogger(__name__)

#: The bounded RAM ring depth (samples kept in memory per mount).
RING_DEPTH = 64

#: Recent-cost window for the rolling average (ticks).
COST_WINDOW = 32

#: The maximum characters of a mount path echoed into an error message.
#: The message must stay a single BOUNDED line — no unbounded repr, no
#: embedded newline smuggled into the log line.
MOUNT_ECHO_MAX = 128

#: The maximum characters of an integer value echoed into an error
#: message (same BOUNDED-line discipline as the mount label).
VALUE_ECHO_MAX = 32


@dataclass(frozen=True)
class Sample:
    """ONE sample tick — the immutable record the ring and the evaluator share."""

    mount: str
    ts: str
    size_bytes: int
    used_bytes: int
    avail_bytes: int
    used_ratio: float

    @property
    def epoch(self) -> float | None:
        """UTC wall epoch for span arithmetic, or ``None``.

        The stamps are NAIVE-UTC ISO-8601 by contract (the models' TZ
        posture), so the parse pins ``timezone.utc`` explicitly —
        calling ``.timestamp()`` on a naive datetime would read it as
        LOCAL time (DST hazard). An UNPARSEABLE stamp returns ``None``:
        the evaluator treats a ``None`` epoch as span-INSUFFICIENT —
        a garbage stamp must never INFLATE the span into a false
        sustained breach (fail-closed).
        """
        try:
            from datetime import datetime, timezone

            return (
                datetime.fromisoformat(self.ts)
                .replace(tzinfo=timezone.utc)
                .timestamp()
            )
        except (TypeError, ValueError):  # noqa: BLE001 — unparseable ⇒ None
            return None


def _bounded_mount(mount: str) -> str:
    """The mount path as it appears in an error message — BOUNDED.

    The mount is operator-supplied: it may be long and it may carry
    control characters.  An error message must stay a single BOUNDED
    line — no unbounded repr, no embedded newline smuggled into the
    log line.
    """
    text = "".join(ch if ch.isprintable() else "?" for ch in str(mount))
    if len(text) > MOUNT_ECHO_MAX:
        text = text[:MOUNT_ECHO_MAX] + "..."
    return text


def _bounded_value(value: int) -> str:
    """An integer value as it appears in an error message — BOUNDED."""
    text = str(int(value))
    if len(text) > VALUE_ECHO_MAX:
        text = text[: VALUE_ECHO_MAX - 3] + "..."
    return text


class DegenerateStatvfsError(RuntimeError):
    """A statvfs read returned a DEGENERATE geometry — an EMPTY read.

    WHY: a zeroed statvfs (``f_frsize <= 0``, ``f_blocks <= 0``,
    ``size_bytes <= 0`` — some overlay/NFS mounts answer zero) is NOT a
    healthy volume; it is an EMPTY read.  The house rule
    ``watchdog-01-zero-sample-is-no-sample``: a 0.0000/0B pair is an
    EMPTY read, NEVER a healthy volume.  Reported as
    size=0/used=0/avail=0/ratio=0.0 the volume looks PERFECTLY healthy,
    the watchdog can never fire, and the operator sees NOTHING — a
    silent blindness.

    The error is TYPED (this class — the mount, the OFFENDING FIELD and
    the observed value ride as attributes) and BOUNDED (a bounded mount
    label, a bounded integer rendering — no unbounded repr, no embedded
    newline).

    It is raised OUT of ``statvfs_sample`` so ``DiskSampler.tick``'s
    EXISTING error path contains it: the tick logs a warning, sets
    ``_last_error``, the ring stays EMPTY, the DB persist is not
    reached, the up gauge stays 0 and the EXISTING no-samples alert
    fires ("the watchdog is BLIND").  NO new alert path, NO new
    machinery, NO new state, NO change to the tick's try/except.
    """

    def __init__(self, mount: str, field: str, value: int) -> None:
        self.mount = _bounded_mount(mount)
        self.field = str(field)
        self.value = int(value)
        super().__init__(
            f"degenerate statvfs: mount={self.mount} field={self.field} "
            f"value={_bounded_value(self.value)} — a zeroed statvfs is "
            f"an EMPTY read, never a healthy volume"
        )


def statvfs_sample(mount: str, *, clock: Callable[[], str] | None = None) -> Sample:
    """Take ONE sample of ``mount`` (pure — no IO beyond statvfs)."""
    st = os.statvfs(mount)
    size_bytes = int(st.f_blocks) * int(st.f_frsize)
    # used = root-reserved-INCLUSIVE (f_bfree counts the reserve as
    # free-to-root) — the SAME math as w6.py.
    used_bytes = (int(st.f_blocks) - int(st.f_bfree)) * int(st.f_frsize)
    avail_bytes = int(st.f_bavail) * int(st.f_frsize)
    # FAIL LOUD on a DEGENERATE geometry (house rule
    # watchdog-01-zero-sample-is-no-sample): a zeroed statvfs is an EMPTY
    # read, NEVER a healthy volume.  Reported as size=0/used=0/avail=0/
    # ratio=0.0 the volume looks PERFECTLY healthy, the watchdog could
    # never fire, and the operator sees NOTHING — a silent blindness.
    #
    # The raise propagates OUT of this function so DiskSampler.tick's
    # EXISTING error path contains it: the tick logs a warning, sets
    # _last_error, the ring stays EMPTY and the DB persist is not
    # reached; the EXISTING no-samples alert then fires ("the watchdog
    # is BLIND").  NO new alert path, NO new machinery, NO new state,
    # NO change to the tick's try/except.
    #
    # The three guards are ordered MOST-SPECIFIC FIRST, so the message
    # names the field that actually broke.  The ``size_bytes`` guard is
    # the last-resort backstop (a positive size follows from a positive
    # f_frsize AND a positive f_blocks — it is there so a non-positive
    # size can NEVER be reported as a healthy-looking zero).
    frsize = int(st.f_frsize)
    if frsize <= 0:
        raise DegenerateStatvfsError(mount, "f_frsize", frsize)
    blocks = int(st.f_blocks)
    if blocks <= 0:
        raise DegenerateStatvfsError(mount, "f_blocks", blocks)
    if size_bytes <= 0:
        raise DegenerateStatvfsError(mount, "size_bytes", size_bytes)
    used_ratio = used_bytes / size_bytes if size_bytes > 0 else 0.0
    ts = clock() if clock is not None else storage.now_iso()
    return Sample(
        mount=mount,
        ts=ts,
        size_bytes=size_bytes,
        used_bytes=used_bytes,
        avail_bytes=avail_bytes,
        used_ratio=used_ratio,
    )


class DiskSampler:
    """The sampler thread — statvfs tick + ring append + PG persist."""

    def __init__(
        self,
        *,
        engine: Any,
        mount: str = "/",
        interval_s: float = 60.0,
        on_sample: Callable[[Sample], None] | None = None,
        on_tick: Callable[[Sample | None], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._engine = engine
        self._mount = mount
        self._interval_s = float(interval_s)
        self._on_sample = on_sample
        # H6(c): fires on EVERY tick (success or failure) — the no-samples
        # alert is INDEPENDENT of the success-only on_sample consumer.
        self._on_tick = on_tick
        self._clock = clock
        self._ring: deque[Sample] = deque(maxlen=RING_DEPTH)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._tick_count = 0
        self._last_error: str = ""
        self._last_sample: Sample | None = None
        self._last_sample_epoch: float = 0.0
        self._last_cost_s: float = 0.0
        self._recent_costs: deque[float] = deque(maxlen=COST_WINDOW)
        self._persist_errors = 0
        #: W7 — the gap (clock seconds) between the PREVIOUS sample and
        #: the one just taken. None until a second tick exists.
        self._last_tick_gap_s: float | None = None

    # ── introspection ───────────────────────────────────────────────────

    @property
    def interval_s(self) -> float:
        """The BOOT-APPLIED tick cadence (read once at arm time)."""
        return self._interval_s

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def tick_count(self) -> int:
        return self._tick_count

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def persist_errors(self) -> int:
        return self._persist_errors

    @property
    def last_sample(self) -> Sample | None:
        return self._last_sample

    def preload(self, rows: list[Any]) -> int:
        """Seed the ring from persisted rows (oldest-first), oldest last.

        The two-sample rule must survive restarts: the persisted spine
        is re-read at arm time and the LAST ``RING_DEPTH`` rows become
        the starting ring. A row missing fields is skipped.
        """
        seeded = 0
        with self._lock:
            for row in rows[-RING_DEPTH:]:
                try:
                    self._ring.append(
                        Sample(
                            mount=str(row.mount),
                            ts=str(row.ts),
                            size_bytes=int(row.size_bytes),
                            used_bytes=int(row.used_bytes),
                            avail_bytes=int(row.avail_bytes),
                            used_ratio=float(row.used_ratio),
                        )
                    )
                    seeded += 1
                except Exception:  # noqa: BLE001 — a bad row is skipped
                    continue
            if self._ring:
                self._last_sample = self._ring[-1]
        return seeded

    def ring_snapshot(self) -> list[Sample]:
        """A copy of the ring, oldest-first."""
        with self._lock:
            return list(self._ring)

    def last_sample_age_seconds(self) -> float | None:
        """Age of the last sample in seconds (None = never sampled)."""
        if self._last_sample_epoch <= 0.0:
            return None
        return max(0.0, self._clock() - self._last_sample_epoch)

    @property
    def last_tick_gap_s(self) -> float | None:
        """W7 — clock gap between the previous and the newest sample.

        ``None`` until a second tick exists. A gap far above the
        interval means the sampler STALLED (the watchdog was blind for
        that span); the consumer alerts on it.
        """
        return self._last_tick_gap_s

    def avg_sample_cost_ms(self) -> float | None:
        """The rolling recent-window per-sample cost, in MILLISECONDS.

        The measured span covers the WHOLE tick: the statvfs read, the
        ring append and the PG persist. Reported in status() and
        asserted bounded by the acceptance tests.
        """
        with self._lock:
            if not self._recent_costs:
                return None
            return (sum(self._recent_costs) / len(self._recent_costs)) * 1000.0

    def last_sample_cost_ms(self) -> float | None:
        with self._lock:
            if self._last_cost_s <= 0.0:
                return None
            return self._last_cost_s * 1000.0

    # ── lifecycle (the MetricsSampler shape) ────────────────────────────

    def start(self) -> bool:
        """Start the sampler thread (a DAEMON thread)."""
        if self.running:
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="disk-watchdog-sampler", daemon=True
        )
        self._thread.start()
        return True

    def stop(self) -> threading.Thread | None:
        """Stop the sampler thread and JOIN it (bounded — the cadence,
        at least 5 s; a stuck tick never wedges shutdown)."""
        thread = self._thread
        self._stop.set()
        if thread is not None and thread.is_alive():
            timeout = max(5.0, float(self._interval_s))
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning(
                    "disk-watchdog sampler: thread did not stop within "
                    "%.1fs — shutdown continues",
                    timeout,
                )
        self._thread = None
        return thread

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # pragma: no cover — the tick never kills the thread
                logger.warning(
                    "disk-watchdog sampler: tick failed", exc_info=True
                )
            self._stop.wait(self._interval_s)

    # ── the tick ────────────────────────────────────────────────────────

    def tick(self) -> Sample | None:
        """Run ONE tick: statvfs → ring → PG persist. Returns the sample.

        Every failure is contained (logged, counted, the thread
        survives). The cost measurement covers the whole tick.
        """
        t0 = time.perf_counter()
        sample: Sample | None = None
        error = ""
        try:
            sample = statvfs_sample(self._mount)
            with self._lock:
                self._ring.append(sample)
                self._last_sample = sample
            now_epoch = self._clock()
            if self._last_sample_epoch > 0.0:
                # W7: the gap SINCE the previous sample — a value far
                # above the interval is a stall the consumer must report.
                self._last_tick_gap_s = max(
                    0.0, now_epoch - self._last_sample_epoch
                )
            self._last_sample_epoch = now_epoch
            self._persist(sample)
        except Exception as exc:  # noqa: BLE001 — the tick must survive
            error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "disk-watchdog sampler: tick error on %s — %s",
                self._mount,
                error,
            )
        finally:
            cost = time.perf_counter() - t0
            with self._lock:
                self._last_cost_s = cost
                self._recent_costs.append(cost)
            self._last_error = error
            self._tick_count += 1
        if self._on_tick is not None:
            try:
                self._on_tick(sample)
            except Exception:  # noqa: BLE001 — a hook never kills the tick
                logger.warning(
                    "disk-watchdog sampler: on_tick hook failed",
                    exc_info=True,
                )
        if sample is not None and self._on_sample is not None:
            try:
                self._on_sample(sample)
            except Exception:  # noqa: BLE001 — the consumer never kills the tick
                logger.warning(
                    "disk-watchdog sampler: on_sample consumer failed",
                    exc_info=True,
                )
        if sample is not None:
            # ONE REAL sample = ONE counter increment (the sampler's own
            # accounting — the liveness surface must not depend on the
            # consumer hook, which a manual tick mutes).
            try:
                from . import liveness

                liveness.record_sample()
            except Exception:  # noqa: BLE001 — metrics never kill the tick
                logger.warning(
                    "disk-watchdog sampler: sample counter increment failed",
                    exc_info=True,
                )
        return sample

    def _persist(self, sample: Sample) -> None:
        """Persist the sample to Postgres IN-PROCESS (the daemon's own
        engine). A persist failure is counted, never fatal."""
        try:
            from daemon.models.disk_watchdog import DiskWatchdogSample

            row = DiskWatchdogSample(
                mount=sample.mount,
                ts=sample.ts,
                size_bytes=sample.size_bytes,
                used_bytes=sample.used_bytes,
                avail_bytes=sample.avail_bytes,
                used_ratio=sample.used_ratio,
            )
            storage.insert_sample(self._engine, row)
        except Exception as exc:  # noqa: BLE001 — never fatal
            self._persist_errors += 1
            logger.warning(
                "disk-watchdog sampler: sample persist failed (%s: %s)",
                type(exc).__name__,
                exc,
            )
