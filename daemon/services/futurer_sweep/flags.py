"""THE ARM SWITCH — one env flag, default OFF, read at CALL TIME.

``ENSEMBLE_FUTURER_SWEEP_ENABLED`` is the sweep's only arm control (plan
§7.2 deliverable 11).  It is read from the process environment at CALL
TIME — never at import time — for the same reason the capability probe
never looks up ``agents/futurer`` at import time: an agent may be absent
after a rollback, and an arm switch read at import time would be frozen at
whatever the process happened to see.

FAIL-CLOSED
-----------

Absent or unreadable ⇒ the sweep is NOT armed.  An unreadable environment
is never treated as "probably on".

WHAT FLIPPING THIS FLAG ALONE CANNOT DO
----------------------------------------

**Flipping this flag ALONE cannot start anything.**  While the spine's
report phase is absent, this flag has NO effect beyond making the provider
ELIGIBLE when a host calls it.  Specifically, flipping it creates:

* NO timer and NO asyncio task;
* NO ``JobSpec`` and NO ``engine_jobs`` row;
* NO ``source_configs`` row;
* NO second scheduler row (the sibling lane owns the scheduler row, its
  conditions and its busy gate — plan §0 P5);
* NO table, NO report store, NO disposition ledger;
* NO live contact of any kind.

The flag's value is the Emperor's / the sibling lane's to set — this lane
DEFINES the read site and leaves it OFF.  (The sibling lane's
``Empress_Love`` flag is NOT read, written or set here.)

ONE NAMED READ SITE
-------------------

:func:`sweep_enabled` below is the ONLY place this package reads the
environment.  Every arm decision routes through it.
"""
from __future__ import annotations

import os

__all__ = ["ENV_FLAG", "sweep_enabled"]


#: The arm flag's exact name.
ENV_FLAG = "ENSEMBLE_FUTURER_SWEEP_ENABLED"

#: The values that mean "armed".  Anything else — including an empty
#: string, a typo, or an unreadable environment — means NOT armed.
_TRUTHY = frozenset({"1", "true", "yes", "on"})


def sweep_enabled() -> bool:
    """Is the sweep armed?  Read at CALL TIME, fail-closed.

    Returns:
        ``True`` only when ``ENSEMBLE_FUTURER_SWEEP_ENABLED`` is set to a
        truthy token (``1`` / ``true`` / ``yes`` / ``on``, case-insensitive).
        ``False`` when the variable is absent, empty, unreadable or holds
        any other value.
    """
    try:
        raw = os.environ.get(ENV_FLAG)
    except Exception:  # noqa: BLE001 — an unreadable env is NOT "armed"
        return False
    if raw is None:
        return False
    try:
        token = str(raw).strip().lower()
    except Exception:  # noqa: BLE001 — defensive; a str() of a str cannot fail
        return False
    return token in _TRUTHY
