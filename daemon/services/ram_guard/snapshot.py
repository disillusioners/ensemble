"""``snapshot`` — the PORTABLE budget snapshot + the usage provider.

ADDENDUM 4 — the **OBSERVATION** role, and the THIRD of the three roles:

* **ACCOUNTING** (the portable core) — ``ceiling.py`` (the derivation),
  ``budget.py`` (the reservation ledger) and THIS module (the projection).
* **ENFORCEMENT** (the platform kill) — ``platform/`` — ``linux-cgroup``
  (the transient unit + ``MemoryMax``), ``linux-tracked`` (the sampling
  lane); later ``macos-rlimit`` (RLIMIT_AS set by the parent) and
  ``windows-jobobject`` (a Job Object owned by the creating process).
* **OBSERVATION / SUPERVISION** (the deployment watchdog + restart) —
  ``publisher.py`` (the DURABLE read-side) and the operator's watchdog
  that lives OUTSIDE the daemon.

**Why a separate artifact and not a log line.**  The observer reads the
published state WHILE THE DAEMON IS DOWN — precisely when the daemon's
own memory (and its in-memory ledger) is unreadable.  So the published
state must outlive the daemon AND the release (addendum 5).

**Portability.**  Nothing in this module touches ``/proc``, ``systemd``
or a signal: it is a PURE projection of numbers the core already holds,
and everything it returns is JSON-serializable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Tuple

try:  # pragma: no cover — the Protocol import is stdlib on 3.8+
    from typing import Protocol, runtime_checkable
except ImportError:  # pragma: no cover
    Protocol = object  # type: ignore[assignment]

    def runtime_checkable(cls):  # type: ignore[misc]
        return cls


#: The snapshot schema version — a reader MUST refuse an unknown major
#: version rather than guess the layout.
SNAPSHOT_SCHEMA_VERSION = 1

#: The documented file name (under the resolved state directory).
#: The channel's snapshot member — the SEAM's name for it (fix cluster
#: F1, item 4e): the shared observer channel's directory holds
#: ``state.json`` (this lane's snapshot) and ``events.jsonl`` (the event
#: ledger).  One directory, two members.
SNAPSHOT_FILE_NAME = "state.json"


@runtime_checkable
class UsageProvider(Protocol):
    """The PORTABLE usage provider — "how much is this execution using?".

    The core never reads ``/proc`` to answer that: it asks the provider.
    The guard implements it from its own accounting (the last sampled
    total), and a platform seam may implement it from the platform's
    own accounting.  ``None`` means UNKNOWN — the caller then treats the
    usage as zero but MUST NOT treat it as a release of the reservation.
    """

    def usage_bytes(self, tracking_id: str) -> Optional[int]:
        """The execution's accounted usage in bytes (``None`` ⇒ unknown)."""
        ...  # pragma: no cover — the protocol declaration


@dataclass(frozen=True)
class ExecutionEntry:
    """ONE live execution, as the observer sees it."""

    tracking_id: str
    surface: str
    instance_id: str
    lane: str
    pid: Optional[int]
    reservation_bytes: int
    usage_bytes: int
    started_at: Optional[float]
    state: str
    unit: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        """The JSON projection — numbers, ids and states only."""
        return {
            "tracking_id": str(self.tracking_id),
            "surface": str(self.surface),
            "instance_id": str(self.instance_id),
            "lane": str(self.lane),
            "pid": (None if self.pid is None else int(self.pid)),
            "reservation_bytes": int(self.reservation_bytes),
            "usage_bytes": int(self.usage_bytes),
            "started_at": (
                None if self.started_at is None else float(self.started_at)
            ),
            "state": str(self.state),
            "unit": (None if self.unit is None else str(self.unit)),
        }


@dataclass(frozen=True)
class LaneView:
    """ONE lane's reservation state."""

    lane: str
    limit_bytes: int
    reserved_bytes: int
    remaining_bytes: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            "lane": str(self.lane),
            "limit_bytes": int(self.limit_bytes),
            "reserved_bytes": int(self.reserved_bytes),
            "remaining_bytes": int(self.remaining_bytes),
        }


