"""``ladder`` — the kill ladder and the pre-kill gate.

Contract: architecture-recommendation.md §4.2 (the ladder contract + the
reason vocabulary (15 codes since §18.2) + the P0–P7 gate + P8-as-post-kill), §15 B4
(the reason/status sets, pinned char-for-character), §15 B16 (the grace
slice constant), §15 B27 (the refusal classification), phase2-plan.md
T11 / T12.

**The ladder is SYNC** — callable from the execution-lane thread with no
event loop (and from a bare thread in tests).  TERM → slice-probed
grace → KILL; KILL is always reachable; zombie-aware skip; idempotent.

**The 15 codes (§15 B4, ordered, exact; §18.2):** the enumeration IS the
authoritative exact set — 15 codes = 9 kept/renamed + 7 added − 1 retired
(``refused:ownership-mismatch`` — retired with P6's ADVISORY demotion).
Any count other than 15 anywhere in the plan set is a defect.

**The gate is P0–P7** — P8 is the POST-KILL probe, not a pre-kill
predicate.  A kill fires iff ALL of P0–P7 evaluate true; "unevaluable"
never means true.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from .linux_proc import PROC_ROOT, read_stat_entry, scan_proc
from ..reasons import (
    OWNERSHIP_ENV_VAR,
    OWNERSHIP_ENV_VAR_BY_LANE,
    OWNERSHIP_ENV_VAR_PROC,
    PERMANENT_REFUSALS,
    REASON_DAEMON_GROUP,
    REASON_GROUP_DEAD_AFTER_GRACE,
    REASON_GROUP_EMPTY,
    REASON_GROUP_UNKNOWN,
    REASON_GUARD_DISABLED,
    REASON_KILL_FAILED,
    REASON_LADDER,
    REASON_LEADER_UNREADABLE,
    REASON_NOT_REGISTERED,
    REASON_PGID_INVALID,
    REASON_PGID_NOT_REGISTERED,
    REASON_PGID_RECYCLED,
    REASON_PGID_SELF,
    REASON_PLATFORM_UNSUPPORTED,
    REASON_SET,
    REASON_TERM_ESRCH,
    REASON_TREE_INCOMPLETE,
    REFUSAL_PREDICATE_BUCKET,
    STATUS_ALREADY_DEAD,
    STATUS_KILL_FAILED,
    STATUS_KILLED,
    STATUS_REFUSED,
    STATUS_SET,
    TRANSIENT_REFUSALS,
    is_permanent_refusal,
    is_transient_refusal,
    refusal_bucket,
)

# ── Module constants (§15 B16 — NOT knobs) ─────────────────────────────────

#: The guard's OWN grace poll slice (the reaper's 0.25 s slice yields
#: ONE slice and no early exit at a 250 ms grace; 0.025 s gives 10
#: slices with a live early exit).  Reimplemented here — the
#: ``bash_spawn_reaper`` import stays forbidden (§7).
RAM_GUARD_GRACE_POLL_SLICE_SECONDS = 0.025

# ── The individual pre-kill predicates (P0–P7; P5a RETIRED §18.3) ─────────


def platform_supported(platform: Optional[str] = None) -> bool:
    """The P0 platform predicate — the SINGLE source of truth.

    ``True`` iff ``platform`` (default ``sys.platform``) starts with
    ``"linux"``.  Used by BOTH ``check_p0_guard_enabled`` and
    ``RamGuard.register`` so the two can never drift.
    """
    plat = sys.platform if platform is None else platform
    return bool(plat) and str(plat).startswith("linux")


def check_p0_guard_enabled(
    *,
    guard_enabled: bool,
    registered: bool,
    platform: Optional[str],
) -> Optional[str]:
    """P0 — the switch is ON ∧ the platform is Linux ∧ the record is registered.

    Returns the refusal reason or ``None`` when the predicate holds.
    """
    if not guard_enabled:
        return REASON_GUARD_DISABLED
    if not registered:
        return REASON_NOT_REGISTERED
    if not platform_supported(platform):
        return REASON_PLATFORM_UNSUPPORTED
    return None


def check_p1_pgid_registered(pgid: int, captured_pgid: Optional[int]) -> Optional[str]:
    """P1 — the pgid is the one THIS guard's registry captured.

    **FAIL-CLOSED.**  A kill fires iff ALL of P0–P7 evaluate TRUE, and
    "unevaluable" never means true: with no captured pgid the predicate
    cannot be established, so the kill is REFUSED
    (``refused:pgid-not-registered``) rather than silently passed.
    """
    if captured_pgid is None:
        return REASON_PGID_NOT_REGISTERED
    if int(captured_pgid) != int(pgid):
        return REASON_PGID_NOT_REGISTERED
    return None


def check_p2_pgid_valid(pgid: int) -> Optional[str]:
    """P2 — ``pgid > 1``."""
    if int(pgid) <= 1:
        return REASON_PGID_INVALID
    return None


def check_p3_daemon_group(pgid: int) -> Optional[str]:
    """P3 — the pgid is not the DAEMON'S GROUP (``os.getpgid(os.getpid())``).

    The daemon's GROUP, not its pid — a pid-group check would miss the
    common case where the daemon shares a group with other processes.

    **FAIL-CLOSED.**  An unevaluable daemon group (the ``getpgid`` call
    raises) is NOT a pass: the safety rail refuses
    (``refused:daemon-group``) rather than letting an unknown group
    through ("unevaluable" never means true).
    """
    try:
        daemon_pgid = os.getpgid(os.getpid())
    except OSError:
        return REASON_DAEMON_GROUP
    if int(pgid) == int(daemon_pgid):
        return REASON_DAEMON_GROUP
    return None


def check_p4_self(pgid: int) -> Optional[str]:
    """P4 — neither the daemon's pid nor its group is the target."""
    try:
        daemon_pid = os.getpid()
    except OSError:  # pragma: no cover — os.getpid never fails on Linux
        return None
    if int(pgid) == int(daemon_pid):
        return REASON_PGID_SELF
    return None


