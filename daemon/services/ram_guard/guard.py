"""``guard`` — the RAM guard: the TICK thread + the EXECUTION-LANE thread.

Contract: architecture-recommendation.md §4.2 (the ladder contract),
§4.3.1 (the verdict-publication ordering + the conditional releases),
§4.4 (the verdict record), §4.5 (the durable event — the HOOK lives
here), §5 (the failure paths — four death modes), §7 (the module
decomposition + the thread lifecycle), §15 B5 (the counter set),
§15 B16 (the two-thread ruling + the pending max), §15 B17 (the
"blocked" invariant), §15 B21 (the release clauses), §15 B23 (the
heartbeat fields), phase2-plan.md T10 / T13 / T14 / T15 / T23.

**The two threads (arch §4.2 / §15 B16).**

    (b) TWO dedicated daemon threads — ONE TICK THREAD and ONE EXECUTION-LANE THREAD — started/stopped together on the FastAPI lifespan (app.state.ram_guard owns both; OFF ⇒ neither thread exists). The tick thread owns registration, the ONE shared /proc scan, the RSS trigger, the peak/counter updates and the breach handoff; it never reads PSS, never signals, never sleeps beyond the poll. The execution-lane thread is the only executor of the kill path: the one-shot PSS confirm (250 ms deadline, fail-open ⇒ kill), then ram_kill_ladder (TERM → slice-probed grace → KILL → the P8 probe), then the verdict publication and the emitter call. The lane never samples and the tick never kills, so a stalled confirm can never delay a tick.

**The blocked invariant (§15 B17, verbatim):**

    no PSS read and no signal on the tick path — both live on the execution-lane thread

**The phase2 risk-row property (§15 B17, verbatim):**

    The confirm and the kill ladder run on the execution-lane thread, never on the tick thread, so a stalled smaps_rollup read can delay a kill but can never delay a tick, a measurement or the liveness sweep.

**The release clauses (§15 B21, verbatim):**

    A release of a CLAIMED record is deferred to the lane (the lane releases after publishing).
    A live watch is never ended by a lane exit; the liveness sweep owns the release at group_member_count == 0.
    The claim token is EPISODE-scoped: taken at observation, released when the episode resolves (KILLED, OVERCOUNTED re-arm, or REFUSED); OVERCOUNTED publishes no verdict — the re-armed threshold IS the episode's recorded outcome.
    The release triggers: (i) group_member_count == 0 (the tick-thread sweep); (ii) terminal resolution with an empty group (the lane); (iii) the post-kill probe confirming the group empty on the RAM path (the lane).

**The canonical Q2 predicate strings (§15 B6, verbatim).**  They are
the rule this module implements:

    the watch stays alive until the group member count reaches 0
    identity = captured pgid ∧ surviving-member group membership
    starttime gate applies to the leader only while alive
    the watch is released only at group member count 0
    group_member_count == 0

Module size rationale (band 1000-3000; the >3000 band obligation applies):
this module crossed the 3000-line band during the contained-retirement
commission (2750 -> 3198 at the commission endpoint; 3222 after this note).  The Leader's ruling for this lane is
NO structural refactor now: the new helpers are methods over self._lock
/ self._registry / self._enforcer, so there is no pure-move seam, and
splitting the concurrency core after four verified rounds would be
disproportionate risk.  The follow-up (liveness / retire helpers ->
their own module) is filed separately.  This note keeps the crossing
findable until the split lands.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from .budget import (
    DEFAULT_FLEET_RESERVE_BYTES,
    DEFAULT_RESERVE_CAP_BYTES,
    DEFAULT_RESERVE_MARGIN_BYTES,
    DEFAULT_UNMEASURED_BUDGET_BYTES,
    REASON_BUDGET_INCONSISTENT,
    AdmissionResult,
    BudgetLedger,
    BudgetSnapshot,
    item_measured_bytes,
)
from .ceiling import (
    CEILING_SOURCE_EXPLICIT,
    CEILING_SOURCE_MEM_AVAILABLE,
    MIB,
    RAM_GUARD_CEILING_FLOOR_BYTES,
    RAM_GUARD_CEILING_FRACTION,
    RAM_GUARD_CEILING_HARD_CAP_BYTES,
    resolve_execution_ceiling,
)
from .platform import MODE_REQUIRE, resolve_enforcer
from .platform.base import ArmedExecution, Capability, MemoryEnforcer
from .errors import (
    CEILING_SOURCE_FLEET_BUDGET,
    budget_int,
    budget_kind_of,
    build_ram_event_payload,
    epoch_to_iso,
    surface_for_lane,
)
from .snapshot import ExecutionEntry, LaneView, build_budget_snapshot
from .events import DurableAppend, RamBreachEmitter
from .platform.ladder import (
    STATUS_KILL_FAILED,
    is_permanent_refusal,
    ram_kill_ladder,
    platform_supported,
)
from .reasons import (
    OWNERSHIP_ENV_VAR_BY_LANE,
    REASON_BUDGET_EXHAUSTED,
    REASON_CONTAINMENT_UNAVAILABLE,
    REASON_KILL_FAILED,
    REASON_LADDER,
    REASON_LEADER_UNREADABLE,
    REASON_PLATFORM_UNSUPPORTED,
    REASON_TREE_INCOMPLETE,
    refusal_bucket,
)
from .platform.linux_proc import (
    PROC_ROOT,
    RAM_GUARD_MAX_TREE_DEPTH,
    RAM_GUARD_MAX_TREE_NODES,
    read_start_time,
    read_stat_entry,
    read_tree_pss,
    read_tree_pss_swap,
    read_tree_rss,
    read_tree_rss_swap,
    resolve_members,
    scan_env_stamp_index,
    scan_proc,
)
from .verdict import (
    STATE_KILL_FAILED,
    STATE_OVERCOUNTED,
    STATE_REFUSED,
    STATE_RELEASED,
    STATE_WATCHING,
    is_episode_resolved,
    TRIGGER_PSS_CONFIRM_UNAVAILABLE,
    TRIGGER_PSS_THRESHOLD,
    TRIGGER_RSS_THRESHOLD,
    SpawnRecord,
    breaches,
    confirm_due,
)

logger = logging.getLogger(__name__)

# ── Module constants (§15 B16 / B23 — NOT knobs) ───────────────────────────

#: The bounded pending set over the registry.  On overflow the NEWEST
#: breach is NOT claimed (its peak and ``ram_breaches_detected`` still
#: update; the state stays WATCHING) and it is re-offered next tick —
#: NO CONFIRM IS EVER SKIPPED, so ``pss_confirm_unavailable`` stays
#: reserved for a genuine confirm failure/timeout and lane congestion
#: can never fire the fairness gate.
RAM_GUARD_PENDING_MAX = 2

#: The liveness sweep's cadence (in ticks).  ~25 ticks at a 1000 ms poll
#: is ~25 s (was ~5 s at the prior 200 ms poll).
RAM_GUARD_SWEEP_EVERY_TICKS = 25

#: How many CONSECUTIVE ticks must observe the unit's ``cgroup.procs`` as
#: EMPTY before the contained execution is judged NOT ALIVE (C1's
#: liveness complement).  Two, because a just-created unit's
#: ``cgroup.procs`` can be transiently empty before the payload execs —
#: one empty observation is never enough.
RAM_GUARD_UNIT_EMPTY_TICKS = 2

#: How many CONSECUTIVE ticks the PROVEN-GONE evidence must hold before
#: the tick-rate retire leg (the orphan net) retires the record.  Two,
#: for the SAME reason as ``RAM_GUARD_UNIT_EMPTY_TICKS``: one observation
#: is never enough — the counter is reset by ANY observation that does
#: not satisfy the WHOLE predicate.
RAM_GUARD_PROVEN_GONE_TICKS = 2

#: The ORPHAN TTL backstop — the tick-age after which a 0-measured
#: reservation is reclaimed REGARDLESS of its creation shape (and
#: REGARDLESS of the F7 skip).  Fifty ticks = TWO sweep periods
#: (``RAM_GUARD_SWEEP_EVERY_TICKS`` = 25): the sweep is the only cadence
#: that reclaims a reservation the tick-rate legs cannot prove gone, so
#: the backstop is expressed in the sweep's own unit.  A module constant,
#: deliberately NOT an operator knob (the house DQ7 rule: the guard's
#: internal disciplines are constants, not settings).
RAM_GUARD_ORPHAN_TTL_TICKS = 50

#: How many holders the refusal's diagnostic carries (C2) — the TOP by
#: PAPER (the biggest paper first: that is what saturates the fleet).
RAM_GUARD_HOLDERS_TOP_N = 8

#: The rendered holders string's HARD CAP — a refusal line stays bounded
#: no matter how many holders the fleet has.
RAM_GUARD_HOLDERS_LINE_MAX_CHARS = 1024

#: Bounded backoff for transient refusals (§18.5) — runtime transients
#: re-arm after this many ticks.
RAM_GUARD_TRANSIENT_BACKOFF_TICKS = 5

#: How many released verdicts stay readable (``read_verdict`` after the
#: release).  Bounded — the registry itself must not retain them (the
#: guard's registry has no entry for a released pid).
RAM_GUARD_RELEASED_CACHE_MAX = 256

# ── The reconcile-fence LATCH (v0.32.54 — module constants, NOT knobs) ────

#: How many CONSECUTIVE successful reconciliations are needed before the
#: reconcile-fence WARNING latch may re-arm.  A success alone never
#: re-arms: a flapping fault (fail/success alternating) must NEVER
#: re-warn — the bounded-log proof.
RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES = 10

#: How many seconds must pass since the last reconcile-fence WARNING
#: before the latch may re-arm.  Together with the success count (BOTH
#: legs must hold), this is what makes the latch's recovery a
#: deliberate event rather than a flapping artefact.
RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS = 60.0

#: The counter set (§15 B5 — ordered, exact).
COUNTER_KEYS: tuple[str, ...] = (
    "ram_kills",
    "ram_breaches_detected",
    "ram_kill_refusals_p0",
    "ram_kill_refusals_p1",
    "ram_kill_refusals_p2",
    "ram_kill_refusals_p3",
    "ram_kill_refusals_p4",
    "ram_kill_refusals_p5",
    "ram_kill_refusals_p7",
    "ram_overcounted",
    "ram_rearms",
    "ram_confirm_failures",
    "ram_events_emitted",
    "ram_events_dropped",
    "ownership_unverified",
    "tree_incomplete",
    # ── The 2026-12-08 tool-level counters (APPENDED — the 16 original
    # keys and their order are unchanged) ──
    "ram_kill_failures",
    "ram_budget_refusals",
    "ram_containment_fallbacks",
    # ── item 4d — the durable containment-kill record ──
    "ram_containment_event_failures",
    # ── The measured-anchored ledger (v0.32.49, APPENDED — the keys
    # above and their order are unchanged) — the TTL safety net's
    # reclaim counter (never-registered in-flight entries) ──
    "ram_budget_inflight_reclaimed",
    # ── The reconcile fence (v0.32.54, APPENDED — the 21 keys above
    # and their order are unchanged) — the ledger's read-side
    # reconciliation failures (the fence is LATCHED, the counter is
    # NOT: the counter is bumped on EVERY failure, so the fault's rate
    # is always visible even while the WARNING is latched) ──
    "ram_budget_reconcile_failures",
)

#: The ``kind`` of a durable containment-kill record (item 4d).  A STABLE
#: string: it is what distinguishes a containment kill from a trip or a
#: loop termination on the shared channel.
DURABLE_KIND_CONTAINMENT_KILL = "containment_kill"

#: The CORRECTION record (fix cycle C1 × item 4d, fix cluster G N1).  Item
#: 4d writes ``kind="containment_kill"`` BEFORE the signal — that ordering
#: IS the safety rule and it cannot wait for the outcome.  So when the kill
#: then could NOT be issued (a refusal, a failed kill, an already-dead
#: group) the channel must not read as a kill that never happened: this
#: record is appended with the outcome, and the two read as a pair.
#:
#: **THE SLUG IS UNDERSCORED** (fix cluster G, N1 + M3): the shared
#: channel's kind grammar is ``^[a-z][a-z0-9_]{0,63}$`` — it has NO
#: hyphen — so the hyphenated spelling would be REFUSED by the channel.
#: One vocabulary, everywhere: code, pins, docs and the runbook.
DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED = "containment_kill_unsucceeded"

#: The eleven-field heartbeat (§15 B23 — ordered, exact).
HEARTBEAT_KEYS: tuple[str, ...] = (
    "enabled",
    "thread_alive",
    "last_tick_at",
    "missed_samples",
    "ticks",
    "registry_depth",
    "lane_alive",
    "lane_pending",
    "last_lane_progress_at",
    "resolved_ceiling_bytes",
    "ceiling_source",
)


@dataclass(frozen=True)
class AdmissionOutcome:
    """The guard's admission verdict for ONE execution (D2 + D3).

    The lanes call this BEFORE the spawn: the ceiling it returns IS the
    transient unit's ``MemoryMax`` and the amount reserved against the
    fleet budget.  A refusal is a typed outcome, never a silent
    downgrade.
    """

    admitted: bool
    ceiling_bytes: int
    ceiling_source: str
    budget: dict
    reason: Optional[str] = None
    lane_key: str = "daemon"
    mem_available_bytes: int = 0
    #: The bytes this admission RESERVED (fix cycle C2).  ``0`` when
    #: refused.  The spawn path needs it to give the grant back when the
    #: enforcer cannot be armed or the launch fails.  (v0.32.49: this is
    #: the PROVISIONAL paper ``min(F, ceiling)`` — never the ceiling
    #: itself; the ledger re-derives the paper per tick.)
    reserved_bytes: int = 0
    #: The id the admission's in-flight ledger entry is keyed by (the
    #: caller's ``tracking_id`` when non-empty, else a minted uuid4).
    #: The lane's release and the registration hand-off both pop the
    #: entry by THIS id — amounts are never matched.
    reservation_id: str = ""
    #: The number of records that were HOLDING paper when this admission
    #: was decided (C2's diagnostic — the fleet's own holder count).
    holders_total: int = 0
    #: The TOP holders by paper (C2's diagnostic) — ONE rendered token:
    #: ``tracking_id:lane:unit:reservation_bytes:measured_bytes:age_s``
    #: per holder, comma-separated, biggest paper first.  Empty on an
    #: admitted outcome.
    holders: str = ""


class GuardCounters:
    """The counters — the §15 B5 set, exactly."""

    def __init__(self) -> None:
        for key in COUNTER_KEYS:
            setattr(self, key, 0)

    def snapshot(self) -> dict[str, int]:
        """The ordered counter snapshot."""
        return {key: int(getattr(self, key)) for key in COUNTER_KEYS}

    def bump(self, key: str, delta: int = 1) -> None:
        """Increment one counter (the caller holds the guard lock)."""
        if key not in COUNTER_KEYS:
            raise KeyError(f"unknown ram-guard counter: {key}")
        setattr(self, key, int(getattr(self, key)) + delta)


class RamGuard:
    """The RAM guard — the registry, the two threads and the kill path.

    The guard is constructed ONCE per daemon lifetime; the ceiling
    resolution is a ONE BOOT-TIME SNAPSHOT (§4.7b): the resolved
    ceiling and its source are stable for the daemon's lifetime and a
    restart re-derives.
    """

    def __init__(
        self,
        *,
        enabled: bool = True,
        ceiling_mib: Optional[int] = None,
        resolved_ceiling: Optional[tuple[int, str]] = None,
        poll_interval_ms: int = 1000,
        grace_ms: int = 250,
        pss_confirm_deadline_ms: int = 250,
        proc_root: Path = PROC_ROOT,
        cgroup_root: Path = Path("/sys/fs/cgroup"),
        emitter: Optional[RamBreachEmitter] = None,
        durable_append: Optional[DurableAppend] = None,
        platform: Optional[str] = None,
        lane_poll_seconds: float = 0.01,
        sweep_every_ticks: int = RAM_GUARD_SWEEP_EVERY_TICKS,
        # ── D2 — the per-execution ceiling ──
        ceiling_fraction: float = RAM_GUARD_CEILING_FRACTION,
        ceiling_floor_bytes: int = RAM_GUARD_CEILING_FLOOR_BYTES,
        ceiling_hard_cap_bytes: int = RAM_GUARD_CEILING_HARD_CAP_BYTES,
        # ── D3 — the fleet / lane budget ──
        fleet_fraction: float = 0.60,
        fleet_reserve_bytes: int = DEFAULT_FLEET_RESERVE_BYTES,
        fleet_hard_cap_bytes: int = 6442450944,
        lane_fraction: float = 0.75,
        # ── The measured-anchored ledger knobs (v0.32.49, §3.1/§7) ──
        reserve_margin_bytes: int = DEFAULT_RESERVE_MARGIN_BYTES,
        reserve_cap_bytes: int = DEFAULT_RESERVE_CAP_BYTES,
        unmeasured_budget_bytes: int = DEFAULT_UNMEASURED_BUDGET_BYTES,
        #: The ADMISSION GATE (§7): OFF disables ONLY the pre-spawn
        #: refusal (the v0.31.68 posture) — registration, measurement
        #: and the kill ladder stay armed.  Default ON.
        admission_gate: bool = True,
        # ── D1 — the containment mode + capability ──
        containment_mode: str = MODE_REQUIRE,
        exec_swap_max_bytes: int = 0,
        exec_deny_unit_spawn: bool = False,
        # ── ADDENDUM 4/5 — the OBSERVATION (the durable publisher) ──
        publisher: Any = None,
        budget_snapshot_path: Optional[str] = None,
        publish_interval_seconds: float = 5.0,
        daemon_instance_id: str = "",
        boot_epoch: Optional[int] = None,
        daemon_footprint: Any = None,
    ) -> None:
        self._enabled = bool(enabled)
        self._poll_interval_ms = int(poll_interval_ms)
        self._poll_interval_seconds = max(self._poll_interval_ms, 1) / 1000.0
        self._grace_seconds = max(int(grace_ms), 0) / 1000.0
        self._pss_confirm_deadline_ms = int(pss_confirm_deadline_ms)
        self._proc_root = Path(proc_root)
        self._cgroup_root = Path(cgroup_root)
        self._emitter = emitter
        self._durable_append = durable_append
        self._platform = platform
        self._lane_poll_seconds = float(lane_poll_seconds)
        self._sweep_every_ticks = int(sweep_every_ticks)
        # ── the unit-state probe (the A1 reader's observability) ──
        #: The per-tick env-stamp index (the free POSITIVE liveness term).
        self._tick_stamp_index: dict = {}
        #: The probe's counters (the SIGNAL — a NUMBER, never a log line).
        self._unit_state_probe_reads = 0
        self._unit_state_probe_failures = 0
        self._unit_state_probe_warnings = 0
        #: The latch's state (one warning per fault signature).
        self._unit_state_latch_signature = ""
        self._unit_state_episode_failures = 0
        self._unit_state_last_warn_at = 0.0
        self._unit_state_failure_streak = 0
        self._unit_state_success_streak = 0

        # ── D2 — the sizing knobs ──
        self._explicit_ceiling_mib = ceiling_mib
        # An INJECTED ceiling (the test/operator seam) governs the
        # ENFORCED ceiling exactly like the ``ceiling_mib`` knob: it is
        # an explicit, stated ceiling — never the derived one.
        self._explicit_ceiling_bytes: Optional[int] = (
            int(resolved_ceiling[0]) if resolved_ceiling else None
        )
        self._ceiling_fraction = float(ceiling_fraction)
        self._ceiling_floor_bytes = int(ceiling_floor_bytes)
        self._ceiling_hard_cap_bytes = int(ceiling_hard_cap_bytes)

        # ── D3 — the reservation ledger ──
        self._budget = BudgetLedger(
            fleet_fraction=fleet_fraction,
            fleet_reserve_bytes=fleet_reserve_bytes,
            fleet_hard_cap_bytes=fleet_hard_cap_bytes,
            lane_fraction=lane_fraction,
            ceiling_floor_bytes=int(ceiling_floor_bytes),
            reserve_margin_bytes=reserve_margin_bytes,
            reserve_cap_bytes=reserve_cap_bytes,
            unmeasured_budget_bytes=unmeasured_budget_bytes,
        )
        # ── The ADMISSION GATE (§7) — OFF disables ONLY the pre-spawn
        # refusal (the v0.31.68 posture); registration, measurement and
        # the kill ladder stay armed. ──
        self._admission_gate = bool(admission_gate)

        # ── D1 — the containment mode + the boot-probed capability ──
        self._containment_mode = str(containment_mode or MODE_REQUIRE)
        self._exec_swap_max_bytes = int(exec_swap_max_bytes or 0)
        self._exec_deny_unit_spawn = bool(exec_deny_unit_spawn)
        self._enforcer: Optional[MemoryEnforcer] = None
        self._enforcer_capability: Optional[Capability] = None

        # ── D3 (corrected) — the safety reserve + the footprint ──
        self._fleet_reserve_bytes = int(fleet_reserve_bytes)
        self._daemon_footprint_provider = daemon_footprint
        self._footprint_unknown_logged = False

        # ── ADDENDUM 4/5 — the OBSERVATION (the durable publisher) ──
        # The publisher is INJECTED (the core never resolves a path and
        # never writes a file); the composition root owns the path and
        # the volatility rules.
        self._publisher = publisher
        self._budget_snapshot_path = (
            str(budget_snapshot_path) if budget_snapshot_path else None
        )
        self._publish_interval_seconds = max(0.5, float(publish_interval_seconds))
        self._daemon_instance_id = str(daemon_instance_id or "")
        self._boot_epoch = boot_epoch
        self._last_published_at = 0.0
        #: A publish was requested but not yet performed (fix cluster C2:
        #: the fsync happens on the TICK thread, never on the agent's
        #: event loop).
        self._snapshot_dirty = False
        #: The platform seam has been resolved (the enforcer may be
        #: ``None`` — the capability is then the answer).
        self._enforcer_resolved = False
        #: The last GRANTED per-execution ceiling (the admission's
        #: outcome) — never written into the boot-time snapshot.
        self._last_granted_ceiling_bytes = 0

        if resolved_ceiling is not None:
            self._resolved_ceiling_bytes, self._ceiling_source = resolved_ceiling
        else:
            # The BOOT snapshot — the heartbeat's starting value.  The
            # ENFORCED ceiling is derived AT SPAWN (D2); this snapshot
            # exists so the heartbeat has a value before the first spawn
            # and so the operator sees the current host context.
            self._resolved_ceiling_bytes, self._ceiling_source = (
                resolve_execution_ceiling(
                    self._available_bytes(),
                    fraction=self._ceiling_fraction,
                    floor_bytes=self._ceiling_floor_bytes,
                    hard_cap_bytes=self._ceiling_hard_cap_bytes,
                    ceiling_mib=ceiling_mib,
                )
            )

        self._lock = threading.RLock()
        self._registry: dict[str, SpawnRecord] = {}
        self._released: "OrderedDict[str, SpawnRecord]" = OrderedDict()
        self._pending: list[tuple[str, int]] = []
        self._counters = GuardCounters()

        # ── The reconcile-fence LATCH (v0.32.54) ──
        #: The fault SIGNATURE the latch is armed for ("" ⇒ the latch is
        #: CLEAR — the next failure warns).  The signature is the
        #: exception type + its message: a CHANGED signature is a NEW
        #: fault (new information) and re-warns once.
        self._reconcile_latch_signature = ""
        #: The failures counted since the latch armed — the episode's
        #: failure count (the recovery line names it).
        self._reconcile_episode_failures = 0
        #: The CONSECUTIVE failure streak (diagnostic — the warning's
        #: episode context).
        self._reconcile_failure_streak = 0
        #: The CONSECUTIVE success streak (the re-arm rule's first leg).
        self._reconcile_success_streak = 0
        #: When the last reconcile-fence WARNING was emitted (the
        #: re-arm rule's second leg).
        self._reconcile_last_warn_at = 0.0

        self._next_claim_token = 0
        self._ticks = 0
        self._missed_samples = 0
        self._lane_failures = 0
        self._last_tick_at: Optional[float] = None
        self._last_lane_progress_at: Optional[float] = None

        self._stop = threading.Event()
        self._tick_thread: Optional[threading.Thread] = None
        self._lane_thread: Optional[threading.Thread] = None

    # ── Read surfaces ──────────────────────────────────────────────────────

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def resolved_ceiling_bytes(self) -> int:
        return self._resolved_ceiling_bytes

    @property
    def ceiling_source(self) -> str:
        return self._ceiling_source

    @property
    def grace_seconds(self) -> float:
        """The configured kill grace, in seconds (the PUBLIC read surface).

        Additive and read-only: the guard's own service-worst-case
        inputs (the confirm deadline + the grace) are what a CONSUMER's
        bounded wait must be derived from (arch §15 B20), and they used
        to be reachable only as private attributes — a private read is a
        silent-revert seam (a rename would quietly re-derive the
        deadline).  The accessors are the seam; the consumer pins them.
        """
        return self._grace_seconds

    @property
    def pss_confirm_deadline_ms(self) -> int:
        """The configured PSS-confirm deadline, in ms (the PUBLIC read surface)."""
        return self._pss_confirm_deadline_ms

    @property
    def counters(self) -> GuardCounters:
        return self._counters

    @property
    def containment_mode(self) -> str:
        """The configured containment mode (``require``/``auto``/``tracked``)."""
        return self._containment_mode

    def _available_bytes(self) -> Optional[int]:
        """The platform's available-memory figure (the seam's answer)."""
        from .platform import memory_info

        try:
            return memory_info().available_bytes()
        except Exception:  # noqa: BLE001 — the seam never raises into the core
            return None

    def resolve_enforcer(
        self, mode: Optional[str] = None
    ) -> tuple[Optional[MemoryEnforcer], Capability]:
        """The platform seam's registry lookup → ``(enforcer, capability)``.

        ``enforcer is None`` ⇒ the execution MUST be refused (the typed
        envelope names the missing capability).  The enforcer is cached:
        the probe is a real transient-unit creation and must not run per
        spawn.
        """
        resolved_mode = str(mode or self._containment_mode)
        # ── fix cluster C2 ──
        # The cache was read and written WITHOUT the lock, so two
        # concurrent first-spawns could both miss it and both run the
        # capability probe — and the probe is a REAL transient unit (two
        # units, two writes, two resolutions).
        with self._lock:
            # The cache is keyed on the RESOLUTION, not on the enforcer:
            # when the capability is unavailable the enforcer is ``None``
            # and a ``self._enforcer is not None`` test would miss every
            # time — so EVERY spawn re-probed (and the probe is a REAL
            # transient unit).
            if self._enforcer_resolved:
                return (
                    self._enforcer,
                    self._enforcer_capability or Capability(True),
                )
            # C4 (fix cycle B): the operator's fence knobs MUST reach the
            # enforcer — the factory used to build it with no arguments,
            # so `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` was accepted and never
            # applied (FALSE ASSURANCE).
            enforcer, capability = resolve_enforcer(
                resolved_mode,
                swap_max_bytes=self._exec_swap_max_bytes,
                deny_unit_spawn=self._exec_deny_unit_spawn,
            )
            self._enforcer = enforcer
            self._enforcer_capability = capability
            self._enforcer_resolved = True
            return enforcer, capability

    @property
    def enforcer(self) -> Optional[MemoryEnforcer]:
        """The platform's enforcer (``None`` when none can be armed)."""
        return self._enforcer

    @property
    def exec_swap_max_bytes(self) -> int:
        """The child unit's ``MemorySwapMax`` (0 = no swap escape)."""
        return self._exec_swap_max_bytes

    @property
    def exec_deny_unit_spawn(self) -> bool:
        """The opt-in ``InaccessiblePaths`` fence on the child unit."""
        return self._exec_deny_unit_spawn

    @property
    def budget_ledger(self) -> BudgetLedger:
        """The reservation ledger — the lanes' admission goes through it."""
        return self._budget

    # ── The OBSERVATION (addendum 4/5) ─────────────────────────────────────

    def _in_cgroup_guarded_pids(self) -> tuple:
        """The live guarded pids whose payload is INSIDE the daemon's cgroup.

        **The D-baseline measurement hazard (fix turn).**  Only the
        TRACKED lane's payloads are in-cgroup: the service lane runs its
        payload in a SIBLING unit, which contributes NOTHING to the
        daemon's cgroup ``anon``.  Subtracting a sibling payload would
        under-count the daemon and inflate the fleet's headroom beyond
        what the host has — so it is never in this set.
        """
        with self._lock:
            pids: list = []
            for record in self._registry.values():
                if str(getattr(record, "containment", "") or "") != "tracked":
                    continue
                for pid in getattr(record, "members", ()) or ():
                    pids.append(int(pid))
        return tuple(pids)

    def _daemon_anon_bytes(self) -> Optional[int]:
        """The daemon's OWN anonymous footprint (``D``) — ``None`` ⇒ UNKNOWN.

        ``D`` EXCLUDES the live in-cgroup fleet's usage (the tracked
        lane's payloads).  Without that exclusion the fleet's own
        consumption is subtracted twice — it is already out of ``A``
        (MemAvailable) AND it is inside the measured ``D`` — and
        ``A − D − R`` collapses: on the reference host that produced a
        budget of 0 and EVERY guarded spawn was refused.

        The provider is the platform seam (``daemon_footprint()``) unless
        one is injected.  ``D`` is read from the daemon's own cgroup
        ``memory.stat`` ``anon`` line (or the ``/proc`` ``RssAnon`` sum)
        — NEVER ``memory.current``, which includes reclaimable cache.

        UNKNOWN ⇒ the ledger makes the fleet budget **0** and every
        admission is REFUSED (fix cluster C2 — fail closed; an unknown
        footprint must never enlarge a budget), and an ERROR is raised
        ONCE so the operator sees WHY.
        """
        provider = self._daemon_footprint_provider
        if provider is None:
            try:
                from .platform import daemon_footprint

                provider = daemon_footprint()
            except Exception:  # noqa: BLE001 — the seam never raises into the core
                provider = None
        value = None
        if provider is not None:
            try:
                # ``own_anon_bytes`` EXCLUDES the live in-cgroup fleet's
                # usage (the tracked lane's payloads) — the D-baseline
                # measurement hazard.  A provider that predates the seam
                # method falls back to the plain measurement.
                own = getattr(provider, "own_anon_bytes", None)
                if callable(own):
                    # A CALLABLE: the provider resolves the pid set as
                    # late as possible (right before the per-pid reads),
                    # which shrinks the window between the cgroup value
                    # and the excluded pids' usage.
                    value = own(
                        exclude_pids=lambda: self._in_cgroup_guarded_pids()
                    )
                else:
                    value = provider.anon_bytes()
            except Exception:  # noqa: BLE001 — the seam never raises into the core
                value = None
        if value is None:
            if not self._footprint_unknown_logged:
                self._footprint_unknown_logged = True
                logger.error(
                    "ram-guard: the daemon's own ANONYMOUS footprint is "
                    "UNKNOWN — the fleet budget is 0 and every admission "
                    "will be REFUSED (fail closed: an unknown footprint "
                    "must never enlarge a budget)"
                )
            return None
        return int(value)

    def usage_bytes(self, tracking_id: str) -> Optional[int]:
        """The PORTABLE usage provider — the execution's accounted usage.

        ``None`` ⇒ UNKNOWN (the caller must NOT treat it as a release of
        the reservation).
        """
        with self._lock:
            record = self._registry.get(tracking_id)
            if record is None:
                return None
            return int(record.last_total_bytes)

    def budget_snapshot(self):
        """The OBSERVER's snapshot — the portable projection.

        PURE with respect to the guard's own state (no mutation, no
        clock); the only read is the daemon's own footprint (which the
        budget itself needs).
        """
        state = self._budget.snapshot_state()
        available = self._available_bytes() or 0
        footprint = self._daemon_anon_bytes()
        fleet_limit = self._budget.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=self._fleet_reserve_bytes,
        )
        lane_limit = self._budget.lane_budget_bytes(fleet_limit)
        fleet_reserved = int(state.get("fleet_reserved_bytes", 0))
        lanes = []
        for lane_key, lane in sorted(dict(state.get("lanes", {})).items()):
            reserved = int(lane.get("reserved_bytes", 0))
            lanes.append(
                LaneView(
                    lane=str(lane_key),
                    limit_bytes=int(lane_limit),
                    reserved_bytes=reserved,
                    remaining_bytes=int(lane_limit) - reserved,
                )
            )
        executions = []
        with self._lock:
            for record in self._registry.values():
                executions.append(
                    ExecutionEntry(
                        tracking_id=record.tracking_id,
                        surface=surface_for_lane(record.lane),
                        instance_id=record.instance_id or "",
                        lane=record.lane or "",
                        pid=int(record.pid) if record.pid else None,
                        reservation_bytes=int(
                            getattr(record, "reservation_bytes", 0) or 0
                        ),
                        usage_bytes=int(record.last_total_bytes or 0),
                        started_at=getattr(record, "started_at", None),
                        state=str(record.state or ""),
                        unit=getattr(record, "unit", None),
                    )
                )
        # M6 (additive) — the measured / provisional split, the same two
        # numbers the admission refuses on, projected into the observer's
        # document (the snapshot schema version stays 1).
        fleet_measured, fleet_unmeasured = self._budget.fleet_measured_unmeasured_bytes(
            self._registry_view()
        )
        return build_budget_snapshot(
            fleet_limit_bytes=int(fleet_limit),
            fleet_reserved_bytes=fleet_reserved,
            fleet_remaining_bytes=int(fleet_limit) - fleet_reserved,
            lane_limit_bytes=int(lane_limit),
            lanes=lanes,
            executions=executions,
            fleet_measured_bytes=int(fleet_measured),
            fleet_unmeasured_bytes=int(fleet_unmeasured),
            boot_epoch=self._boot_epoch,
            instance_id=self._daemon_instance_id,
            generated_at=time.time(),
        )

    def _publish_snapshot(self) -> bool:
        """Publish the snapshot — the observer's read-side.

        NEVER raises into the guard: a failure is logged and the
        ENFORCEMENT path (admission, ceiling, containment, kill)
        continues untouched.
        """
        publisher = self._publisher
        if publisher is None:
            return False
        try:
            document = self.budget_snapshot().as_dict()
            return bool(publisher.publish(document))
        except Exception:  # noqa: BLE001 — the observer never breaks the guard
            logger.error(
                "ram-guard: the budget snapshot could not be built/published "
                "— the observer's read-side is degraded; the enforcement path "
                "is unaffected"
            )
            return False

    def _request_snapshot_publish(self) -> None:
        """ASK for a publish — the WRITE happens off the caller's thread.

        **Fix cluster C2.**  ``admit()`` and ``release()`` run on the
        agent's event loop; the publisher's write is a synchronous
        ``fsync``, so under I/O pressure it stalls EVERY agent on the
        loop.  The request is a dirty flag; the TICK thread performs the
        write (at most one poll interval of latency).
        """
        with self._lock:
            self._snapshot_dirty = True

    def _maybe_publish_snapshot(self) -> None:
        """The BOUNDED refresh — the dirty flag OR the interval.

        The TICK thread is the only writer: it performs the pending
        (dirty) publish and the interval refresh.
        """
        if self._publisher is None:
            return
        now = time.time()
        with self._lock:
            dirty = bool(self._snapshot_dirty)
            if not dirty and (
                now - self._last_published_at < self._publish_interval_seconds
            ):
                return
            self._snapshot_dirty = False
            self._last_published_at = now
        self._publish_snapshot()

    def resolve_execution_ceiling(
        self, available_bytes: Optional[int] = None
    ) -> tuple[int, str]:
        """The AT-SPAWN per-execution ceiling → ``(bytes, source)``.

        D2: derived from ``MemAvailable`` AT SPAWN; ``MemTotal`` is never
        an input.  The explicit operator knob wins when set.  The
        available-memory figure may be PRE-READ by the caller (the
        admission's ONE read, threaded here) — ``None`` reads it now.
        """
        if available_bytes is None:
            available_bytes = self._available_bytes()
        return resolve_execution_ceiling(
            available_bytes,
            fraction=self._ceiling_fraction,
            floor_bytes=self._ceiling_floor_bytes,
            hard_cap_bytes=self._ceiling_hard_cap_bytes,
            ceiling_mib=self._explicit_ceiling_mib,
            ceiling_bytes=self._explicit_ceiling_bytes,
        )

    def admit(
        self,
        *,
        tracking_id: str,
        instance_id: Optional[str],
        lane: str,
        ceiling_bytes: Optional[int] = None,
    ) -> AdmissionOutcome:
        """Admit ONE execution — the SHARED admission path (D2 + D3 + D6).

        Both surfaces call this before the spawn.  It resolves the
        per-execution ceiling (D2), reserves it against the fleet and
        lane budgets (D3, measured-anchored), and returns a typed
        refusal when the budget is exhausted.

        **The v0.32.49 measured-anchored algebra (§3).**  The ceiling is
        computed ONCE here and never moves (it is the kernel's
        ``MemoryMax``); the LEDGER entry the admission mints holds only
        the provisional paper ``min(F, ceiling)`` until the execution's
        first sample lands, and is then re-derived every measurement
        tick from what the execution actually measures.

        **Why there is NO aggregate Σ-ceiling bound** (architect ruling,
        2026-12-10, verbatim): bounding Σ granted ceilings ≤ k×L is the
        same worst-case-projection fallacy that caused the 2026-12-10
        outage (two 4 GiB ceilings against a ~6 GiB fleet starved every
        bash.exec on a host with 9.8 GB free).  v0.31.68, the
        known-good baseline, has no aggregate ceiling bound at all.  The
        real OOM protection is per-exec kernel MemoryMax plus the 1 Hz
        measured kill lane — both untouched by this change.  The bounds
        that ship: Σ derived reservations ≤ L at admission, the
        unmeasured cap U, and per-tick reconciliation.
        """
        lane_key = instance_id or "daemon"
        floor_bytes: Optional[int] = None
        if ceiling_bytes is not None:
            # The PER-CALL ceiling (the internal/test seam) is EXPLICIT:
            # it is granted as requested and is exempt from the
            # admission floor (an explicit ceiling is a stated request).
            requested_ceiling = int(ceiling_bytes)
            ceiling_source = CEILING_SOURCE_EXPLICIT
            floor_bytes = 0
        # ── The OFF short-circuit FIRST (M7): a gate-OFF admission pays
        # NO host read — neither the MemAvailable read nor the daemon's
        # own ANONYMOUS-footprint read (the footprint reader logs an
        # ERROR and fail-closes the fleet budget when UNKNOWN — pure
        # noise on a path that reserves nothing).  The OFF outcome's
        # ceiling is the guard's ONE BOOT-TIME SNAPSHOT (or the caller's
        # explicit per-call ceiling); ``mem_available_bytes`` is 0 —
        # honest: it was not read. ──
        if not self._enabled or not self._admission_gate:
            # The OFF short-circuit (§6 leak table, last row): admitted,
            # reserved 0, NO ledger entry — mirrors ``register()``'s
            # disabled refusal and the guard-off posture at
            # ``spawn.py`` (the pre-existing "the lanes spawn directly"
            # branch).  Without this, an admission on a disabled guard
            # reserved paper that ``register()`` then refused to
            # consume — the register-never-called leak shape.
            if ceiling_bytes is None:
                requested_ceiling = int(self._resolved_ceiling_bytes)
                ceiling_source = str(self._ceiling_source)
            # M8: the budget block carries the SNAPSHOT SHAPE with
            # ``budget_kind=""`` — never ``{}`` — so every consumer
            # (the record's budget block, the envelope builder) reads a
            # coherent admitted snapshot, not a keyless dict.  The
            # zero-snapshot: the gate-OFF admission reserves nothing and
            # derived no limits.
            #
            # v0.32.54 — WHY ``""`` HERE (and only here): the gate-OFF
            # admission took NO LEDGER DECISION AT ALL (no ledger
            # entry, no paper, no limits derived).  ``""`` means
            # exactly ONE thing — "no budget term was involved in this
            # decision" — and that is the truth here.  It is NOT the
            # gate-ON admitted path: that one IS a projection (the
            # paper behind the grant is ``min(F, ceiling)`` with
            # ``samples == 0``) and reads ``projection``.
            return AdmissionOutcome(
                admitted=True,
                ceiling_bytes=requested_ceiling,
                ceiling_source=ceiling_source,
                budget=BudgetSnapshot(
                    fleet_limit_bytes=0,
                    fleet_reserved_bytes=0,
                    fleet_remaining_bytes=0,
                    lane_limit_bytes=0,
                    lane_reserved_bytes=0,
                    execution_ceiling_bytes=0,
                    budget_kind="",
                ).as_dict(),
                reason=None,
                lane_key=lane_key,
                mem_available_bytes=0,
                reserved_bytes=0,
                reservation_id="",
            )
        # ── ONE MemAvailable read per admission (§6) — threaded to both
        # the ceiling resolver and the ledger; BELOW the OFF
        # short-circuit (M7) so the gate-ON flow only pays it. ──
        available = self._available_bytes()
        if available is None:
            available = 0
        if ceiling_bytes is None:
            requested_ceiling, ceiling_source = self.resolve_execution_ceiling(
                available_bytes=available
            )
            if ceiling_source == CEILING_SOURCE_EXPLICIT:
                # An EXPLICIT ceiling (the operator knob or the injected
                # test seam) is exempt from the ADMISSION floor: it is a
                # stated request.  The fleet/lane remaining still bound
                # it — only the DERIVED ceiling is floor-clamped.
                floor_bytes = 0
        # ── D3 (corrected) — the daemon's own ANONYMOUS footprint (D) ──
        footprint = self._daemon_anon_bytes()
        # The reservation id: the caller's tracking id when it has one
        # (the common case — the lane's own stamp), else a minted uuid4
        # (no ``""`` key collision; the lane's finally releases it).
        reservation_id = tracking_id or ("ram-res-%s" % uuid4().hex)
        # The TTL sweep + the hand-off reconciliation run BEFORE the
        # arithmetic so the view is fresh (a wedged tick thread cannot
        # strand paper under an admission).
        if self._reconcile_budget(time.time()) is None:
            # Reconciliation failed — surface a TYPED refusal instead of
            # crashing or admitting on a degraded view.
            return AdmissionOutcome(
                admitted=False,
                ceiling_bytes=0,
                ceiling_source=CEILING_SOURCE_FLEET_BUDGET,
                budget=BudgetSnapshot(
                    fleet_limit_bytes=0,
                    fleet_reserved_bytes=0,
                    fleet_remaining_bytes=0,
                    lane_limit_bytes=0,
                    lane_reserved_bytes=0,
                    execution_ceiling_bytes=0,
                    budget_kind="inconsistent",
                ).as_dict(),
                reason=REASON_BUDGET_INCONSISTENT,
                lane_key=lane_key,
                mem_available_bytes=available,
                reserved_bytes=0,
                reservation_id=reservation_id,
            )
        # The registry view the ledger admits against — captured ONCE
        # here as a SNAPSHOT (the view's own read takes the guard lock)
        # and then HELD, so the refusal's holder view (C2) is the SAME
        # view the decision was made on (zero new I/O).  Per NF-4 the
        # ROWS are derived from that snapshot OUTSIDE the lock.
        registry_view = self._registry_view()
        result: AdmissionResult = self._budget.admit(
            lane_key=lane_key,
            requested_ceiling_bytes=requested_ceiling,
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=self._fleet_reserve_bytes,
            floor_bytes=floor_bytes,
            registry_view=registry_view,
            reservation_id=reservation_id,
        )
        self._flush_budget_reclaims()
        if not result.admitted:
            snapshot = result.budget.as_dict()
            # ── C2 — the refusal says WHO is holding the fleet ──
            # The holders are the TOP records by PAPER (the biggest paper
            # first — that is what saturates the fleet).  The line also
            # carries the two INPUTS of the fleet formula (``A`` and
            # ``D``), so an operator can see the headroom that was left.
            holder_rows, holders_total = self._holders_view(registry_view)
            holders = self._render_holders(holder_rows)
            logger.error(
                "ram-guard: admission REFUSED (tracking_id=%s lane=%s "
                "reason=%s fleet_limit=%d reserved=%d measured=%d "
                "unmeasured=%d floor=%d mem_available_bytes=%d "
                "daemon_anon_bytes=%d holders_total=%d holders=%s) — the "
                "execution is never started",
                tracking_id,
                lane_key,
                result.reason,
                snapshot.get("fleet_limit_bytes", 0),
                snapshot.get("fleet_reserved_bytes", 0),
                snapshot.get("fleet_measured_bytes", 0),
                snapshot.get("fleet_unmeasured_bytes", 0),
                snapshot.get("admission_floor_bytes", 0),
                available,
                0 if footprint is None else int(footprint),
                holders_total,
                holders,
            )
            return AdmissionOutcome(
                admitted=False,
                ceiling_bytes=0,
                # The ceiling_source describes the REFUSAL (the
                # fleet/lane budget refused the admission) — never a
                # ceiling derivation.
                ceiling_source=CEILING_SOURCE_FLEET_BUDGET,
                budget=snapshot,
                reason=result.reason,
                lane_key=lane_key,
                mem_available_bytes=available,
                reserved_bytes=0,
                reservation_id=reservation_id,
                holders_total=holders_total,
                holders=holders,
            )
        with self._lock:
            # ── fix cluster C2 ──
            # The shared fields were OVERWRITTEN on every admission, so
            # the "ONE BOOT-TIME SNAPSHOT" they document was not one: it
            # was a racy, per-admission value the NEXT admission could
            # change under the reader.  The GRANTED ceiling travels with
            # the admission outcome (the tools register
            # ``prepared.ceiling_bytes``); the shared fields keep the
            # boot-time snapshot.
            self._last_granted_ceiling_bytes = int(result.ceiling_bytes)
        # The ledger MUTATED (a reservation was granted) — the observer's
        # read-side is refreshed by the TICK thread (the write is an fsync;
        # it must not run on the agent's event loop).
        self._request_snapshot_publish()
        return AdmissionOutcome(
            admitted=True,
            ceiling_bytes=result.ceiling_bytes,
            ceiling_source=ceiling_source,
            budget=result.budget.as_dict(),
            reason=None,
            lane_key=lane_key,
            mem_available_bytes=available,
            # The PROVISIONAL paper (min(F, ceiling)) — never the
            # ceiling itself; the record re-derives it per tick.
            reserved_bytes=int(getattr(result, "reserved_bytes", 0) or 0),
            reservation_id=result.reservation_id,
        )

    def counters_snapshot(self) -> dict[str, int]:
        """The ordered counter snapshot (§15 B5)."""
        with self._lock:
            return self._counters.snapshot()

    # ── The measured-anchored reconciliation (v0.32.49, §3.2/§6) ──────────

    def _registry_view(self) -> list:
        """A COPY of the live registry records (the ledger's view).

        A record whose reservation has ALREADY been returned
        (``reservation_returned``) is EXCLUDED: the ledger's paper is
        derived from the view, and a returned reservation must not hold
        paper (the invariant ``_release_reservation_once`` exists to
        enforce).  The record object itself stays in the registry —
        its verdict remains readable — but it no longer counts against
        the fleet budget.
        """
        with self._lock:
            return [
                record
                for record in self._registry.values()
                if not getattr(record, "reservation_returned", False)
            ]

    def _holders_view(self, view, limit: int = RAM_GUARD_HOLDERS_TOP_N) -> tuple:
        """The TOP holders by PAPER — the refusal's diagnostic (C2).

        One dict per holder: ``tracking_id`` · ``lane`` · ``unit`` ·
        ``reservation_bytes`` · ``measured_bytes`` · ``age_s``.  The list
        is sorted by the paper, DESCENDING — the biggest paper first,
        because that is what saturates the fleet.

        **ZERO new I/O:** the records are the admission's OWN registry
        view — a SNAPSHOT taken UNDER the guard lock, with the rows here
        derived from it OUTSIDE the lock (NF-4) — and the
        ``measured`` value is read by the LEDGER's own reader so the
        diagnostic can never disagree with the pricing.

        **THE SCOPE (NF-4).**  The view is the registry SNAPSHOT taken
        under the guard lock; the rows are derived from it OUTSIDE the
        lock.  The view does NOT include the ledger's IN-FLIGHT entries
        — the admission's own entry, and any other admitted-but-not-yet-
        registered execution — so during the admit→register hand-off the
        holders can UNDERCOUNT against ``fleet_reserved_bytes`` (the
        envelope's ``reservation_bytes`` is the ledger's own number and
        stays truthful).  Read the holders as "the records that were
        holding paper", never as "the fleet's whole paper".

        Returns ``(holders, holders_total)`` — the TOP ``limit`` holders
        and the TOTAL number of records that were holding paper.
        """
        now = time.time()
        rows = []
        for record in view:
            started = getattr(record, "started_at", None)
            age = 0
            if started:
                try:
                    age = int(max(0.0, now - float(started)))
                except (TypeError, ValueError):
                    age = 0
            rows.append(
                {
                    "tracking_id": str(getattr(record, "tracking_id", "") or ""),
                    "lane": str(getattr(record, "lane", "") or ""),
                    "unit": str(getattr(record, "unit", "") or ""),
                    "reservation_bytes": int(
                        getattr(record, "reservation_bytes", 0) or 0
                    ),
                    "measured_bytes": item_measured_bytes(record),
                    "age_s": age,
                }
            )
        rows.sort(key=lambda row: int(row["reservation_bytes"]), reverse=True)
        return tuple(rows[: max(0, int(limit))]), len(rows)

    def _render_holders(self, holders) -> str:
        """The holders as ONE bounded line (C2).

        ``tracking_id:lane:unit:reservation_bytes:measured_bytes:age_s``
        per holder, comma-separated, capped at
        ``RAM_GUARD_HOLDERS_LINE_MAX_CHARS`` — a refusal line never grows
        without bound, whatever the fleet's holder count is.
        """
        parts = []
        for row in holders:
            parts.append(
                "%s:%s:%s:%d:%d:%d"
                % (
                    row.get("tracking_id", ""),
                    row.get("lane", ""),
                    row.get("unit", "") or "-",
                    int(row.get("reservation_bytes", 0) or 0),
                    int(row.get("measured_bytes", 0) or 0),
                    int(row.get("age_s", 0) or 0),
                )
            )
        rendered = ",".join(parts)
        if len(rendered) > RAM_GUARD_HOLDERS_LINE_MAX_CHARS:
            rendered = (
                rendered[: RAM_GUARD_HOLDERS_LINE_MAX_CHARS - 3] + "..."
            )
        return rendered

    def _flush_budget_reclaims(self) -> int:
        """Surface the ledger's TTL-net reclaims into the guard counter.

        The counter bump holds the guard lock — ``GuardCounters.bump``
        documents "the caller holds the guard lock" (the tick thread
        and the admission path both land here; the bump is the only
        writer).
        """
        pending = self._budget.take_pending_reclaims()
        if pending:
            with self._lock:
                self._counters.bump("ram_budget_inflight_reclaimed", pending)
        return pending

    def _reconcile_budget(self, now: float) -> Optional[int]:
        """The ledger's per-tick reconciliation — the ONE lane writer.

        Runs on the 1 Hz MEASUREMENT tick (``_tick_once``) and before
        every admission: registered in-flight entries are handed off to
        their records, never-registered entries past the TTL are
        RECLAIMED (counted), and every lane's ``reserved_bytes`` is
        RE-DERIVED from (records ∪ in-flight) — never accumulated.

        Re-derivation writes ONLY ledger state (plus each record's
        ``reservation_bytes`` paper projection for the observer's
        snapshot); it NEVER changes a live record's ``ceiling_bytes`` /
        ``MemoryMax`` / kill threshold.

        The RETURN is the reclaims surfaced ONCE: ``BudgetLedger
        .reconcile`` already queues each reclaim into
        ``_pending_reclaims``, so the flush alone carries the count —
        adding ``reconcile``'s own return double-counted the same
        event in this method's return value.

        **THE FENCE IS LATCHED + COUNTED (v0.32.54).**  The failure leg
        bumps ``ram_budget_reconcile_failures`` on EVERY failure (the
        counter is the SIGNAL — it must stay monotonic) and the WARNING
        is LATCHED (a persistent fault used to log one line per second,
        unbounded).  The latch re-arms only after BOTH >= 10 consecutive
        successes AND >= 60 s since the last warning.  The three legs
        keep their OWN dispositions — the latch changes the LOG VOLUME
        and the COUNTER, never a leg's behaviour.
        """
        try:
            view = self._registry_view()
            self._budget.reconcile(view, now=now)
            total = self._flush_budget_reclaims()
            papers = self._budget.reservation_papers(view)
            with self._lock:
                for record in view:
                    paper = papers.get(record.tracking_id)
                    if paper is not None:
                        record.reservation_bytes = int(paper)
            self._note_reconcile_success(now)
            return total
        except Exception as exc:  # noqa: BLE001 — single chokepoint: every caller inherits the fence
            self._note_reconcile_failure(now, exc)
            return None

    def _note_reconcile_failure(self, now: float, exc: BaseException) -> None:
        """The reconcile fence's FAILURE leg — count it, latch the WARNING.

        **The counter is the SIGNAL.**  It is bumped on EVERY failure:
        a latched WARNING must never hide the fault's RATE (the counter
        is monotonic — it only grows).

        **The WARNING is LATCHED.**  The latch is armed for a fault
        SIGNATURE (the exception type + its message):

        * the SAME signature ⇒ the latch is armed ⇒ NO new WARNING (the
          persistent-fault case: one line, not one line per second);
        * a CHANGED signature ⇒ a NEW fault ⇒ warn ONCE and re-arm for
          it (new information is new information);
        * a success does NOT re-arm — see :meth:`_note_reconcile_success`.

        The bump holds the guard lock (``GuardCounters.bump`` documents
        "the caller holds the guard lock").
        """
        signature = "%s: %s" % (type(exc).__name__, exc)
        with self._lock:
            self._counters.bump("ram_budget_reconcile_failures")
            self._reconcile_failure_streak += 1
            self._reconcile_success_streak = 0
            if self._reconcile_latch_signature == signature:
                # LATCHED — the same fault, already warned about.  The
                # counter still counts it (the rate stays visible).
                self._reconcile_episode_failures += 1
                return
            # A NEW signature (or the first failure of an episode): warn
            # ONCE and arm the latch for it.
            self._reconcile_latch_signature = signature
            self._reconcile_episode_failures = 1
            self._reconcile_last_warn_at = float(now)
            episode_failures = self._reconcile_episode_failures
            consecutive = self._reconcile_failure_streak
        logger.warning(
            "ram-guard: budget reconciliation failed "
            "(%s: %s) — the ledger's read-side is degraded "
            "(episode failures=%d, consecutive=%d; latched until %d "
            "clean reconciles and %ds)",
            type(exc).__name__,
            exc,
            episode_failures,
            consecutive,
            RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES,
            int(RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS),
        )

    def _note_reconcile_success(self, now: float) -> None:
        """The reconcile fence's SUCCESS leg — the latch's re-arm rule.

        A success does NOT immediately re-arm the latch: a flapping
        fault (fail/success alternating) must NEVER re-warn.  The latch
        re-arms ONLY after BOTH >= 10 consecutive successful
        reconciliations AND >= 60 s since the last warning — then ONE
        INFO recovery line names the episode's failure count and the
        latch clears (the NEXT failure warns again).
        """
        episode_failures = 0
        with self._lock:
            self._reconcile_success_streak += 1
            self._reconcile_failure_streak = 0
            if not self._reconcile_latch_signature:
                # No episode is open — nothing to re-arm.
                return
            if (
                self._reconcile_success_streak
                < RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES
            ):
                return
            if (
                float(now) - self._reconcile_last_warn_at
                < RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS
            ):
                return
            # RE-ARM: the episode is over — ONE INFO line, then the
            # latch clears (the next failure warns again).
            episode_failures = self._reconcile_episode_failures
            self._reconcile_latch_signature = ""
            self._reconcile_episode_failures = 0
            self._reconcile_last_warn_at = 0.0
            self._reconcile_success_streak = 0
        logger.info(
            "ram-guard: budget reconciliation RECOVERED after %d failure(s) "
            "— the ledger's read-side is healthy again",
            episode_failures,
        )

    def health(self) -> dict[str, Any]:
        """The eleven-field heartbeat (§15 B23, ordered, exact).

        ``thread_alive`` / ``lane_alive`` are the threads' ``is_alive()``
        — they report a WEDGED thread green.  The wedge signals are
        ``last_lane_progress_at`` (frozen) and ``lane_pending``
        (climbing) (§5).
        """
        with self._lock:
            payload: dict[str, Any] = {
                "enabled": self._enabled,
                "thread_alive": bool(self._tick_thread is not None and self._tick_thread.is_alive()),
                "last_tick_at": self._last_tick_at,
                "missed_samples": self._missed_samples,
                "ticks": self._ticks,
                "registry_depth": len(self._registry),
                "lane_alive": bool(self._lane_thread is not None and self._lane_thread.is_alive()),
                "lane_pending": len(self._pending),
                "last_lane_progress_at": self._last_lane_progress_at,
                "resolved_ceiling_bytes": self._resolved_ceiling_bytes,
                "ceiling_source": self._ceiling_source,
            }
        assert tuple(payload.keys()) == HEARTBEAT_KEYS, "heartbeat key set drifted"
        return payload

    # ── Registry API ───────────────────────────────────────────────────────

    def register(
        self,
        *,
        tracking_id: str,
        instance_id: Optional[str],
        lane: str,
        pid: int,
        pgid: int,
        start_time_jiffies: Optional[int],
        start_time_status: Optional[str] = None,
        ceiling_bytes: Optional[int] = None,
        poll_interval_ms: Optional[int] = None,
        grace_ms: Optional[int] = None,
        unit: Optional[str] = None,
        containment: str = "tracked",
        ceiling_source: str = "",
        budget: Optional[dict] = None,
        lane_key: str = "daemon",
        reserved_bytes: int = 0,
        sid: int = -1,
        job_ref: Optional[str] = None,
    ) -> Optional[SpawnRecord]:
        """Register a watched spawn → its :class:`SpawnRecord`.

        ``instance_id=None`` ⇒ **NOT registered** (§16.3 — the narrow
        claim: an instance-less spawn is invisible to the guard in v1
        and only the unit cap covers it).  ``ceiling_bytes`` is the
        runtime-injection parameter (arch §2 DQ7); the RESOLVED ceiling
        is the default.
        """
        if not self._enabled:
            return None
        if not tracking_id:
            return None
        if not instance_id:
            return None
        # Belt-and-braces: non-Linux platform ⇒ refuse registration with
        # the platform-unsupported reason (P0 is the reason authority).
        if not platform_supported(self._platform):
            record = SpawnRecord(
                tracking_id=tracking_id,
                instance_id=instance_id,
                lane=lane,
                pid=int(pid),
                pgid=int(pgid),
                start_time_jiffies=start_time_jiffies,
                ceiling_bytes=int(ceiling_bytes if ceiling_bytes is not None else self._resolved_ceiling_bytes),
                poll_interval_ms=int(poll_interval_ms if poll_interval_ms is not None else self._poll_interval_ms),
                grace_ms=int(grace_ms if grace_ms is not None else int(self._grace_seconds * 1000)),
                unit=unit,
                containment=containment,
                ceiling_source=ceiling_source,
                budget=dict(budget or {}),
                lane_key=lane_key,
                reserved_bytes=int(reserved_bytes),
                sid=int(sid),
                job_ref=job_ref,
            started_at=time.time(),
            )
            with self._lock:
                record.state = STATE_REFUSED
                record.reason = REASON_PLATFORM_UNSUPPORTED
                record.ever_members = (int(pid),)
                # the orphan TTL's age base — stamped UNDER the lock in
                # BOTH registration branches (the age is a property of
                # the record's lifetime, never of its measurement).
                record.registered_tick = int(self._ticks)
                self._registry[tracking_id] = record
                self._counters.bump("ram_kill_refusals_" + refusal_bucket(REASON_PLATFORM_UNSUPPORTED))
            # The registration hand-off (v0.32.49): the record owns the
            # derived paper now — the admission's in-flight entry pops.
            self.release_grant(tracking_id)
            return record
        # Resolve the identity classification (backward-compat: infer
        # from start_time_jiffies when the lane did not pass one).
        if start_time_status is None:
            start_time_status = "ok" if start_time_jiffies is not None else "unreadable"
        # Absent leader (process already gone): do NOT register a
        # refused/unreadable record — no watch, no counter, no refusal.
        # (absent-specific handling; avoids the leader-unreadable label.)
        if start_time_status == "absent":
            return None
        # Platform-unavailable is handled by the gate above.
        if int(sid) < 0:
            # The leader's SESSION id — the union's second leg.  Read it
            # HERE (at registration) so the session relation can never
            # drift onto a recycled pid.
            try:
                sid = int(read_stat_entry(self._proc_root, int(pid)).sid or -1)
            except Exception:  # noqa: BLE001 — an unreadable sid is -1
                sid = -1
        record = SpawnRecord(
            tracking_id=tracking_id,
            instance_id=instance_id,
            lane=lane,
            pid=int(pid),
            pgid=int(pgid),
            start_time_jiffies=start_time_jiffies,
            ceiling_bytes=int(ceiling_bytes if ceiling_bytes is not None else self._resolved_ceiling_bytes),
            poll_interval_ms=int(poll_interval_ms if poll_interval_ms is not None else self._poll_interval_ms),
            grace_ms=int(grace_ms if grace_ms is not None else int(self._grace_seconds * 1000)),
            unit=unit,
            containment=containment,
            ceiling_source=ceiling_source,
            budget=dict(budget or {}),
            lane_key=lane_key,
            reserved_bytes=int(reserved_bytes),
            sid=int(sid),
            job_ref=job_ref,
            started_at=time.time(),
        )
        with self._lock:
            existing = self._registry.get(tracking_id)
            if existing is not None and existing.state != STATE_RELEASED:
                logger.warning(
                    "ram-guard register: tracking id already live — "
                    "overwriting the earlier watch (id=%s, prior_state=%s)",
                    tracking_id,
                    existing.state,
                )
                # C2: the overwritten watch's grant must go back — the
                # overwrite drops the ONLY reference to it.
                self._release_reservation_once(existing)
            # C1 (cycle 3): seed the ever-member set with the leader's
            # pid — a member unreadable FROM BIRTH is still watched.
            record.ever_members = (int(pid),)
            # §18.5: a record registered with an unreadable identity has
            # a structurally unprovable identity ⇒ REFUSED-watching at
            # registration (one count, no claim, no confirm, measure-only).
            # Absent leaders were already filtered above (no registration).
            if start_time_status == "unreadable" or start_time_jiffies is None:
                record.state = STATE_REFUSED
                record.reason = REASON_LEADER_UNREADABLE
                self._counters.bump("ram_kill_refusals_" + refusal_bucket(REASON_LEADER_UNREADABLE))
            # The ORPHAN TTL's age base (the orphan net): the guard's tick
            # counter AT REGISTRATION, stamped UNDER the lock so the age
            # is a property of the record's lifetime.  A record whose
            # SAMPLING is blocked (never sampled) still ages — the age is
            # what the TTL backstop reads, never the sample count.
            record.registered_tick = int(self._ticks)
            self._registry[tracking_id] = record
        # ── The registration hand-off (v0.32.49, §6): the admission's
        # in-flight ledger entry pops — the RECORD owns the derived
        # paper now, and the next tick's reconciliation re-derives it.
        # The ledger-first release is IDEMPOTENT (a re-registration
        # overwrite, or an entry the TTL net already took, is a no-op).
        self.release_grant(tracking_id)
        # ── D4 — the SPAWN log line (closes the proc.exec attribution gap) ──
        self._log_spawn(record)
        return record

    def read_verdict(self, tracking_id: str) -> Optional[SpawnRecord]:
        """The verdict record for ``tracking_id`` (live or recently released)."""
        with self._lock:
            record = self._registry.get(tracking_id)
            if record is not None:
                return record
            return self._released.get(tracking_id)

    def _release_reservation_once(self, record: SpawnRecord) -> None:
        """Return a record's reservation to the ledger — AT MOST ONCE.

        **Fix cycle C2 (2026-12-08).**  Every exit path funnels through
        here: ``release()``, the liveness sweep, the lane's pop, a
        ``register()`` overwrite.  ``reservation_returned`` is set under
        the lock, so two racing paths cannot double-release, and a
        record that is POPPED without going through ``release()`` can
        never leak its grant — the defect that drove the lane to
        ``budget-exhausted`` after ~2–3 executions.

        **v0.32.49:** the LEDGER-FIRST release — the admission's
        in-flight entry (keyed by the record's ``tracking_id``) is
        popped by ID, unconditionally and idempotently, BEFORE the
        record retire; the paper then drops because the record leaves
        the derived view.  No amount is ever matched (the amount-
        matching defect is structurally gone).
        """
        with self._lock:
            if getattr(record, "reservation_returned", False):
                return
            # R-A / N8 (review): the grant is released FIRST and only then is
            # the flag set.  The OLD order set the flag first ⇒ a raise inside
            # release_grant would leave the flag set and the reservation LEAKED
            # (every retry would early-return and the paper would never come
            # back).  release_grant is idempotent by ID ⇒ a retry after a raise
            # completes the return exactly once.  The whole check → release →
            # set sequence stays under the guard lock, so it remains atomic.
            #
            # Ledger-first, by ID (the in-flight entry is usually already
            # gone — the registration handed it off; this covers an
            # unregistered/admitted-then-released shape).
            self._budget.release_grant(getattr(record, "tracking_id", "") or "")
            record.reservation_returned = True
            # _reconcile_budget now sits INSIDE the lock, immediately AFTER the
            # flag: it re-derives and publishes the ledger's view, so the paper
            # reads as RETURNED in the same critical section that returned it
            # (no window where the flag says "returned" while the derived view
            # still holds the paper).  Lock order is guard → ledger (the
            # ledger's lock never reaches back) ⇒ no inversion.
            self._reconcile_budget(time.time())
        # The record's OWN static field is bookkeeping only (the ledger
        # is derived); keep the legacy attribute write for observers.
        reserved = int(getattr(record, "reserved_bytes", 0) or 0)
        if reserved > 0:
            self._request_snapshot_publish()

    def release_reservation(
        self,
        *,
        lane_key: str = "daemon",
        reserved_bytes: int = 0,
        reservation_id: str = "",
    ) -> None:
        """Return a reservation taken by :meth:`admit` — the spawn paths.

        The PREPARED spawn's release hook: the step-3 refusal (no
        enforcer could be armed) and the spawn-failure path (``arm()``
        raised or returned nothing) both reserved at admission and must
        give it back.  Without this, a ``containment-unavailable``
        refusal leaks a grant and the NEXT spawn is refused with
        ``budget-exhausted``, MASKING the real reason.

        **v0.32.49:** the release is BY RESERVATION ID (the admission's
        in-flight entry) — never an amount match.  ``lane_key`` /
        ``reserved_bytes`` remain accepted for call-site compatibility
        and are informational only.
        """
        self._budget.release_grant(str(reservation_id or ""))
        self._flush_budget_reclaims()
        self._request_snapshot_publish()

    def release_grant(self, reservation_id: str) -> bool:
        """Pop an admission's in-flight ledger entry — by ID, idempotent.

        The LEDGER-FIRST release (v0.32.49): the lane's finally, the
        registration hand-off and the spawn-failure paths all release
        the admission's entry by its reservation id.  ``False`` ⇒ there
        was no such entry (already handed off to a record, already
        released, or already TTL-reclaimed) — never an error.
        """
        released = self._budget.release_grant(str(reservation_id or ""))
        if released:
            self._flush_budget_reclaims()
            self._reconcile_budget(time.time())
        return released

    def _retire_record(self, tracking_id: str, record: SpawnRecord) -> None:
        """THE ONE retire path — pop → mark_released → _remember_released →
        _release_reservation_once.

        **Why it is ONE block (R1).**  The POP makes the record disappear
        from ``budget_snapshot()['executions']``; the FLAG
        (``reservation_returned``) is what returns the PAPER (the ledger's
        view EXCLUDES returned reservations); ``mark_released()`` gives the
        terminal state; ``_remember_released()`` keeps the verdict
        readable.  Skipping a step breaks real behaviour — so every exit
        path calls THIS.

        **Idempotent:** the paper's return is guarded by
        ``reservation_returned`` (set under the lock), so two racing paths
        cannot double-release it.

        **The lock:** ``self._lock`` is an ``RLock`` ⇒ this is safe to call
        from inside a held lock (the sweep and the ladder's terminal block
        hold it).
        """
        with self._lock:
            self._registry.pop(tracking_id, None)
            record.mark_released()
            self._remember_released(record)
            # C2: the pop MUST also return the grant, or the ledger leaks
            # one reservation per retire.
            self._release_reservation_once(record)

    def release(
        self, tracking_id: str, *, force: bool = False, unit_stopped: bool = False
    ) -> bool:
        """The guard-side release API.

        A release of a **CLAIMED** record is DEFERRED TO THE LANE (the
        lane releases after publishing), and a release of a record whose
        WATCH IS STILL LIVE is refused — the liveness sweep owns the
        release at ``group_member_count == 0``.  ``force=True`` is the
        LANE's own terminal path (and the sweep's).

        **C1 — the CONTAINED-EXEC FAST PATH.**  ``unit_stopped=True`` is
        the CALLER's confirmation that the record's OWN unit was STOPPED
        (``systemctl stop`` succeeded ⇒ the unit's cgroup is empty ⇒ the
        payload inside it is dead).  For a SERVICE-CONTAINED record that
        confirmation is STRONGER than the evidence the liveness sweep
        waits for (the unit's cgroup DIRECTORY can outlive the payload
        for a long time — that is exactly what stranded the paper), so
        the two LIVENESS gates (``group_member_count`` /
        ``group_scan_complete``) are bypassed and the record is retired
        AT ONCE: the paper goes back in the SAME call, with no tick and
        no wait for the 25-tick sweep.

        The CLAIM gate is NOT bypassed — a claimed record's release
        stays deferred to the lane.  The confirmation is honoured ONLY
        for a record that is service-contained AND names a unit: a
        tracked record (the ``cmd &`` shape) has no unit to stop, so it
        keeps the conservative gates.

        **THE IDENTITY CONTRACT IS THE CALLER'S.**  The guard checks
        only three things: ``unit_stopped=True``, a service-contained
        record, and a non-empty ``record.unit``.  It CANNOT verify that
        the unit the caller stopped IS this record's own unit — the
        guard never sees the stopped unit's name.  A caller that passes
        ``unit_stopped=True`` MUST therefore have confirmed that
        identity itself (the bash and proc lanes do: they compare the
        unit they stopped against ``record.unit`` before passing the
        confirmation on).  A third caller that omits that cross-check
        would bypass the liveness gates for a record whose unit it never
        stopped.
        """
        with self._lock:
            record = self._registry.get(tracking_id)
            if record is None:
                return False
            if not force:
                if record.claim_token is not None:
                    return False
                if not self._contained_stop_confirmed(record, unit_stopped):
                    if record.group_member_count > 0:
                        return False
                    if not getattr(record, "group_scan_complete", True):
                        # The scan-completeness gate (leader ruling, P1):
                        # emptiness is unprovable on an incomplete scan.
                        return False
            # The ONE retire path (pop → mark_released → _remember_released →
            # _release_reservation_once) — called INSIDE the gate's lock scope
            # (review MAJOR-1): "check + pop" is ONE atomic step, so a claim
            # set by the tick between the gates and the pop is impossible (the
            # ladder would otherwise find no registry row while the paper was
            # returned).  The sweep and the ladder's terminal block call the
            # helper inside their own lock scope the same way; the lock is an
            # RLock ⇒ re-entering it here is safe.
            self._retire_record(tracking_id, record)
            return True

    def _contained_stop_confirmed(self, record, unit_stopped: bool) -> bool:
        """Is the record's OWN unit confirmed STOPPED?  (C1's gate.)

        The confirmation counts ONLY for a SERVICE-CONTAINED record that
        names a unit: a tracked record (the ``cmd &`` shape) has no unit
        to stop, so it keeps the conservative liveness gates.

        **THE UNIT IDENTITY IS NOT CHECKED HERE** — this gate sees only
        the boolean.  It is the CALLER's duty to have confirmed that the
        unit it stopped IS the record's own unit (the bash and proc
        lanes compare the stopped unit against ``record.unit`` before
        they pass the confirmation on); a caller that omits that
        cross-check would have its confirmation honoured for a record
        whose unit it never stopped.
        """
        if not unit_stopped:
            return False
        if not self._is_service_contained(record):
            return False
        return bool(str(getattr(record, "unit", "") or ""))

    def _remember_released(self, record: SpawnRecord) -> None:
        self._released[record.tracking_id] = record
        self._released.move_to_end(record.tracking_id)
        while len(self._released) > RAM_GUARD_RELEASED_CACHE_MAX:
            self._released.popitem(last=False)

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start BOTH threads.  OFF ⇒ NEITHER thread exists."""
        if not self._enabled:
            return
        self._stop.clear()
        self._tick_thread = threading.Thread(
            target=self._tick_loop, name="ram-guard-tick", daemon=True
        )
        self._lane_thread = threading.Thread(
            target=self._lane_loop, name="ram-guard-lane", daemon=True
        )
        self._tick_thread.start()
        try:
            self._lane_thread.start()
        except Exception:
            self._stop.set()
            if self._tick_thread is not None and self._tick_thread.is_alive():
                self._tick_thread.join(timeout=3.0)
            raise

    def stop(self) -> None:
        """Signal the stop flag on both threads (the join is the caller's)."""
        self._stop.set()

    def join(self, timeout: float = 5.0) -> None:
        """Join both threads with a bounded timeout (never on the loop)."""
        for thread in (self._tick_thread, self._lane_thread):
            if thread is not None and thread.is_alive():
                thread.join(timeout=timeout)

    # ── The tick thread ────────────────────────────────────────────────────

    def _tick_loop(self) -> None:
        """The tick thread's body — its own restart loop, its own try/except.

        The tick path NEVER logs (test-plan S17) — a failure increments
        ``missed_samples`` and the loop restarts the body.
        """
        while not self._stop.is_set():
            try:
                self._tick_once()
                self._maybe_publish_snapshot()
                with self._lock:
                    self._missed_samples = 0
            except Exception:
                with self._lock:
                    self._missed_samples += 1
                # A short backoff keeps a permanently-failing tick from
                # spinning hot; the restart is still prompt.
                self._stop.wait(0.05)
                continue
            self._stop.wait(self._poll_interval_seconds)

    def _tick_once(self) -> None:
        """One tick — the ONE shared scan serving ALL live spawns."""
        now = time.time()
        with self._lock:
            self._ticks += 1
            records = list(self._registry.values())
        # The scan is OUTSIDE the lock — it is the expensive part.
        table = scan_proc(self._proc_root)
        # ── The env-stamp index — ONE pass over the daemon uid's processes,
        # matching every live record's ownership stamp.  This is the leg
        # that reaches the ORPHAN (re-parented to init ⇒ outside both the
        # pgid relation and the ppid closure). ──
        stamp_index = self._scan_env_stamp_index(records)
        # the FREE positive-liveness term (the unit-state predicate reads
        # it: a live process carrying this execution's stamp ⇒ ALIVE)
        self._tick_stamp_index = stamp_index
        if not table.scan_complete:
            # Skip-fast: enumeration failed — increment enumeration_failures
            # for every record under a SINGLE lock instead of per-record.
            with self._lock:
                for record in records:
                    record.enumeration_failures += 1
            # Still run liveness sweep + heartbeat stamping below.
        else:
            for record in records:
                self._sample_record(record, table, now, stamp_index)
        # ── the fence-gated tick-rate retire leg (A2) — it runs BEFORE the
        # sweep, so a record it retired is no longer in the registry when
        # the sweep looks.
        self._retire_vanished_units()
        # ── the PROVEN-GONE tick-rate retire leg (the orphan net) — it
        # runs AFTER the fence-gated leg and BEFORE the sweep.  It is
        # FENCE-INDEPENDENT: it never consults the escape fence, because
        # it does not infer "the payload is dead" from the cgroup's
        # absence — it demands POSITIVE evidence from four independent
        # sources, twice in a row.
        self._retire_proven_gone_units()
        if self._sweep_every_ticks > 0 and self._ticks % self._sweep_every_ticks == 0:
            self._liveness_sweep()
        # ── The measured-anchored reconciliation (v0.32.49, §3.2) — the
        # 1 Hz MEASUREMENT tick re-derives the ledger from (records ∪
        # in-flight): hand-offs pop, TTL-expired never-registered
        # entries are reclaimed (counted), lane.reserved_bytes is
        # re-derived.  It writes ONLY ledger state + each record's
        # ``reservation_bytes`` paper projection — NEVER a live
        # record's ceiling_bytes / MemoryMax / kill threshold. ──
        # M5: the reconcile is BEST-EFFORT — an exception here must NOT
        # skip the heartbeat stamp below, skip the snapshot publish, or
        # count a missed sample (a degraded OBSERVER read-side must
        # never masquerade as a failed MEASUREMENT tick).
        # The chokepoint (``_reconcile_budget``) now owns the
        # try/except, so every caller — including this tick — inherits
        # the fence; the outer fence is redundant and was dropped.
        self._reconcile_budget(now)
        # Heartbeat truthfulness (C6): stamp last_tick_at ONLY after a
        # completed scan (a failed tick leaves it stale).
        with self._lock:
            self._last_tick_at = now

    def _scan_env_stamp_index(self, records) -> dict:
        """The per-tick ownership-stamp index → ``{tracking_id: pids}``.

        One ``/proc`` sweep per tick, matching every live record's stamp
        (the lane's own variable).  A record with no lane mapping (an
        unknown lane) is simply not stamped.
        """
        markers: dict[str, str] = {}
        for record in records:
            name = OWNERSHIP_ENV_VAR_BY_LANE.get(record.lane)
            if not name:
                continue
            markers[record.tracking_id] = name
        if not markers:
            return {}
        try:
            index = scan_env_stamp_index(
                self._proc_root, markers=markers, uid=os.geteuid()
            )
        except Exception:  # noqa: BLE001 — the scan never raises into the tick
            return {}
        return index

    def _sample_record(
        self, record: SpawnRecord, table, now: float, stamp_index: Optional[dict] = None
    ) -> None:
        """Sample one record — the union trigger, the peak, the counters."""
        if not table.scan_complete:
            # ENUMERATION FAILURE — the sample is DROPPED: the peak keeps
            # its value, no breach is evaluated, ``enumeration_failures``
            # climbs.  NEVER kill on no-evidence (test-plan S6 / N3).
            with self._lock:
                record.enumeration_failures += 1
            return

        members, group_count, killable = self._resolve_members(
            record, table, stamp_index
        )
        # ── C1's liveness COMPLEMENT — the cgroup.procs EMPTINESS probe ──
        # The probe is I/O ⇒ it runs OUTSIDE the guard lock; the counter
        # and the gate decision are applied under it (below).
        unit_empty = self._unit_cgroup_empty(record)
        # The HARDENED accounting metric: RSS + VmSwap (the Dec-7 fleet
        # exhausted 8 GiB of swap BEFORE the kernel OOM killed it, and a
        # pure-RSS accounting is blind to that).
        reading = read_tree_rss_swap(self._proc_root, members)

        # ── the ledger's measurement anchor (B1) — OUTSIDE the guard lock
        # (the anchor's read touches the platform seam; a fork must never
        # happen under the guard lock).
        self._update_ledger_anchor(record)

        with self._lock:
            # Leader ruling (extended, cycle 3) — ALL consumers read the
            # record's OWN ever-member set, never a host-global unreadable
            # list.  C1: the union carries observed-but-unreadable members
            # FORWARD (the pre-fix shape re-intersected with table.entries
            # and forgot them on tick 3 — the sweep released a live watch).
            ever = set(record.ever_members)
            ever.update(members)
            unreadable_members = tuple(
                p for p in table.unreadable_pids if p in ever
            )
            record.ever_members = tuple(sorted(ever))
            record.members = members
            record.group_member_count = group_count
            # ── C1 — the EMPTY-CGROUP liveness (TWO consecutive ticks) ──
            # The unit's cgroup DIRECTORY can outlive its payload, so the
            # directory's existence is not liveness; an EMPTY
            # ``cgroup.procs`` is the positive proof that the unit holds
            # nothing.  TWO CONSECUTIVE empty observations are required: a
            # just-created unit's ``cgroup.procs`` can be transiently
            # empty before the payload execs, and one empty observation is
            # never enough.
            #
            # ``unit_seen_non_empty`` records the OTHER answer of the SAME
            # probe: the unit really held a process at least once.  It is
            # the slow-start guard's evidence (an execution that has not
            # started yet also has an empty cgroup.procs) — see
            # ``_empty_unit_retire_ready``.
            empty_retire = False
            if unit_empty is True:
                record.unit_empty_ticks = (
                    int(getattr(record, "unit_empty_ticks", 0) or 0) + 1
                )
                if record.unit_empty_ticks >= RAM_GUARD_UNIT_EMPTY_TICKS:
                    record.group_member_count = 0
                    empty_retire = True
            else:
                record.unit_empty_ticks = 0
                if unit_empty is False:
                    # the cgroup.procs EXISTS and carries at least one pid
                    record.unit_seen_non_empty = True
            record.group_scan_complete = (
                bool(table.scan_complete) and not unreadable_members
            )
            record.members_total = len(members)
            record.members_killable = killable
            record.members_unreachable = len(members) - killable
            record.unreadable_pids = reading.unreadable_pids
            record.gone_pids = reading.gone_pids
            # tree_complete = the P8 verdict on kills; per-tick keep the
            # honest reading/scan completeness — WATCHED-GROUP scoped
            # (never host-global unreadable_pids).
            record.tree_complete = bool(reading.complete) and bool(table.scan_complete) and not unreadable_members
            record.metric = reading.metric
            record.trigger_metric = reading.metric
            record.record_sample(reading.total_bytes, now)

            # ── C1 — the bounded TICK-PATH retire leg ──
            # The emptiness proof is TWO CONSECUTIVE observations of an
            # EMPTY unit cgroup ⇒ the contained execution is over ⇒ the
            # record is retired HERE, on the tick, with no sweep and no
            # lane exit.  The probe's I/O ran OUTSIDE the lock (above);
            # the retire runs INSIDE it, through the ONE retire path.
            #
            # The gates (claim, kill-failed, slow-start, domain) are in
            # ``_empty_unit_retire_ready``.
            if empty_retire and self._empty_unit_retire_ready(record):
                self._retire_record(record.tracking_id, record)
                return

            # REFUSED-but-watching (Ruling A): RSS-only, no PSS, no
            # ladder, no pending slot — cheap by construction.
            if record.state == STATE_REFUSED:
                return

            # Transient backoff (§18.5): a re-armed record waits.
            if record.state == STATE_WATCHING and record.transient_backoff > 0:
                record.transient_backoff -= 1
                return

            threshold = record.effective_threshold_bytes
            if not breaches(reading.total_bytes, threshold):
                return

            if record.state == STATE_OVERCOUNTED:
                if not confirm_due(
                    reading.total_bytes,
                    record.rearm_threshold_bytes,
                    record.last_confirm_rss_bytes,
                ):
                    return
            elif record.state != STATE_WATCHING:
                return

            self._counters.bump("ram_breaches_detected")

            # Pending slot reservation (§18.5): a previously-claimed
            # record holds at most PENDING_MAX-1 slots, reserving one for
            # a never-claimed record.
            cap = RAM_GUARD_PENDING_MAX
            if record.ever_claimed:
                cap = RAM_GUARD_PENDING_MAX - 1
            if len(self._pending) >= cap:
                # §18.5 (cycle 3): the pending-full blind spot is LOGGED —
                # content-free (the id + the depth only).  No counter: the
                # §15 B5 set is frozen exact and a pending-full tick does
                # not claim (ram_breaches_detected already counted the
                # detection above).
                logger.warning(
                    "ram-guard: pending full — breach not claimed this tick "
                    "(id=%s depth=%d cap=%d)",
                    record.tracking_id,
                    len(self._pending),
                    cap,
                )
                return

            record.mark_breached(now)
            self._next_claim_token += 1
            record.claim_token = self._next_claim_token
            record.ever_claimed = True
            self._pending.append((record.tracking_id, record.claim_token))

    def _is_service_contained(self, record) -> bool:
        """Is this record under SERVICE containment?

        The record's ``containment`` is the LABEL ("service" / "tracked" /
        "unavailable" / "none") — the value the envelope carries.  The
        enforcer's own NAME ("linux-cgroup") is accepted too, so a record
        registered by an older caller is still classified correctly.
        """
        containment = str(getattr(record, "containment", "") or "")
        return containment in ("service", "linux-cgroup")

    def _unit_alive(self, record) -> Optional[bool]:
        """Is the CONTAINMENT UNIT still alive?  ``None`` ⇒ not applicable.

        **Fix cycle C1 (M2).**  Under service containment the payload
        lives in the UNIT's cgroup, so the CLIENT group's emptiness says
        nothing about it.  The unit's liveness is the question that
        matters: while the unit exists the payload may still be running
        and the reservation must NOT go back to the fleet budget.
        """
        if not self._is_service_contained(record):
            return None
        enforcer = self._enforcer
        if enforcer is None:
            return None
        checker = getattr(enforcer, "unit_alive", None)
        if not callable(checker):
            return None
        unit = getattr(record, "unit", None)
        if not unit:
            return None
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            unit=str(unit),
            tracking_id=str(record.tracking_id),
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        try:
            return bool(checker(handle))
        except Exception:  # noqa: BLE001 — the liveness question never raises
            logger.error(
                "ram-guard: the unit liveness probe FAILED (unit=%s) — the "
                "record is treated as ALIVE (the reservation is kept)",
                unit,
                exc_info=True,
            )
            return True

    def _resolve_members(
        self, record: SpawnRecord, table, stamp_index: Optional[dict] = None
    ) -> tuple[tuple[int, ...], int, int]:
        """Resolve the record's member set — with the CARRY-FORWARD rule.

        A pid joins the record's member set iff (a) it was already an
        observed member of this record, or (b) it is a bounded
        descendant of an already-observed member, or (c) it shares the
        captured pgid and is not a pgid-leader replacement (the recycle
        verdict is P5's — P5a RETIRED, §18.3).

        Without the carry-forward the re-anchor would re-adopt a
        recycled pgid's members.
        """
        stamped = ()
        if stamp_index:
            stamped = tuple(stamp_index.get(record.tracking_id, ()))
        resolved = resolve_members(
            table,
            pgid=record.pgid,
            leader_pid=record.pid,
            max_depth=RAM_GUARD_MAX_TREE_DEPTH,
            max_nodes=RAM_GUARD_MAX_TREE_NODES,
            sid=record.sid,
            env_stamped_pids=stamped,
        )
        observed_alive = {pid for pid in record.members if pid in table.entries}
        carry = self._descendant_closure(table, observed_alive)

        leader_replaced = False
        if record.pgid in table.entries and record.start_time_jiffies is not None:
            current = read_start_time(self._proc_root, record.pgid)
            if current is not None and current != record.start_time_jiffies:
                leader_replaced = True

        allowed: set[int] = set(observed_alive)
        for pid in resolved.pids:
            entry = table.entries.get(pid)
            if entry is None:
                continue
            if pid in observed_alive or pid in carry:
                allowed.add(pid)
                continue
            if entry.pgrp == record.pgid and not leader_replaced:
                allowed.add(pid)

        members = tuple(sorted(allowed))
        group_count = sum(
            1 for pid in members if (table.entries.get(pid) is not None and table.entries[pid].pgrp == record.pgid)
        )
        # ── M2 (fix cycle C1): CONTAINMENT-AWARE LIVENESS ──
        # The pgid count is the CLIENT's group.  Under service containment
        # the payload lives in the UNIT's cgroup (a different session), so
        # the count is always 0 and the release gates fired when the
        # `systemd-run --wait` CLIENT exited — while the payload still ran
        # inside the unit.  The reservation then went back to the fleet
        # budget and the SUM across concurrent executions (the thing the
        # aggregate budget exists to bound) was no longer bounded.
        # The UNIT's liveness is the question that matters.
        if self._is_service_contained(record):
            alive = self._unit_alive(record)
            if alive is not None:
                group_count = 1 if alive else 0
        # The HARDENED reachability: every member is signalled INDIVIDUALLY
        # (the per-pid union kill), so a member that left the pgid is
        # still REACHABLE.  Only an UNREADABLE member is unreachable.
        unreadable = set(table.unreadable_pids)
        killable = sum(1 for pid in members if pid not in unreadable)
        return members, group_count, killable

    def _empty_unit_retire_ready(self, record) -> bool:
        """MAY the tick-path leg retire this record?  (the leg's gates)

        The leg retires a record whose unit's cgroup has been observed
        EMPTY for ``RAM_GUARD_UNIT_EMPTY_TICKS`` consecutive ticks.  The
        gates:

        * **the CLAIM gate** — a claimed record's release belongs to the
          lane that owns the claim (the kill arm publishes through it).
          A claimed record is NEVER auto-retired;
        * **the kill-failed rule** (the GONE leg's rule, T-B3): a record
          whose kill FAILED keeps its paper — the survivors may still
          hold their memory;
        * **the SLOW-START guard** — the unit's cgroup must have been
          observed NON-EMPTY at least once (``unit_seen_non_empty``).  A
          unit whose payload has not exec'd YET also has an empty
          ``cgroup.procs``, so emptiness alone cannot tell "the execution
          is over" from "the execution has not started"; the non-empty
          observation is the evidence that the execution really RAN in
          that cgroup before it emptied.  Without it, a payload that
          execs after more than two ticks would lose its reservation to
          this leg;
        * **the domain** — service-contained records only (the
          complement's domain).  A tracked record (the ``cmd &`` shape)
          is never touched by this leg.
        """
        if record.claim_token is not None:
            return False
        if getattr(record, "state", "") == STATE_KILL_FAILED:
            return False
        if not self._is_service_contained(record):
            return False
        if not getattr(record, "unit_seen_non_empty", False):
            return False
        return True

    def _unit_cgroup_empty(self, record) -> Optional[bool]:
        """Is the record's unit cgroup EMPTY (no process lives in it)?

        **C1's liveness COMPLEMENT.**  The unit's cgroup DIRECTORY can
        outlive its payload (systemd removes it lazily) — the directory's
        existence is therefore NOT liveness.  An EMPTY ``cgroup.procs``
        is the positive proof that the unit holds nothing.

        The PLATFORM seam owns the read; the core never touches the
        cgroup tree.  ``None`` ⇒ the question does not apply (a tracked
        record, no enforcer, no unit) or the read failed — NEVER
        "empty".
        """
        if not self._is_service_contained(record):
            return None
        enforcer = self._enforcer
        if enforcer is None:
            return None
        checker = getattr(enforcer, "unit_cgroup_empty", None)
        if not callable(checker):
            return None
        unit = getattr(record, "unit", None)
        if not unit:
            return None
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            unit=str(unit),
            tracking_id=str(record.tracking_id),
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        try:
            return checker(handle)
        except Exception:  # noqa: BLE001 — the liveness question never raises
            return None

    def _descendant_closure(self, table, seeds) -> set[int]:
        """The bounded descendant closure from the already-observed members."""
        closure: set[int] = set()
        frontier = list(seeds)
        depth = 0
        while frontier and depth < RAM_GUARD_MAX_TREE_DEPTH:
            next_frontier: list[int] = []
            for parent in frontier:
                for child in table.children.get(parent, ()):
                    if child in closure or child in seeds:
                        continue
                    if len(closure) >= RAM_GUARD_MAX_TREE_NODES:
                        return closure
                    closure.add(child)
                    next_frontier.append(child)
            frontier = next_frontier
            depth += 1
        return closure

    # ── the unit-state reader (A1) + the R6 predicate ─────────────────────

    #: The unit-state tri-state.
    UNIT_STATE_ALIVE = "ALIVE"
    UNIT_STATE_GONE = "GONE"
    UNIT_STATE_UNKNOWN = "UNKNOWN"

    def _read_unit_state(self, record):
        """The unit's OWN state — the CACHED read (NO extra fork).

        ``None`` ⇒ the read FAILED (rc != 0) or the platform has no such
        reader ⇒ the caller treats the state as UNKNOWN — never as
        "gone".
        """
        enforcer = self._enforcer
        if enforcer is None:
            return None
        reader = getattr(enforcer, "unit_state", None)
        if not callable(reader):
            return None
        unit = getattr(record, "unit", None)
        if not unit:
            return None
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            unit=str(unit),
            tracking_id=str(record.tracking_id),
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        with self._lock:
            self._unit_state_probe_reads += 1
        try:
            state = reader(handle)
        except Exception:  # noqa: BLE001 — the probe never raises
            self._note_unit_state_failure(time.time(), "exception")
            return None
        if state is None:
            self._note_unit_state_failure(time.time(), "read-failed")
            return None
        self._note_unit_state_success(time.time())
        return state

    def _escape_excluded(self) -> bool:
        """Could the payload have escaped its unit's cgroup?

        **ONLY the deny fence excludes it.**  With the fence armed the
        payload cannot reach either bus socket ⇒ it cannot mint a sibling
        unit ⇒ everything it spawned stays in its cgroup ⇒ the cgroup's
        absence IS the payload's death.  The fence is a PATH denial, not a
        sandbox (``config.py:1884-1888``) ⇒ this is sound to the fence's
        DOCUMENTED scope.

        With the fence OFF (production) ⇒ ``False`` ⇒ the fast path never
        fires ⇒ the reservation is KEPT (fail-safe).
        """
        return bool(self._exec_deny_unit_spawn)

    def _unit_state(self, record) -> str:
        """ALIVE / GONE / UNKNOWN — the R6 predicate.

        **GONE ⇒ the PAYLOAD is dead** — and that is only provable when
        the payload could not have escaped its unit's cgroup (the deny
        fence).  With the fence OFF the answer is UNKNOWN ⇒ the
        reservation is KEPT.

        The reference path is the unit's REPORTED ``ControlGroup`` when it
        is non-empty, else the path the guard OBSERVED ALIVE for that unit
        earlier (``record.unit_cgroup_path``) — gated on that field being
        non-empty, so "not started" can never read as "gone" (the
        cluster-E conflation).
        """
        if not self._is_service_contained(record):
            return self.UNIT_STATE_UNKNOWN
        if not getattr(record, "unit", None):
            return self.UNIT_STATE_UNKNOWN
        if record.claim_token is not None:
            # a CLAIMED record's release is deferred to the lane
            return self.UNIT_STATE_UNKNOWN
        # the POSITIVE liveness term — the per-tick env-stamp index (the
        # tick already computed it ⇒ FREE): a live process carries this
        # execution's stamp ⇒ the payload lives ⇒ ALIVE.
        if (self._tick_stamp_index or {}).get(record.tracking_id):
            return self.UNIT_STATE_ALIVE
        state = self._read_unit_state(record)
        if state is None:
            # the read FAILED ⇒ UNKNOWN (never ALIVE, never GONE)
            return self.UNIT_STATE_UNKNOWN
        reported = str(getattr(state, "control_group", "") or "")
        remembered = str(getattr(record, "unit_cgroup_path", "") or "")
        reference = reported or remembered
        if not reference:
            # the unit was never observed ⇒ "not started" is NOT "gone"
            return self.UNIT_STATE_UNKNOWN
        path = Path(self._cgroup_root) / reference.lstrip("/")
        if path.is_dir():
            if reported:
                with self._lock:
                    record.unit_cgroup_path = reported
            return self.UNIT_STATE_ALIVE
        # the cgroup is GONE — the unit itself must be finished too
        if str(getattr(state, "active_state", "")) not in ("inactive", "failed"):
            return self.UNIT_STATE_UNKNOWN
        if not remembered:
            # the unit was NEVER observed alive ⇒ "not started" ≠ "gone"
            return self.UNIT_STATE_UNKNOWN
        if not self._escape_excluded():
            # R6: the escape cannot be excluded ⇒ KEEP the reservation
            return self.UNIT_STATE_UNKNOWN
        return self.UNIT_STATE_GONE

    def _retire_vanished_units(self) -> int:
        """The fence-gated tick-rate retire leg (A2).

        **LAZY (R-GO-2a): with the deny fence OFF the leg never runs and
        never reads** ⇒ the production cost is ZERO — no subprocess, no
        extra read, no warning.

        The gates it bypasses, for SERVICE-CONTAINED records only: the
        ``samples <= 0`` gate and the ``group_scan_complete`` gate (that
        gate is the CLIENT group's ``/proc`` scan-completeness; under
        service containment the emptiness question is answered by the
        unit).  The ``claim_token`` gate is NOT bypassed — a claimed
        record's release is deferred to the lane.
        """
        if not self._exec_deny_unit_spawn:
            return 0
        with self._lock:
            records = list(self._registry.values())
        retired = 0
        for record in records:
            if not self._is_service_contained(record):
                continue
            if record.claim_token is not None:
                continue
            if getattr(record, "state", "") == STATE_KILL_FAILED:
                # Leader's rule (T-B3): the GONE leg must NOT retire a
                # record whose kill FAILED — the survivors may still hold
                # their memory (the union is not confirmed empty), so the
                # paper stays until it is.
                continue
            if self._unit_state(record) != self.UNIT_STATE_GONE:
                continue
            with self._lock:
                if record.tracking_id not in self._registry:
                    continue
                # Review MAJOR-2: the claim/state re-check AND the retire must
                # happen in ONE lock scope.  A claim set between the earlier
                # gates and this point would otherwise let the leg pop a
                # CLAIMED record (the lane's publish would then find no row).
                # The lock is an RLock ⇒ the helper is safe to call here.
                if record.claim_token is not None:
                    continue
                if getattr(record, "state", "") == STATE_KILL_FAILED:
                    continue
                self._retire_record(record.tracking_id, record)
            retired += 1
        return retired

    # ── the PROVEN-GONE tick-rate retire leg (the orphan net) ─────────────

    def _retire_proven_gone_units(self) -> int:
        """The PROVEN-GONE tick-rate retire leg — the ORPHAN NET.

        **THE SHAPE IT CLOSES (the 2026-12-17 orphan commission).**  A
        contained bash exec that runs and EXITS BETWEEN two ticks: its
        unit deactivated and was garbage collected, so ``systemctl stop``
        no longer returns 0 (the lane's C1 fast path is unwinnable), the
        unit's cgroup was never observed NON-EMPTY (the tick-path
        empty-cgroup leg's slow-start guard refuses it) and the F7 skip
        holds the paper while the cgroup DIRECTORY lingers.  The only
        reclaim left was the 25-tick sweep ⇒ up to a full sweep period
        (25-125 s) of stranded 256 MiB / 0-measured paper per orphan,
        and the fleet saturates (``budget-reservation-saturated``).

        **THE EVIDENCE — four INDEPENDENT sources, TWICE in a row:**

        1. the unit's OWN state read SUCCEEDED and reports the VANISHED
           shape (an empty ``ControlGroup`` AND (``LoadState=not-found``
           OR ``ActiveState`` in ``inactive``/``failed``));
        2. the unit's cgroup DIRECTORY is GONE (``_unit_alive`` is
           ``False`` — never ``None``, never "unknown");
        3. NO live process carries the execution's ownership stamp (the
           tick's own env-stamp index — the free POSITIVE liveness term);
        4. the record's own group count is zero.

        **THE ESCAPE FENCE IS NEVER CONSULTED.**  ``_escape_excluded()``
        is not called here: the leg does not infer "the payload is dead"
        from the cgroup's absence (that inference is the fence-gated R6
        predicate's job, and it stays fence-gated).  The leg demands
        POSITIVE evidence instead, and it demands it TWICE — one
        observation is never enough, and ANY observation that does not
        satisfy the WHOLE predicate resets the counter.

        **THE GATES.**  A CLAIMED record's release belongs to the lane
        that owns the claim (the kill arm publishes through it); a
        KILL_FAILED record keeps its paper (its survivors may still hold
        their memory — the GONE leg's rule, T-B3).

        **THE PROBE COUNT.**  The evidence re-uses the guard's ONE unit
        reader (``_read_unit_state``), so a failed/successful read is
        counted and latched EXACTLY like the tick's own read — the
        probe's read counter therefore carries one extra read per
        service-contained record per tick (diagnostic only; no test, no
        heartbeat, no envelope publishes it), and the WARNING LATCH is
        unchanged (a failed read still warns ONCE per episode).

        Returns the number of records retired.
        """
        with self._lock:
            records = list(self._registry.values())
        retired = 0
        for record in records:
            # The evidence is gathered OUTSIDE the guard lock (the unit
            # read may fork — the platform's CACHED read is the same one
            # the tick's ledger anchor already used, so it is ONE fork per
            # unit per tick, never two).
            proven = self._proven_gone_evidence(record)
            with self._lock:
                if record.tracking_id not in self._registry:
                    continue
                if self._registry.get(record.tracking_id) is not record:
                    # the id was re-registered with a DIFFERENT record
                    # while we probed ⇒ never retire the wrong one
                    continue
                if not proven:
                    # ANY observation that does not satisfy the whole
                    # predicate resets the counter (the discipline of
                    # ``RAM_GUARD_UNIT_EMPTY_TICKS``).
                    record.proven_gone_ticks = 0
                    continue
                record.proven_gone_ticks = (
                    int(getattr(record, "proven_gone_ticks", 0) or 0) + 1
                )
                if record.proven_gone_ticks < RAM_GUARD_PROVEN_GONE_TICKS:
                    continue
                # The claim / kill-failed gates are re-checked INSIDE the
                # lock: a claim set between the evidence and the retire
                # must never be popped (the lane publishes through it).
                if record.claim_token is not None:
                    continue
                if getattr(record, "state", "") == STATE_KILL_FAILED:
                    continue
                self._retire_record(record.tracking_id, record)
                logger.debug(
                    "ram-guard: the PROVEN-GONE leg retired an orphan "
                    "(tracking_id=%s ticks=%d)",
                    record.tracking_id,
                    record.proven_gone_ticks,
                )
                retired += 1
        return retired

    def _proven_gone_evidence(self, record) -> bool:
        """The PROVEN-GONE evidence — FENCE-INDEPENDENT (the leg's gate).

        ``True`` ⇒ EVERY source agrees that the contained execution is
        over.  ``False`` ⇒ the paper is kept (fail-safe): an UNKNOWN
        answer is never "gone".
        """
        # ── the cheap gates (no I/O) ──
        if record.claim_token is not None:
            return False
        if getattr(record, "state", "") == STATE_KILL_FAILED:
            return False
        if not self._is_service_contained(record):
            return False
        if not str(getattr(record, "unit", "") or ""):
            return False
        # The POSITIVE liveness term (the tick's OWN env-stamp index —
        # FREE): a live process carries this execution's ownership stamp
        # ⇒ the payload lives ⇒ it is never "gone".
        if (self._tick_stamp_index or {}).get(record.tracking_id):
            return False
        # The record's own group count (the CLIENT group's; under
        # service containment the payload lives in the UNIT's cgroup,
        # so this is a NECESSARY condition, never a sufficient one).
        if int(getattr(record, "group_member_count", 0) or 0) > 0:
            return False
        # ── the unit's OWN state (the cached read — no extra fork) ──
        state = self._read_unit_state(record)
        if state is None:
            # the read FAILED ⇒ UNKNOWN (never "gone")
            return False
        if not self._unit_state_vanished_shape(state):
            return False
        # ── the cgroup DIRECTORY is GONE ──
        if self._unit_alive(record) is not False:
            # None (the question does not apply) and True (the dir is
            # there) both keep the paper.
            return False
        return True

    @staticmethod
    def _unit_state_vanished_shape(state) -> bool:
        """Does the unit's OWN state report the VANISHED shape?

        The shape: an EMPTY ``ControlGroup`` AND (``LoadState=not-found``
        OR ``ActiveState`` in ``inactive``/``failed``).

        **WHY BOTH LEGS.**  A unit that was never started reports the
        same empty ``ControlGroup`` — the ``LoadState``/``ActiveState``
        legs are what separate "vanished" from "not found yet", and the
        cgroup-DIRECTORY leg (the caller) is what separates "the
        execution is over" from "it never ran".
        """
        if state is None:
            return False
        if str(getattr(state, "control_group", "") or ""):
            return False
        load_state = str(getattr(state, "load_state", "") or "")
        active_state = str(getattr(state, "active_state", "") or "")
        return load_state == "not-found" or active_state in ("inactive", "failed")

    def _note_unit_state_failure(self, now: float, kind: str) -> None:
        """The unit-state read's FAILURE leg — count it, latch the WARNING.

        **The counter is the SIGNAL** (bumped on EVERY failure); **the
        WARNING is LATCHED** per fault signature — the reconcile fence's
        discipline (the 1 s cache TTL against a 1 Hz tick would otherwise
        produce one WARNING per second per record, forever).
        """
        with self._lock:
            self._unit_state_probe_failures += 1
            self._unit_state_failure_streak += 1
            self._unit_state_success_streak = 0
            if self._unit_state_latch_signature == kind:
                self._unit_state_episode_failures += 1
                return
            self._unit_state_latch_signature = kind
            self._unit_state_episode_failures = 1
            self._unit_state_last_warn_at = float(now)
            episode = self._unit_state_episode_failures
            self._unit_state_probe_warnings += 1
        logger.warning(
            "ram-guard: the unit-state read FAILED (kind=%s) — the unit's "
            "state is UNKNOWN; the reservation is KEPT (episode failures=%d; "
            "the warning is latched until %d clean reads and %ds)",
            kind,
            episode,
            RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES,
            int(RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS),
        )

    def _note_unit_state_success(self, now: float) -> None:
        """The unit-state read's SUCCESS leg — the latch's re-arm rule.

        A success does NOT immediately re-arm the latch: a flapping fault
        must NEVER re-warn.  The latch re-arms only after BOTH the
        consecutive-success count AND the elapsed-since-warning legs hold.
        """
        with self._lock:
            self._unit_state_success_streak += 1
            self._unit_state_failure_streak = 0
            if not self._unit_state_latch_signature:
                return
            if (
                self._unit_state_success_streak
                < RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES
            ):
                return
            if (
                float(now) - self._unit_state_last_warn_at
                < RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS
            ):
                return
            self._unit_state_latch_signature = ""
            self._unit_state_episode_failures = 0
            self._unit_state_last_warn_at = 0.0
            self._unit_state_success_streak = 0

    def unit_state_probe_stats(self) -> dict:
        """The unit-state probe's OBSERVABLE numbers — never a log string."""
        with self._lock:
            return {
                "reads": int(self._unit_state_probe_reads),
                "failures": int(self._unit_state_probe_failures),
                "warnings": int(self._unit_state_probe_warnings),
                "latched": bool(self._unit_state_latch_signature),
            }

    # ── the ledger's measurement anchor (B1/R-GO-3) ───────────────────────

    def _update_ledger_anchor(self, record) -> None:
        """The TRI-STATE ledger anchor.

        * **MEASURED** — the unit's cgroup was read ⇒ the anchor is the
          unit's ``memory.current`` (the payload's REAL memory; the
          client's ``/proc`` tree measures the WRAPPER).
        * **VANISHED** — the unit reports NO cgroup ⇒ the ledger holds the
          SMALL floor (the execution is over).
        * **STICKY** — the cgroup exists but ``memory.current`` could not
          be read ⇒ the PREVIOUS anchor is kept: the execution may be
          GROWING, and freeing its paper would break the "a growing
          execution never frees paper" invariant.
        * **NO cgroup basis** — tracked containment, or the enforcer is
          not the cgroup enforcer ⇒ the ledger keeps the ``/proc`` view,
          byte-identical to the pre-fix behaviour.

        The read is the enforcer's CACHED read ⇒ NO extra subprocess.
        """
        if not self._is_service_contained(record):
            return
        enforcer = self._enforcer
        if enforcer is None:
            return
        usage_reader = getattr(enforcer, "usage", None)
        if not callable(usage_reader):
            return
        unit = getattr(record, "unit", None)
        if not unit:
            return
        state = self._read_unit_state(record)
        if state is None or getattr(state, "read_failed", False):
            # the read FAILED ⇒ the anchor is UNCHANGED (sticky) — a failed
            # read is NEVER "the unit vanished"
            return
        reported = str(getattr(state, "control_group", "") or "")
        if not reported:
            # The empty-ControlGroup shape is what EVERY vanished unit reports —
            # but "not started" is NOT "gone" (the lane's divergence #1; the same
            # gate the retire leg enforces).  Review MINOR-3: without an
            # OBSERVED-ALIVE path the anchor stays STICKY (unchanged) — otherwise
            # a record in the arm()→register()→first-tick window is priced at the
            # small floor for a tick, and a unit that never starts holds the
            # small floor indefinitely.
            if not str(getattr(record, "unit_cgroup_path", "") or ""):
                return
            # OBSERVED ALIVE, and now it reports NO cgroup ⇒ GONE ⇒ the SMALL floor
            with self._lock:
                record.ledger_anchor_state = "vanished"
                record.ledger_measured_bytes = 0
            return
        # Leg B is the ALWAYS-ON leg, so it records its OWN "observed alive"
        # evidence (review MINOR-3): the same field the retire leg uses.
        # Without this, the fence-OFF production path (where leg A never runs)
        # would have NO writer for the gate ⇒ the anchor could never read
        # "vanished".  A NON-EMPTY reported ControlGroup is itself the evidence
        # that the unit was observed alive.
        if not str(getattr(record, "unit_cgroup_path", "") or ""):
            with self._lock:
                record.unit_cgroup_path = reported
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            unit=str(unit),
            tracking_id=str(record.tracking_id),
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        try:
            usage = usage_reader(handle)
        except Exception:  # noqa: BLE001 — the anchor never raises
            return
        if getattr(usage, "complete", False):
            with self._lock:
                record.ledger_anchor_state = "measured"
                record.ledger_measured_bytes = max(
                    0, int(getattr(usage, "rss_bytes", 0) or 0)
                )
        # else: UNREADABLE-BUT-ALIVE ⇒ STICKY (the anchor is unchanged)

    # ── The liveness sweep (T15) ───────────────────────────────────────────

    def _liveness_sweep(self) -> None:
        """The bounded, NON-LETHAL sweep — it never signals.

        A dead pid ⇒ the entry is dropped.  A live-but-unreleased entry
        is KEPT WATCHING — the safe direction: the runaway stays
        guarded.

        **F7 — the persistent-unit gate.**  A service-contained record
        that names a unit whose payload was NEVER observed in its cgroup
        is NOT retired while that unit's cgroup DIRECTORY is still
        present: the payload may still exec.  The gate is a PURE SKIP —
        only the retire is withheld (no ``mark_released``, no
        ``_remember_released``, no paper return, no partial retire).

        **The leak safety.**  A record whose unit directory is GONE stays
        sweep-reachable whatever the prior-non-empty evidence says: a
        never-exec'd orphan whose directory vanished is exactly the
        last-resort paper the sweep exists to reclaim.

        **The design sentence (F9).**  A never-exec'd unit whose dir is
        present is skipped on EVERY pass: it holds its paper until the
        dir goes away, the payload execs, the lane releases it with a
        stop confirmation, or the record is claimed/killed.  There is no
        third outcome — the skip is a pure skip, and the paper is
        deliberately held while the payload may still start.

        **THE ORPHAN TTL BACKSTOP (the 2026-12-17 orphan commission).**
        The F7 skip above is a PURE skip — it has no end of its own.  A
        0-measured reservation that the F7 skip holds is therefore held
        until the dir goes away, which for a unit that lingers is
        unbounded.  The TTL backstop is the HARD end: a 0-measured
        reservation older than ``RAM_GUARD_ORPHAN_TTL_TICKS`` ticks is
        reclaimed REGARDLESS of how it was created and REGARDLESS of the
        F7 skip.  Its predicate is narrow — no claimed record, no
        KILL_FAILED record, the LEDGER's own reader says 0 measured
        bytes, and NO evidence of a live payload process (no env-stamped
        process, no observed member, and — for a contained record — the
        unit's cgroup is GONE or EMPTY; a probe that answers
        None/UNKNOWN keeps the paper, fail-safe).  The unit's OWN
        ``MemoryMax`` remains the kernel's backstop for as long as that
        unit lives, so the backstop can release PAPER but never an
        unbounded payload.
        """
        # ── PHASE 1 — the candidate snapshot (under the lock) ──
        with self._lock:
            candidates = [
                (tracking_id, record)
                for tracking_id, record in list(self._registry.items())
                if record.claim_token is None
                and record.samples > 0
                and record.group_member_count <= 0
                and getattr(record, "group_scan_complete", True)
            ]
            # ── PHASE 1b — the ORPHAN TTL BACKSTOP's candidates ──
            # The TTL's candidate set is DISJOINT from the sweep's own
            # filter above (it does not require ``samples > 0``: a
            # record whose SAMPLING is blocked still ages, and the age
            # is what the TTL reads).  The measured value is read by the
            # LEDGER's OWN reader (``item_measured_bytes``) so the
            # backstop can never disagree with the pricing that
            # saturated the fleet.
            ttl_candidates = [
                (tracking_id, record)
                for tracking_id, record in list(self._registry.items())
                if record.claim_token is None
                and getattr(record, "state", "") != STATE_KILL_FAILED
                and item_measured_bytes(record) == 0
                and self._tick_age(record) >= RAM_GUARD_ORPHAN_TTL_TICKS
            ]
        # ── PHASE 2 — the dir-presence probe, OUTSIDE the lock ──
        # The probe can FORK (``systemctl show`` — the cgroup cache's TTL
        # is one tick and the sweep runs every 25) ⇒ a fork must NEVER
        # happen under the guard lock.
        #
        # NF-6: ONLY the candidates that could actually be SKIPPED are
        # probed.  A candidate that already fails one of the predicate's
        # CHEAP conditions (1: service-contained, 2: unit named, 4: never
        # observed non-empty) can never be skipped, so it is not probed at
        # all.  The filter uses ONLY the predicate's own cheap conditions
        # (never something else, e.g. ``samples``), and the gate
        # re-checks them itself ⇒ a non-probed candidate can never
        # produce a skip.
        dir_present = {
            tracking_id: self._unit_dir_present(record)
            for tracking_id, record in candidates
            if self._sweep_skippable_candidate(record)
        }
        # ── PHASE 2b — the TTL's liveness probe, OUTSIDE the lock ──
        # The same discipline: the platform's liveness answers are I/O
        # (the cgroup cache's read may fork) ⇒ they never run under the
        # guard lock.  The answer is CACHED per unit per tick, so this
        # probe adds NO fork beyond the tick's own.
        ttl_clear = {
            tracking_id: self._ttl_liveness_clear(record)
            for tracking_id, record in ttl_candidates
        }
        # ── PHASE 3 — the authoritative gates + the retire (locked) ──
        with self._lock:
            # ── PHASE 3a — the ORPHAN TTL BACKSTOP (it OVERRIDES the F7
            # skip: it runs FIRST and it never consults the skip). ──
            for tracking_id, record in ttl_candidates:
                if tracking_id not in self._registry:
                    continue
                if self._registry.get(tracking_id) is not record:
                    # the id was re-registered with a DIFFERENT record
                    # while we probed ⇒ never retire the wrong one
                    continue
                if record.claim_token is not None:
                    continue
                if getattr(record, "state", "") == STATE_KILL_FAILED:
                    continue
                if item_measured_bytes(record) != 0:
                    continue
                if self._tick_age(record) < RAM_GUARD_ORPHAN_TTL_TICKS:
                    continue
                if not ttl_clear.get(tracking_id, False):
                    # there IS evidence of a live payload process ⇒ the
                    # paper is KEPT (fail-safe).
                    continue
                self._retire_record(tracking_id, record)
                logger.debug(
                    "ram-guard: the orphan TTL backstop reclaimed a "
                    "0-measured reservation (tracking_id=%s age_ticks=%d)",
                    tracking_id,
                    self._tick_age(record),
                )
            # ── PHASE 3b — the sweep's own candidates (unchanged) ──
            for tracking_id, record in candidates:
                if tracking_id not in self._registry:
                    continue
                if self._registry.get(tracking_id) is not record:
                    # the id was re-registered with a DIFFERENT record
                    # while we probed ⇒ never retire the wrong one
                    continue
                if record.claim_token is not None:
                    continue
                if record.samples <= 0:
                    continue
                if record.group_member_count > 0 or not getattr(record, "group_scan_complete", True):
                    continue
                if self._sweep_skip_persistent_unit(
                    record, dir_present.get(tracking_id, False)
                ):
                    logger.debug(
                        "ram-guard: the sweep SKIPS a contained unit whose payload "
                        "was never observed (tracking_id=%s)",
                        tracking_id,
                    )
                    continue
                self._retire_record(tracking_id, record)

    def _tick_age(self, record) -> int:
        """The record's TICK AGE — ``ticks - registered_tick``.

        The age is a property of the record's LIFETIME (the tick counter
        at registration), never of its measurement: a record whose
        sampling is blocked (never sampled) still ages, and the orphan
        TTL backstop reads the age, not the sample count.
        """
        registered = int(getattr(record, "registered_tick", 0) or 0)
        return max(0, int(self._ticks) - registered)

    def _ttl_liveness_clear(self, record) -> bool:
        """Is there NO evidence of a live payload process?  (the TTL's leg)

        **FAIL-SAFE.**  A probe that answers ``None``/UNKNOWN keeps the
        paper: only a POSITIVE "the payload is gone" answer clears it.

        * the env-stamp index (the tick's OWN) — a live process carries
          this execution's ownership stamp ⇒ the payload lives;
        * the observed member set — empty;
        * a SERVICE-CONTAINED record — the UNIT's cgroup is GONE
          (``_unit_alive`` is ``False``) or EMPTY
          (``_unit_cgroup_empty`` is ``True``); the containment's
          liveness is the payload's liveness, because the payload lives
          in the unit's cgroup;
        * a TRACKED record — its OWN group's liveness, and its group
          membership must be KNOWN (a never-sampled record's membership
          is UNKNOWN ⇒ the paper is kept).
        """
        if (self._tick_stamp_index or {}).get(record.tracking_id):
            return False
        if tuple(getattr(record, "members", ()) or ()):
            return False
        if not self._is_service_contained(record):
            return (
                int(getattr(record, "samples", 0) or 0) > 0
                and int(getattr(record, "group_member_count", 0) or 0) <= 0
                and bool(getattr(record, "group_scan_complete", True))
            )
        if self._unit_alive(record) is False:
            return True
        return self._unit_cgroup_empty(record) is True

    def _sweep_skippable_candidate(self, record) -> bool:
        """Could this record be SKIPPED by the F7 gate?  (the probe filter)

        The three CHEAP conditions of the four-condition conjunction: the
        service containment (1), the unit name (2) and the
        never-observed-non-empty evidence (4).  A record that fails one
        of them can never be skipped, so the sweep does not PROBE it (the
        probe can fork).

        **The filter uses ONLY the predicate's own cheap conditions** —
        never anything else (e.g. ``samples``) — and the gate re-checks
        them itself, so a NON-PROBED candidate can never produce a skip.
        """
        if not self._is_service_contained(record):
            return False
        if not str(getattr(record, "unit", "") or ""):
            return False
        if getattr(record, "unit_seen_non_empty", False):
            return False
        return True

    def _sweep_skip_persistent_unit(self, record, dir_present: bool) -> bool:
        """F7's gate — a contained unit that never ran is NOT swept.

        **THE CONJUNCTION — all four must hold to SKIP the retire:**

        1. the record is SERVICE-CONTAINED;
        2. it names a UNIT;
        3. that unit's cgroup DIRECTORY is STILL PRESENT;
        4. the unit's cgroup was NEVER observed NON-EMPTY (the payload was
           never seen in it).

        **THE LEAK SAFETY.**  Condition 3 is what keeps a dir-gone
        orphan sweep-reachable: a never-exec'd orphan whose directory
        vanished is exactly the last-resort paper the sweep exists to
        reclaim, so the skip must NOT apply to it, whatever the
        prior-non-empty evidence says.  Everything else sweeps exactly
        as it did before (a tracked record is never skipped).
        """
        if not self._is_service_contained(record):
            return False
        if not str(getattr(record, "unit", "") or ""):
            return False
        if not dir_present:
            return False
        if getattr(record, "unit_seen_non_empty", False):
            return False
        return True

    def _unit_dir_present(self, record) -> bool:
        """Is the record's unit's cgroup DIRECTORY still present?

        **THE PRECISE DIRECTORY-EXISTENCE SIGNAL** — the platform seam's
        ``unit_alive`` (``linux_cgroup.py``'s ``LinuxCgroupEnforcer
        .unit_alive`` ⇒ ``_cgroup_dir_for(...) is not None``), i.e. the
        SAME signal the pre-complement ``group_member_count`` stamping
        used ("= 1 iff the unit's cgroup dir exists").

        It is deliberately NOT ``_unit_cgroup_empty``: that probe answers
        ``None`` for BOTH "no unit" and "cgroup.procs missing /
        unreadable" — reading ``None`` as "the dir is gone" would sweep a
        record whose directory is present but whose procs read failed, and
        reading it as "the dir is present" would strand a dir-gone orphan
        forever (the RC1 leak class).

        ``False`` ⇒ UNKNOWN or GONE ⇒ the caller treats the record as
        sweep-reachable: the paper comes back (the leak-safe direction).

        **AN EXCEPTION HERE READS AS "DIR GONE" (NF-7)** — the opposite
        of ``_unit_alive``, whose failure is "ALIVE" (the watch is kept).
        A failed probe therefore makes the record SWEEP-REACHABLE: the
        guard is leak-safe over fleet-safe (a stranded paper is a leak;
        a swept record whose payload is still starting is the lesser
        risk, and the F7 skip's own evidence is re-checked by the gate).

        **THE SAFETY CLAUSE — the backstop while it lives.**  A TRANSIENT
        probe failure (an unreadable cgroup path, a vanished mount, any
        ``Exception`` on the seam) reads exactly like a genuinely gone
        directory: ``False`` ⇒ the record is SWEPT and the paper returns
        to the fleet budget.  That is accepted because the swept-but-
        still-live unit is never unbounded — the unit's OWN ``MemoryMax``
        remains the backstop for as long as the unit lives: the kernel
        enforces the unit's ceiling regardless of this watch, so a
        transient probe failure can release a PAPER but never an
        unbounded payload.
        """
        if not self._is_service_contained(record):
            return False
        enforcer = self._enforcer
        if enforcer is None:
            return False
        checker = getattr(enforcer, "unit_alive", None)
        if not callable(checker):
            return False
        unit = getattr(record, "unit", None)
        if not unit:
            return False
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            unit=str(unit),
            tracking_id=str(record.tracking_id),
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        try:
            return bool(checker(handle))
        except Exception:  # noqa: BLE001 — the probe never raises into the sweep
            return False

    # ── The execution-lane thread ──────────────────────────────────────────

    def _lane_loop(self) -> None:
        """The lane's body — its own restart loop, its own try/except.

        The lane is an EXECUTOR, not a supervisor: it never watches the
        tick and the tick never watches it.
        """
        while not self._stop.is_set():
            try:
                self._lane_once()
            except Exception:
                with self._lock:
                    self._lane_failures += 1
                self._stop.wait(0.05)
                continue
            self._stop.wait(self._lane_poll_seconds)

    def _lane_once(self) -> None:
        """Service ONE claimed breach (if any)."""
        with self._lock:
            if not self._pending:
                # The lane is idle — the progress heartbeat still
                # advances (the wedge signal is the heartbeat FROZEN
                # while a service is stuck, §5).
                self._last_lane_progress_at = time.time()
                return
            tracking_id, token = self._pending.pop(0)
        try:
            self._service_claim(tracking_id, token)
        except Exception:
            with self._lock:
                record = self._registry.get(tracking_id)
                if record is not None and record.claim_token == token:
                    record.claim_token = None
                    self._next_claim_token += 1
                    record.claim_token = self._next_claim_token
                    self._pending.append((tracking_id, record.claim_token))
            raise
        finally:
            with self._lock:
                self._last_lane_progress_at = time.time()

    def _service_claim(self, tracking_id: str, token: int) -> None:
        """The kill path — confirm → ladder → publication → the emitter."""
        with self._lock:
            record = self._registry.get(tracking_id)
            if record is None or record.claim_token != token:
                # The record was released (or re-registered) while the
                # claim was in flight — nothing to service.
                return
            was_overcounted = record.state == STATE_OVERCOUNTED

        # ── 1. the one-shot PSS confirm (the DECIDING value) ──
        reading, confirm_ok, elapsed_ms = self._run_confirm(record)

        if not confirm_ok:
            # FAIL-OPEN ⇒ kill (a confirm failure/timeout never saves
            # the tree).  The deciding value is the RSS peak.
            with self._lock:
                self._counters.bump("ram_confirm_failures")
                record.trigger = TRIGGER_PSS_CONFIRM_UNAVAILABLE
                record.confirmed_pss_bytes = None
            self._run_ladder(record)
            return

        with self._lock:
            record.confirmed_pss_bytes = reading.total_bytes
        if reading.total_bytes < record.ceiling_bytes:
            # The summed RSS over-counted the shared pages — the
            # OVERCOUNTED re-arm.  No verdict, no event: the re-armed
            # threshold IS the episode's recorded outcome.
            shared_extra = max(0, int(record.last_total_bytes) - int(reading.total_bytes))
            with self._lock:
                record.mark_overcounted(
                    now=time.time(),
                    shared_extra_bytes=shared_extra,
                    summed_rss_bytes=int(record.last_total_bytes),
                )
                self._counters.bump("ram_overcounted")
                self._counters.bump("ram_rearms")
                record.claim_token = None
            return

        with self._lock:
            record.trigger = (
                TRIGGER_PSS_THRESHOLD if was_overcounted else TRIGGER_RSS_THRESHOLD
            )
        self._run_ladder(record)

    def _run_confirm(self, record: SpawnRecord):
        """The PSS confirm — the deciding value, under the deadline.

        Returns ``(reading, ok, elapsed_ms)``.  ``ok`` is False on a
        confirm failure, an incomplete reading or a deadline overrun —
        each of which is a FAIL-OPEN ⇒ kill.
        """
        members = record.members
        started = time.monotonic()
        reading = read_tree_pss_swap(self._proc_root, members)
        elapsed_ms = (time.monotonic() - started) * 1000.0
        timed_out = elapsed_ms > self._pss_confirm_deadline_ms
        ok = (not timed_out) and bool(reading.complete)
        return reading, ok, elapsed_ms

    def _run_ladder(self, record: SpawnRecord) -> None:
        """The durable append → the ladder → the publication → the emitter.

        **THE ORDER IS THE SAFETY RULE (2026-12-08 item 4d).**  The
        durable containment-kill record is WRITTEN AND FSYNCED
        **BEFORE** the kill is issued, and OUTSIDE the lock (the same
        discipline as the WATCHING→KILLED emitter call below).  A
        dropped trip is an INVISIBLE LANE DEATH: the in-process bus
        stays a fast path, but it is never the only surface.

        The write's SUCCESS is not the guarantee — the ORDER is.  If the
        append fails the kill STILL proceeds (see ``_append_durable``).
        """
        # ── 0. the DURABLE record — BEFORE the kill, OUTSIDE the lock ──
        self._append_durable(record)

        with self._lock:
            tracking_id = record.tracking_id

        if self._is_service_contained(record):
            # M4 (fix cycle C1): under SERVICE containment the sampling
            # ladder is the WRONG TARGET — its ``os.killpg`` hits the
            # CLIENT's process group, while the payload lives in the
            # UNIT's cgroup.  The kill must go through the enforcer, which
            # stops the unit (and therefore the whole cgroup).
            status, reason = self._terminate_service(record)
        else:
            status, reason = ram_kill_ladder(
                record.pgid,
                record.start_time_jiffies,
                self._grace_seconds,
                proc_root=self._proc_root,
                tracking_id=record.tracking_id,
                captured_pgid=record.pgid,
                registered=True,
                guard_enabled=self._enabled,
                platform=self._platform,
                lane=record.lane,
                on_ownership_unverified=lambda: self._bump("ownership_unverified"),
                watched_pids=record.ever_members,
                union_pids=record.members,
            )

        # ── 0b. the OUTCOME correction (fix cycle C1 × item 4d) ──
        # The durable record was written BEFORE the signal (the ORDER
        # guarantee).  If the kill could not be issued, the channel must
        # not read as a kill that never happened — record the failure.
        if status != "killed":
            self._append_durable_outcome(record, status, reason)

        now = time.time()
        publish = False
        refusal: Optional[str] = None
        with self._lock:
            if status == "killed":
                record.mark_killed(now, reason)
                self._counters.bump("ram_kills")
                if reason == REASON_TREE_INCOMPLETE:
                    self._counters.bump("tree_incomplete")
                publish = True
                group_empty = reason != REASON_TREE_INCOMPLETE
            elif status == STATUS_KILL_FAILED:
                # The kill did NOT complete — survivors remain.  The record
                # STAYS in the ledger (the survivors still count against
                # the lane + fleet budgets) and the envelope carries the
                # member count.  It is NOT a KILLED verdict.
                record.mark_kill_failed(now, reason)
                self._counters.bump("ram_kill_failures")
                publish = True
                group_empty = False
            elif status == "already-dead":
                # ``already-dead:group-empty`` — the group is empty, the
                # watch is over, nothing was signalled.
                record.reason = reason
                record.mark_released()
                group_empty = True
            else:
                bucket = refusal_bucket(reason)
                if bucket is not None:
                    self._counters.bump(f"ram_kill_refusals_{bucket}")
                permanent = is_permanent_refusal(reason)
                record.mark_refused(reason, permanent=permanent)
                if not permanent:
                    record.transient_backoff = RAM_GUARD_TRANSIENT_BACKOFF_TICKS
                    record.reason = None
                group_empty = False
                refusal = reason
            # C2 (cycle 3): the claim token stays HELD across the emit —
            # a tick+sweep racing the payload build cannot release the
            # record mid-flight and flip the payload's state to RELEASED.

        # §4.3.1 item 1 — the terminal verdict is PUBLISHED (state=KILLED)
        # BETWEEN mark_killed and the release block: the event payload and
        # the transition log line MUST carry the terminal state, never the
        # post-release RELEASED.  (The emitter call itself stays OUTSIDE
        # the lock; the ordering AND the held claim carry the guarantee.)
        if publish:
            self._emit(record)

        with self._lock:
            record.claim_token = None
            if group_empty:
                # The terminal resolution with an empty group — the
                # lane releases (B21 trigger (ii)/(iii)).
                if tracking_id in self._registry:
                    # THE ONE retire path (the ladder's share of it).
                    self._retire_record(tracking_id, record)

        if refusal is not None:
            # A REFUSAL emits NO event (arch §17.2 — operational, not
            # forensic) but it DOES carry a transition log line
            # (arch §5 / :779: "counters + the transition log line").
            # The line is CONTENT-FREE: the reason code and the
            # counters only — no argv, no env, no paths, no reprs.
            self._log_refusal(record, refusal)

    # ── The event HOOK (T23) ───────────────────────────────────────────────

    def _log_spawn(self, record: SpawnRecord) -> None:
        """The SPAWN log line — ONE per guarded execution, on BOTH surfaces.

        D4: the proc lane used to leave NO spawn trace, so a proc.exec
        kill could not be attributed to any instance.  This line closes
        that gap: it names the instance, the lane, the tracking id, the
        containment, the unit and the budget state.  CONTENT-FREE — ids
        and numbers only (no argv, no env, no paths, no reprs).

        **THE TRUTH KEYS (v0.32.54).**  The line carries the SAME
        record-scoped facts the kill envelope carries — ``ts_iso`` (the
        ISO form of the SAME ``ts`` value, never a second clock read),
        ``reservation_bytes`` (the ledger's derived paper),
        ``measured_bytes`` (the record's observed peak),
        ``admission_floor_bytes`` (``F``) and ``budget_kind`` (WHICH
        TERM this decision was) — at TOP LEVEL, so a reader never has
        to dig into the nested block to learn whether the spawn was a
        projection.  The ``budget_kind`` is CLAMPED to the closed
        vocabulary: a kind outside it reads ``""``.
        """
        stamp = time.time()
        budget_block = getattr(record, "budget", None) or {}
        payload = {
            "event": "spawn",
            "ts": stamp,
            # ── The truth keys — the kill envelope's formulas, mirrored ──
            "ts_iso": epoch_to_iso(stamp),
            "reservation_bytes": int(
                getattr(record, "reservation_bytes", 0) or 0
            ),
            "measured_bytes": int(getattr(record, "observed_peak_bytes", 0) or 0),
            "admission_floor_bytes": budget_int(
                budget_block, "admission_floor_bytes", 0
            ),
            # The CLAMPED kind — the top level and the nested block can
            # never DISAGREE about the vocabulary: the nested block is
            # the raw snapshot, the top level is the closed-vocabulary
            # truth ("projection" on the gate-ON admitted path, "" on
            # the gate-OFF path — no ledger decision at all).
            "budget_kind": budget_kind_of(budget_block),
            "instance_id": record.instance_id,
            "job_ref": getattr(record, "job_ref", None),
            "lane": record.lane,
            "surface": record.lane,
            "tracking_id": record.tracking_id,
            "unit": getattr(record, "unit", None),
            "containment": getattr(record, "containment", "tracked"),
            "limit_bytes": int(record.ceiling_bytes),
            "peak_bytes": int(record.observed_peak_bytes),
            "reason": record.reason or "",
            "ceiling_source": getattr(record, "ceiling_source", ""),
            "budget": dict(budget_block),
        }
        logger.info("ram-guard: %s", json.dumps(payload, default=str))

    def _log_refusal(self, record: SpawnRecord, reason: str) -> None:
        """The REFUSAL transition log line — CONTENT-FREE (arch §5 / :779).

        A refusal emits NO event (§17.2) but it IS logged: the reason
        code (the 15-code enum, §18.2) and the counters only — the same
        negative-space discipline the envelope and the event payload
        obey (no argv, no env, no stdout/stderr, no secret ids, no
        per-member lists, no host paths, no exception reprs).
        """
        payload = {
            "reason": reason,
            "state": record.state,
            "tracking_id": record.tracking_id,
            "ram_kill_refusals_p0": self._counters.ram_kill_refusals_p0,
            "ram_kill_refusals_p1": self._counters.ram_kill_refusals_p1,
            "ram_kill_refusals_p2": self._counters.ram_kill_refusals_p2,
            "ram_kill_refusals_p3": self._counters.ram_kill_refusals_p3,
            "ram_kill_refusals_p4": self._counters.ram_kill_refusals_p4,
            "ram_kill_refusals_p5": self._counters.ram_kill_refusals_p5,
            "ram_kill_refusals_p7": self._counters.ram_kill_refusals_p7,
            "ram_kills": self._counters.ram_kills,
        }
        logger.warning("ram-guard: %s", json.dumps(payload, default=str))

    def _emit(self, record: SpawnRecord) -> None:
        """The WATCHING→KILLED emitter call — EXACTLY ONCE, outside the lock.

        The call is wrapped so it can never raise into the lane; a
        raising emitter increments ``ram_events_dropped``.  Refusals
        emit NO event (§17.2) — this method is only reached on a kill.
        """
        if not record.instance_id:
            return  # defensive (arch §4.5)
        try:
            payload = build_ram_event_payload(record)
        except Exception:
            with self._lock:
                self._counters.bump("ram_events_dropped")
            return
        # The transition log line — the allow-listed key set, content-free.
        logger.info("ram-guard: %s", json.dumps(payload, default=str))
        emitter = self._emitter
        if emitter is None:
            return  # no emitter wired ⇒ no event, counter only
        try:
            delivered = bool(emitter(record.instance_id, payload))
        except Exception:
            with self._lock:
                self._counters.bump("ram_events_dropped")
            logger.warning(
                "ram-guard: event emitter raised; the event was DROPPED",
                exc_info=True,
            )
            return
        with self._lock:
            if delivered:
                self._counters.bump("ram_events_emitted")
            else:
                self._counters.bump("ram_events_dropped")

    # ── Counter helper ────────────────────────────────────────────────────

    def _build_durable_record(self, record: SpawnRecord) -> dict:
        """The metadata-only containment-kill record (item 4d).

        NEVER an environment, NEVER a command line, NEVER a payload —
        the same content-free discipline as the transition log line.
        ``evidence`` is a path-or-ref the observer can follow; when the
        guard knows of no durable location the APPENDER stamps its own.
        """
        budget = getattr(record, "budget", None) or {}
        publisher = getattr(self, "_publisher", None)
        evidence = ""
        publisher_path = getattr(publisher, "path", None)
        if publisher_path is not None:
            evidence = str(publisher_path)
        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": DURABLE_KIND_CONTAINMENT_KILL,
            "instance_id": str(record.instance_id or ""),
            "lane": str(record.lane or ""),
            "surface": surface_for_lane(record.lane),
            "tracking_id": str(record.tracking_id),
            "unit": record.unit,
            "limit_bytes": int(record.ceiling_bytes),
            "peak_bytes": int(record.observed_peak_bytes or 0),
            "reason": str(record.reason or record.trigger or ""),
            "budget": dict(budget),
            "reserved_bytes": int(getattr(record, "reserved_bytes", 0) or 0),
            "evidence": evidence,
        }

    def _append_durable(self, record: SpawnRecord) -> bool:
        """Write the containment-kill record — and NEVER withhold the kill.

        Returns ``True`` only when the record was appended AND fsynced.
        On ANY failure — no appender injected, the appender returning
        ``False``, or the appender raising — this logs an ERROR, bumps
        ``ram_containment_event_failures`` and returns ``False``.  The
        caller kills regardless: **the ORDER is the guarantee, not the
        write's success.**
        """
        appender = self._durable_append
        if appender is None:
            # No durable surface was wired (a bare/test construction).
            # Counted and logged — never silent.
            with self._lock:
                self._counters.bump("ram_containment_event_failures")
            logger.error(
                "ram-guard: no durable append surface is wired — the "
                "containment-kill record for tracking_id=%s was NOT "
                "written; the kill STILL proceeds (the ORDER is the "
                "guarantee, not the write's success)",
                record.tracking_id,
            )
            return False
        try:
            payload = self._build_durable_record(record)
            ok = bool(appender(payload))
            failure = None if ok else "the appender returned False"
        except Exception as exc:  # noqa: BLE001 — the kill never raises
            ok = False
            failure = "%s: %s" % (type(exc).__name__, exc)
        if not ok:
            with self._lock:
                self._counters.bump("ram_containment_event_failures")
            logger.error(
                "ram-guard: the durable containment-kill record for "
                "tracking_id=%s was NOT written (%s) — the kill STILL "
                "proceeds; the ORDER is the guarantee, not the write's "
                "success",
                record.tracking_id,
                failure,
            )
        return ok

    def _terminate_service(self, record: SpawnRecord) -> tuple[str, str]:
        """The SERVICE kill — the UNIT, not the client's process group.

        **Fix cycle C1 (M4).**  Under service containment the payload is
        in the transient unit's cgroup; the sampling ladder's
        ``os.killpg`` targets the CLIENT's group and cannot stop it.  The
        kill therefore goes through the ENFORCER, which stops the unit —
        the whole cgroup, with the payload inside it.

        The reason is the generic kill reason (``killed:ladder``); the
        ENVELOPE's ``containment`` field carries the mechanism
        ("service").  A dedicated reason code would be a vocabulary
        change (the set is pinned) — flagged, not taken here.
        """
        enforcer = self._enforcer
        if enforcer is None:
            logger.error(
                "ram-guard: the service kill has NO enforcer (unit=%s) — "
                "the kill was NOT delivered",
                getattr(record, "unit", None),
            )
            return STATUS_KILL_FAILED, REASON_KILL_FAILED
        handle = ArmedExecution(
            kind=str(getattr(enforcer, "name", "?")),
            pid=int(record.pid),
            pgid=int(record.pgid),
            unit=getattr(record, "unit", None),
            tracking_id=str(record.tracking_id),
            process=None,
            metadata={
                "lane": record.lane,
                # B1: the record's last observed cgroup path lets the
                # enforcer derive the unit's manager when the handle
                # carries no metadata bus.
                "unit_cgroup_path": str(
                    getattr(record, "unit_cgroup_path", "") or ""
                ),
            },
        )
        try:
            killed = bool(enforcer.terminate(handle, force=True))
        except Exception:  # noqa: BLE001 — the kill never raises into the lane
            logger.error(
                "ram-guard: the service containment kill FAILED (unit=%s)",
                getattr(record, "unit", None),
                exc_info=True,
            )
            return STATUS_KILL_FAILED, REASON_KILL_FAILED
        if killed:
            return "killed", REASON_LADDER
        return STATUS_KILL_FAILED, REASON_KILL_FAILED

    def _append_durable_outcome(
        self, record: SpawnRecord, status: str, reason: Optional[str]
    ) -> bool:
        """Append the CORRECTION record when the kill was NOT issued.

        The pre-kill record cannot be un-written (it is the receipt that
        makes the ordering safe), so honesty is restored by appending
        ``kind="containment_kill_unsucceeded"`` with the outcome.  The
        same failure discipline as ``_append_durable``: never raise,
        count the failure, never withhold anything.
        """
        appender = self._durable_append
        if appender is None:
            return False
        try:
            payload = self._build_durable_record(record)
            payload["kind"] = DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED
            payload["outcome"] = "%s:%s" % (status, reason or "")
            ok = bool(appender(payload))
            failure = None if ok else "the appender returned False"
        except Exception as exc:  # noqa: BLE001 — never raise into the lane
            ok = False
            failure = "%s: %s" % (type(exc).__name__, exc)
        if not ok:
            with self._lock:
                self._counters.bump("ram_containment_event_failures")
            logger.error(
                "ram-guard: the durable OUTCOME record for tracking_id=%s "
                "was NOT written (%s) — the channel may read as a kill "
                "that did not happen",
                record.tracking_id,
                failure,
            )
        return ok

    def _bump(self, key: str) -> None:
        with self._lock:
            self._counters.bump(key)


__all__ = [
    "COUNTER_KEYS",
    "DURABLE_KIND_CONTAINMENT_KILL",
    "DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED",
    "HEARTBEAT_KEYS",
    "RAM_GUARD_PENDING_MAX",
    "RAM_GUARD_SWEEP_EVERY_TICKS",
    "GuardCounters",
    "RamGuard",
]