@dataclass(frozen=True)
class BudgetSnapshotDocument:
    """The published document — the observer's whole view of the guard.

    The freshness triple (``generated_at`` + ``boot_epoch`` +
    ``instance_id``) is what lets an EXTERNAL watchdog distinguish a
    live snapshot from a stale one, and decide "the daemon died at T".

    **M6 (additive, schema stays 1).**  ``fleet_measured_bytes`` /
    ``fleet_unmeasured_bytes`` are the admission's own two truth
    numbers (Σ sampled ``last_total_bytes``; Σ provisional paper over
    in-flight + registered-unsampled), projected for the observer —
    additive fields with ZERO defaults, so a v1 reader written before
    this addition parses every document unchanged.
    """

    fleet_limit_bytes: int
    fleet_reserved_bytes: int
    fleet_remaining_bytes: int
    lane_limit_bytes: int
    lanes: Tuple[LaneView, ...] = ()
    executions: Tuple[ExecutionEntry, ...] = ()
    #: Σ ``last_total_bytes`` over SAMPLED live records (M6, additive).
    fleet_measured_bytes: int = 0
    #: Σ derived paper over UNsampled items — in-flight +
    #: registered-unsampled (M6, additive).
    fleet_unmeasured_bytes: int = 0
    generated_at: float = 0.0
    boot_epoch: Optional[int] = None
    instance_id: str = ""
    schema_version: int = SNAPSHOT_SCHEMA_VERSION

    def as_dict(self) -> Dict[str, Any]:
        """The JSON projection — every value is a number, a string or None."""
        return {
            "schema_version": int(self.schema_version),
            "generated_at": float(self.generated_at),
            "boot_epoch": (
                None if self.boot_epoch is None else int(self.boot_epoch)
            ),
            "instance_id": str(self.instance_id),
            "fleet_limit_bytes": int(self.fleet_limit_bytes),
            "fleet_reserved_bytes": int(self.fleet_reserved_bytes),
            "fleet_remaining_bytes": int(self.fleet_remaining_bytes),
            "lane_limit_bytes": int(self.lane_limit_bytes),
            "fleet_measured_bytes": int(self.fleet_measured_bytes),
            "fleet_unmeasured_bytes": int(self.fleet_unmeasured_bytes),
            "lanes": [lane.as_dict() for lane in self.lanes],
            "executions": [entry.as_dict() for entry in self.executions],
        }


def build_budget_snapshot(
    *,
    fleet_limit_bytes: int,
    fleet_reserved_bytes: int,
    fleet_remaining_bytes: int,
    lane_limit_bytes: int,
    lanes: Iterable[LaneView] = (),
    executions: Iterable[ExecutionEntry] = (),
    fleet_measured_bytes: int = 0,
    fleet_unmeasured_bytes: int = 0,
    boot_epoch: Optional[int] = None,
    instance_id: str = "",
    generated_at: float = 0.0,
) -> BudgetSnapshotDocument:
    """Build the published document — PURE (no I/O, no clock, no state)."""
    return BudgetSnapshotDocument(
        fleet_limit_bytes=int(fleet_limit_bytes),
        fleet_reserved_bytes=int(fleet_reserved_bytes),
        fleet_remaining_bytes=int(fleet_remaining_bytes),
        lane_limit_bytes=int(lane_limit_bytes),
        lanes=tuple(lanes),
        executions=tuple(executions),
        fleet_measured_bytes=int(fleet_measured_bytes),
        fleet_unmeasured_bytes=int(fleet_unmeasured_bytes),
        generated_at=float(generated_at),
        boot_epoch=(None if boot_epoch is None else int(boot_epoch)),
        instance_id=str(instance_id),
    )


__all__ = [
    "BudgetSnapshotDocument",
    "ExecutionEntry",
    "LaneView",
    "SNAPSHOT_FILE_NAME",
    "SNAPSHOT_SCHEMA_VERSION",
    "UsageProvider",
    "build_budget_snapshot",
]
