"""``platform.base`` — the PORTABILITY SEAM (the one interface).

Contract: the 2026-12-08 tool-level fix, addendum 2 (the Emperor's
standing portability constraint): *"Our system later will need run on
macOS, Linux (Ubuntu) and maybe Windows. Our solution need prepare for
that day."*

**The shape of the seam.**  Everything that is NOT a mechanism lives in
the portable core (``ceiling.py`` — the derivation, ``budget.py`` — the
reservation ledger AND the admission, ``verdict.py`` — the records and the
kill DECISION, ``reasons.py`` — the reason vocabulary, ``errors.py`` — the
envelope, ``spawn.py`` — the shared spawn preparation, ``support.py`` — the
shared helpers).  Everything that IS a mechanism lives behind the ONE
interface below.

**The two interfaces.**

``MemoryInfo`` — the platform's answer to "how much memory is
available right now":

    available_bytes() -> int | None

``None`` means UNKNOWN, and the core's rule is fail-closed: the caller
falls back to the per-execution FLOOR with the STATED
``ceiling_source="floor-fallback"``.  The only implementation today is
Linux's ``/proc/meminfo:MemAvailable``.

``MemoryEnforcer`` — the platform's answer to "run this command so its
memory cannot take the host down":

    name                          -> str
    probe()                       -> Capability
    arm(request, budget_bytes)    -> ArmedExecution      (launches, CONTAINED)
    usage(handle)                 -> UsageBytes          (the accounting)
    terminate(handle, *, force)   -> bool                (the kill)
    classify(handle, exit_code)   -> ExitClass           (the verdict)
    release(handle)               -> None                (the cleanup)

**``arm`` is ASYNCHRONOUS** — it launches the command, so the caller
awaits it.  Every other method is synchronous.

**The wrapper rule (addendum 2 P3).**  When the TOOL wraps the command
(the timeout, the session leader, the shell), **the wrapper lives
INSIDE the enforcer's handle, never outside it**.  A wrapper OUTSIDE
the handle is a process the enforcer does not account for — the exact
2026-12-07 shape, where the tracked shell died and the workers it had
spawned outlived the accounting.  The enforcers therefore own the
spawn: the tool asks for an ``ArmedExecution`` and receives the process
handle back, already inside the enforcement boundary.

**THE PORTABLE PRINCIPLE: enforce WITHOUT privilege.**

Every platform's enforcement arrives by an ACCOUNT/GROUP-level
authorization, never by running the daemon as root:

* **Linux** — the daemon's own service account is authorized to mint a
  transient unit on the SYSTEM bus (the account/group authorization;
  the exact polkit rule is not readable to an unprivileged observer, so
  the daemon does not depend on its TEXT, only on the EFFECT).  The
  daemon never needs to run as root, and the unit it runs under needs
  no change (no ``Delegate=``, no ``MemoryMax=`` on the daemon unit —
  those are the operator's decisions, and the unit is fenced).
* **macOS** — ``RLIMIT_AS`` enforced by the PARENT process: no
  privilege at all.
* **Windows** — a Job Object owned by the CREATING process: no
  elevation.

⇒ The privilege required is a property of the DEPLOYMENT (an account,
a group, a service identity), never of the code.  The interface is
what travels; the mechanism behind it is per-platform.

**Why the transient SERVICE on Linux (and not a delegated sub-cgroup).**
The transient service's cgroup is a SIBLING of the daemon unit's cgroup
(under ``/system.slice/``), so the unit's own ``OOMPolicy=stop`` is
never triggered by a child kill.  A DELEGATED child cgroup would sit
UNDER the unit's cgroup, where the unit's hierarchical ``memory.events``
may aggregate the child's ``oom_kill`` — an UNPROVEN risk, and
precisely why the sibling route is chosen.  Delegation would also
require a unit change (fenced) and would hand over the whole cgroup
tree (broader than needed).

**Why the kill is not a signal number.**  ``terminate`` takes a
``force`` BOOLEAN, not a POSIX signal: Windows has no signals, and a
macOS ``rlimit`` has no kill at all (its failure mode is an allocation
error inside the process).  The enforcer translates ``force`` into
whatever its platform does:

* ``linux-cgroup``   — ``systemctl kill/stop`` on the transient unit
  (the whole cgroup, not a process group);
* ``linux-tracked``  — per-pid ``os.kill`` over the accounted UNION
  plus the process-group signal;
* ``macos-rlimit``   — (named for the future) the allocation failure
  plus the tracked kill;
* ``windows-jobobject`` — (named for the future) ``TerminateJobObject``.

**``classify`` answers one question**: how did the execution END?
``ok`` · ``enforcer-oom`` (the kernel stopped it at its limit) ·
``guard-killed`` (the guard's own kill) · ``timeout`` · ``unattributed``
(an exit the platform cannot explain — NEVER mapped to ``ok``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# ── The exit classes (the verdict vocabulary) ──────────────────────────────

EXIT_OK = "ok"
EXIT_ENFORCER_OOM = "enforcer-oom"
EXIT_GUARD_KILLED = "guard-killed"
EXIT_TIMEOUT = "timeout"
EXIT_UNATTRIBUTED = "unattributed"

@dataclass(frozen=True)
class Capability:
    """What a platform can (or cannot) do — the probe's answer."""

    available: bool
    reason: str = ""
    detail: str = ""
    #: The manager the probe actually ran on (``user`` / ``system``), or ""
    #: when the platform has no bus notion.  RECORDED so a caller can SEE a
    #: probe/spawn bus disagreement (review cycle-2 fold-in: a probe that ran
    #: before ``/run/user/<uid>/bus`` existed describes the LEGACY bus while
    #: the next spawn resolves the user bus — observable instead of invisible).
    bus: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "available": bool(self.available),
            "reason": self.reason,
            "detail": self.detail,
            "bus": self.bus,
        }


