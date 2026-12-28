"""``reasons`` — the RAM guard's REASON VOCABULARY (the portable core).

Contract: the 2026-12-08 tool-level fix, addendum 2 (the portability
seam).  The reason codes are **policy**, not mechanism: the platform
enforcers and the portable core must name the SAME outcomes, so the
vocabulary lives here — in the portable core — and the platform seam
imports it.

The set is the frozen §15 B4 fifteen (the 2026-12-08 tool-level fix
appends five more), plus the kill-failed state.
"""

from __future__ import annotations

from typing import Optional

#: The ownership-stamp environment variable.  The SAME literal as
#: ``bash_spawn_reaper.BASH_TRACKING_ENV_VAR`` — duplicated (not
#: imported) because the import freeze forbids importing the reaper;
#: the coupling is pinned by a test instead.
#:
#: This is also the LEGACY default: a caller that does not pass
#: ``lane`` gets the bash lane's variable, exactly as before the
#: lane-aware P6 (leader ruling 2026-11-11).
OWNERSHIP_ENV_VAR = "ENSEMBLE_BASH_TRACKING_ID"

#: The proc lane's ownership-stamp variable — the SAME literal as
#: ``proc_tools._TRACKING_ENV_VAR`` (duplicated, not imported: the
#: import freeze forbids ``ram_guard → daemon/tools``; the coupling is
#: pinned by a test).
OWNERSHIP_ENV_VAR_PROC = "ENSEMBLE_PROC_TRACKING_ID"

#: The per-lane ownership-stamp variables (leader ruling 2026-11-11).
#: The stamp is set BY THE TOOL at its spawn boundary, under the LANE'S
#: OWN variable, and inherited down the tree — so P6 reads the
#: LANE-APPROPRIATE variable for the spawn it is about to signal:
#: the lane's own stamp matching ⇒ VERIFIED (a positive signal, NOT
#: counted as unverified); the stamp absent ⇒ unverifiable (PROCEED +
#: ``ownership_unverified++``); the OTHER lane's stamp present ⇒
#: MISMATCH ⇒ REFUSE (cross-presence does not occur legitimately).
OWNERSHIP_ENV_VAR_BY_LANE = {
    "bash": OWNERSHIP_ENV_VAR,
    "proc": OWNERSHIP_ENV_VAR_PROC,
}


# ── The reason set (§15 B4 — the 15 codes, EXTENDED by the 2026-12-08
# tool-level fix: D1/D2/D3/D4 add five codes + the kill-failed state) ────

REASON_TERM_ESRCH = "killed:term-esrch"
REASON_GROUP_DEAD_AFTER_GRACE = "killed:group-dead-after-grace"
REASON_LADDER = "killed:ladder"
REASON_TREE_INCOMPLETE = "killed:tree-incomplete"
REASON_GROUP_EMPTY = "already-dead:group-empty"
REASON_GUARD_DISABLED = "refused:guard-disabled"
REASON_NOT_REGISTERED = "refused:not-registered"
REASON_PLATFORM_UNSUPPORTED = "refused:platform-unsupported"
REASON_PGID_NOT_REGISTERED = "refused:pgid-not-registered"
REASON_PGID_INVALID = "refused:pgid-invalid"
REASON_PGID_SELF = "refused:pgid-self"
REASON_DAEMON_GROUP = "refused:daemon-group"
REASON_PGID_RECYCLED = "refused:pgid-recycled"
REASON_LEADER_UNREADABLE = "refused:leader-unreadable"
REASON_OWNERSHIP_MISMATCH = "refused:ownership-mismatch"  # RETIRED (§18.2) — kept for compat only; no longer in REASON_SET

