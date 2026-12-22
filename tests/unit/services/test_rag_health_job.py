"""PHASE-2 PROOF — the RAG health-probe ADAPTER (Leg A, design §2.5/§9.1 row 4).

WHAT THIS FILE PINS (design §9.1 row 17 / §9.3):

* ONE request per cycle (the 1-in-N fidelity selection);
* the HEALTH probe is OFFLOADED to a thread (its thread carries HTTP ONLY —
  no DB handle, A6) and the FIDELITY probe is awaited natively;
* SAVE-BEFORE-DELIVER: the pending notice is written at the SAME save that
  records the transition edge (``pending_notice`` is a STR,
  ``pending_since`` is a whole-second epoch INT — N-04);
* the POST-DELIVERY CLEARING WRITE (the pending is cleared only if the
  re-loaded pending still matches the delivered payload — N1a);
* the heartbeat (the owner sidecar is written after each save);
* the delivery carries the daemon's ``manager.engine``;
* **M6** — the re-delivery of an inherited pending (outside the grace
  window) **plus the FORCED RE-LOCK-FAILURE arm** (F-05: the pending is NOT
  cleared without the lock; the ``pending_clear_deferred`` marker is
  recorded and the next locked cycle clears it WITHOUT re-delivering);
* **N3** — a CAPTURED delivery clears the pending too;
* the EVENTS (the alert / recovery / undelivered edges);
* the capture-only WARNING (A10);
* the never-raises contract;
* the lock-busy skip (the peer holds the state lock);
* the DANGLING-MARKER path (a marker whose payload does NOT match the
  file's pending must NOT suppress the delivery and must be cleared);
* the CORRUPT-``pending_since`` case (the shared loader's int branch
  swallows a corrupt value ⇒ ``0`` ⇒ "no grace elapsed").

NO live RAG load: the probes are monkeypatched, the delivery is
monkeypatched, and the state file lives in ``tmp_path``.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from daemon.rag import health_probe
from daemon.rag import health_probe_ownership as ownership
from daemon.services import rag_health_job
from daemon.services.rag_health_delivery import DeliveryOutcome


# ── fakes ─────────────────────────────────────────────────────────────────


@dataclass
class _Manager:
    """The minimal Manager surface the adapter uses (``manager.engine``)."""

    engine: object = None


def _outcome(check: str, ok: bool, reason: str = "") -> health_probe.RagProbeOutcome:
    return health_probe.RagProbeOutcome(
        check=check,
        ok=ok,
        reason=reason,
        checked_at="2026-12-22T00:00:00",
        latency_ms=1,
    )


class _ProbeLog:
    """The fake probe surface — a call log + the scripted outcomes."""

    def __init__(self) -> None:
        self.health_calls: list[Any] = []
        self.fidelity_calls: list[Any] = []
        self.health_threads: list[int] = []
        self.fidelity_threads: list[int] = []
        self.health_outcome: health_probe.RagProbeOutcome = _outcome(
            "health", True
        )
        self.fidelity_outcome: health_probe.RagProbeOutcome = _outcome(
            "fidelity", True
        )
        self.raises: Exception | None = None

    def health(self, config: Any) -> health_probe.RagProbeOutcome:
        self.health_calls.append(config)
        self.health_threads.append(threading.get_ident())
        if self.raises is not None:
            raise self.raises
        return self.health_outcome

    async def fidelity(self, config: Any) -> health_probe.RagProbeOutcome:
        self.fidelity_calls.append(config)
        self.fidelity_threads.append(threading.get_ident())
        if self.raises is not None:
            raise self.raises
        return self.fidelity_outcome


class _DeliveryLog:
    """The fake delivery transport — a call log + the scripted outcomes."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.outcomes: list[DeliveryOutcome] = [
            DeliveryOutcome("ari-seat", True, False, "delivered", "msg"),
            DeliveryOutcome("ari-room", True, False, "delivered", "msg"),
        ]
        self.state_at_delivery: list[dict[str, Any]] = []

    async def __call__(self, *, message, notice_kind, engine, capture_only):
        self.calls.append(
            {
                "message": message,
                "notice_kind": notice_kind,
                "engine": engine,
                "capture_only": capture_only,
            }
        )
        return list(self.outcomes)


# ── fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def state_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The shared latch file (the single resolution point, A11)."""
    path = tmp_path / "rag-health-state.json"
    monkeypatch.setenv("RAG_HEALTH_STATE_FILE", str(path))
    monkeypatch.setenv("LIGHTRAG_HOST", "http://rag.invalid:9621")
    monkeypatch.setenv("LIGHTRAG_API_KEY", "not-a-secret")
    return path


@pytest.fixture
def probes(monkeypatch: pytest.MonkeyPatch) -> _ProbeLog:
    log = _ProbeLog()
    monkeypatch.setattr(health_probe, "probe_health", log.health)
    monkeypatch.setattr(health_probe, "probe_fidelity", log.fidelity)
    return log


@pytest.fixture
def delivery(monkeypatch: pytest.MonkeyPatch, state_path: Path) -> _DeliveryLog:
    log = _DeliveryLog()
    original = rag_health_job.rag_health_delivery.deliver_rag_health_notice

    async def _spy(*, message, notice_kind, engine, capture_only):
        # Snapshot the state file AS IT IS ON DISK at delivery time — the
        # save-before-deliver pin reads it.
        if state_path.exists():
            log.state_at_delivery.append(json.loads(state_path.read_text()))
        return await log(
            message=message,
            notice_kind=notice_kind,
            engine=engine,
            capture_only=capture_only,
        )

    monkeypatch.setattr(
        rag_health_job.rag_health_delivery,
        "deliver_rag_health_notice",
        _spy,
    )
    assert original is not None
    return log


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch):
    """The A8 INJECTABLE CLOCK — a whole-second epoch INT (never a float)."""
    state = {"now": 1_800_000_000}

    def _now() -> int:
        return int(state["now"])

    monkeypatch.setattr(rag_health_job, "_now_epoch_seconds", _now)
    return state


def _executor(manager: _Manager | None = None, *, threshold: int = 1):
    return rag_health_job.build_rag_health_probe_executor(
        lambda: manager if manager is not None else _Manager(),
        interval_s=60.0,
        threshold=threshold,
    )


