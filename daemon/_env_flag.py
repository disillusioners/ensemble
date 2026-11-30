"""Shared env-flag helper — neutral leaf at the ``daemon`` package root.

This module lives at ``daemon/_env_flag.py`` (NOT under ``daemon/services/`` or
``daemon/tools/``) so it carries **no layering inversion**: ``daemon.tools``
and ``daemon/services`` both import *down* into the package root, and the
helper itself imports nothing from either layer. It imports stdlib only.

Two policies are supported; which one applies is **data**, not code:

* **DEFAULT policy** (``disable_values=DISABLE_VALUES`` and ``truthy_values=None``)
  — the Phase 0 / Phase 1a policy. A switch is ON unless its value is one of
  ``{"0", "false", "no", "off"}`` (case- and whitespace-insensitive); an
  ABSENT or UNKNOWN value leaves the feature ON. This is the policy the six
  Phase-0 swapped call sites (and the Phase 1a scope switch) use, and it is
  preserved **byte-for-byte** by the default arguments — see AC9.

* **EXTENDED policy** (``disable_values=EXTENDED_DISABLE_VALUES``,
  ``truthy_values=EXTENDED_TRUTHY_VALUES``, ``warn_unknown=True``) — the
  ``job_recovery_service`` policy (``daemon/services/job_recovery_service.py``
  circa :344). Falsy spellings: ``{"0", "00", "-0", "0.", "0x0", "false",
  "no", "off"}``; truthy spellings: ``{"1", "true", "yes", "on", ""}``; an
  UNKNOWN value leaves the feature ON but emits a single WARNING. The extended
  family is **NOT migrated in Phase 1a** — the plan pinned those switches
  untouched (``phase1a-plan.md`` §9, the 13 pre-existing copies). The helper
  exposes the parameters so the extended family can be adopted LATER without a
  breaking change: ``env_flag_enabled(var, disable_values=EXTENDED_DISABLE_VALUES,
  truthy_values=EXTENDED_TRUTHY_VALUES, warn_unknown=True)``.

The two policies are documented here (not in the plan) because the plan owns
the migration schedule, not the helper's API.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

#: The Phase 0 / Phase 1a disable set — a switch is OFF only when its value is
#: one of these (case- and whitespace-insensitive). Every other value —
#: including an ABSENT or UNKNOWN variable — leaves the feature ON.
DISABLE_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})

#: The extended (job_recovery_service) disable set — additional falsy spellings.
EXTENDED_DISABLE_VALUES: frozenset[str] = frozenset(
    {"0", "00", "-0", "0.", "0x0", "false", "no", "off"}
)

#: The extended (job_recovery_service) truthy spellings.
EXTENDED_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on", ""})

#: The value assumed when the variable is ABSENT (the switches default ON).
DEFAULT_VALUE: str = "1"


def env_flag_enabled(
    var: str,
    *,
    disable_values: frozenset[str] = DISABLE_VALUES,
    truthy_values: frozenset[str] | None = None,
    warn_unknown: bool = False,
    default_value: str = DEFAULT_VALUE,
) -> bool:
    """Return whether the ``var`` kill switch leaves its feature ON.

    Policy (data, not code):

    * if the raw (stripped, lower-cased) value is in ``disable_values`` ⇒ OFF;
    * else, if ``truthy_values`` is given and the value is in it ⇒ ON;
    * else, if ``truthy_values`` is ``None`` (the DEFAULT policy) ⇒ ON
      (unknown ⇒ ON, no warning);
    * else (extended policy, value in neither set) ⇒ ON, plus a single WARNING
      when ``warn_unknown`` is True.

    Args:
        var: The environment variable name.
        disable_values: The set of values that disable the feature.
        truthy_values: The set of values that explicitly enable it. ``None``
            selects the default policy (unknown ⇒ ON, no warning).
        warn_unknown: Emit a single WARNING for an unknown value (extended
            policy only).
        default_value: The value assumed when the variable is ABSENT.

    Returns:
        ``True`` when the feature is enabled.
    """
    raw = os.environ.get(var, default_value).strip().lower()
    if raw in disable_values:
        return False
    if truthy_values is not None and raw in truthy_values:
        return True
    if truthy_values is None:
        # Default policy: unknown ⇒ ON, no warning.
        return True
    # Extended policy: unknown ⇒ ON, with an optional single warning.
    if warn_unknown:
        logger.warning(
            "env_flag: %s=%r is not in the disable set %s nor the truthy set %s; "
            "treating as enabled (fail-open).",
            var,
            raw,
            sorted(disable_values),
            sorted(truthy_values),
        )
    return True


__all__ = [
    "DEFAULT_VALUE",
    "DISABLE_VALUES",
    "EXTENDED_DISABLE_VALUES",
    "EXTENDED_TRUTHY_VALUES",
    "env_flag_enabled",
]
