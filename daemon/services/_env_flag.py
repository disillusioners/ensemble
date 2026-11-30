"""Shared env-flag helper — the ONE place the kill-switch polarity rule lives.

Phase 1a T3. This is a **leaf module**: it imports ``os`` and nothing else, so
it carries no daemon import graph, opens no cycle, and is importable from both
``daemon/tools/`` and ``daemon/services/`` without dragging a package
``__init__`` into the import path.

Every Phase 0 kill switch carried its own byte-identical copy of the same
rule::

    os.environ.get(<CONST>, "1").strip().lower() not in frozenset({"0", "false", "no", "off"})

This helper is a **behaviour-identical** swap for all six of them (and for the
Phase 1a scope switch, which shares the same disable set by contract).

The truth table is unchanged:

===========================  ==========
``var`` value               enabled?
===========================  ==========
absent (unset)              yes
``"1"``                      yes
``""`` (empty)               yes
``"0"``                      no
``"false"`` / ``"False"``    no
``"no"`` / ``"NO"``          no
``"off"`` / ``"OFF"``        no
``" 0 "`` (whitespace)       no
``" true "``                 yes
===========================  ==========

Case- and whitespace-insensitive: the value is ``.strip()``-ed and
``.lower()``-ed before the disable-set lookup.
"""

from __future__ import annotations

import os

#: The disable set — a switch is OFF only when its value is one of these.
#: Any other value (including an ABSENT variable) leaves the feature ON.
DISABLE_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})

#: The value assumed when the variable is ABSENT (the switches default ON).
DEFAULT_VALUE: str = "1"


def env_flag_enabled(var: str) -> bool:
    """Return whether the ``var`` kill switch leaves its feature ON (default ON).

    Args:
        var: The environment variable name (e.g.
            ``"ENSEMBLE_BLUEPRINT_PROGRESSIVE"``).

    Returns:
        ``True`` when the feature is enabled, ``False`` when the variable is
        set to one of :data:`DISABLE_VALUES` (case/whitespace-insensitive).
    """
    raw = os.environ.get(var, DEFAULT_VALUE)
    return raw.strip().lower() not in DISABLE_VALUES


__all__ = ["DISABLE_VALUES", "DEFAULT_VALUE", "env_flag_enabled"]
