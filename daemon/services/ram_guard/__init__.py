"""``ram_guard`` — the RAM-based auto-termination guard (measurement substrate).

Contract: architecture-recommendation.md §4 (the frozen contracts),
§7 (the module decomposition + the import freeze), §15 B7 (the emitter
interface), §15 B15 (the phase ownership), phase2-plan.md T1.

**The import freeze (§7 / §15 B7, verbatim):**

    Import direction: `tools/* → ram_guard` only; `ram_guard → stdlib` only. `ram_guard` imports NOTHING from `daemon/` — no `tools/*`, no `resource_monitor`, no `repositories`, no `event_bus`, no `main_loop_bridge`, no `bash_spawn_reaper`. The event dependency is satisfied by an INJECTED callable (`RamBreachEmitter`), whose implementation lives OUTSIDE the package (`daemon/services/ram_guard_events.py`) and is wired at the composition root (the FastAPI lifespan).

**The module decomposition (§7, frozen):**

    daemon/services/ram_guard/
      __init__.py     facade: get_ram_guard(), register/read_verdict/release
      tree_reader.py  scan_proc / resolve_members / read_tree_rss / read_tree_pss / exceeds  (pure, injectable)
      ceiling.py      derive_ceiling_bytes + resolve_execution_ceiling — the DERIVED per-command ceiling clamp(0.50 × MemAvailable-at-spawn, 256 MiB floor, 4 GiB hard cap), re-derived per spawn; the EXPLICIT RAM_GUARD_CEILING_MIB path is NOT clamped (pure, injectable roots)
      verdict.py      SpawnRecord, PeakRecord, breach predicate, OVERCOUNTED re-arm
      ladder.py       ram_kill_ladder + P0–P7 + the P8 post-kill probe + the grace slice constant
      guard.py        the TWO threads (tick + execution lane) + registry + pending set + GuardCounters + liveness sweep + the emitter call site
      errors.py       format_ram_envelope (one producer, two surfaces) + build_ram_event_payload (the allow-list)
      events.py       RamBreachEmitter type alias ONLY (stdlib typing; no emitter implementation here)
    daemon/services/ram_guard_events.py   OUTSIDE the package: the bus-backed emitter impl + the loop bridge

**Phase ownership (§15 B15, verbatim):**

    Phase 2 owns the event HOOK, the DQ6 consumer-gate artifact (pins-only), the execution-lane thread, and the ceiling detector (ceiling.py).
    Phase 5 owns the event EMITTER, the loop bridge, the lifespan wiring AND the lifespan construction (app.state.ram_guard), and the root-Config wiring of RamGuardConfig.
    Phase 7 owns the operator documentation and the honesty set (fifteen items).
"""

from __future__ import annotations

import threading
from typing import Optional

from .events import RamBreachEmitter
from .guard import GuardCounters, RamGuard
from .verdict import SpawnRecord

# ── The composition-root slot ──────────────────────────────────────────────

#: The current guard.  ``None`` until the composition root (the FastAPI
#: lifespan — PHASE 5) installs one; the facade calls are then
#: complete no-ops, which is the OFF posture (arch §4.6 item 6).
_guard: Optional[RamGuard] = None
_guard_lock = threading.Lock()


def get_ram_guard() -> Optional[RamGuard]:
    """The installed guard (or ``None`` when the guard is OFF/unwired)."""
    return _guard


def set_ram_guard(guard: Optional[RamGuard]) -> None:
    """Install (or clear) the guard — the composition root's call.

    Phase 5's lifespan owns this; the facade exists so the tool lanes
    never import ``guard.py`` directly.
    """
    global _guard
    with _guard_lock:
        _guard = guard


# ── The DRAIN GATE (the daemon's shutdown arm) ─────────────────────────────

#: The PROCESS-GLOBAL drain latch.  ``True`` while the daemon is DRAINING
#: (shutting down).
#:
#: **Why it exists (the 2026-12-27 v0.33.0 promote incident).**  The
#: daemon entered its graceful shutdown while turns were still running
#: tools.  The lifespan's ram-guard teardown clears the installed guard
#: BEFORE the drain completes, so every in-flight turn's next spawn took
#: the UN-CONTAINED fallback — a DIRECT CHILD of the daemon, inside the
#: daemon's cgroup.  The launcher then SIGKILLed that cgroup at 70 s
#: ("child pid ... still alive after 70s - SIGKILL last resort") and the
#: kill landed on ``git worktree remove`` 0.985 s after its spawn: 2,919
#: tracked files deleted, no git verb in any log.
#:
#: The latch closes that window: while it is armed, a spawn that would
#: run UN-CONTAINED (a direct child of the daemon) is REFUSED with the
#: typed reason ``daemon_draining`` BEFORE the child is started.  A
#: CONTAINED execution (the transient-unit lane — a sibling unit that
#: survives the daemon's death) is NOT refused.
#:
#: **It is armed by the SHUTDOWN paths only** — the FastAPI lifespan's
#: shutdown handler (the TOP of its sequence, before the ram-guard
#: teardown) and the manager's own ``shutdown()``.  It is never armed by
#: a spawn, an admission or a tool call.
_spawn_draining: bool = False
_spawn_draining_lock = threading.Lock()


def set_spawn_draining(flag: bool) -> None:
    """Arm (or disarm) the drain gate — the shutdown paths' call.

    Idempotent: arming an armed latch is a no-op, and disarming a
    disarmed latch is a no-op.  The latch is deliberately NOT reset by
    the guard's own teardown (``set_ram_guard(None)``) — that teardown is
    exactly the moment the un-contained fallback OPENS, so the latch must
    already be armed by then.
    """
    global _spawn_draining
    with _spawn_draining_lock:
        _spawn_draining = bool(flag)


def is_spawn_draining() -> bool:
    """``True`` while the daemon is DRAINING (shutting down)."""
    with _spawn_draining_lock:
        return _spawn_draining


def register(**kwargs) -> Optional[SpawnRecord]:
    """Register a watched spawn (no-op when no guard is installed)."""
    guard = get_ram_guard()
    if guard is None:
        return None
    return guard.register(**kwargs)


def read_verdict(tracking_id: str) -> Optional[SpawnRecord]:
    """The verdict record for ``tracking_id`` (``None`` when unclaimed/unwired)."""
    guard = get_ram_guard()
    if guard is None:
        return None
    return guard.read_verdict(tracking_id)


def release(
    tracking_id: str, *, force: bool = False, unit_stopped: bool = False
) -> bool:
    """Release a watched spawn (no-op when no guard is installed).

    ``unit_stopped`` is the CALLER's confirmation that the record's OWN
    unit was stopped (C1's contained-exec fast path) — the facade passes
    it straight through to the guard.
    """
    guard = get_ram_guard()
    if guard is None:
        return False
    return guard.release(
        tracking_id, force=force, unit_stopped=unit_stopped
    )


def release_grant(reservation_id: str) -> bool:
    """Release an ADMISSION's in-flight ledger entry by ID (v0.32.49).

    The LEDGER-FIRST release: the lane's finally, the registration
    hand-off and the spawn-failure paths all pop the admission's
    in-flight entry by its reservation id — idempotent, never an amount
    match.  No-op when no guard is installed.
    """
    guard = get_ram_guard()
    if guard is None:
        return False
    return guard.release_grant(str(reservation_id or ""))


__all__ = [
    "GuardCounters",
    "RamBreachEmitter",
    "RamGuard",
    "SpawnRecord",
    "get_ram_guard",
    "is_spawn_draining",
    "read_verdict",
    "register",
    "release",
    "release_grant",
    "set_ram_guard",
    "set_spawn_draining",
]
