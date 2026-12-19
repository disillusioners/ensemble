"""The ``satellites`` repository package (satellite ensure audit, D8).

The dedicated ``satellite_audit_events`` ledger behind the kingdom-node
start-time ensure. See ``models.py`` for the table + outcome vocabulary and
``repository.py`` for the audit-before-signal commit contract.
"""

from .models import (
    OUTCOME_ENSURE_INTERRUPTED,
    OUTCOME_KILLED,
    OUTCOME_KILL_PENDING,
    OUTCOME_LEFT_ALONE,
    OUTCOME_PORT_STILL_OCCUPIED,
    OUTCOME_REFUSED_FOREIGN,
    OUTCOME_REFUSED_VERSION_UNESTABLISHED,
    OUTCOME_SKIPPED_GATE,
    OUTCOME_STARTED_LOST_RACE,
    OUTCOME_STARTED_OK,
    OUTCOME_STARTED_UNHEALTHY,
    OUTCOME_UNATTRIBUTABLE,
    REFUSED_PREDICATE_PREFIX,
    STARTED_EXITED_PREFIX,
    START_REFUSED_PREFIX,
    SatelliteAuditEvent,
)
from .repository import SatelliteAuditRepository

__all__ = [
    "OUTCOME_ENSURE_INTERRUPTED",
    "OUTCOME_KILLED",
    "OUTCOME_KILL_PENDING",
    "OUTCOME_LEFT_ALONE",
    "OUTCOME_PORT_STILL_OCCUPIED",
    "OUTCOME_REFUSED_FOREIGN",
    "OUTCOME_REFUSED_VERSION_UNESTABLISHED",
    "OUTCOME_SKIPPED_GATE",
    "OUTCOME_STARTED_LOST_RACE",
    "OUTCOME_STARTED_OK",
    "OUTCOME_STARTED_UNHEALTHY",
    "OUTCOME_UNATTRIBUTABLE",
    "REFUSED_PREDICATE_PREFIX",
    "STARTED_EXITED_PREFIX",
    "START_REFUSED_PREFIX",
    "SatelliteAuditEvent",
    "SatelliteAuditRepository",
]