def check_p5_leader_identity(stat, leader_start_time: Optional[int]) -> Optional[str]:
    """P5 — the leader-identity gate, THREE outcomes.

    * leader alive ∧ starttime matches ⇒ ``None`` (the predicate holds)
    * leader alive ∧ starttime mismatch ⇒ ``refused:pgid-recycled``
    * leader ABSENT (ENOENT) or a ZOMBIE ⇒ ``None`` (NOT APPLICABLE —
      the identity re-anchors on the surviving group members and the
      kill may proceed on group membership)
    * leader stat UNREADABLE ⇒ ``refused:leader-unreadable``
      (fail-closed — an unreadable identity is not a confirmed-dead
      leader; the WATCH stays alive, only the kill is refused)
    """
    if stat.unreadable:
        return REASON_LEADER_UNREADABLE
    if stat.absent:
        return None  # the leader is gone — the watch stays alive
    state = stat.state or ""
    if state.startswith("Z"):
        return None  # a zombie leader is dead (awaiting reap)
    if leader_start_time is None:
        return REASON_LEADER_UNREADABLE  # nothing to compare against
    if stat.start_time_jiffies != leader_start_time:
        return REASON_PGID_RECYCLED
    return None


def read_ownership_stamp(
    proc_root: Path,
    pid: int,
    tracking_id: str,
    *,
    env_var: str = OWNERSHIP_ENV_VAR,
) -> Optional[bool]:
    """The ownership stamp of one member (TRI-STATE).

    ``True``  — the environ carries the EXACT stamp entry (verified).

    ``False`` — the ownership stamp VARIABLE is PRESENT but carries a
    DIFFERENT value: a REAL mismatch (the PID was recycled, or a
    foreign-lane stamp is present).  Under Ruling B (§18.2) a mismatch
    NEVER refuses — it counts as UNVERIFIABLE for the aggregation.

    ``None``  — the stamp CANNOT BE VERIFIED: the ownership variable is
    ABSENT from the environ, or the environ is unreadable (fail-open,
    with ``ownership_unverified++``).

    Contract (LEADER RULING B 2026-11-11, §18.2 — supersedes the
    pre-ruling refusal semantics): env stamps are ADVISORY.  A stamp
    that EXISTS and DIFFERS is UNVERIFIABLE (the kill proceeds with
    ``ownership_unverified++``); a stamp that is ABSENT or unreadable is
    likewise UNVERIFIABLE.  ABSENT ≠ MISMATCH historically; under Ruling
    B NEITHER refuses.  The variable that is checked is the LANE'S OWN
    (``env_var``): stamps are set per-lane by the tool at its spawn
    boundary and inherited down the tree.

    The house idiom (bash_spawn_reaper._verify_member_env_procfs) already
    makes this exact three-way split: exact match ⇒ True, marker present
    with a different value ⇒ False, marker absent ⇒ None (fail-open).
    """
    path = Path(proc_root) / str(pid) / "environ"
    try:
        data = path.read_bytes()
    except OSError:
        return None
    entries = data.split(b"\x00")
    needle = f"{env_var}={tracking_id}".encode("utf-8")
    if needle in entries:
        return True
    # The ownership variable is PRESENT with a DIFFERENT value ⇒ a REAL
    # mismatch (PID recycled, or a foreign-lane stamp present).  The
    # marker being present at all is the signal; the exact value is what
    # we verify.
    marker_prefix = f"{env_var}=".encode("utf-8")
    if any(e.startswith(marker_prefix) for e in entries):
        return False
    # The ownership variable is ABSENT ⇒ unverifiable (fail-open).
    return None


