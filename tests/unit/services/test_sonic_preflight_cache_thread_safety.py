"""Thread-safety pins for the sonic pre-flight module caches (f1-cachelocks).

WHY THIS LEG EXISTS
-------------------
``f1-offloop-route`` moves the sync spawn onto a worker thread for sonic
agents, so TWO ``run_sonic_preflight`` calls can run CONCURRENTLY in one
process.  The module caches — ``_FAILURE_CACHE`` and ``_CATALOG_CACHE``
— are PROCESS-GLOBAL dicts, and before f1-cachelocks they were
unlocked.  This leg pins the locks:

* NO EXCEPTION / NO DEADLOCK — a 16-thread storm over every mutating
  path of both caches must leave every thread finished (a join timeout
  catches a deadlock, e.g. a plain ``Lock`` re-entering itself);
* DICT CONSISTENCY — every stored ``CacheEntry`` carries its own key,
  every entry's fields are well-formed, expiry-pops never surface a
  torn entry, and ``clear_failure_cache`` leaves an empty dict;
* THE DEDUPE INVARIANT — a concurrent COLD burst on
  ``_catalog_drift_check`` (all workers miss the cache simultaneously)
  performs EXACTLY ONE ``fetch_catalog`` call: the first thread fetches
  under ``_CATALOG_LOCK``, every waiter blocks at most one fetch
  timeout and then hits the fresh cache.

NEGATIVE CONTROL (the teeth)
----------------------------
The same cold burst is re-run with BOTH locks replaced by no-op context
managers; there the dedupe check MUST FAIL (measured fetch count > 1 —
with the release-barrier + slow-fake design it is deterministically one
fetch per worker).  A pin that cannot fail is decoration, not a pin.

HERMETIC
--------
``fetch_catalog`` is stubbed with a counting fake, ``sp.httpx`` is a
tripwire (ANY attribute access raises — no socket is ever opened), and
no database is touched.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from daemon.services import sonic_preflight as sp

WORKERS = 16  # the concurrency floor required by the module brief
JOIN_TIMEOUT_S = 60.0
CATALOG_FAKE_SLEEP_S = 0.1  # widens the miss window for the burst
FAKE_CATALOG = ["agentic", "coding", "vision", "agentic-ha"]


class NetworkTripwire:
    """Any attribute access raises — the leg must NEVER touch the network."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(
            f"NETWORK TRIPWIRE: the leg must never contact a provider "
            f"(attempted httpx.{name})"
        )


class _NoOpLock:
    """The NEGATIVE-CONTROL lock: a context manager that guards nothing."""

    def __enter__(self) -> "_NoOpLock":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


class _CountingCatalog:
    """A counting fake ``fetch_catalog`` (the injectable seam)."""

    def __init__(self, catalog: list[str] | None = None, sleep_s: float = 0.0):
        self._catalog = list(catalog) if catalog is not None else list(FAKE_CATALOG)
        self._sleep_s = sleep_s
        self.calls = 0
        self._calls_lock = threading.Lock()

    def __call__(self, *, base_url: str, api_key: str, timeout_s: float) -> list[str]:
        with self._calls_lock:
            self.calls += 1
        if self._sleep_s > 0:
            time.sleep(self._sleep_s)
        return list(self._catalog)


@pytest.fixture(autouse=True)
def _hermetic_preflight(monkeypatch: pytest.MonkeyPatch):
    """No network, empty caches, original locks, per-test isolation."""
    monkeypatch.setattr(sp, "httpx", NetworkTripwire())
    monkeypatch.setattr(sp, "fetch_catalog", _CountingCatalog())
    with sp._CATALOG_LOCK:
        sp._CATALOG_CACHE.clear()
    with sp._FAILURE_CACHE_LOCK:
        sp._FAILURE_CACHE.clear()
    yield


def _run_catalog_burst(fake: _CountingCatalog) -> tuple[list[BaseException], int]:
    """Release WORKERS threads at a barrier into ``_catalog_drift_check``.

    All workers share ONE cache key (same base_url + api_key), so the
    burst is a COLD burst: every worker misses before the first store
    lands (the fake fetch sleeps, widening the miss window).
    """
    barrier = threading.Barrier(WORKERS)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait(timeout=10.0)
            stale, unmapped = sp._catalog_drift_check(
                base_url="https://preflight-thread-test.invalid/v1",
                api_key="thread-test-key",
                member_map={},
                timeout_s=5.0,
                ttl_s=60.0,
            )
            assert isinstance(stale, list) and isinstance(unmapped, list)
        except BaseException as exc:  # noqa: BLE001 — collected, not raised
            errors.append(exc)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(WORKERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=JOIN_TIMEOUT_S)
    stuck = [thread for thread in threads if thread.is_alive()]
    assert not stuck, (
        f"DEADLOCK: {len(stuck)}/{WORKERS} workers stuck in "
        f"_catalog_drift_check after {JOIN_TIMEOUT_S}s"
    )
    return errors, fake.calls