@dataclass(frozen=True)
class ExitClass:
    """How the execution ended."""

    kind: str = EXIT_OK
    reason: str = ""
    peak_bytes: Optional[int] = None

    @property
    def ok(self) -> bool:
        return self.kind == EXIT_OK

    @property
    def enforcer_oom(self) -> bool:
        return self.kind == EXIT_ENFORCER_OOM


@dataclass(frozen=True)
class UsageBytes:
    """The execution's memory usage — the accounting metric.

    ``rss_bytes`` + ``swap_bytes`` are the RESIDENT and the PAGED-OUT
    parts (the Dec-7 fleet exhausted 8 GiB of swap before the kernel
    OOM killed it, and a pure-RSS accounting is blind to that).

    ``deciding_bytes`` is the platform's DECIDING value for the kill
    (Linux: the shared-page total + swap, so a fork-heavy tree whose
    RSS over-counts shared pages is still not killed).  It is zero when
    the platform enforces the limit in the kernel (the kernel decides).
    """

    rss_bytes: int = 0
    swap_bytes: int = 0
    deciding_bytes: int = 0
    member_count: int = 0
    member_pids: tuple[int, ...] = ()
    complete: bool = True
    unreadable_pids: tuple[int, ...] = ()
    metric: str = ""

    @property
    def total_bytes(self) -> int:
        return int(self.rss_bytes) + int(self.swap_bytes)


@dataclass(frozen=True)
class MemoryRequest:
    """What the tool wants executed."""

    argv: List[str] = field(default_factory=list)
    cwd: Optional[str] = None
    env: Dict[str, str] = field(default_factory=dict)
    stdin: Any = None
    stdout: Any = None
    stderr: Any = None
    #: ``True`` ⇒ ``argv`` is a shell COMMAND STRING (``/bin/sh -c``).
    shell: bool = False
    tracking_id: str = ""
    lane: str = ""
    instance_id: Optional[str] = None
    timeout_seconds: Optional[float] = None
    #: The tool's own wrapper — it MUST live INSIDE the handle.
    wrapper_argv: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class ArmedExecution:
    """The enforcer's handle — what the guard tracks and the tool holds."""

    kind: str = ""
    pid: int = 0
    pgid: int = 0
    unit: Optional[str] = None
    tracking_id: str = ""
    #: The spawned process (opaque to the core).
    process: Any = None
    #: The platform's own bookkeeping (the cgroup's cgroup path, the
    #: accounted union, …).
    metadata: Dict[str, Any] = field(default_factory=dict)
    #: The enforcer that armed this execution — the tool's handle back
    #: to the mechanism (the kill, the verdict, the release).
    enforcer: Any = None