def _foreign_stamp_present(
    proc_root: Path,
    members,
    foreign_vars,
) -> bool:
    """Does any member carry ANOTHER lane's ownership stamp?

    The CROSS-LANE tripwire (leader ruling 2026-11-11): stamps are set
    per-lane at the tool's spawn boundary and inherited down the tree;
    cross-presence does not occur legitimately, so it is defense-in-depth
    for a process-killing subsystem.  An unreadable environ says nothing
    and is skipped (the lane's own aggregate owns the unverifiable
    outcome).
    """
    for pid in members:
        path = Path(proc_root) / str(pid) / "environ"
        try:
            data = path.read_bytes()
        except OSError:
            continue
        entries = data.split(b"\x00")
        for var in foreign_vars:
            prefix = f"{var}=".encode("utf-8")
            if any(e.startswith(prefix) for e in entries):
                return True
    return False


def check_p6_ownership(
    proc_root: Path,
    members: tuple[int, ...],
    tracking_id: Optional[str],
    *,
    lane: Optional[str] = None,
) -> tuple[Optional[str], bool]:
    """P6 — the ownership stamp (LANE-AWARE).

    Returns ``(reason, unverifiable)``.  TWO outcomes under Ruling B
    (§18.2 — the stamp is ADVISORY; P6 NEVER refuses):

      - VERIFIED (``unverifiable=False``): ≥1 stamp-bearing member
        matches AND all stamp-bearing members match (§18.9 two-pass
        aggregation) — a positive signal, NOT counted as unverified;
      - otherwise (mismatch, absent, unreadable, or a foreign stamp)
        ⇒ PROCEED with ``unverifiable=True`` (``ownership_unverified++``).

    The primary identity (captured pgid ∧ leader starttime) is
    re-verified by P5 BEFORE P6 runs — the gate ordering IS the
    ruling's "re-verify primary identity" leg.

    ``lane=None`` (the legacy default — direct callers without a lane)
    checks the bash lane's variable and runs NO cross-lane tripwire,
    exactly as before the lane-aware P6.  The guard passes the record's
    lane.
    """
    if not tracking_id or not members:
        return None, False
    lane_var = (
        OWNERSHIP_ENV_VAR
        if lane is None
        else OWNERSHIP_ENV_VAR_BY_LANE.get(lane, OWNERSHIP_ENV_VAR)
    )
    foreign_vars = (
        tuple(
            var
            for key, var in OWNERSHIP_ENV_VAR_BY_LANE.items()
            if key != lane and var != lane_var
        )
        if lane is not None
        else ()
    )
    # LEADER RULING B (2026-11-11): env stamps are ADVISORY.  A mismatch
    # (foreign stamp present, or the lane's own stamp present with a
    # different value) NEVER permanent-refuses — it re-verifies the primary
    # identity (the captured pgid ∧ the leader's starttime, already
    # established by P5 before P6 runs) and, on a hold, PROCEEDS
    # with ownership_unverified++.  The lane-aware structure stays.
    if foreign_vars and _foreign_stamp_present(proc_root, members, foreign_vars):
        return None, True
    # §18.9 — TWO-PASS aggregation: VERIFIED requires (a) ≥1 stamp-bearing
    # member matching AND (b) ALL stamp-bearing members matching.  A single
    # early return on the first match is the uniformity violation: one
    # t-1 member + one SOMETHING-ELSE member must NOT read as verified.
    matched_any = False
    all_matching = True
    for pid in members:
        stamp_state = read_ownership_stamp(proc_root, pid, tracking_id, env_var=lane_var)
        if stamp_state is None:
            continue  # absent/unreadable — not a stamp-bearing member
        if stamp_state:
            matched_any = True
        else:
            all_matching = False
    if matched_any and all_matching:
        return None, False
    return None, True