def test_catalog_cold_burst_fetches_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """THE DEDUPE INVARIANT: a concurrent cold burst fetches EXACTLY once."""
    fake = _CountingCatalog(sleep_s=CATALOG_FAKE_SLEEP_S)
    monkeypatch.setattr(sp, "fetch_catalog", fake)
    errors, fetch_count = _run_catalog_burst(fake)
    assert errors == [], f"catalog burst raised: {errors!r}"
    assert fetch_count == 1, (
        f"DEDUPE BROKEN under the real lock: {fetch_count} fetches for a "
        f"{WORKERS}-thread cold burst (want exactly 1)"
    )
    # The cache now carries the fresh entry for the burst key.  The read is
    # taken UNDER the lock (the dict is never read unguarded, anywhere in
    # this file) — the workers are already joined here, so the value is
    # stable, but the discipline is unconditional.
    with sp._CATALOG_LOCK:
        catalog_entries = dict(sp._CATALOG_CACHE)
    assert len(catalog_entries) == 1


def test_negative_control_burst_without_locks_breaks_dedupe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TEETH: with no-op locks the same burst MUST fetch more than once."""
    fake = _CountingCatalog(sleep_s=CATALOG_FAKE_SLEEP_S)
    monkeypatch.setattr(sp, "fetch_catalog", fake)
    monkeypatch.setattr(sp, "_CATALOG_LOCK", _NoOpLock())
    monkeypatch.setattr(sp, "_FAILURE_CACHE_LOCK", _NoOpLock())
    errors, fetch_count = _run_catalog_burst(fake)
    assert errors == [], f"no-op burst raised: {errors!r}"
    # The POINT of the control: WITHOUT the locks the catalog is NOT
    # fetched exactly once.  The EXACT count is NOT pinned — it depends on
    # the size of the miss window (0.1 s) versus the workers' scheduling:
    # on a loaded box some workers can dedupe by themselves and the count
    # lands BELOW the worker count.  Pinning it would make this control
    # fail for the WRONG reason (a timing artefact, not a lock removal).
    assert fetch_count > 1, (
        f"NEGATIVE CONTROL HAS NO TEETH: only {fetch_count} fetch(es) with "
        f"both locks replaced by no-ops — the dedupe check did NOT fail, "
        f"so this leg cannot detect a lock removal"
    )


def test_failure_cache_thread_storm_is_consistent() -> None:
    """16 threads × mixed store/lookup/expire/clear — no exception, no torn state."""
    barrier = threading.Barrier(WORKERS)
    errors: list[BaseException] = []
    rounds = 150
    key_pool = [
        sp.provider_fingerprint("https://preflight-thread-test.invalid/v1", f"member-{i}", "thread-test-key")
        for i in range(8)
    ]
    known_reasons = {"quota", "timeout", "auth"}

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=10.0)
            for round_ in range(rounds):
                key = key_pool[(idx + round_) % len(key_pool)]
                op = round_ % 6
                if op == 0:
                    sp.store_failure_cache(
                        key, reason="quota", detail=f"w{idx}", ttl_s=60.0
                    )
                elif op == 1:
                    sp.store_cached_outcome(
                        key, ok=False, reason="timeout", detail=f"w{idx}", ttl_s=60.0
                    )
                elif op == 2:
                    entry = sp.lookup_cached_outcome(key)
                    if entry is not None:
                        assert entry.key == key, "torn entry: key mismatch"
                        assert entry.reason in known_reasons
                elif op == 3:
                    # ttl <= 0 is a no-op write — must not raise under load
                    sp.store_cached_outcome(
                        key, ok=True, reason="pass", detail=f"w{idx}", ttl_s=-1.0
                    )
                elif op == 4:
                    # near-instant expiry → exercises the expire-pop path.
                    # THREAD-PRIVATE key: no other worker writes it, so the
                    # "expired ⇒ None" assertion is deterministic even while
                    # the other 15 workers hammer the shared pool.
                    private_key = f"{key_pool[0]}|expire-{idx}"
                    sp.store_cached_outcome(
                        private_key, ok=False, reason="auth", detail=f"w{idx}", ttl_s=0.001
                    )
                    time.sleep(0.002)
                    assert sp.lookup_cached_outcome(private_key) is None
                else:
                    if round_ % 12 == 5:
                        # The clear path, exercised under contention.  The
                        # dict MUST NOT be read directly here: the other 15
                        # workers are still storing, so an unguarded read
                        # is a false red (and can raise "dictionary changed
                        # size during iteration").  Snapshot UNDER the lock
                        # and assert the SHAPE, not emptiness — a concurrent
                        # store may legitimately re-populate the dict right
                        # after the clear, so "is it empty?" is not a
                        # well-posed question while workers run.  The
                        # emptiness claim is asserted deterministically
                        # AFTER the storm (single-threaded, below).
                        sp.clear_failure_cache()
                        with sp._FAILURE_CACHE_LOCK:
                            after_clear = dict(sp._FAILURE_CACHE)
                        for cleared_key, cleared_entry in after_clear.items():
                            assert cleared_entry.key == cleared_key, (
                                f"torn entry after clear: dict key "
                                f"{cleared_key!r} vs entry key "
                                f"{cleared_entry.key!r}"
                            )
                    else:
                        sp.store_failure_cache(
                            key, reason="quota", detail=f"w{idx}", ttl_s=60.0
                        )
        except BaseException as exc:  # noqa: BLE001 — collected, not raised
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(idx,), daemon=True)
        for idx in range(WORKERS)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=JOIN_TIMEOUT_S)
    stuck = [thread for thread in threads if thread.is_alive()]
    assert not stuck, (
        f"DEADLOCK: {len(stuck)}/{WORKERS} workers stuck in the failure-cache "
        f"storm after {JOIN_TIMEOUT_S}s (plain-Lock re-entry?)"
    )
    assert errors == [], f"failure-cache storm raised: {errors!r}"

    # Post-storm dict consistency: every remaining entry is well-formed
    # and its key agrees with its dict key.
    with sp._FAILURE_CACHE_LOCK:
        snapshot = dict(sp._FAILURE_CACHE)
    for key, entry in snapshot.items():
        assert entry.key == key, f"torn entry: dict key {key!r} vs entry key {entry.key!r}"
        assert entry.reason in known_reasons
        assert isinstance(entry.expires_at, float)
        assert entry.ok is False  # only failures were stored successfully
    # And every live entry still resolves through the public API.
    for key in snapshot:
        resolved = sp.lookup_cached_outcome(key)
        if resolved is not None:
            assert resolved.key == key

    # The clear path, asserted DETERMINISTICALLY: every worker has been
    # joined, so nothing writes concurrently here.  The read is taken under
    # the lock (the dict is never read unguarded, anywhere in this file).
    sp.clear_failure_cache()
    with sp._FAILURE_CACHE_LOCK:
        cleared = dict(sp._FAILURE_CACHE)
    assert cleared == {}, (
        f"clear_failure_cache left residue: {sorted(cleared)}"
    )


def test_mixed_cache_workload_never_deadlocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both caches hammered AT ONCE — no cross-lock deadlock (locks never nest)."""
    fake = _CountingCatalog(sleep_s=CATALOG_FAKE_SLEEP_S)
    monkeypatch.setattr(sp, "fetch_catalog", fake)
    errors: list[BaseException] = []
    catalog_threads = 8
    failure_threads = WORKERS - catalog_threads
    barrier = threading.Barrier(WORKERS)
    key_pool = [
        sp.provider_fingerprint("https://preflight-thread-test.invalid/v1", f"member-{i}", "mixed-key")
        for i in range(4)
    ]

    def catalog_worker() -> None:
        try:
            barrier.wait(timeout=10.0)
            for _ in range(5):
                sp._catalog_drift_check(
                    base_url="https://preflight-thread-test.invalid/v1",
                    api_key="mixed-key",
                    member_map={},
                    timeout_s=5.0,
                    ttl_s=60.0,
                )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    def failure_worker(idx: int) -> None:
        try:
            barrier.wait(timeout=10.0)
            for round_ in range(120):
                key = key_pool[(idx + round_) % len(key_pool)]
                if round_ % 3 == 0:
                    sp.store_failure_cache(key, reason="quota", detail="mixed", ttl_s=60.0)
                elif round_ % 3 == 1:
                    sp.lookup_cached_outcome(key)
                else:
                    sp.clear_failure_cache()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=catalog_worker, daemon=True) for _ in range(catalog_threads)]
    threads += [
        threading.Thread(target=failure_worker, args=(idx,), daemon=True)
        for idx in range(failure_threads)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=JOIN_TIMEOUT_S)
    stuck = [thread for thread in threads if thread.is_alive()]
    assert not stuck, (
        f"DEADLOCK under the mixed workload: {len(stuck)} stuck threads — "
        f"a lock-order inversion or nested acquisition exists"
    )
    assert errors == [], f"mixed workload raised: {errors!r}"
    assert fake.calls == 1, (
        f"mixed workload broke catalog dedupe: {fake.calls} fetches (want 1)"
    )