# ── The 2026-12-08 tool-level codes (D1/D2/D3/D4) ─────────────────────────
#: The transient unit's cgroup OOM killer fired (the KERNEL stopped the
#: execution at its ``MemoryMax``) — the PROVEN cause.
REASON_CGROUP_OOM_KILL = "cgroup-oom-kill"
#: The fleet/lane reservation budget was exhausted — the execution was
#: REFUSED before spawn.
REASON_BUDGET_EXHAUSTED = "budget-exhausted"
#: The kernel containment is UNAVAILABLE and the mode is ``require``.
REASON_CONTAINMENT_UNAVAILABLE = "containment-unavailable"
#: The command's leading token is ``systemd-run`` — the tripwire
#: refused it (it would mint its own scope and leave the capped cgroup).
REASON_UNIT_SPAWN_REFUSED = "unit-spawn-refused"
#: A recursive root-filesystem scan was refused (operator ruling: REFUSE,
#: never scope-down — a root-wide recursive scan is never legitimate).
REASON_ROOT_FS_SCAN_REFUSED = "root-fs-scan-refused"
#: The execution died of SIGKILL with NO PROVEN cause (the unit vanished
#: before its state could be read) — never silently mapped to success.
REASON_SIGKILL_UNATTRIBUTED = "killed:sigkill-unattributed"
#: The kill did NOT complete — members of the union survived it.  The
#: record STAYS in the ledger (the survivors are still ours).
REASON_KILL_FAILED = "kill-failed"
REASON_GROUP_UNKNOWN = "refused:group-unknown"
#: The fleet/lane budget refused on PROJECTION paper alone (the
#: measured usage fits): the measured-anchored reservation ledger
#: (v0.32.49) reserves ``budget-exhausted`` for the genuine measured
#: shortage (``measured + F > L``) and moves every projection-bound
#: refusal here — transient, self-healing ≤ 1 tick.
REASON_BUDGET_RESERVATION_SATURATED = "budget-reservation-saturated"

#: The daemon is DRAINING (shutting down) — an execution that would run
#: as a DIRECT CHILD of the daemon is REFUSED before it starts.
#:
#: Why (the 2026-12-27 v0.33.0 promote incident): the daemon entered its
#: graceful shutdown while turns were still running tools; the lifespan's
#: ram-guard teardown opened the UN-CONTAINED fallback, so the next spawn
#: became a direct child inside the daemon's cgroup — and the launcher's
#: cgroup SIGKILL (70 s) took it down MID-VERB (``git worktree remove``
#: died 0.985 s after its spawn: 2,919 tracked files deleted, no git verb
#: in any log).
#:
#: **NOT a member of ``REASON_SET``.**  That set is the KILL-LATTICE
#: vocabulary (the states the ladder's predicates can produce) and it is
#: pinned EXACTLY by ``tests/unit/services/test_ram_guard_ladder.py``.
#: This code is an ADMISSION refusal — like the tripwire's
#: ``unit-spawn-refused`` — it never reaches the ladder.  (The precedent
#: for a constant that lives outside the set: ``REASON_OWNERSHIP_MISMATCH``.)
REASON_DAEMON_DRAINING = "daemon_draining"

#: The authoritative exact set — 22 codes: the 15 §15 B4 originals (below,
#: order unchanged) + the six 2026-12-08 tool-level codes + the v0.32.49
#: admission code (§15 B4; §18.2; the v0.32.49 measured-anchored ledger).
REASON_SET: tuple[str, ...] = (
    REASON_TERM_ESRCH,
    REASON_GROUP_DEAD_AFTER_GRACE,
    REASON_LADDER,
    REASON_TREE_INCOMPLETE,
    REASON_GROUP_EMPTY,
    REASON_GUARD_DISABLED,
    REASON_NOT_REGISTERED,
    REASON_PLATFORM_UNSUPPORTED,
    REASON_PGID_NOT_REGISTERED,
    REASON_PGID_INVALID,
    REASON_PGID_SELF,
    REASON_DAEMON_GROUP,
    REASON_PGID_RECYCLED,
    REASON_LEADER_UNREADABLE,
    REASON_GROUP_UNKNOWN,
    # ── The 2026-12-08 tool-level codes (APPENDED — the fifteen above
    # and their order are unchanged) ──
    REASON_CGROUP_OOM_KILL,
    REASON_BUDGET_EXHAUSTED,
    REASON_CONTAINMENT_UNAVAILABLE,
    REASON_UNIT_SPAWN_REFUSED,
    REASON_ROOT_FS_SCAN_REFUSED,
    REASON_SIGKILL_UNATTRIBUTED,
    REASON_KILL_FAILED,
    # ── The measured-anchored reservation ledger (v0.32.49, APPENDED —
    # the codes above and their order are unchanged; NOT in the
    # TRANSIENT/PERMANENT kill-lattice sets — it is an ADMISSION
    # refusal, never a kill-decision state) ──
    REASON_BUDGET_RESERVATION_SATURATED,
)

#: The status set (§15 B4 — the three original statuses plus the
#: 2026-12-08 kill-failed state).
STATUS_SET: tuple[str, ...] = (
    "killed",
    "already-dead",
    "refused",
    "kill-failed",
)

STATUS_KILLED = "killed"
STATUS_ALREADY_DEAD = "already-dead"
STATUS_REFUSED = "refused"
#: The kill did NOT complete — members of the union survived it.
STATUS_KILL_FAILED = "kill-failed"