def check_p7_group_liveness(
    scan_complete: bool,
    member_count: int,
    unreadable_pids=(),
    watched_pids: tuple[int, ...] = (),
) -> Optional[str]:
    """P7 — the group is still alive.

    ``group_member_count == 0`` ⇒ ``already-dead:group-empty`` (release,
    no signal) — and ONLY at member count 0 on a COMPLETE scan whose
    WATCHED-GROUP emptiness is provable.  Leader ruling (extended, cycle
    3): an unreadable pid makes emptiness unprovable ONLY if it belongs
    to the watched group (the record's ever-member set) — foreign
    unreadables NEVER poison (hidepid hosts still reach group-empty).
    An unevaluable group ⇒ ``refused:group-unknown``.
    """
    if not scan_complete:
        return REASON_GROUP_UNKNOWN
    if int(member_count) == 0:
        poison = [p for p in unreadable_pids if not watched_pids or p in watched_pids]
        if poison:
            # C2 + leader ruling (watched-scoped): emptiness is UNPROVABLE
            # while a WATCHED member is unreadable — it could be alive.
            return REASON_GROUP_UNKNOWN
        return REASON_GROUP_EMPTY
    # LIVE group members ⇒ the kill proceeds even with unreadable pids
    # (hidepid>0 hosts must still kill their own trees).
    return None


# ── The ladder ──────────────────────────────────────────────────────────────


