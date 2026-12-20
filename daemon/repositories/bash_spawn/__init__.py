"""Bash-spawn durable registry package (bash-tool orphan reaper Phase 1).

Exposes:
* :mod:`daemon.repositories.bash_spawn.models` — :class:`BashSpawnRecord`
  SQLModel + index-name constants; the sibling path-hint table
  :class:`BashSpawnPathHint` (disk-watchdog v2.1, requirement A).
* :mod:`daemon.repositories.bash_spawn.repository` —
  :class:`BashSpawnRepository` sync class.
* :mod:`daemon.repositories.bash_spawn.path_hints` — the pure
  :func:`extract_path_hints` extractor, the :func:`parse_hints` decoder
  and the owner-tap read :func:`load_recent_hints` (never raises).
"""

from __future__ import annotations

from .models import (
    IDX_BOOT_OPEN,
    IDX_INSTANCE_OPEN,
    IDX_PATH_HINT_CREATED_AT,
    IDX_PGID,
    UQ_PATH_HINT_TRACKING_ID,
    UQ_TRACKING_ID,
    BashSpawnPathHint,
    BashSpawnRecord,
)
from .path_hints import extract_path_hints, load_recent_hints, parse_hints
from .repository import BashSpawnRepository

__all__ = [
    "BashSpawnPathHint",
    "BashSpawnRecord",
    "BashSpawnRepository",
    "IDX_INSTANCE_OPEN",
    "IDX_BOOT_OPEN",
    "IDX_PGID",
    "IDX_PATH_HINT_CREATED_AT",
    "UQ_TRACKING_ID",
    "UQ_PATH_HINT_TRACKING_ID",
    "extract_path_hints",
    "load_recent_hints",
    "parse_hints",
]