def _read_state(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# ── ONE request per cycle + the offload ──────────────────────────────────


async def test_one_request_per_cycle(probes: _ProbeLog, state_path: Path):
    """ONE request per cycle — the 1-in-N selection (2 health + 1 fidelity)."""
    executor = _executor()
    for _ in range(3):
        await executor()

    assert len(probes.health_calls) == 2, (
        "the health GET runs on 2 of every 3 cycles"
    )
    assert len(probes.fidelity_calls) == 1, (
        "the fidelity POST runs on 1 of every 3 cycles"
    )
    assert len(probes.health_calls) + len(probes.fidelity_calls) == 3


async def test_the_health_probe_is_offloaded_to_a_thread(
    probes: _ProbeLog, state_path: Path
):
    """A6 — the health probe runs OFF the event loop (HTTP only, no DB)."""
    executor = _executor()
    await executor()

    assert probes.health_threads, "the health probe did not run"
    assert probes.health_threads[0] != threading.get_ident(), (
        "the health probe must run in a worker thread (asyncio.to_thread) — "
        "it must never block the daemon's event loop"
    )


async def test_the_fidelity_probe_is_awaited_natively(
    probes: _ProbeLog, state_path: Path
):
    """The fidelity probe is awaited NATIVELY (it is already async)."""
    probes.fidelity_outcome = _outcome("fidelity", True)
    state = health_probe.RagHealthState(cycles=2)
    health_probe.save_state_atomic(state_path, state)

    executor = _executor()
    await executor()

    assert probes.fidelity_calls, "the fidelity probe did not run"
    assert probes.fidelity_threads[0] == threading.get_ident(), (
        "the fidelity probe is awaited natively (no thread offload)"
    )


# ── save-before-deliver + the pending fields' TYPES ──────────────────────


async def test_the_pending_is_saved_before_the_delivery(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """E8 — the pending is written at the SAME save as the edge.

    A daemon death between the save and the delivery must not lose the
    alert: the pending notice is on disk BEFORE the transport runs.
    """
    probes.health_outcome = _outcome("health", False, "connection refused")

    executor = _executor(threshold=1)
    await executor()

    assert delivery.calls, "the alert was never delivered"
    assert delivery.state_at_delivery, "the delivery never observed the state"
    on_disk = delivery.state_at_delivery[0]
    assert on_disk["pending_notice"] == "alert", (
        "the pending notice must be ON DISK before the delivery runs"
    )
    assert isinstance(on_disk["pending_notice"], str), (
        "pending_notice is a STR"
    )
    assert isinstance(on_disk["pending_since"], int), (
        "pending_since is a whole-second epoch INT (never a float — a "
        f"float reloads as a STRING and breaks the grace comparison); got "
        f"{type(on_disk['pending_since']).__name__}"
    )
    assert not isinstance(on_disk["pending_since"], bool)
    assert on_disk["pending_since"] > 0


async def test_the_state_file_never_carries_a_float_pending_since(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """N-04 — the persisted ``pending_since`` is an INT (the loader's int
    branch is the only branch that keeps it numeric)."""
    probes.health_outcome = _outcome("health", False, "connection refused")
    executor = _executor(threshold=1)
    await executor()

    raw = state_path.read_text(encoding="utf-8")
    assert '"pending_since": ' in raw
    value = _read_state(state_path)["pending_since"]
    assert isinstance(value, int) and not isinstance(value, bool)
    # The reload must keep it numeric (the int branch, NOT the str branch).
    assert isinstance(health_probe.load_state(state_path).pending_since, int)


# ── the post-delivery clearing write ─────────────────────────────────────


async def test_the_post_delivery_clear_removes_the_pending(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """N1a — a delivered pending is CLEARED by the post-delivery write."""
    probes.health_outcome = _outcome("health", False, "connection refused")

    executor = _executor(threshold=1)
    await executor()

    final = _read_state(state_path)
    assert final["pending_notice"] == "", (
        "the delivered pending must be cleared"
    )
    assert final["pending_since"] == 0


async def test_a_failed_delivery_keeps_the_pending(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """A FAILED delivery leaves the pending set (the retry is intended)."""
    probes.health_outcome = _outcome("health", False, "connection refused")
    delivery.outcomes = [
        DeliveryOutcome("ari-seat", False, False, "failed", "msg"),
        DeliveryOutcome("ari-room", False, False, "failed", "msg"),
    ]

    executor = _executor(threshold=1)
    await executor()

    final = _read_state(state_path)
    assert final["pending_notice"] == "alert", (
        "a failed delivery must leave the pending set (the next cycle "
        "retries)"
    )


async def test_n3_a_captured_delivery_clears_the_pending(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """N3 — the clear predicate is ``delivered=True`` OR ``captured=True``."""
    probes.health_outcome = _outcome("health", False, "connection refused")
    delivery.outcomes = [
        DeliveryOutcome("ari-seat", False, True, "captured", "msg"),
        DeliveryOutcome("ari-room", False, True, "captured", "msg"),
    ]

    executor = _executor(threshold=1)
    await executor()

    final = _read_state(state_path)
    assert final["pending_notice"] == "", (
        "a CAPTURED delivery is evidence — it must clear the pending too "
        "(otherwise the pending accumulates forever in rig mode)"
    )


# ── the heartbeat + the engine ───────────────────────────────────────────


async def test_the_heartbeat_is_written_after_the_save(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """§5.3 item 2 — the owner heartbeat is written after EACH save."""
    executor = _executor()
    await executor()

    sidecar = ownership.owner_sidecar_path(str(state_path))
    assert sidecar.exists(), f"the owner sidecar was not written: {sidecar}"
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    assert payload["owner"] == "daemon"
    assert payload["pid"] == os.getpid()
    assert isinstance(payload["ts"], float), (
        "the sidecar ts is an epoch FLOAT (its own schema — it never "
        "travels through the shared loader)"
    )


async def test_the_delivery_carries_the_manager_engine(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """§2.4 — the delivery reuses the runner's transport with the daemon's
    sync engine (``manager.engine``)."""
    probes.health_outcome = _outcome("health", False, "connection refused")
    manager = _Manager(engine=object())
    executor = _executor(manager)
    await executor()

    assert delivery.calls, "no delivery happened"
    assert delivery.calls[0]["engine"] is manager.engine, (
        "the delivery must receive the daemon's engine (manager.engine)"
    )


# ── M6 — the re-delivery + the FORCED RE-LOCK-FAILURE arm ───────────────


def _seed_pending(
    path: Path,
    *,
    pending_since: int,
    notice: str = "alert",
    marker: str = "",
) -> None:
    state = health_probe.RagHealthState(
        cycles=5,
        alert_active=True,
        health_consecutive_failures=3,
        health_first_failure_at="2026-12-22T00:00:00",
        last_failure_at="2026-12-22T00:00:00",
        last_failure_reason="connection refused",
        last_probe_at="2026-12-22T00:00:00",
        pending_notice=notice,
        pending_since=pending_since,
        pending_clear_deferred=marker,
    )
    health_probe.save_state_atomic(path, state)


async def test_m6_an_inherited_pending_is_re_delivered_after_the_grace(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """M6 — an inherited pending is re-delivered ONCE (outside the grace)."""
    grace = rag_health_job.PENDING_GRACE_SECONDS_DEFAULT
    _seed_pending(state_path, pending_since=clock["now"] - grace - 1)
    probes.health_outcome = _outcome("health", False, "still failing")

    executor = _executor(threshold=3)
    await executor()

    assert len(delivery.calls) == 1, (
        "the inherited pending must be re-delivered once"
    )
    assert delivery.calls[0]["notice_kind"] == "alert"
    final = _read_state(state_path)
    assert final["pending_notice"] == "", "the re-delivered pending is cleared"


async def test_m6_an_inherited_pending_inside_the_grace_is_not_re_delivered(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """N1b — inside the grace window the writer's delivery is protected."""
    _seed_pending(state_path, pending_since=clock["now"])
    probes.health_outcome = _outcome("health", False, "still failing")

    executor = _executor(threshold=3)
    await executor()

    assert not delivery.calls, (
        "a pending inside the grace window must NOT be re-delivered"
    )
    assert _read_state(state_path)["pending_notice"] == "alert"


async def test_m6_the_forced_re_lock_failure_defers_the_clear(
    probes: _ProbeLog,
    delivery: _DeliveryLog,
    state_path: Path,
    clock,
    monkeypatch: pytest.MonkeyPatch,
):
    """F-05 — the FORCED RE-LOCK-FAILURE arm.

    The writer CANNOT re-take the flock after a successful delivery ⇒ the
    pending is NOT cleared (a clear without the lock would race the peer),
    the payload is kept in memory, and the NEXT locked cycle stamps the
    durable ``pending_clear_deferred`` marker and clears the pending
    WITHOUT re-delivering it.
    """
    probes.health_outcome = _outcome("health", False, "connection refused")

    real_lock = ownership.state_lock
    calls = {"n": 0}

    @contextmanager
    def _flaky_lock(state_path: str):
        calls["n"] += 1
        acquired = calls["n"] == 1  # the FIRST lock (the cycle) succeeds
        yield acquired

    monkeypatch.setattr(ownership, "state_lock", _flaky_lock)

    saves: list[tuple[str, str, int]] = []
    real_save = health_probe.save_state_atomic

    def _spy_save(path, state):
        saves.append(
            (
                getattr(state, "pending_notice", ""),
                getattr(state, "pending_clear_deferred", ""),
                int(getattr(state, "pending_since", 0) or 0),
            )
        )
        return real_save(path, state)

    monkeypatch.setattr(health_probe, "save_state_atomic", _spy_save)

    marks: list[tuple[str, int]] = []
    real_mark = ownership.mark_pending_delivered

    def _spy_mark(state, *, kind, since):
        marks.append((kind, int(since)))
        return real_mark(state, kind=kind, since=since)

    monkeypatch.setattr(ownership, "mark_pending_delivered", _spy_mark)

    executor = _executor(threshold=1)
    await executor()

    # 1) the delivery happened, 2) the pending was NOT cleared.
    assert len(delivery.calls) == 1
    after_first = _read_state(state_path)
    assert after_first["pending_notice"] == "alert", (
        "a pending cleared WITHOUT the lock would race the peer — the "
        "re-lock failure must leave the pending set"
    )
    assert not marks, (
        "the marker is stamped by the NEXT locked cycle (not by the cycle "
        "whose re-lock failed)"
    )

    # 3) the marker is recorded (durably, by the NEXT locked cycle) and the
    #    pending is cleared WITHOUT a second delivery.
    #
    # WHICH PATH CYCLE 2 TAKES (F-05, Leg A) — read this before "improving"
    # the assertion: the clear is driven by the IN-MEMORY ``deferred_clear``
    # payload that cycle 1 carried across the await boundary (Leg A holds
    # it in a closure cell), NOT by a marker read back off the disk.  Cycle
    # 2 re-takes the lock, calls ``mark_pending_delivered`` to STAMP that
    # in-memory payload into the freshly loaded state, and then clears the
    # pending in the SAME save — so the marker is durable only for the
    # instant of that one atomic write (Leg B, a separate process, reads
    # its marker back off the disk instead; that is the sibling's leg and
    # it is pinned by the runner's own receipt).  What THIS test proves is
    # the two observable consequences: the pending survives cycle 1 (it is
    # NOT cleared without the lock) and cycle 2 clears it WITHOUT a second
    # delivery, carrying the payload that was actually delivered.
    monkeypatch.setattr(ownership, "state_lock", real_lock)
    await executor()

    assert len(delivery.calls) == 1, (
        "the deferred clear must NOT re-deliver the notice"
    )
    final = _read_state(state_path)
    assert final["pending_notice"] == "", (
        "the next locked cycle must clear the already-delivered pending"
    )
    assert marks, (
        "the pending_clear_deferred marker must be RECORDED (durably, under "
        "the lock) before the pending is cleared — a missing marker record "
        "is the RED"
    )
    kind, since = marks[-1]
    assert kind == "alert", marks
    assert since == int(after_first["pending_since"]), (
        "the marker must carry the DELIVERED payload ('<kind>:<pending_since>')"
    )


# ── the DANGLING-MARKER path ─────────────────────────────────────────────


async def test_a_dangling_marker_does_not_suppress_the_delivery(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """A marker whose payload does NOT match the file's pending must NOT
    suppress the delivery — and it must be CLEARED (self-healing).

    A parseable-but-mismatched marker that merely PRESENCE-checked would
    permanently kill the alert channel for that state file.
    """
    grace = rag_health_job.PENDING_GRACE_SECONDS_DEFAULT
    _seed_pending(
        state_path,
        pending_since=clock["now"] - grace - 1,
        marker="alert:999999",  # a payload that does NOT match
    )
    probes.health_outcome = _outcome("health", False, "still failing")

    executor = _executor(threshold=3)
    await executor()

    assert len(delivery.calls) == 1, (
        "a DANGLING marker must not suppress the delivery (a bounded "
        "duplicate is the correct failure mode)"
    )
    final = _read_state(state_path)
    assert final["pending_clear_deferred"] == "", (
        "the state file must never retain a marker that does not match its "
        "pending (self-healing)"
    )


async def test_a_matching_marker_suppresses_the_re_delivery(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """The MATCHING marker means "already delivered — await only the
    clear": neither leg may re-deliver it."""
    grace = rag_health_job.PENDING_GRACE_SECONDS_DEFAULT
    since = clock["now"] - grace - 1
    _seed_pending(state_path, pending_since=since, marker=f"alert:{since}")
    probes.health_outcome = _outcome("health", False, "still failing")

    executor = _executor(threshold=3)
    await executor()

    assert not delivery.calls, (
        "a pending carrying its deferred-clear marker was ALREADY "
        "delivered — it must not be re-delivered"
    )
    final = _read_state(state_path)
    assert final["pending_notice"] == "", (
        "the locked cycle clears the already-delivered pending"
    )
    assert final["pending_clear_deferred"] == ""


# ── the CORRUPT pending_since ────────────────────────────────────────────


async def test_a_corrupt_pending_since_loads_as_zero(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """The shared loader's int branch SWALLOWS a corrupt ``pending_since``.

    The loader coerces numerically only ``bool`` and ``int`` defaults; an
    unparseable value falls through to the declared default (``0``) — so
    the loaded value is the INT ``0`` (never a string) and the grace
    window reads as "no grace elapsed" ⇒ the pending is re-delivered.
    """
    state_path.write_text(
        json.dumps(
            {
                "cycles": 5,
                "alert_active": True,
                "pending_notice": "alert",
                "pending_since": "not-a-number",
            }
        ),
        encoding="utf-8",
    )
    loaded = health_probe.load_state(state_path)
    assert loaded.pending_since == 0, (
        "a corrupt pending_since must load as the INT default 0 (the "
        f"loader skips the unparseable value); got {loaded.pending_since!r}"
    )
    assert isinstance(loaded.pending_since, int)

    probes.health_outcome = _outcome("health", False, "still failing")
    executor = _executor(threshold=3)
    await executor()

    assert len(delivery.calls) == 1, (
        "a corrupt pending_since means 'no grace elapsed' — the pending is "
        "re-delivered (the clearing write must still happen)"
    )


# ── the events ───────────────────────────────────────────────────────────


async def test_the_alert_edge_emits_the_alert_event(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, monkeypatch
):
    """§2.4 — the alert edge emits ``rag_health_alert_fired``."""
    from daemon.services import event_registry

    event_registry.reset_for_tests()
    probes.health_outcome = _outcome("health", False, "connection refused")

    executor = _executor(threshold=1)
    await executor()

    entries = event_registry.recent("rag_health_alert_fired")
    assert entries, (
        "the alert edge must emit the rag_health_alert_fired event "
        "(the in-process ring is the observability surface)"
    )
    dims = entries[-1]["dims"]
    assert dims.get("host"), dims
    assert dims.get("check") == "health", dims
    assert dims.get("owner") == "daemon", dims
    assert "threshold" in dims, dims


async def test_the_recovery_edge_emits_the_recovered_event(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, clock
):
    """§2.4 — the recovery edge emits ``rag_health_recovered``."""
    from daemon.services import event_registry

    event_registry.reset_for_tests()
    probes.health_outcome = _outcome("health", False, "connection refused")
    executor = _executor(threshold=1)
    await executor()

    event_registry.reset_for_tests()
    probes.health_outcome = _outcome("health", True)
    await executor()

    entries = event_registry.recent("rag_health_recovered")
    assert entries, "the recovery edge must emit rag_health_recovered"
    assert entries[-1]["dims"].get("owner") == "daemon"


async def test_a_failed_delivery_emits_the_undelivered_event(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """§2.4 — a notice a surface failed to deliver emits
    ``rag_health_notice_undelivered``."""
    from daemon.services import event_registry

    event_registry.reset_for_tests()
    probes.health_outcome = _outcome("health", False, "connection refused")
    delivery.outcomes = [
        DeliveryOutcome("ari-seat", False, False, "failed", "msg"),
        DeliveryOutcome("ari-room", False, False, "failed", "msg"),
    ]

    executor = _executor(threshold=1)
    await executor()

    entries = event_registry.recent("rag_health_notice_undelivered")
    assert entries, "a failed delivery must emit rag_health_notice_undelivered"
    assert entries[-1]["dims"].get("transition") == "alert"


# ── the capture-only WARNING (A10) ───────────────────────────────────────


def test_the_capture_only_env_is_warned_about(
    monkeypatch: pytest.MonkeyPatch, caplog
):
    """A10 — a capture-only daemon env is a SILENT DEAD ALERT: warn loudly."""
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_ONLY", "1")
    with caplog.at_level("WARNING"):
        rag_health_job.build_rag_health_probe_executor(
            lambda: _Manager(), interval_s=60.0
        )
    assert any(
        "RAG_HEALTH_CAPTURE_ONLY" in record.getMessage()
        for record in caplog.records
    ), "the capture-only mode must be warned about at build time"


@pytest.mark.parametrize("value", ["false", "0", "no", "off", "False", "NO", "OFF"])
def test_capture_only_env_false_does_not_warn(
    monkeypatch: pytest.MonkeyPatch, caplog, value: str
):
    """N1/H1 — the warning must NOT fire for false-ish values."""
    monkeypatch.setenv("RAG_HEALTH_CAPTURE_ONLY", value)
    with caplog.at_level("WARNING"):
        rag_health_job.build_rag_health_probe_executor(
            lambda: _Manager(), interval_s=60.0
        )
    assert not any(
        "RAG_HEALTH_CAPTURE_ONLY" in record.getMessage()
        and "will CAPTURE" in record.getMessage()
        for record in caplog.records
    ), f"no capture-only warning may fire for value {value!r}"


# ── the never-raises contract + the lock-busy skip ───────────────────────


async def test_the_executor_never_raises(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path, caplog
):
    """The never-raises contract — a cycle failure is an ERROR log."""
    import logging
    caplog.set_level(logging.ERROR, logger="daemon.services.rag_health_job")
    probes.raises = RuntimeError("probe exploded")

    executor = _executor()
    await executor()  # must NOT raise

    assert any(
        "probe cycle failed (never-raises contract)" in rec.message
        for rec in caplog.records
    ), "a cycle failure must emit an ERROR log"


async def test_a_busy_lock_skips_the_cycle(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """§5.3 item 4 — the peer holds the state lock ⇒ the cycle is skipped."""
    with ownership.state_lock(str(state_path)) as acquired:
        assert acquired is True
        executor = _executor()
        await executor()

    assert not probes.health_calls, (
        "a busy state lock must skip the cycle (no request, no state write)"
    )
    assert not delivery.calls


async def test_the_cycle_writes_nothing_when_the_lock_is_busy(
    probes: _ProbeLog, delivery: _DeliveryLog, state_path: Path
):
    """A skipped cycle leaves the state file untouched."""
    with ownership.state_lock(str(state_path)) as acquired:
        assert acquired is True
        executor = _executor()
        await executor()

    assert not state_path.exists(), (
        "a skipped cycle must not create or write the state file"
    )


# ── N2: the DEGRADED (None) lock refuses the clear but the cycle runs ────


async def test_n2_degraded_lock_refuses_the_clear_but_cycle_runs(
    probes: _ProbeLog,
    delivery: _DeliveryLog,
    state_path: Path,
    clock,
    monkeypatch: pytest.MonkeyPatch,
):
    """N2 — a DEGRADED (None) state lock: the cycle still runs, the
    deferred-clear is REFUSED (left for the next cycle), the pending
    survives."""
    grace = 300
    _seed_pending(state_path, pending_since=clock["now"] - grace - 1)
    probes.health_outcome = _outcome("health", False, "connection refused")

    @contextmanager
    def _degraded_lock(state_path: str):
        yield None

    monkeypatch.setattr(ownership, "state_lock", _degraded_lock)

    marks: list[tuple[str, int]] = []
    real_mark = ownership.mark_pending_delivered

    def _spy_mark(state, *, kind, since):
        marks.append((kind, int(since)))
        return real_mark(state, kind=kind, since=since)

    monkeypatch.setattr(ownership, "mark_pending_delivered", _spy_mark)

    executor = _executor(threshold=1)
    await executor()  # cycle 1 — sets deferred_clear in memory
    await executor()  # cycle 2 — degraded: must NOT stamp/clear

    assert probes.health_calls, "the cycle must still run under a degraded lock"
    assert not marks, (
        "a degraded lock must REFUSE the deferred-clear stamp "
        "(pending_clear_deferred must not be recorded)"
    )
    after = _read_state(state_path)
    assert after["pending_notice"] == "alert", (
        "the pending must survive a degraded lock (clear refused)"
    )
