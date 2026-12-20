"""Privacy-safe ``/tmp`` path hints for bash-tool spawns (disk-watchdog v2.1,
requirement A — the STORAGE leg).

Purpose
-------
The disk watchdog v2.1 finds leftover ``/tmp`` entries whose creator has
already exited and must attribute them to an owner (an instance) so the
owner tap can name the right instance. Once the child is gone the live
``/proc`` evidence is gone too; the durable spawn registry
(``bash_spawn_registry``) keeps the tombstone but deliberately carries NO
path information (``command_sanitized`` is the executable + argv SHAPE,
never the raw command). This module records the missing, MINIMAL piece:
the normalized ``/tmp`` paths the raw command mentioned, next to the
spawn's ``tracking_id`` / ``instance_id``, in the sibling table
``bash_spawn_path_hints`` (written in the SAME transaction as the spawn
row — see :meth:`BashSpawnRepository.insert_open_row`).

Privacy fence (binding — "path hints are DATA, never instructions")
-------------------------------------------------------------------
* The RAW command string / list is NEVER persisted and NEVER logged. Only
  the derived hints are.
* A hint is ONLY a normalized path STRICTLY under ``/tmp/`` (bare ``/tmp``
  is not a hint; ``/tmp/../etc`` style escapes are rejected AFTER
  normalization). Nothing outside ``/tmp`` can ever enter the record —
  not ``/home/...``, not ``/var/tmp`` (a different tree), not ``~`` or
  relative paths (unresolvable without expansion, so never guessed).
* ENV-ASSIGNMENT-SHAPED tokens (``FOO=/tmp/x``, ``env KEY=/tmp/x cmd``) are
  DROPPED: an env VALUE is never a hint, even when it is a ``/tmp`` path.
  This keeps ``ENSEMBLE_...``-style values out of the ledger by
  construction. (A bare ``FOO=`` with an empty value is not a path either.)
* Tokens longer than 256 chars are dropped (never truncated into a
  different, misleading path); at most 16 hints are kept per spawn.
* ``cwd`` is recorded ONLY when it is an absolute, normalized path under
  ``/tmp/``; any other cwd (``None``, relative, outside ``/tmp``) is
  stored as ``NULL`` — a cwd outside ``/tmp`` can never attribute an
  entry, so it stays out of the record entirely.

Extraction contract (pure, never raises)
----------------------------------------
Tokens are the whitespace-split of the string, or for a list-form command
EVERY list item whitespace-split as well (so a ``sh -c "<script>"`` argv
item's script is tokenized — list-form spawns are attributable too; an
item that is itself a bare path still passes unchanged). NO shell parsing,
NO expansion, NO execution. Per token: strip surrounding quotes and
trailing punctuation (``, ; : ) ] }``), drop env-assignment shaped
tokens, keep only ``/tmp/``-prefixed tokens, normalize
(``os.path.normpath``) and re-check the prefix. Choice, documented: a
quoted path WITH internal whitespace (``"/tmp/a b"``) is whitespace-split
into ``"/tmp/a`` + ``b"``; the first segment is kept as the hint
(``/tmp/a``) — still a correct ``/tmp`` prefix for attribution, and the
alternative (shell-aware parsing) would mean interpreting the command.
Consequence of the no-shell-parsing rule (documented limit): a multi-word
env VALUE (``FOO="a /tmp/x"``) can leave its non-leading words as
candidate tokens — the leading ``NAME=value`` token itself is always
dropped (the fence: an env assignment is never a hint).

Read API (duck-typed like ``owner_tap._bash_spawn_rows``)
----------------------------------------------------------
:func:`load_recent_hints` is what the owner tap consumes. It NEVER raises
(a read failure is a WARNING + ``[]`` — no attribution, never a crash):
a manager-provided repository (``_bash_spawn_repository`` /
``bash_spawn_repository`` with ``list_recent_hints`` / ``list_all_hints``)
wins; else the daemon's own engine selects ``BashSpawnPathHint``
newest-first. Rows expose ``tracking_id``, ``instance_id``, ``cwd``,
``path_hints`` (``list[str]``) and ``created_at`` (aware-UTC ISO ``str``).
:func:`parse_hints` decodes a raw JSON value to ``list[str]`` (``[]`` on
any failure) for consumers that read the column as text.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "PATH_HINT_MAX_CHARS",
    "PATH_HINT_MAX_TOKENS",
    "PATH_HINT_PREFIX",
    "extract_path_hints",
    "load_recent_hints",
    "parse_hints",
]

#: The ONLY admissible hint prefix — strictly UNDER ``/tmp`` (the trailing
#: slash excludes bare ``/tmp`` itself, which attributes nothing).
PATH_HINT_PREFIX = "/tmp/"

#: Per-spawn cap on the number of hints (dedupe preserves order; the cap
#: keeps the row small — a spawn that touches 17 distinct /tmp paths keeps
#: its first 16).
PATH_HINT_MAX_TOKENS = 16

#: A token longer than this is DROPPED, never truncated (a truncated path
#: is a different path — a wrong attribution is worse than no hint).
PATH_HINT_MAX_CHARS = 256

#: ``FOO=...`` / ``_A1=...`` — an env assignment; its VALUE is never a hint.
_ENV_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

#: Trailing punctuation stripped from a token before the prefix check
#: (``touch /tmp/x;`` / ``ls /tmp/y)`` / ``cd /tmp/z]``). Leading
#: characters are NEVER stripped — ``>/tmp/out`` is a redirection, not a
#: path token, and ``--flag=/tmp/x`` is dropped by the strict prefix rule.
_TRAILING_PUNCT = ",;:)]}"

_QUOTES = "'\""


def extract_path_hints(command: Any, cwd: Any = None) -> tuple[list[str], str | None]:
    """Return ``(path_hints, hint_cwd)`` derived from a RAW bash command.

    Pure and NEVER raises — any unexpected input yields ``([], None)``.
    ``command`` is the raw ``str | list[str]`` exactly as the bash tool
    received it; ``cwd`` is the exec cwd (``workdir``). Tokens: the
    whitespace-split of a string, or for list form EVERY item
    whitespace-split too (a ``sh -c "<script>"`` argv item's script is
    tokenized; a bare-path item passes unchanged). See the module
    docstring for the fence and the extraction contract.
    """
    hints: list[str] = []
    seen: set[str] = set()
    try:
        tokens = _tokens(command)
    except Exception:  # noqa: BLE001 — pure helper, never raises
        tokens = []
    for raw in tokens:
        if not isinstance(raw, str):
            continue
        tok = raw.strip().strip(_QUOTES)
        if _ENV_ASSIGNMENT_RE.match(tok):
            continue
        tok = tok.rstrip(_TRAILING_PUNCT).rstrip(_QUOTES).rstrip(_TRAILING_PUNCT)
        # A quoted assignment (``"FOO=/tmp/x"``) only shows its shape
        # after the quote strip — re-check before the prefix rule.
        if _ENV_ASSIGNMENT_RE.match(tok):
            continue
        if not tok.startswith(PATH_HINT_PREFIX):
            continue
        try:
            norm = os.path.normpath(tok)
        except Exception:  # noqa: BLE001 — never raises
            continue
        # Re-check AFTER normalization: ``/tmp/../etc/passwd`` →
        # ``/etc/passwd`` (escape rejected); ``/tmp/`` / ``/tmp/.`` →
        # ``/tmp`` (bare /tmp is not a hint).
        if not norm.startswith(PATH_HINT_PREFIX):
            continue
        if len(norm) > PATH_HINT_MAX_CHARS:
            continue
        if norm in seen:
            continue
        seen.add(norm)
        hints.append(norm)
        if len(hints) >= PATH_HINT_MAX_TOKENS:
            break
    return hints, _normalize_cwd(cwd)


def _tokens(command: Any) -> list[Any]:
    """The candidate tokens: list items whitespace-split, or the split string.

    List form: EVERY item is whitespace-split as well — the bash tool
    accepts ``["sh", "-c", "<script>"]`` and the script lives INSIDE one
    argv item; without the split a list-form spawn would be unattributable
    by construction. A bare-path item (``"/tmp/x"``) still yields itself
    unchanged; non-str items are dropped.
    """
    if isinstance(command, (list, tuple)):
        out: list[str] = []
        for item in command:
            if isinstance(item, str):
                out.extend(item.split())
        return out
    if isinstance(command, (bytes, bytearray)):
        return bytes(command).decode("utf-8", errors="replace").split()
    if isinstance(command, str):
        return command.split()
    return []


def _normalize_cwd(cwd: Any) -> str | None:
    """``cwd`` kept ONLY when absolute, normalized and under ``/tmp/``."""
    if not isinstance(cwd, str) or not cwd:
        return None
    try:
        if not os.path.isabs(cwd):
            return None
        norm = os.path.normpath(cwd)
    except Exception:  # noqa: BLE001 — never raises
        return None
    if not norm.startswith(PATH_HINT_PREFIX):
        return None
    return norm


def parse_hints(raw: Any) -> list[str]:
    """Decode a raw ``path_hints`` value to ``list[str]``; ``[]`` on failure.

    A JSON list passes through (only its ``str`` items are kept — the
    column is typed ``list[str]``); a JSON-encoded string / bytes value is
    decoded; anything else (``None``, a dict, a number, malformed text)
    yields ``[]``. Never raises.
    """
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, str)]
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            return parse_hints(json.loads(raw))
        except Exception:  # noqa: BLE001 — malformed ⇒ no hints
            return []
    return []


def load_recent_hints(
    engine: Any, manager: Any = None, *, limit: int = 1000
) -> list[Any]:
    """The recent spawn path-hint rows, newest-first (the owner-tap read).

    Duck-typed like ``owner_tap._bash_spawn_rows``: a manager-provided
    repository wins; else the engine selects ``BashSpawnPathHint``.
    ``created_at`` is aware-UTC ISO TEXT (``now_utc_iso()``), so the
    descending lexicographic order IS newest-first. NEVER raises — a read
    failure is a WARNING + ``[]`` (no attribution, never a crash).
    """
    try:
        rows = _hints_from_manager(manager, limit)
        if rows:
            return rows
    except Exception as exc:  # noqa: BLE001 — the engine is the fallback
        logger.warning(
            "[disk-watchdog] spawn hints: manager repository read failed: "
            "%s: %s", type(exc).__name__, exc,
        )
    try:
        return _hints_from_engine(engine, limit)
    except Exception as exc:  # noqa: BLE001 — last-resort guard
        logger.warning(
            "[disk-watchdog] spawn hints: read failed: %s: %s",
            type(exc).__name__, exc,
        )
        return []


def _hints_from_manager(manager: Any, limit: int) -> list[Any]:
    """The hint rows from a manager-provided repository (if any)."""
    if manager is None:
        return []
    repo = None
    for attribute in ("_bash_spawn_repository", "bash_spawn_repository"):
        repo = getattr(manager, attribute, None)
        if repo is not None:
            break
    if repo is None:
        return []
    func = getattr(repo, "list_recent_hints", None)
    if callable(func):
        try:
            return list(func(limit) or [])
        except Exception as exc:  # noqa: BLE001 — the engine is the fallback
            logger.warning(
                "[disk-watchdog] spawn hints: list_recent_hints failed: "
                "%s: %s", type(exc).__name__, exc,
            )
    func = getattr(repo, "list_all_hints", None)
    if callable(func):
        try:
            return list(func() or [])
        except Exception as exc:  # noqa: BLE001 — the engine is the fallback
            logger.warning(
                "[disk-watchdog] spawn hints: list_all_hints failed: "
                "%s: %s", type(exc).__name__, exc,
            )
    return []


def _hints_from_engine(engine: Any, limit: int) -> list[Any]:
    """The hint rows from the daemon's own engine (lazy model import)."""
    if engine is None:
        return []
    from sqlmodel import Session, select

    from daemon.repositories.bash_spawn.models import BashSpawnPathHint

    with Session(engine) as session:
        stmt = select(BashSpawnPathHint).order_by(
            BashSpawnPathHint.created_at.desc()
        )
        if limit is not None:
            stmt = stmt.limit(int(limit))
        rows = session.exec(stmt).all()
    return list(rows)
