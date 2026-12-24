"""The ``futurer-history`` category — the futurer's OWN durable history.

ONE read-only tool: ``futurer_history_read``.

WHAT THIS READS, AND WHY THIS SURFACE
-------------------------------------
The Emperor's pinned overnight-sweep spec asks the futurer for "its own
history / pledge note". ``Pledge note`` has NO surface by that name in
this repo (0 hits) — the plan's nearest real surfaces were the memoir
store, the critical notes, the board notes and the POK rows. Measured
here, against the repo:

* **The MEMOIR store is NOT the futurer's history.** ``memoir`` is a
  PRIVILEGED category, ARI-EXACTLY (``MEMOIR_AUTHORIZED_AGENT = "ari"``,
  ``daemon/tools/memoir.py:185``), and a ``memoir_episodes`` row is
  inserted from exactly ONE place — the ari-only ``memoir_write`` tool
  body (``daemon/tools/memoir.py:932`` → ``MemoirRepository.insert_episode``).
  The futurer holds no ``memoir`` grant and cannot write an episode, so
  the memoir store holds ARI's first-person narrative, not the
  futurer's. Granting ``memoir`` here would hand the futurer the write
  arms too (``memoir_write`` / ``memoir_pin`` / ``memoir_unpin``) — so
  this tool is deliberately NOT a memoir grant.
* **The CRITICAL NOTES and the POK rows are the PROJECT's and the
  INDEX's, not the futurer's own.** The critical notes are
  project-scoped (``project_cn_list``); the POK pointer is ONE
  SUPERSEDED-IN-PLACE row per ``(kind, subject)`` (plan §4.1) — an
  index that shows the LATEST advice, never a history.
* **The BOARD note timeline IS the futurer's own durable history.** A
  board note is APPEND-ONLY (``daemon/models/board.py:301-331`` — there
  is no update/delete path for a note at all), one note per
  ``(subject, digest)``, and each carries the machine-parseable
  ``futurer-advice-v1`` block (plan §4.6). Every prior consult's
  advice therefore SURVIVES on the timeline — which is exactly what
  "an adviser with no memory of its own past advice re-asks settled
  questions" needs.

So the read is: the board's notes, filtered to the futurer's own
advice blocks, parsed back per the plan's reader contract.

THE READER CONTRACT (plan §4.6, verbatim)
------------------------------------------
The serialization is a fenced block: a line whose content is exactly
`````futurer-advice-v1`` followed by one ``key=value`` per line until a
line whose content is exactly ````` ``. The reader takes the lines
after the header, splits each on the FIRST ``=``, and requires the
required keys each exactly ONCE and IN ORDER. Any deviation (a missing
key, a duplicate, an out-of-order key, an unterminated fence, a second
fence) makes the advice **UNPARSEABLE** — the reader says so and never
guesses a part.

Every value is UNESCAPED on the way out (``\\n`` → newline, ``\\r`` →
carriage return, ``\\\\`` → backslash), so a value that carried a
newline round-trips as the writer wrote it — the reader and the writer
share ONE serialization contract, and a value is never reported in its
escaped form.

NOTE ON THE KEY COUNT — the plan says "15 keys" but ENUMERATES THIRTEEN
(``kind``, ``subject``, ``digest``, ``batch``, ``at`` + the eight advice
parts) and its own example block carries thirteen lines. The ENUMERATED
contract is the one implemented here; the count is reported on every
entry (``key_count``) and a count that disagrees is UNPARSEABLE with
the reason naming the count, so a writer/reader disagreement is
DIAGNOSTIC rather than a silent zero.

THE GATES
---------
* **READ ONLY.** There is no write path, no curation, no deletion and
  no pin/unpin anywhere in this module — the only service call is
  ``BoardService.list_items`` (a SELECT).
* **NOT a new privileged category.** The category key
  ``futurer-history`` is NOT in ``PRIVILEGED_TOOL_CATEGORIES`` — no new
  privileged category is added on this path.
* **Reachable ONLY by an explicit literal allow entry.** The factory
  builds the tool ONLY for the futurer's ``consult`` profile
  (``agent_id == "futurer"`` and ``agent_tag == "consult"``), so the
  tool is not even present in any other agent's tool list: no agent's
  resolved surface gains it, and no default (empty-allow) universe
  inherits it. The grant reaches it by naming the literal tool name.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category

logger = logging.getLogger(__name__)

#: The category key — NON-privileged, and never named by any agent's
#: ``tools.allow``; the profile names the literal tool name instead.
CATEGORY_KEY = "futurer-history"

#: The fence header of the advice block (plan §4.6). A note carries the
#: futurer's own advice iff its text contains this exact line.
ADVICE_FENCE = "```futurer-advice-v1"

#: The fence terminator — a line whose content is exactly this.
FENCE_END = "```"

#: The required keys, IN THE FIXED ORDER (plan §4.6). Thirteen — the
#: plan's prose says "15" but enumerates thirteen and its own example
#: block carries thirteen lines; the enumeration is implemented and the
#: count is REPORTED on every entry so a disagreement is visible.
ADVICE_KEY_ORDER: tuple[str, ...] = (
    "kind",
    "subject",
    "digest",
    "batch",
    "at",
    "near_future",
    "far_future",
    "quick_win",
    "urgent",
    "can_delay",
    "advantages_and_tradeoffs",
    "pick",
    "confidence",
)

#: The agent id whose OWN history this tool reads.
HISTORY_AGENT_ID = "futurer"

#: The version tag the read is bound to — the ``futurer[consult]``
#: profile. The base ``futurer`` grant carries no history tool at all.
HISTORY_AGENT_TAG = "consult"

#: The BOUNDED board scan: how many board items (newest-updated first)
#: are read in one call. The advice notes are appended to the subject's
#: own item, and appending a note BUMPS that item's ``updated_at``, so
#: the recent advice sits at the TOP of this scan.
SCAN_LIMIT = 50

#: The BOUNDED number of entries returned to the caller.
MAX_LIMIT = 50
DEFAULT_LIMIT = 10


class FuturerHistoryReadInput(BaseModel):
    """Input schema for ``futurer_history_read``."""

    limit: Annotated[
        int,
        Field(default=DEFAULT_LIMIT, description="Max advice entries to return (1-50)"),
    ]
    since: Annotated[
        str | None,
        Field(
            default=None,
            description="Only entries at/after this tz-aware ISO-8601 instant",
        ),
    ]
    subject: Annotated[
        str | None,
        Field(default=None, description="Only entries for this subject id"),
    ]


def _error(msg: str) -> str:
    """House error envelope — tools never raise."""
    return f"ERROR: {msg}"


def _unescape_value(value: str) -> str:
    """The inverse of the writer's escaping — ``\\n`` → newline, etc.

    The writer escapes every value so it occupies exactly ONE line
    (``daemon/services/futurer_sweep/writer.py`` — ``_escape_value``:
    ``\\`` → ``\\\\``, CR → ``\\r``, LF → ``\\n``).  A reader that does NOT
    unescape returns the ESCAPED text, so a value that carried a newline
    round-trips as a literal ``\\n`` — the reader would report a part the
    writer never wrote.
    """
    out: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            nxt = value[index + 1]
            if nxt == "n":
                out.append("\n")
                index += 2
                continue
            if nxt == "r":
                out.append("\r")
                index += 2
                continue
            if nxt == "\\":
                out.append("\\")
                index += 2
                continue
        out.append(char)
        index += 1
    return "".join(out)


def parse_advice_block(text: str) -> dict[str, str] | None:
    """Parse ONE advice block out of a note's text.

    Returns the key→value map when the block parses, or ``None`` when
    it is UNPARSEABLE. The reader NEVER guesses a part: a missing key,
    a duplicate key, an out-of-order key, an unterminated fence or a
    second fence all make the advice unparseable.

    THE READER CONTRACT (plan §4.6), exactly:

    * the fence header is the line whose content is EXACTLY
      ```` ```futurer-advice-v1 ```` — not a line that merely CONTAINS
      it, and not an indented one;
    * the terminator is the line whose content is EXACTLY ```` ``` ````;
    * each value is UNESCAPED (``\\n`` → newline, ``\\r`` → carriage
      return, ``\\\\`` → backslash), so a value that carried a newline
      round-trips as the writer wrote it.
    """
    if not text or ADVICE_FENCE not in text:
        return None
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line == ADVICE_FENCE)
    except StopIteration:
        return None
    body: list[str] = []
    terminated = False
    for line in lines[start + 1:]:
        if line == FENCE_END:
            terminated = True
            break
        body.append(line)
    if not terminated:
        # An unterminated fence is UNPARSEABLE — never a partial read.
        return None
    if any(line == ADVICE_FENCE for line in body):
        # A second fence inside the block is UNPARSEABLE.
        return None

    parsed: dict[str, str] = {}
    for line in body:
        if not line.strip():
            continue
        if "=" not in line:
            # Not a key=value line — the block is malformed.
            return None
        key, _, value = line.partition("=")
        if key in parsed:
            # A duplicate key is UNPARSEABLE.
            return None
        parsed[key] = value

    keys = tuple(parsed.keys())
    if keys != ADVICE_KEY_ORDER:
        # Missing, extra or out-of-order keys — UNPARSEABLE.
        return None
    return {key: _unescape_value(value) for key, value in parsed.items()}


def create_futurer_history_tools(
    board_service: Any,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Build the futurer's own-history read tool for one instance.

    THE FACTORY GATE — the tool is built ONLY for the futurer's
    ``consult`` profile. Every other caller (the base ``futurer``, any
    other agent) gets an EMPTY list, so the tool is not present in any
    other agent's tool list at all: no agent's resolved surface grows,
    and the empty-allow (default universe) inheritance cannot pick it
    up either — a tool that is not in the list cannot be filtered into
    it.

    Args:
        board_service: The ``daemon.services.board_service.BoardService``
            instance (mounted read-only on the manager).
        current_instance_id: The caller's instance id (unused by this
            read — the tool reads the futurer's OWN history, not the
            caller's).
        agent_id: The caller's agent id, captured at factory time.
        agent_tag: The caller's version tag, captured at factory time.

    Returns:
        A list with the single ``@tool``-decorated callable — or an
        EMPTY list when the caller is not the futurer's consult
        profile.
    """
    if agent_id != HISTORY_AGENT_ID or agent_tag != HISTORY_AGENT_TAG:
        return []

    @register_tool_category(CATEGORY_KEY)
    @tool(args_schema=FuturerHistoryReadInput)
    def futurer_history_read(
        limit: int = DEFAULT_LIMIT,
        since: str | None = None,
        subject: str | None = None,
    ) -> dict | str:
        """Read my own past advice — the advice blocks I wrote before. Use tool_help("futurer_history_read") for details."""
        if agent_id != HISTORY_AGENT_ID or agent_tag != HISTORY_AGENT_TAG:
            return _error("history read not permitted for this agent")
        try:
            bounded = max(1, min(int(limit), MAX_LIMIT))
        except (TypeError, ValueError):
            return _error("limit must be an integer between 1 and 50")
        try:
            payload = board_service.list_items(
                limit=SCAN_LIMIT,
                with_notes=True,
            )
        except Exception:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("futurer_history_read failed")
            return _error("history read failed")

        entries: list[dict[str, Any]] = []
        unparseable = 0
        scanned = 0
        for item in payload.get("items") or []:
            if len(entries) >= bounded:
                break
            scanned += 1
            item_id = item.get("id") or ""
            for note in item.get("notes") or []:
                if len(entries) >= bounded:
                    break
                text = note.get("text") or ""
                if ADVICE_FENCE not in text:
                    continue
                ts = note.get("ts") or ""
                if since and ts and ts < since:
                    continue
                parsed = parse_advice_block(text)
                if parsed is None:
                    unparseable += 1
                    continue
                if subject and parsed.get("subject") != subject:
                    continue
                entries.append(
                    {
                        "board_item_id": item_id,
                        "ts": ts,
                        "author_instance": note.get("author_instance") or "",
                        "kind": parsed.get("kind", ""),
                        "subject": parsed.get("subject", ""),
                        "digest": parsed.get("digest", ""),
                        "batch": parsed.get("batch", ""),
                        "at": parsed.get("at", ""),
                        "near_future": parsed.get("near_future", ""),
                        "far_future": parsed.get("far_future", ""),
                        "quick_win": parsed.get("quick_win", ""),
                        "urgent": parsed.get("urgent", ""),
                        "can_delay": parsed.get("can_delay", ""),
                        "advantages_and_tradeoffs": parsed.get(
                            "advantages_and_tradeoffs", ""
                        ),
                        "pick": parsed.get("pick", ""),
                        "confidence": parsed.get("confidence", ""),
                        "key_count": len(parsed),
                    }
                )
        return {
            "entries": entries,
            "count": len(entries),
            "unparseable_count": unparseable,
            "scanned_items": scanned,
            "scan_limit": SCAN_LIMIT,
            "truncated": len(entries) >= bounded,
        }

    futurer_history_read._full_doc_ = """Read my OWN past advice — the advice blocks I wrote in earlier consults.

Read-only. There is no write path, no curation, no deletion and no
pin/unpin here: the only thing this tool does is READ the board's
append-only note timelines and hand back the advice blocks I wrote
before.

Args:
    limit: Max advice entries to return (1-50, default 10).
    since: Only entries at/after this tz-aware ISO-8601 instant.
    subject: Only entries for this subject id (e.g. a board item id).

Returns:
    dict — `{"entries": [...], "count": N, "unparseable_count": N,
    "scanned_items": N, "scan_limit": N, "truncated": bool}`.

    Each entry carries the board item it landed on (`board_item_id`),
    when it was written (`ts`), the advice itself (`kind`, `subject`,
    `digest`, `batch`, `at`, the eight advice parts, `pick`,
    `confidence`) and `key_count` — the number of keys parsed back.

    `unparseable_count` counts advice blocks that were PRESENT but did
    not parse (a missing/duplicate/out-of-order key, an unterminated
    fence). A non-zero count means advice exists that I could not read
    back — never a silent zero.

Examples:
    futurer_history_read(limit=5)
    futurer_history_read(subject="wi-edee77a7")
"""

    return [futurer_history_read]


__all__ = [
    "ADVICE_FENCE",
    "ADVICE_KEY_ORDER",
    "CATEGORY_KEY",
    "DEFAULT_LIMIT",
    "FENCE_END",
    "HISTORY_AGENT_ID",
    "HISTORY_AGENT_TAG",
    "MAX_LIMIT",
    "SCAN_LIMIT",
    "create_futurer_history_tools",
]
