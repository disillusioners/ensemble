"""``daemon.services.system_schedules`` — the SYSTEM SCHEDULE row class.

A **system schedule** is a schedule row the DAEMON owns:

* minted by the daemon (never by an agent),
* ``system_owned=True`` (agent cancel refuses it; the supersede
  release skips it),
* bound to NO instance (the C1 binding carrier is never written),
* fired by the CENTRAL polling/event core (the ordinary
  ``source_configs`` scheduler adapter + the boot filter).

THE TWO MODULES
---------------
* :mod:`daemon.services.system_schedules.registry` — the CODE-OWNED
  registry: one frozen ``SystemScheduleDef`` per member (key, label,
  owner, trigger kind, condition, payload, settings prefix, threshold
  keys). MEMBER #1 is the disk cleanup backstop
  (``disk_watchdog_backstop_v1``). Adding member #2 is: write a
  definition, append it to ``SYSTEM_SCHEDULES`` — nothing else.
* :mod:`daemon.services.system_schedules.seeder` — the BOOT SEEDER:
  idempotently ensures every registered row exists and matches the
  registry shape (converge in place; never a second row), on ANY
  install, with ZERO configuration.

IMPORT SAFETY
--------------
Importing this package registers nothing, starts nothing and touches no
database. The registry resolves its members' owner constants lazily.
"""

from __future__ import annotations

from .registry import (
    DISK_WATCHDOG_BACKSTOP,
    SYSTEM_SCHEDULES,
    SystemScheduleDef,
    default_threshold_table,
    get_definition,
    registry_keys,
)
from .seeder import (
    ACTION_ADOPTED,
    ACTION_CONVERGED,
    ACTION_FAILED,
    ACTION_MINTED,
    ACTION_REFUSED_UNREADABLE,
    SCAN_UNREADABLE,
    SeedOutcome,
    ensure_all_system_schedules,
    ensure_system_schedule,
)

__all__ = [
    "ACTION_ADOPTED",
    "ACTION_CONVERGED",
    "ACTION_FAILED",
    "ACTION_MINTED",
    "ACTION_REFUSED_UNREADABLE",
    "DISK_WATCHDOG_BACKSTOP",
    "SCAN_UNREADABLE",
    "SYSTEM_SCHEDULES",
    "SeedOutcome",
    "SystemScheduleDef",
    "default_threshold_table",
    "ensure_all_system_schedules",
    "ensure_system_schedule",
    "get_definition",
    "registry_keys",
]