# ── The refusal classification (§15 B27 — verbatim) ─────────────────────────

#: The refusal classification (§15 B27, verbatim):
#:
#:     transient (re-arm to WATCHING; re-claimable on a later tick): refused:leader-unreadable, refused:group-unknown
#:     permanent (kill-decision terminal; the record stays
#:     REFUSED-but-watching per ruling A §18.1): refused:guard-disabled,
#:     refused:not-registered, refused:platform-unsupported,
#:     refused:pgid-not-registered, refused:pgid-invalid, refused:pgid-self,
#:     refused:daemon-group, refused:pgid-recycled
#:     retired (§18.2): refused:ownership-mismatch
#:
#: (The two RENAMED/REMOVED members of the iteration-001 vocabulary are
#: recorded here as ruled: ``refused:platform-win32`` was RENAMED to
#: ``refused:platform-unsupported`` — the guard is Linux-only by design
#: and a win32-specific name is wrong on macOS/BSD — and NOTHING was
#: REMOVED.)

#: TRANSIENT — re-arm to WATCHING; re-claimable on a later tick.
TRANSIENT_REFUSALS: tuple[str, ...] = (
    REASON_LEADER_UNREADABLE,
    REASON_GROUP_UNKNOWN,
)

#: PERMANENT — kill-decision terminal (ruling A §18.1): the
#: record stays REFUSED-but-watching; NO release.
PERMANENT_REFUSALS: tuple[str, ...] = (
    REASON_GUARD_DISABLED,
    REASON_NOT_REGISTERED,
    REASON_PLATFORM_UNSUPPORTED,
    REASON_PGID_NOT_REGISTERED,
    REASON_PGID_INVALID,
    REASON_PGID_SELF,
    REASON_DAEMON_GROUP,
    REASON_PGID_RECYCLED,
)

#: Which pre-kill predicate each refusal belongs to — the counter
#: buckets ``ram_kill_refusals_p0 … p7`` (§15 B5; there is NO p8).
REFUSAL_PREDICATE_BUCKET: dict[str, str] = {
    REASON_GUARD_DISABLED: "p0",
    REASON_NOT_REGISTERED: "p0",
    REASON_PLATFORM_UNSUPPORTED: "p0",
    REASON_PGID_NOT_REGISTERED: "p1",
    REASON_PGID_INVALID: "p2",
    REASON_DAEMON_GROUP: "p3",
    REASON_PGID_SELF: "p4",
    REASON_PGID_RECYCLED: "p5",
    REASON_LEADER_UNREADABLE: "p5",
    REASON_GROUP_UNKNOWN: "p7",
}


def is_transient_refusal(reason: str) -> bool:
    """``True`` for the two transient refusals (§15 B27)."""
    return reason in TRANSIENT_REFUSALS


def is_permanent_refusal(reason: str) -> bool:
    """``True`` for the EIGHT permanent refusals (§15 B27; §18.2
    retired ``refused:ownership-mismatch``)."""
    return reason in PERMANENT_REFUSALS


def refusal_bucket(reason: str) -> Optional[str]:
    """The counter bucket (``p0``…``p7``) a refusal reason belongs to."""
    return REFUSAL_PREDICATE_BUCKET.get(reason)



__all__ = [
    "PERMANENT_REFUSALS",
    "REASON_BUDGET_EXHAUSTED",
    "REASON_BUDGET_INCONSISTENT",
    "REASON_BUDGET_RESERVATION_SATURATED",
    "REASON_CONTAINMENT_UNAVAILABLE",
    "REASON_DAEMON_DRAINING",
    "REASON_GROUP_DEAD_AFTER_GRACE",
    "REASON_GROUP_EMPTY",
    "REASON_KILL_FAILED",
    "REASON_LADDER",
    "REASON_ROOT_FS_SCAN_REFUSED",
    "REASON_SIGKILL_UNATTRIBUTED",
    "REASON_TERM_ESRCH",
    "REASON_TREE_INCOMPLETE",
    "REASON_UNIT_SPAWN_REFUSED",
    "REFUSAL_PREDICATE_BUCKET",
    "STATUS_ALREADY_DEAD",
    "STATUS_KILL_FAILED",
    "STATUS_KILLED",
    "STATUS_REFUSED",
    "TRANSIENT_REFUSALS",
    "is_permanent_refusal",
    "is_transient_refusal",
    "refusal_bucket",
]