class MemoryFootprint:
    """The platform's answer to "how much ANONYMOUS memory does the daemon
    itself hold right now?".

    This is the ``D`` term of the fleet-budget algebra (the daemon's OWN
    anonymous footprint).  It is a SEPARATE seam from
    :class:`MemoryInfo` because the two answer different questions:
    ``MemoryInfo`` is the host's REAL headroom (``MemAvailable``),
    ``MemoryFootprint`` is the daemon's own claim on it.

    ``None`` means UNKNOWN, and the core's rule is **fail-closed**: an
    UNKNOWN footprint makes the fleet budget **0** and every admission is
    REFUSED (fix cluster C2 — an unknown footprint must never ENLARGE a
    budget).

    **``D`` must mean the DAEMON'S OWN footprint** (the D-baseline
    measurement hazard, fix turn): ``A`` (``MemAvailable``) ALREADY
    excludes all used anonymous memory — the daemon's own AND the live
    fleet's, whenever the fleet runs inside the daemon's cgroup.  A
    ``D`` read straight off the unit cgroup's ``memory.stat`` therefore
    double-counts that fleet, and ``A − D − R`` collapses (measured on
    the reference host: ``D ≈ 5.14 GiB`` against ``A ≈ 5.16 GiB`` ⇒ a
    budget of 0 ⇒ every guarded spawn refused).  :meth:`own_anon_bytes`
    is the term the algebra wants.
    """

    def anon_bytes(self) -> Optional[int]:
        """The daemon's own anonymous bytes (``None`` ⇒ UNKNOWN)."""
        raise NotImplementedError

    def own_anon_bytes(
        self, exclude_pids: tuple = (), **kwargs
    ) -> Optional[int]:
        """The daemon's OWN anonymous bytes — the ``D`` term of the algebra.

        ``exclude_pids`` are the live guarded pids whose payload is INSIDE
        the daemon's cgroup: their anonymous usage is PART of the measured
        figure and is subtracted here, so the fleet does not eat its own
        budget.  A payload in a SIBLING cgroup contributes nothing to the
        measurement and must NOT be in this set — subtracting it would
        under-count the daemon and inflate the fleet's headroom beyond
        what the host has.

        The default implementation has no per-pid knowledge and returns
        the plain measurement.
        """
        return self.anon_bytes()


class MemoryInfo:
    """The platform's available-memory source.

    ``available_bytes()`` returns ``None`` when the platform cannot
    answer — the core then applies its STATED floor fallback.
    """

    name = "abstract"

    def available_bytes(self) -> Optional[int]:  # pragma: no cover — abstract
        raise NotImplementedError


class MemoryEnforcer:
    """The platform's enforcement mechanism.

    The ONE seam every platform implements.  Both Linux paths — the
    cgroup (D1) and the tracked lane (Option B) — are implementations
    of THIS interface, so the tool lanes never know which one they
    are talking to.
    """

    name = "abstract"

    def probe(self) -> Capability:  # pragma: no cover — abstract
        raise NotImplementedError

    async def arm(
        self, request: MemoryRequest, budget_bytes: int
    ) -> ArmedExecution:  # pragma: no cover — abstract
        raise NotImplementedError

    def usage(self, handle: ArmedExecution) -> UsageBytes:  # pragma: no cover
        raise NotImplementedError

    def unit_alive(self, handle: ArmedExecution) -> Optional[bool]:
        """Is the CONTAINMENT UNIT still alive?  ``None`` ⇒ not applicable.

        **Fix cycle C1 (M2) — the containment-aware liveness question.**
        Under service containment the payload lives in the UNIT's cgroup,
        so the CLIENT process group's emptiness says NOTHING about it: the
        release gates used to fire when the ``systemd-run --wait`` client
        exited, returning the reservation while the payload still ran —
        "the orphaned ~7 GiB counted toward nothing".

        The tracked lane has no unit ⇒ ``None`` (the pgid/sid/union
        predicate answers the question there).
        """
        return None

    def terminate(
        self, handle: ArmedExecution, *, force: bool = False
    ) -> bool:  # pragma: no cover
        raise NotImplementedError

    def classify(
        self, handle: ArmedExecution, exit_code: Optional[int]
    ) -> ExitClass:  # pragma: no cover
        raise NotImplementedError

    def release(self, handle: ArmedExecution) -> bool:  # pragma: no cover
        """Release the execution's resources.

        Returns the STOP CONFIRMATION (``True`` iff the unit was stopped
        and its payload is dead) — the caller's evidence that the
        contained execution is really gone.
        """
        raise NotImplementedError


__all__ = [
    "EXIT_ENFORCER_OOM",
    "EXIT_GUARD_KILLED",
    "EXIT_OK",
    "EXIT_TIMEOUT",
    "EXIT_UNATTRIBUTED",
    "ArmedExecution",
    "Capability",
    "ExitClass",
    "MemoryEnforcer",
    "MemoryFootprint",
    "MemoryInfo",
    "MemoryRequest",
    "UsageBytes",
]
