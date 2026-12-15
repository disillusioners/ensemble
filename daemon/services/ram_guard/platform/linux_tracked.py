"""``platform.linux_tracked`` — the LINUX-TRACKED enforcer (Option B).

The second Linux implementation of the ONE seam
(:class:`~daemon.services.ram_guard.platform.base.MemoryEnforcer`).
It is the always-on second line AND the explicit fallback.

**What it does.**  It launches the command the ordinary way (a new
session, so the tool's own timeout/kill contract is unchanged) and
then ACCOUNTS for it by reading ``/proc``: the accounted population is
the UNION of

* the tracked **process group**,
* the tracked **session**,
* the **ownership stamp** (``ENSEMBLE_BASH_TRACKING_ID`` read from
  ``/proc/<pid>/environ``) — the leg that reaches the ORPHAN,
* the bounded **ppid closure** from the leader.

The kill is the same union: a per-pid signal over the union PLUS the
process-group signal.  That is what the Dec-7 evidence demands: the
guard SAW all 18 members on every tick while ``members_killable`` was
0, because the pgid-scoped signal could not reach a process that had
left the group.

**Fix cycle C1 (M3):** that paragraph described what the code did NOT
do — ``terminate()`` passed an EMPTY union to the ladder, so a member
that had left the process group was unreachable by the tool-timeout
kill, while the guard's own sampling ladder could reach it.  Two
different kill semantics under one name, and the ``auto`` fallback
inherited the weaker one.  The union is now COMPUTED here (the same
hardened relation the accounting uses) and passed to the ladder.

**The accounting metric is RSS + swap.**  The Dec-7 fleet exhausted
8 GiB of swap BEFORE the kernel OOM killed it; a pure-RSS accounting
is blind to that.

**The deciding value is PSS + swap.**  The PSS leg preserves the house
fairness rule (a fork-heavy tree whose RSS over-counts shared pages is
NOT killed); the swap leg closes the swap hole (swapped pages are
exclusively owned, so adding them cannot double-count a shared page).

**This enforcer is the WEAK one** — it samples, so it can lose the
race against a fast allocation ramp.  It is the fallback, never the
silent default.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path
from typing import Optional

from .base import (
    EXIT_ENFORCER_OOM,
    EXIT_GUARD_KILLED,
    EXIT_OK,
    EXIT_TIMEOUT,
    EXIT_UNATTRIBUTED,
    ArmedExecution,
    Capability,
    ExitClass,
    MemoryEnforcer,
    MemoryRequest,
    UsageBytes,
)
from .ladder import OWNERSHIP_ENV_VAR_BY_LANE, ram_kill_ladder
from .linux_proc import (
    PROC_ROOT,
    RAM_GUARD_MAX_TREE_DEPTH,
    RAM_GUARD_MAX_TREE_NODES,
    read_start_time,
    read_tree_pss_swap,
    read_tree_rss_swap,
    resolve_members,
    scan_env_stamp_index,
    scan_proc,
)

logger = logging.getLogger(__name__)


class LinuxTrackedEnforcer(MemoryEnforcer):
    """The Linux SAMPLING enforcer — the tracked lane (Option B)."""

    name = "linux-tracked"

    def __init__(
        self,
        *,
        proc_root: Path = PROC_ROOT,
        grace_seconds: float = 0.25,
    ) -> None:
        self._proc_root = Path(proc_root)
        self._grace_seconds = float(grace_seconds)

    # ── The capability ─────────────────────────────────────────────────────

    def probe(self) -> Capability:
        """The tracked lane needs nothing but ``/proc``."""
        if not sys.platform.startswith("linux"):
            return Capability(
                available=False,
                reason="platform %s has no /proc accounting" % sys.platform,
            )
        return Capability(available=True, reason="linux /proc accounting")

    # ── The launch ─────────────────────────────────────────────────────────

    async def arm(
        self, request: MemoryRequest, budget_bytes: int
    ) -> ArmedExecution:
        """Launch the command — the tool's own wrapper lives INSIDE.

        The wrapper rule (addendum 2 P3): the spawned process IS the
        handle.  There is no process outside the enforcer's boundary
        that the accounting could miss.
        """
        kwargs: dict = {}
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        if request.shell:
            proc = await asyncio.create_subprocess_shell(
                request.argv[0] if len(request.argv) == 1 else " ".join(request.argv),
                stdin=request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=request.stdout if request.stdout is not None else asyncio.subprocess.PIPE,
                stderr=request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT,
                cwd=request.cwd,
                env=dict(request.env) if request.env else None,
                **kwargs,
            )
        else:
            proc = await asyncio.create_subprocess_exec(
                *request.argv,
                stdin=request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=request.stdout if request.stdout is not None else asyncio.subprocess.PIPE,
                stderr=request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT,
                cwd=request.cwd,
                env=dict(request.env) if request.env else None,
                **kwargs,
            )
        try:
            pgid = os.getpgid(proc.pid)
        except (ProcessLookupError, OSError):
            pgid = proc.pid
        return ArmedExecution(
            kind=self.name,
            pid=int(proc.pid),
            pgid=int(pgid),
            unit=None,
            tracking_id=request.tracking_id,
            process=proc,
            metadata={
                "lane": request.lane,
                "instance_id": request.instance_id,
                "budget_bytes": int(budget_bytes),
                # M3 (fix cycle C1): the leader's START TIME — the
                # ladder's P5 identity check compares the live leader's
                # stat against it, and a ``None`` made the ladder REFUSE
                # (``refused:leader-unreadable``).  The tracked lane's
                # tool-timeout kill was therefore a REFUSAL, never a
                # kill.  Captured at arm time, while the leader exists.
                "leader_start_time_jiffies": self._leader_start_time(proc.pid),
            },
            # C1 (fix cycle): the handle's way back to the mechanism.
            # Without this the three tool-side helpers
            # (terminate/classify/release) found ``None`` and SILENTLY
            # no-op'd — the timeout killed only the ``--wait`` client,
            # the kernel's OOM verdict was never read, and every
            # execution leaked a unit row AND its world-readable
            # ExecStart.  A test double supplied the field production
            # never set, which is exactly why the suite stayed green.
            enforcer=self,
        )

    # ── The accounting ─────────────────────────────────────────────────────

    def _union(
        self, handle: ArmedExecution, table, stamp_index
    ) -> tuple:
        """The accounted UNION — the members this execution owns."""
        pid = int(handle.pid)
        pgid = int(handle.pgid)
        lane = str(handle.metadata.get("lane") or "")
        marker = OWNERSHIP_ENV_VAR_BY_LANE.get(lane)
        stamped = ()
        if marker and stamp_index:
            stamped = tuple(stamp_index.get(handle.tracking_id, ()))
        sid = -1
        entry = table.entries.get(pid)
        if entry is not None:
            sid = entry.sid
        resolved = resolve_members(
            table,
            pgid=pgid,
            leader_pid=pid,
            max_depth=RAM_GUARD_MAX_TREE_DEPTH,
            max_nodes=RAM_GUARD_MAX_TREE_NODES,
            sid=sid,
            env_stamped_pids=stamped,
        )
        return resolved.pids

    def usage(self, handle: ArmedExecution) -> UsageBytes:
        """The accounted usage — RSS + swap over the UNION.

        The deciding value (PSS + swap) is read only on the kill path
        (the confirm), never on the tick path.
        """
        table = scan_proc(self._proc_root)
        if not table.scan_complete:
            return UsageBytes(complete=False, metric="summed_rss_swap_bytes")
        try:
            stamp_index = scan_env_stamp_index(
                self._proc_root,
                markers=(
                    {
                        handle.tracking_id: OWNERSHIP_ENV_VAR_BY_LANE[
                            str(handle.metadata.get("lane") or "")
                        ]
                    }
                    if OWNERSHIP_ENV_VAR_BY_LANE.get(
                        str(handle.metadata.get("lane") or "")
                    )
                    else {}
                ),
                uid=os.geteuid(),
            )
        except Exception:  # noqa: BLE001 — the scan never raises
            stamp_index = {}
        members = self._union(handle, table, stamp_index)
        reading = read_tree_rss_swap(self._proc_root, members)
        return UsageBytes(
            rss_bytes=int(reading.total_bytes),
            swap_bytes=0,
            deciding_bytes=0,
            member_count=len(members),
            member_pids=tuple(members),
            complete=bool(reading.complete),
            unreadable_pids=tuple(reading.unreadable_pids),
            metric=reading.metric,
        )

    def deciding_bytes(self, handle: ArmedExecution) -> int:
        """The CONFIRM's deciding value — PSS + swap over the union.

        Read ONLY on the kill path (the fairness + swap-hole rules).
        """
        table = scan_proc(self._proc_root)
        if not table.scan_complete:
            return 0
        members = self._union(handle, table, {})
        reading = read_tree_pss_swap(self._proc_root, members)
        return int(reading.total_bytes)

    # ── The kill ───────────────────────────────────────────────────────────

    def terminate(
        self, handle: ArmedExecution, *, force: bool = False
    ) -> bool:
        """Kill the execution — the UNION, per pid AND by group.

        **Fix cycle C1 (M3).**  The union used to be EMPTY
        (``union_pids=()``): a member that left the process group — the
        Dec-7 escape — was NOT reachable by this kill, while the guard's
        own sampling ladder could reach it.  The union is now computed
        from the same hardened relation the accounting uses (pgid ∪ sid ∪
        env-stamp ∪ ppid-closure), so the tool-timeout kill and the
        guard's breach kill reach the SAME members.
        """
        union = self._union_pids(handle)
        leader_start = handle.metadata.get("leader_start_time_jiffies")
        status, _reason = ram_kill_ladder(
            int(handle.pgid),
            None if leader_start is None else int(leader_start),
            self._grace_seconds,
            proc_root=self._proc_root,
            tracking_id=handle.tracking_id or None,
            captured_pgid=int(handle.pgid),
            registered=True,
            guard_enabled=True,
            platform="linux",
            lane=str(handle.metadata.get("lane") or "") or None,
            watched_pids=union,
            union_pids=union,
        )
        return status in ("killed", "already-dead")

    def _leader_start_time(self, pid: int) -> Optional[int]:
        """The leader's start time (jiffies) — read while it still lives."""
        try:
            value = read_start_time(self._proc_root, int(pid))
        except Exception:  # noqa: BLE001 — never raise into the spawn
            return None
        return None if value is None else int(value)

    def _union_pids(self, handle: ArmedExecution) -> tuple:
        """The accounted union — the members this execution owns.

        The SAME relation the accounting uses (``_union``), so the kill
        and the accounting never disagree about who is owned.  An
        incomplete scan yields an EMPTY union — the kill then falls back
        to the process-group signal, never to a partial per-pid sweep.
        """
        table = scan_proc(self._proc_root)
        if not table.scan_complete:
            return ()
        try:
            stamp_index = scan_env_stamp_index(
                self._proc_root,
                markers=(
                    {
                        handle.tracking_id: OWNERSHIP_ENV_VAR_BY_LANE[
                            str(handle.metadata.get("lane") or "")
                        ]
                    }
                    if OWNERSHIP_ENV_VAR_BY_LANE.get(
                        str(handle.metadata.get("lane") or "")
                    )
                    else {}
                ),
                uid=os.geteuid(),
            )
        except Exception:  # noqa: BLE001 — never raise into the tool
            stamp_index = {}
        return tuple(self._union(handle, table, stamp_index))

    # NOTE (fix cycle C1, M3): ``kill_union`` was DELETED.  It had no
    # caller, and the per-pid union kill it implemented is what the
    # LADDER already does (``platform/ladder.py`` signals every union pid
    # individually, then the group).  Keeping a second, unreferenced copy
    # of the kill semantics under a second name is how the two drifted
    # apart in the first place.

    # ── The verdict ────────────────────────────────────────────────────────

    def classify(
        self, handle: ArmedExecution, exit_code: Optional[int]
    ) -> ExitClass:
        """How did the execution end?

        The tracked lane cannot PROVE a cgroup OOM (there is no cgroup),
        so a SIGKILL is ``unattributed`` — never mapped to ``ok``.
        """
        if exit_code is None:
            return ExitClass(kind=EXIT_UNATTRIBUTED, reason="no exit code")
        if exit_code == 0:
            return ExitClass(kind=EXIT_OK)
        if exit_code == -signal.SIGKILL or exit_code == 137:
            return ExitClass(
                kind=EXIT_UNATTRIBUTED,
                reason="killed:sigkill-unattributed",
            )
        if exit_code == -signal.SIGTERM or exit_code == 143:
            return ExitClass(kind=EXIT_TIMEOUT, reason="sigterm")
        return ExitClass(kind=EXIT_UNATTRIBUTED, reason=f"exit:{exit_code}")

    def release(self, handle: ArmedExecution) -> bool:
        """The tracked lane holds no resources — nothing to release.

        ``False`` ⇒ NO stop confirmation: the tracked lane has no unit
        (the payload lives in the client's group), so there is nothing to
        stop and nothing to confirm.
        """
        return False


__all__ = [
    "EXIT_ENFORCER_OOM",
    "EXIT_GUARD_KILLED",
    "LinuxTrackedEnforcer",
]
