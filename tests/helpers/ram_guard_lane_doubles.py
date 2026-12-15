"""The lane doubles for the ADMISSION + ARMING seam (the 2026-12-08 fix).

The tool lanes now go through ``prepare_spawn``: the TRIPWIRE, the
ADMISSION (``guard.admit``) and the CONTAINMENT
(``guard.resolve_enforcer`` → ``enforcer.arm``).  The lane tests' guard
doubles predate that seam — so the doubles are extended HERE, with the
SAME contract (never weakened, never re-implemented by the test):

* ``admit()`` returns a REAL :class:`AdmissionOutcome` — ADMITTED, with a
  stated ceiling and budget (the lane's refusal path is exercised by the
  refusal-specific tests, not by weakening this double);
* ``resolve_enforcer()`` returns a :class:`LaneEnforcer` whose ``arm()``
  launches the command the ORDINARY way (a new session), so the lane's
  own timeout/kill contract is unchanged and the ORDERING assertions
  still observe a REAL spawn;
* the enforcer's ``terminate`` / ``classify`` / ``release`` are RECORDED,
  so a lane test can still assert that the kill went THROUGH the
  enforcer rather than around it.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any, Dict, List, Optional

from daemon.services.ram_guard.guard import AdmissionOutcome
from daemon.services.ram_guard.platform.base import (
    EXIT_OK,
    ArmedExecution,
    Capability,
    ExitClass,
    MemoryEnforcer,
)

#: The ceiling the lane doubles grant (a stated, generous ceiling — the
#: lane tests are about the ORDERING and the shape, not the sizing).
LANE_DOUBLE_CEILING_BYTES = 512 * 1024 * 1024


def admitted_outcome(
    *,
    instance_id: Optional[str] = None,
    lane: str = "bash",
    ceiling_bytes: int = LANE_DOUBLE_CEILING_BYTES,
) -> AdmissionOutcome:
    """A REAL admitted outcome — the lane's happy path."""
    ceiling = int(ceiling_bytes)
    # v0.32.49 / M1 (Phase 3): the admission's in-flight entry id.  The
    # lane's release sites (proc lane) gate on ``ram_reservation_id`` so
    # the ledger release runs even when the registration never ran; the
    # recording double carries it so those sites fire (the test seam
    # tracks the production field).
    import uuid as _uuid

    return AdmissionOutcome(
        admitted=True,
        ceiling_bytes=ceiling,
        ceiling_source="mem-available",
        budget={
            "fleet_limit_bytes": ceiling * 4,
            "fleet_reserved_bytes": ceiling,
            "fleet_remaining_bytes": ceiling * 3,
            "lane_limit_bytes": ceiling * 3,
            "lane_reserved_bytes": ceiling,
            "execution_ceiling_bytes": ceiling,
        },
        reason=None,
        lane_key=(instance_id or "daemon"),
        mem_available_bytes=0,
        reservation_id="ram-res-%s" % _uuid.uuid4().hex,
    )


def refused_outcome(
    reason: str = "budget-exhausted",
    *,
    instance_id: Optional[str] = None,
    lane: str = "bash",
    ceiling_bytes: int = 0,
) -> AdmissionOutcome:
    """A REAL refused outcome — the lane's typed refusal."""
    return AdmissionOutcome(
        admitted=False,
        ceiling_bytes=int(ceiling_bytes),
        ceiling_source="mem-available",
        budget={},
        reason=reason,
        lane_key=(instance_id or "daemon"),
        mem_available_bytes=0,
    )


class LaneEnforcer(MemoryEnforcer):
    """The lane's enforcer double — the ORDINARY spawn, recorded."""

    name = "lane-double"

    def __init__(self) -> None:
        self.armed: List[ArmedExecution] = []
        self.terminated: List[Dict[str, Any]] = []
        self.released: List[str] = []
        self.classified: List[Any] = []

    async def arm(self, request, budget_bytes: int) -> ArmedExecution:
        """Launch the command the ORDINARY way (a new session)."""
        kwargs: Dict[str, Any] = {}
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        stdin = (
            request.stdin if request.stdin is not None else asyncio.subprocess.DEVNULL
        )
        stdout = (
            request.stdout if request.stdout is not None else asyncio.subprocess.PIPE
        )
        stderr = (
            request.stderr if request.stderr is not None else asyncio.subprocess.STDOUT
        )
        env = dict(request.env) if request.env else None
        if request.shell:
            command = (
                request.argv[0]
                if len(request.argv) == 1
                else " ".join(request.argv)
            )
            proc = await asyncio.create_subprocess_shell(
                command,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                cwd=request.cwd,
                env=env,
                **kwargs,
            )
        else:
            proc = await asyncio.create_subprocess_exec(
                *request.argv,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                cwd=request.cwd,
                env=env,
                **kwargs,
            )
        # The pgid is NOT re-derived here: the lane CAPTURES it once (at
        # spawn) and the house contract forbids a second ``os.getpgid``
        # (the TOCTOU the capture block already respects).  The lane
        # spawns with ``start_new_session=True``, so the pgid IS the pid.
        pgid = proc.pid
        armed = ArmedExecution(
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
            },
            enforcer=self,
        )
        self.armed.append(armed)
        return armed

    def terminate(self, handle: ArmedExecution, *, force: bool = False) -> bool:
        self.terminated.append(
            {"tracking_id": handle.tracking_id, "force": bool(force)}
        )
        return True

    def classify(self, handle: ArmedExecution, exit_code: Optional[int]) -> ExitClass:
        self.classified.append(exit_code)
        return ExitClass(kind=EXIT_OK)

    def release(self, handle: ArmedExecution) -> bool:
        self.released.append(handle.tracking_id)
        # ``False`` ⇒ NO stop confirmation: this double models no unit
        # stop, so the lanes never claim a confirmation they cannot
        # prove (the contained-exec fast path stays off in the lane
        # tests that do not exercise it).
        return False


def guard_double_admission(
    double,
    *,
    instance_id: Optional[str] = None,
    lane: str = "bash",
    ceiling_bytes: int = LANE_DOUBLE_CEILING_BYTES,
) -> AdmissionOutcome:
    """The ``admit()`` half — recorded on ``double.admissions``.

    The admissions are recorded on their OWN list (never on the
    double's ``events``): the ORDERING assertions read ``events`` and
    must see exactly the lane's OWN ordering.
    """
    outcome = admitted_outcome(
        instance_id=instance_id, lane=lane, ceiling_bytes=ceiling_bytes
    )
    admissions = getattr(double, "admissions", None)
    if admissions is None:
        admissions = []
        double.admissions = admissions
    admissions.append(outcome)
    return outcome


def guard_double_enforcer(double):
    """The ``resolve_enforcer()`` half — the lane's enforcer double."""
    enforcer = getattr(double, "enforcer", None)
    if enforcer is None:
        enforcer = LaneEnforcer()
        double.enforcer = enforcer
    return enforcer, Capability(available=True, reason="lane double")


__all__ = [
    "LANE_DOUBLE_CEILING_BYTES",
    "LaneEnforcer",
    "admitted_outcome",
    "guard_double_admission",
    "guard_double_enforcer",
    "refused_outcome",
]
