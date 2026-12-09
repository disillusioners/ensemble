"""The observer channel's READ half — the outside-process reader.

An OUTSIDE process (no daemon, no config, no database) can read the
channel with the standard library alone::

    import json
    from pathlib import Path

    channel = Path("/home/nea/agents-ensemble/.agents/shared/state")
    state = json.loads((channel / "state.json").read_text())
    events = [json.loads(line) for line in (channel / "events.jsonl").read_text().splitlines()]

The helpers here do exactly that, with the two-generation read order
baked in: ``events.jsonl.1`` (the OLDER generation) is read FIRST, then
``events.jsonl`` (the NEWER one), so the returned list is the full
retained history in chronological order.

The reader needs NOTHING from the daemon — it imports no ``daemon``
module, reads no settings and touches no database.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

from .writer import (
    EVENTS_FILENAME,
    ROTATED_EVENTS_FILENAME,
    STATE_FILENAME,
)

logger = logging.getLogger(__name__)

#: The member names, in the order the reader walks them.
_GENERATION_ORDER = (ROTATED_EVENTS_FILENAME, EVENTS_FILENAME)


def read_snapshot(channel_dir: str | Path) -> Optional[dict[str, Any]]:
    """The snapshot member alone (the current state).

    A reader of ``state.json`` needs NOTHING from ``events.jsonl`` — the
    two members are independent.

    Returns:
        The parsed snapshot, or ``None`` when it is missing or
        unparseable.
    """
    path = Path(channel_dir) / STATE_FILENAME
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def read_events(
    channel_dir: str | Path,
    *,
    include_rotated: bool = True,
) -> list[dict[str, Any]]:
    """The event members alone (the full retained history).

    The rotated generation (``events.jsonl.1`` — the OLDER one) is read
    FIRST and the current ledger (``events.jsonl``) SECOND, so the list is
    chronological.  A malformed line is skipped rather than raising — the
    ledger is evidence, and a partial line must not hide the rest.

    Args:
        channel_dir: The channel directory.
        include_rotated: Whether the rotated generation is included.

    Returns:
        The parsed events, oldest first.
    """
    directory = Path(channel_dir)
    names = _GENERATION_ORDER if include_rotated else (EVENTS_FILENAME,)
    events: list[dict[str, Any]] = []
    for name in names:
        path = directory / name
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                events.append(record)
    return events


def find_events(
    channel_dir: str | Path,
    kind: str,
    *,
    include_rotated: bool = True,
) -> list[dict[str, Any]]:
    """The events of ONE ``kind`` (the operator's discriminator).

    The ``kind`` field is how an operator tells the two terminators
    apart WITHOUT reading the daemon's logs.

    Returns:
        The matching events, oldest first.
    """
    return [
        record
        for record in read_events(channel_dir, include_rotated=include_rotated)
        if record.get("kind") == kind
    ]


def read_channel(channel_dir: str | Path) -> dict[str, Any]:
    """Both members in one call (a convenience for an outside reader).

    Returns:
        ``{"state": <snapshot or None>, "events": [<event>, ...]}``.
    """
    return {
        "state": read_snapshot(channel_dir),
        "events": read_events(channel_dir),
    }
