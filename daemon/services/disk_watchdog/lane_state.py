"""``disk_watchdog.lane_state`` — the anti-runaway lane state machine (R2).

ONE row per population in ``disk_watchdog_lane_state`` (the SQLModel
``DiskWatchdogLaneState`` in ``daemon/models/disk_watchdog.py``) carries
what the last settled lane did and when the next AUTOMATIC dispatch is
allowed:

* a PRODUCTIVE lane (reclaimed bytes >= the no-op threshold AND a real
  action taken) resets the streak and sets the MIN SPACING deadline
  (``now + min_spacing_s``, 15 min default) — reclaim worked, give the
  disk room to breathe;
* a NO-OP / FAILED / UNKNOWN lane increments the streak and DOUBLES the
  backoff deadline (``min(base * 2**(n-1), cap)``: 1 h, 2 h, 4 h, 8 h →
  capped at 6 h) — a lane that reclaims nothing must not re-dispatch
  every tick.

The settle is IDEMPOTENT on ``last_lane_ref`` (the lane's job id): the
service may observe the same terminal lane on several ticks and the
state machine must record it once.

Import direction: THIS module imports ``storage`` (never the reverse) —
``storage`` owns the raw row reads/writes, this module owns the policy.
All stamps are naive-UTC ISO-8601 TEXT (the package's TZ posture).

Reclaim credit rule (PD-4a split): a lane's reclaimed bytes are credited
as DELETED bytes only. A same-filesystem move frees zero bytes, so
archived bytes are NEVER a reclaim. ``parse_reclaimed_bytes`` credits:

* ``bytes_deleted`` alone -> that figure (``bytes_archived`` ignored);
* ``bytes_reclaimed`` + ``bytes_archived`` -> ``bytes_reclaimed -
  bytes_archived`` (floored at 0);
* ``bytes_reclaimed`` alone (legacy) -> the legacy figure verbatim
  (uncorroborated — the split was not reported; named in release notes);
* ``bytes_archived`` alone -> 0 (archived bytes are never credited).

``bytes_reclaimed`` on its own is therefore uncorroborated: a lane that
only moved files can still report a large ``bytes_reclaimed`` and pass
the no-op threshold, so the split keys must be reported for the credit
to be trustworthy.

Credit SEMANTICS — the hazards this rule rests on:

* INCLUSIVE vs DELTA. The classifier credits ``bytes_reclaimed -
  bytes_archived``; that is correct ONLY IF ``bytes_reclaimed`` is
  INCLUSIVE of the archived bytes (deleted + archived). The lane skill's
  own ``df``-before/after measurement is a free-space DELTA in which a
  same-filesystem move contributes 0 — so a producer that reports a
  DELTA and ALSO reports ``bytes_archived`` would be UNDER-credited
  (fail-closed into the anti-runaway backoff). The lane's producer
  grammar therefore defines ``bytes_reclaimed`` as the INCLUSIVE SUM
  (deleted + archived).
* df vs SUM. The ``df`` delta measures what was FREED; the sum measures
  what was TOUCHED. The two differ exactly for a same-filesystem move
  (0 freed, full size touched).
* FAIL-OPEN on legacy (leader ruling). A legacy-only report (no split
  keys) is credited VERBATIM and stays UNCORROBORATED — deliberately:
  failing closed would classify EVERY productive lane as a no-op and
  DOUBLE the anti-runaway backoff. The uncorroborated residual is named
  in the release notes, not hidden.
* The PD-4a SCHEMA ITSELF IS FROZEN
  (``.agents/shared/planning/maintenance-system/decisions.md``) and the
  split's producer grammar is an OPEN leader-owned follow-up; only the
  LANE's own skill states it.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import storage

logger = logging.getLogger(__name__)

#: The closed outcome vocabulary the settle records.
OUTCOMES: tuple[str, ...] = ("productive", "no-op", "failed", "unknown")


@dataclass
class LaneState:
    """The table-backed lane state for ONE population.

    Field-for-field the ``disk_watchdog_lane_state`` row; the SQLModel is
    the schema, this dataclass is the policy's own copy (read_state
    converts, record_outcome returns the post-write state).
    """

    population: str
    consecutive_noop_lanes: int = 0
    last_lane_ref: str = ""
    last_outcome: str = "unknown"
    last_reclaimed_bytes: int = 0
    next_auto_dispatch_at: str = ""
    updated_at: str = ""


def _now_dt(now: datetime | None) -> datetime:
    """The naive-UTC now (caller-supplied for tests, else storage's)."""
    if now is not None:
        return now.replace(tzinfo=None) if now.tzinfo else now
    return datetime.fromisoformat(storage.now_iso())


def read_state(engine: object, population: str) -> LaneState:
    """The stored state for ``population`` (defaults when absent).

    A missing row (first lane ever) and an unreadable row both yield the
    defaults: the gate then has no deadline and rule 6 / rule 3 still
    govern. A read failure is LOGGED, never raised.
    """
    try:
        row = storage.read_lane_state(engine, population)
    except Exception as exc:  # noqa: BLE001 — never raise out of a read
        logger.warning(
            "[disk-watchdog] lane-state read failed (%s: %s) — defaults",
            type(exc).__name__,
            exc,
        )
        return LaneState(population=population)
    if row is None:
        return LaneState(population=population)
    return LaneState(
        population=str(row.population),
        consecutive_noop_lanes=int(row.consecutive_noop_lanes or 0),
        last_lane_ref=str(row.last_lane_ref or ""),
        last_outcome=str(row.last_outcome or "unknown"),
        last_reclaimed_bytes=int(row.last_reclaimed_bytes or 0),
        next_auto_dispatch_at=str(row.next_auto_dispatch_at or ""),
        updated_at=str(row.updated_at or ""),
    )


def record_outcome(
    engine: object,
    population: str,
    lane_ref: str,
    outcome: str,
    reclaimed_bytes: int | None,
    *,
    noop_threshold_bytes: int,
    base_s: int,
    cap_s: int,
    min_spacing_s: int,
    now: datetime | None = None,
) -> LaneState:
    """Settle ONE lane's outcome into the state (idempotent per lane).

    ``outcome`` is the closed vocabulary (an unknown value is recorded
    as ``"unknown"`` — fail-closed toward backoff). A ``"productive"``
    claim that does not clear ``noop_threshold_bytes`` is DOWNGRADED to
    ``"no-op"``: productive is a measured fact, not a caller's mood.

    Idempotence: when the stored ``last_lane_ref`` already equals
    ``lane_ref`` the stored state is returned UNCHANGED (no write).
    """
    state = read_state(engine, population)
    if lane_ref and state.last_lane_ref == lane_ref:
        return state

    now_dt = _now_dt(now)
    stamp = now_dt.isoformat()
    normalized = outcome if outcome in OUTCOMES else "unknown"
    reclaimed = int(reclaimed_bytes or 0)
    if normalized == "productive" and reclaimed < int(noop_threshold_bytes):
        # A productive claim must clear the threshold (the measured fact
        # wins over the label).
        normalized = "no-op"

    if normalized == "productive":
        streak = 0
        deadline = now_dt + timedelta(seconds=int(min_spacing_s))
    else:
        streak = int(state.consecutive_noop_lanes) + 1
        # min(base * 2**(n-1), cap); the exponent is bounded because the
        # cap (<= 86400 by config bounds) dominates long before 2**32.
        raw = int(base_s) * (2 ** min(streak - 1, 32))
        deadline = now_dt + timedelta(seconds=min(raw, int(cap_s)))

    new_state = LaneState(
        population=population,
        consecutive_noop_lanes=streak,
        last_lane_ref=str(lane_ref),
        last_outcome=normalized,
        last_reclaimed_bytes=reclaimed,
        next_auto_dispatch_at=deadline.isoformat(),
        updated_at=stamp,
    )
    try:
        from daemon.models.disk_watchdog import DiskWatchdogLaneState

        storage.write_lane_state(
            engine,
            DiskWatchdogLaneState(
                population=new_state.population,
                consecutive_noop_lanes=new_state.consecutive_noop_lanes,
                last_lane_ref=new_state.last_lane_ref,
                last_outcome=new_state.last_outcome,
                last_reclaimed_bytes=new_state.last_reclaimed_bytes,
                next_auto_dispatch_at=new_state.next_auto_dispatch_at,
                updated_at=new_state.updated_at,
            ),
        )
    except Exception as exc:  # noqa: BLE001 — the settle is best effort:
        # a write failure must not kill the service tick; the deadline
        # simply does not advance (rule 6 / rule 3 still govern).
        logger.warning(
            "[disk-watchdog] lane-state write failed (%s: %s) — state "
            "not persisted",
            type(exc).__name__,
            exc,
        )
    return new_state


# ── reclaimed-bytes extraction (the tolerant parser) ─────────────────────

#: A fenced block (```` ```json … ``` ```` or a bare fence).
_FENCE_RE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\r?\n?(.*?)```", re.DOTALL)
#: The bytes key, JSON (``"bytes_reclaimed": 123``) or prose (``= 123``).
_BYTES_RE = re.compile(r"bytes_reclaimed[\"']?\s*[:=]\s*(\d+)")
#: Deleted bytes (the credited figure): a real delete frees space.
_BYTES_DELETED_RE = re.compile(r"bytes_deleted[\"']?\s*[:=]\s*(\d+)")
#: Archived bytes (NEVER credited): a same-filesystem move frees zero bytes.
_BYTES_ARCHIVED_RE = re.compile(r"bytes_archived[\"']?\s*[:=]\s*(\d+)")
#: The actions key as a bracketed list in prose.
_ACTIONS_LIST_RE = re.compile(
    r"actions_taken[\"']?\s*[:=]\s*\[([^\]]*)\]", re.DOTALL
)
#: A quoted string inside an actions list.
_QUOTED_RE = re.compile(r"[\"']([^\"']*)[\"']")


def _try_json(text: str):
    """``json.loads`` or None (never raises)."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _find_bytes(obj) -> int | None:
    """The first ``bytes_reclaimed`` integer anywhere in a JSON value."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "bytes_reclaimed":
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        for value in obj.values():
            found = _find_bytes(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_bytes(item)
            if found is not None:
                return found
    return None


def _find_bytes_deleted(obj) -> int | None:
    """The first ``bytes_deleted`` integer anywhere in a JSON value."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "bytes_deleted":
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        for value in obj.values():
            found = _find_bytes_deleted(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_bytes_deleted(item)
            if found is not None:
                return found
    return None


def _find_bytes_archived(obj) -> int | None:
    """The first ``bytes_archived`` integer anywhere in a JSON value."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "bytes_archived":
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        for value in obj.values():
            found = _find_bytes_archived(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_bytes_archived(item)
            if found is not None:
                return found
    return None


def _credit_from_values(deleted, archived, reclaimed) -> int | None:
    """Apply the reclaim-credit rule to the three extracted figures.

    ``bytes_deleted`` wins (archived ignored); otherwise
    ``bytes_reclaimed - bytes_archived`` (floor 0) when both present;
    otherwise the legacy ``bytes_reclaimed`` figure; archived-only -> 0.
    """
    if deleted is not None:
        return int(deleted)
    if reclaimed is not None:
        if archived is not None:
            return max(0, int(reclaimed) - int(archived))
        return int(reclaimed)
    if archived is not None:
        return 0
    return None


def _find_actions(obj) -> list:
    """The first ``actions_taken`` list anywhere in a JSON value."""
    if isinstance(obj, dict):
        value = obj.get("actions_taken")
        if isinstance(value, list):
            return list(value)
        if value is not None:
            return [value]
        for item in obj.values():
            found = _find_actions(item)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_actions(item)
            if found:
                return found
    return []


def _actions_from_text(text: str) -> list:
    """Best-effort actions list from prose (``actions_taken: [...]``)."""
    match = _ACTIONS_LIST_RE.search(text or "")
    if not match:
        return []
    inner = match.group(1)
    quoted = _QUOTED_RE.findall(inner)
    if quoted:
        return [q for q in quoted if q]
    bare = [part.strip() for part in inner.split(",") if part.strip()]
    return bare


def _from_json_value(value) -> tuple[int | None, list]:
    """(credited bytes, actions) from a parsed JSON value, descending envelopes."""
    if isinstance(value, str):
        inner = _try_json(value)
        if inner is not None:
            return _from_json_value(inner)
        deleted_m = _BYTES_DELETED_RE.search(value)
        archived_m = _BYTES_ARCHIVED_RE.search(value)
        reclaimed_m = _BYTES_RE.search(value)
        if deleted_m or archived_m or reclaimed_m:
            deleted = int(deleted_m.group(1)) if deleted_m else None
            archived = int(archived_m.group(1)) if archived_m else None
            reclaimed = int(reclaimed_m.group(1)) if reclaimed_m else None
            credit = _credit_from_values(deleted, archived, reclaimed)
            return credit, _actions_from_text(value)
        return None, []
    if isinstance(value, dict):
        deleted = _find_bytes_deleted(value)
        archived = _find_bytes_archived(value)
        reclaimed = _find_bytes(value)
        credit = _credit_from_values(deleted, archived, reclaimed)
        actions = _find_actions(value)
        if credit is not None or actions:
            return credit, actions
        # The turn-result envelope: {"success":…, "content": "<agent text>"}.
        for key in ("content", "message", "result", "text", "output"):
            inner = value.get(key)
            if isinstance(inner, str):
                got = _from_json_value(inner)
                if got[0] is not None or got[1]:
                    return got
        for inner in value.values():
            if isinstance(inner, (dict, list)):
                got = _from_json_value(inner)
                if got[0] is not None:
                    return got
        return None, []
    if isinstance(value, list):
        for item in value:
            got = _from_json_value(item)
            if got[0] is not None:
                return got
    return None, []


def _json_object_spans(text: str, max_attempts: int = 50):
    """Yield balanced ``{…}`` substrings (string-aware), bounded."""
    attempts = 0
    for start, char in enumerate(text):
        if char != "{" or attempts >= max_attempts:
            continue
        attempts += 1
        depth = 0
        in_string = False
        escape = False
        for pos in range(start, len(text)):
            current = text[pos]
            if escape:
                escape = False
                continue
            if current == "\\" and in_string:
                escape = True
            elif current == '"':
                in_string = not in_string
            elif not in_string:
                if current == "{":
                    depth += 1
                elif current == "}":
                    depth -= 1
                    if depth == 0:
                        yield text[start : pos + 1]
                        break


def parse_reclaimed_bytes(content: object) -> tuple[int | None, list]:
    """Tolerantly extract ``(credited_bytes, actions_taken)``.

    The PD-4a block lives inside the agent's FREE TEXT (the turn's last
    assistant message), not in a structured column. Tiers, in order:

    1. ``json.loads(content)`` (the envelope shape
       ``{"success":true,"message_id":…,"content":"<agent text>"}`` is
       descended into; a JSON-encoded inner string is re-parsed);
    2. a fenced ```` ```json ```` block inside the text;
    3. the first embedded JSON object carrying the metrics block;
    4. a bare regex over ``bytes_deleted`` / ``bytes_archived`` /
       ``bytes_reclaimed``.

    Credit rule (PD-4a split): archived bytes are NOT reclaimed — a
    same-filesystem move frees zero bytes. ``bytes_deleted`` wins;
    ``bytes_reclaimed`` + ``bytes_archived`` credits their difference
    (floored at 0); a lone ``bytes_reclaimed`` (legacy, uncorroborated)
    credits that figure verbatim; ``bytes_archived`` alone credits 0.
    A report carrying only the legacy ``bytes_reclaimed`` key is
    uncorroborated — that residual is named in the release notes, not
    hidden.

    A miss returns ``(None, [])`` → the caller classifies no-op →
    backoff (fail-closed toward the anti-runaway deadline). Never raises.
    """
    text = content if isinstance(content, str) else ""
    if not text.strip():
        return None, []

    # Tier 1: the whole text is JSON (or the envelope carrying the text).
    parsed = _try_json(text)
    if parsed is not None:
        found, actions = _from_json_value(parsed)
        if found is not None or actions:
            return found, actions

    # Tier 2: a fenced block.
    for fence in _FENCE_RE.finditer(text):
        body = fence.group(1).strip()
        if not body:
            continue
        inner = _try_json(body)
        if inner is not None:
            found, actions = _from_json_value(inner)
            if found is not None:
                return found, actions
        # Prose credit in the fenced body (any of the three keys).
        d_m = _BYTES_DELETED_RE.search(body)
        a_m = _BYTES_ARCHIVED_RE.search(body)
        r_m = _BYTES_RE.search(body)
        if d_m or a_m or r_m:
            deleted = int(d_m.group(1)) if d_m else None
            archived = int(a_m.group(1)) if a_m else None
            reclaimed = int(r_m.group(1)) if r_m else None
            credit = _credit_from_values(deleted, archived, reclaimed)
            return credit, _actions_from_text(body)

    # Tier 3: the first embedded JSON object carrying the metrics block.
    for span in _json_object_spans(text):
        if (
            "bytes_reclaimed" not in span
            and "bytes_deleted" not in span
            and "bytes_archived" not in span
        ):
            continue
        inner = _try_json(span)
        if inner is None:
            continue
        found, actions = _from_json_value(inner)
        if found is not None:
            return found, actions

    # Tier 4: the bare regex.
    d_m = _BYTES_DELETED_RE.search(text)
    a_m = _BYTES_ARCHIVED_RE.search(text)
    r_m = _BYTES_RE.search(text)
    if d_m or a_m or r_m:
        deleted = int(d_m.group(1)) if d_m else None
        archived = int(a_m.group(1)) if a_m else None
        reclaimed = int(r_m.group(1)) if r_m else None
        credit = _credit_from_values(deleted, archived, reclaimed)
        return credit, _actions_from_text(text)
    return None, []


def classify_outcome(
    reclaimed_bytes: int | None,
    actions_taken: list | None,
    *,
    noop_threshold_bytes: int,
) -> str:
    """``"productive"`` iff bytes clear the threshold AND a real action ran.

    Anything else is ``"no-op"`` (a missing block, a below-threshold
    reclaim, an empty action list, or the sentinel ``["none"]``).
    """
    actions = list(actions_taken or [])
    if reclaimed_bytes is None:
        return "no-op"
    if int(reclaimed_bytes) < int(noop_threshold_bytes):
        return "no-op"
    if not actions or actions == ["none"]:
        return "no-op"
    return "productive"


def effective_deadline(state: LaneState) -> tuple[str, str]:
    """``(backoff_until_iso, min_spacing_until_iso)`` from the state.

    A productive lane carries only the min-spacing deadline; every other
    outcome carries only the backoff deadline.
    """
    deadline = state.next_auto_dispatch_at or ""
    if state.last_outcome == "productive":
        return "", deadline
    return deadline, ""


def gate_reason(state: LaneState, now: datetime | None = None) -> str | None:
    """The anti-runaway refusal text, or None when the gate is open.

    Open when there is no deadline, the deadline passed, or the stamp is
    unparseable (the ``_backoff_reason`` posture: an unreadable deadline
    never bars forever). ``now`` is naive-UTC (tests inject it).
    """
    deadline = state.next_auto_dispatch_at or ""
    if not deadline:
        return None
    try:
        until = datetime.fromisoformat(str(deadline))
    except (TypeError, ValueError):
        return None
    if until.tzinfo:
        until = until.replace(tzinfo=None)
    if _now_dt(now) < until:
        return (
            "anti-runaway spacing: next automatic dispatch not before "
            f"{deadline} (consecutive no-op lanes: "
            f"{state.consecutive_noop_lanes})"
        )
    return None