def _group_alive(pgid: int) -> bool:
    """Is the process group still alive? (``killpg(pgid, 0)`` — a probe.)"""
    try:
        os.killpg(int(pgid), 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # EPERM / probe failure ⇒ assume alive
    return True


def _union_alive(union_pids, proc_root: Path) -> tuple[int, ...]:
    """The union members that are still ALIVE (not gone, not a zombie).

    The hardened union's liveness check: the tracked PROCESS GROUP can
    be empty while a survivor is still running — the Dec-7 shape.  The
    group being empty is NOT evidence that the execution is dead.
    """
    alive: list[int] = []
    for pid in union_pids or ():
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        if pid <= 0:
            continue
        try:
            stat = read_stat_entry(proc_root, pid)
        except Exception:  # noqa: BLE001 — an unreadable member is UNPROVABLE
            alive.append(pid)
            continue
        if stat.absent:
            continue
        if stat.unreadable:
            alive.append(pid)
            continue
        if (stat.state or "").startswith("Z"):
            continue
        alive.append(pid)
    return tuple(alive)


def _grace_wait_for_death(
    pgid: int,
    grace_seconds: float,
    union_pids=(),
    proc_root: Path = PROC_ROOT,
) -> None:
    """Sleep the TERM→KILL grace in short poll slices, exiting early.

    The slices are computed ARITHMETICALLY (not off a monotonic
    deadline) so the total converges to exactly ``grace_seconds`` for a
    live group — including under a mocked ``time.sleep`` in tests.  The
    death probe is ``killpg(pgid, 0)`` — signal 0 is a LIVENESS PROBE,
    not a signal.

    With a UNION the probe ALSO considers the union's members: a group
    that emptied while a survivor is still running is NOT a death.
    """
    if grace_seconds <= 0:
        return
    interval = RAM_GUARD_GRACE_POLL_SLICE_SECONDS
    slices = max(1, int(-(-grace_seconds // interval)))  # ceil
    for i in range(slices):
        remaining = grace_seconds - i * interval
        if remaining <= 0:
            return
        if not _group_alive(pgid):
            if union_pids and _union_alive(union_pids, proc_root):
                pass  # the group is empty but a union member survives
            else:
                return  # the group died mid-grace — don't burn the remainder
        elif not union_pids:
            pass
        time.sleep(min(interval, remaining))


def probe_tree_after_kill(
    proc_root: Path,
    pgid: int,
    watched_pids: tuple[int, ...] = (),
    union_pids: tuple[int, ...] = (),
) -> bool:
    """P8 — the POST-KILL verification probe.

    ``True`` when the tree's death could be VERIFIED (the scan
    completed and no live member of the group remains).  ``False`` when
    the outcome is unknown or incomplete ⇒ the reason becomes
    ``killed:tree-incomplete``.

    With a UNION the probe ALSO requires the union to be empty: a
    survivor outside the tracked group means the execution is NOT dead.
    """
    table = scan_proc(proc_root)
    if not table.scan_complete:
        return False
    # Leader ruling (extended, cycle 3): unreadable pids poison the death
    # verification ONLY if they belong to the WATCHED group (the record's
    # ever-member set) — never a host-global unreadable list.
    poison = [p for p in table.unreadable_pids if not watched_pids or p in watched_pids]
    if poison:
        return False
    if table.by_pgrp.get(int(pgid), ()):
        return False
    if union_pids and _union_alive(union_pids, proc_root):
        return False
    return True


def ram_kill_ladder(
    pgid: int,
    leader_start_time: Optional[int],
    grace_seconds: float,
    *,
    proc_root: Path = PROC_ROOT,
    tracking_id: Optional[str] = None,
    captured_pgid: Optional[int] = None,
    registered: bool = True,
    guard_enabled: bool = True,
    platform: Optional[str] = None,
    lane: Optional[str] = None,
    on_ownership_unverified: Optional[Callable[[], None]] = None,
    watched_pids: tuple[int, ...] = (),
    union_pids: tuple[int, ...] = (),
) -> tuple[str, str]:
    """Kill one process group → ``(status, reason)``.

    The pre-kill gate is **P0–P7** (P5a RETIRED — §18.3); a kill fires
    iff ALL of them evaluate true.  Then: TERM → slice-probed grace → KILL, and finally
    the **P8 post-kill probe**.

    ``watched_pids`` — the record's EVER-MEMBER set (cycle 3): P7 and P8
    judge unreadable pids over THIS set only, never a host-global list.

    ``lane`` — the SPAWN'S lane (``"bash"`` | ``"proc"``): P6 reads the
    LANE-APPROPRIATE ownership stamp (leader ruling 2026-11-11).  The
    guard passes the record's lane; ``None`` (direct callers) keeps the
    legacy bash-variable behaviour with no cross-lane tripwire.

    ``status`` ∈ ``{killed, already-dead, refused}``; ``reason`` ∈ the
    15-code set (§15 B4; §18.2).

    The ladder is **idempotent**: a repeat call on a dead group finds
    ``group_member_count == 0`` at P7 and returns
    ``already-dead:group-empty`` — no second signal is ever delivered.
    """
    # ── P0 — the switch, the platform, the registration ──
    reason = check_p0_guard_enabled(
        guard_enabled=guard_enabled,
        registered=registered,
        platform=platform,
    )
    if reason is not None:
        return (STATUS_REFUSED, reason)

    # ── P1 — the pgid came from THIS guard's registry ──
    reason = check_p1_pgid_registered(pgid, captured_pgid)
    if reason is not None:
        return (STATUS_REFUSED, reason)

    # ── P2 / P3 / P4 — the safety rails ──
    reason = check_p2_pgid_valid(pgid)
    if reason is not None:
        return (STATUS_REFUSED, reason)
    reason = check_p3_daemon_group(pgid)
    if reason is not None:
        return (STATUS_REFUSED, reason)
    reason = check_p4_self(pgid)
    if reason is not None:
        return (STATUS_REFUSED, reason)

    # ── P5 — the leader identity (the recycle verdict; P5a retired) ──
    # The leader's pid IS the pgid (POSIX: a group leader's pid becomes
    # the group id), so ONE direct stat read serves both predicates.
    leader_stat = read_stat_entry(proc_root, int(pgid))
    reason = check_p5_leader_identity(leader_stat, leader_start_time)
    if reason is not None:
        return (STATUS_REFUSED, reason)
    # P5a RETIRED (§18.3): probe-proven byte-identical to P5; the
    # recycle outcome is produced by check_p5_leader_identity above.

    # ── ONE scan serves P6 (the ownership stamp) and P7 (the liveness) ──
    table = scan_proc(proc_root)
    members = table.by_pgrp.get(int(pgid), ()) if table.scan_complete else ()

    # ── P6 — the ownership stamp (lane-aware: the guard passes the
    # record's lane; a direct caller without a lane gets the legacy
    # bash-variable behaviour) ──
    reason, unverifiable = check_p6_ownership(
        proc_root, members, tracking_id, lane=lane
    )
    if reason is not None:
        return (STATUS_REFUSED, reason)
    if unverifiable and on_ownership_unverified is not None:
        on_ownership_unverified()

    # ── P7 — the group is still alive ──
    reason = check_p7_group_liveness(
        table.scan_complete, len(members), table.unreadable_pids, watched_pids
    )
    if reason is not None:
        if reason == REASON_GROUP_EMPTY:
            return (STATUS_ALREADY_DEAD, REASON_GROUP_EMPTY)
        return (STATUS_REFUSED, reason)

    # ── TERM ──
    term_esrch = False
    try:
        os.killpg(int(pgid), signal.SIGTERM)
    except ProcessLookupError:
        term_esrch = True
    except OSError:
        pass  # EPERM / other ⇒ continue to the KILL leg (KILL is always reachable)
    # ── TERM over the UNION (per pid) — the hardened leg ──
    # The pgid-scoped signal alone cannot reach a member that left the
    # group (the Dec-7 shape: the guard SAW all 18 members but
    # ``members_killable`` was 0).  Each union member is signalled
    # INDIVIDUALLY; an ESRCH is the member's own death confirmation.
    if union_pids:
        for pid in union_pids:
            try:
                os.kill(int(pid), signal.SIGTERM)
            except ProcessLookupError:
                continue
            except OSError:
                continue
    if term_esrch and not union_pids:
        # The group died between the gate and the TERM — nothing left to
        # signal; skip the grace + KILL legs.  The ESRCH is itself the
        # death confirmation, so the P8 probe (which runs AFTER the
        # KILL) does not apply here.
        return (STATUS_KILLED, REASON_TERM_ESRCH)

    # ── slice-probed grace ──
    if grace_seconds > 0:
        _grace_wait_for_death(
            int(pgid), grace_seconds, union_pids=union_pids, proc_root=proc_root
        )

    # ── zombie-aware KILL skip ──
    post_grace = scan_proc(proc_root)
    union_alive = _union_alive(union_pids, proc_root) if union_pids else ()
    if (
        post_grace.scan_complete
        and not post_grace.by_pgrp.get(int(pgid), ())
        and not union_alive
    ):
        return _finish_kill(
            STATUS_KILLED,
            REASON_GROUP_DEAD_AFTER_GRACE,
            proc_root,
            pgid,
            watched_pids,
            union_pids,
        )

    try:
        os.killpg(int(pgid), signal.SIGKILL)
    except ProcessLookupError:
        pass  # ESRCH: the group exited during the grace window
    except OSError:
        pass
    if union_pids:
        for pid in union_pids:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError:
                continue
            except OSError:
                continue
    return _finish_kill(
        STATUS_KILLED, REASON_LADDER, proc_root, pgid, watched_pids, union_pids
    )


def _finish_kill(
    status: str, reason: str, proc_root: Path, pgid: int,
    watched_pids: tuple[int, ...] = (),
    union_pids: tuple[int, ...] = (),
) -> tuple[str, str]:
    """Apply the P8 post-kill probe to a kill outcome (watched-scoped).

    With a UNION, a SURVIVOR changes the outcome: the kill did not
    complete ⇒ ``(kill-failed, "kill-failed")``.  The caller keeps the
    record in the ledger (the survivors still count against the budgets)
    and the envelope carries the member count.
    """
    if not probe_tree_after_kill(proc_root, pgid, watched_pids, union_pids):
        if union_pids and _union_alive(union_pids, proc_root):
            return (STATUS_KILL_FAILED, REASON_KILL_FAILED)
        reason = REASON_TREE_INCOMPLETE
    return (status, reason)


__all__ = [
    "OWNERSHIP_ENV_VAR",
    "OWNERSHIP_ENV_VAR_BY_LANE",
    "OWNERSHIP_ENV_VAR_PROC",
    "PERMANENT_REFUSALS",
    "RAM_GUARD_GRACE_POLL_SLICE_SECONDS",
    "REASON_SET",
    "REFUSAL_PREDICATE_BUCKET",
    "STATUS_ALREADY_DEAD",
    "STATUS_KILLED",
    "STATUS_REFUSED",
    "STATUS_SET",
    "TRANSIENT_REFUSALS",
    "check_p0_guard_enabled",
    "check_p1_pgid_registered",
    "check_p2_pgid_valid",
    "check_p3_daemon_group",
    "check_p4_self",
    "check_p5_leader_identity",
    "check_p6_ownership",
    "check_p7_group_liveness",
    "is_permanent_refusal",
    "is_transient_refusal",
    "probe_tree_after_kill",
    "ram_kill_ladder",
    "read_ownership_stamp",
    "refusal_bucket",
]
