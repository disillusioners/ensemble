"""Ari-managing-Empyrea capability gate — ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``.

DEFAULT OFF. This module is the ENTIRE server-side truth of the
"Ari is managing Empyrea" surface: an ENV-ONLY, read-only capability
flag consumed by ``GET /api/settings/ari-managing-empyrea``
(``daemon/routers/settings.py``). There is NO managed key (a managed
key would carry a DB-override write path — an API-flippable switch,
which this flag must never be), NO yaml block (a yaml block would be
silently ignored — the prompt-assent precedent), NO DB table, and NO
boot-time or TTL cache.

Truth semantics (mirrors ``daemon/services/metrics_gate.py``'s
``TRUTHY_VALUES`` — the house's authoritative per-request env
kill-switch vocabulary; the set is duplicated here, deliberately NOT
imported, so this module stays import-light and the vocabulary is
documented locally):

* env ABSENT ⇒ OFF (the default — absence is never a statement of
  intent to enable).
* env set-but-EMPTY ⇒ OFF.
* value (trimmed, case-insensitive) in ``{"1", "true", "yes"}`` ⇒ ON.
* EVERY other explicit value (``0``, ``false``, ``no``, ``off``,
  ``maybe``, ``2``, whitespace-only, anything unrecognized) ⇒ OFF —
  an invalid/garbage value FAILS CLOSED to off, never on.

READ COST / FRESHNESS: the env read is a plain ``os.environ.get``
PER REQUEST — never boot-cached, never TTL-cached, never a
module-level snapshot — so an operator flipping the env var is
visible on the NEXT request with NO daemon restart (the emergency
per-request read is the same property ``metrics_gate`` exists to
guarantee for the metrics kill-switch).
"""

from __future__ import annotations

import os

#: The capability-gate env var (leader-ruled name; follows the house's
#: settled capability-flag shape ``ENSEMBLE_<X>_ENABLED`` — 25/25
#: census over daemon/, config.yaml, .env.example).
ENV_VAR = "ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED"

#: The ONLY values that mean ON (matched after ``strip().lower()``).
#: Mirrors ``daemon/services/metrics_gate.py``'s ``TRUTHY_VALUES`` —
#: the house's per-request env kill-switch vocabulary. EVERY other
#: explicit value means OFF (fail closed).
TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes"})


def is_ari_managing_empyrea_enabled() -> bool:
    """Whether the "Ari is managing Empyrea" surface is enabled.

    DEFAULT OFF; the value is SERVER-SIDE truth re-read from the
    environment PER REQUEST:

    * absent ⇒ ``False`` (off is the default — never a cached,
      never a boot-time decision);
    * present-but-empty ⇒ ``False``;
    * ``value.strip().lower()`` in ``TRUTHY_VALUES`` ⇒ ``True``;
    * every other value (including garbage) ⇒ ``False`` — fail
      CLOSED to off, never on.

    NEVER raises, NEVER caches, NEVER consults a module-level
    snapshot: flipping ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``
    takes effect on the next request with NO daemon restart.
    """
    raw = os.environ.get(ENV_VAR)
    if raw is None:
        return False
    return raw.strip().lower() in TRUTHY_VALUES


__all__ = [
    "ENV_VAR",
    "TRUTHY_VALUES",
    "is_ari_managing_empyrea_enabled",
]
