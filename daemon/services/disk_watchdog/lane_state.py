"""``disk_watchdog.lane_state`` — the anti-runaway lane state machine (R2).

ONE row per population in ``disk_watchdog_lane_state`` (the SQLModel
``DiskWatchdogLaneState`` in ``daemon/models/disk_watchdog.py``) carries
what the last settled lane did and when the next AUTOMATIC dispatch is
allowed:

* a PRODUCTIVE lane (a MEASURED reclaim — a byte figure above zero AND
  a real action taken) resets the streak and sets the MIN SPACING
  deadline (``now + min_spacing_s``, 15 min default) — reclaim worked,
  give the disk room to breathe;
* a NO-OP / FAILED / UNKNOWN lane increments the streak and DOUBLES the
  backoff deadline (``min(base * 2**(n-1), cap)``: 1 h, 2 h, 4 h, 8 h →
  capped at 6 h) — a lane that reclaims nothing must not re-dispatch
  every tick.

THE KIND-OF-THING RULE (v0.33.21). The brake's definition of "nothing
happened" must be the SAME KIND OF THING as what the brake measures.
The brake measures RECLAIMED BYTES and REAL ACTIONS, so the void is
defined in the same currency: a lane is a void only when it reclaimed
NOTHING (no byte figure at all, or zero bytes) or when no real action
ran. A lane that reclaimed a real but SUB-1 GiB figure is PRODUCTIVE —
it freed space and removed paths.

THE OLD RULE (removed). A lane was a void whenever its reclaim sat
below ``noop_threshold_bytes`` (1 GiB). The measured lane (2,010 paths,
657,358,848 B gross, 41,964 inodes) was booked ``no-op`` with
``last_reclaimed_bytes=0`` under it: the void streak grew 3 → 4, the
consecutive-void cap engaged, and the house's only automated reclaim
lever locked ITSELF out for five hours over a lane that WORKED. A byte
floor is not a measure of "did anything happen". The knob survives as a
READABLE setting (``noop_threshold_bytes`` — its name, its managed key
and its default are read by files outside this package); its ROLE
changed: it is NO LONGER the productivity gate, it is inert for
classification.

THE HOUSE ACTIVITY VOCABULARY (the S1-S6 alignment). The settle and the
reclaim-side instrument (``scripts/maintenance/worktree_retire.py``)
must mean the SAME thing by "productive". The instrument's RETIRE
reasons are written from four activity tokens — ``merged-into-latest``,
``porcelain-empty``, ``pushed`` and ``abandoned`` (aged out: 7 d; a
5-7 d tree is REPORT-only, a <5 d tree is BLOCKED) — and the classifier
RECOGNISES them as real actions (:data:`HOUSE_ACTIVITY_TOKENS`,
:func:`is_house_activity`). The recognition is an ALIGNMENT, NOT a
narrowing: any OTHER real action id is still a real action, so a lane
that removed 2,010 paths under an id this module has never seen cannot
book a void again and re-engage the cap.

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
the productivity gate, so the split keys must be reported for the
credit to be trustworthy.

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
#: ``"self-check-stop"`` (M2) is a NON-PRODUCTIVE outcome: a lane that
#: hard-stopped at its own STEP-0 self-check (0 B, before the census —
#: ``stale_delivery`` / ``no_rm_batch``) grew the streak AND armed the
#: exponential deadline, exactly like a no-op lane; it additionally
#: RELEASES the lane's rule-6 anchor (the void lives in the service).
OUTCOMES: tuple[str, ...] = (
    "productive",
    "no-op",
    "failed",
    "unknown",
    "self-check-stop",
    "removed-nothing",
)

#: The sentinel the lane reports when it ran NOTHING (``actions_taken``
#: is "idempotent action ids or ``none``" — the lane skill's own
#: grammar, ``agents/maintenancer/skills-template/lane-disk-sweep.md``).
NO_ACTION_SENTINEL = "none"

#: THE HOUSE ACTIVITY VOCABULARY (v0.33.21 — the S1-S6 alignment).
#:
#: The reclaim-side instrument (``scripts/maintenance/worktree_retire.py``)
#: writes its RETIRE reasons from exactly four activity tokens — the
#: settle and the S1-S6 instrument must mean the SAME thing by
#: "productive", so the vocabulary is named HERE and recognised by the
#: classifier:
#:
#: * ``merged-into-latest`` — the tree's HEAD is an ancestor of latest
#:   (the RETIRE reason lists of ``worktree_retire.py`` — rule (a)
#:   MERGED+PUSHED, and the base-class variant);
#: * ``porcelain-empty`` — the tree is clean (same reason lists);
#: * ``pushed`` — the branch is PUSHED, never assumed (same reasons);
#: * ``abandoned`` — the tree is abandoned AND aged out (rule (b)): the
#:   window constants are ``worktree_retire.ABANDONED_DAYS`` (7.0) and
#:   ``worktree_retire.REPORT_WINDOW_DAYS`` (5.0) — a 5-7 d tree is
#:   REPORT-only, a <5 d tree is BLOCKED. The instrument writes the age
#:   INTO the token (``abandoned(age=8.3d>=7d)``), so the bare prefix
#:   is the token.
#:
#: This is an ALIGNMENT, NOT a narrowing: the classifier accepts ANY
#: other real action id too (see :func:`classify_action_list`).
HOUSE_ACTIVITY_TOKENS: tuple[str, ...] = (
    "merged-into-latest",
    "porcelain-empty",
    "pushed",
    "abandoned",
)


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
    claim is recorded AS CLAIMED: the classifier
    (:func:`classify_outcome`) is the measured-fact gate — it demands a
    byte figure above zero AND a real action — so the settle does NOT
    second-guess the label with a byte floor.

    The old DOWNGRADE (a ``"productive"`` claim below
    ``noop_threshold_bytes`` became ``"no-op"``) is GONE (v0.33.21): it
    grew the streak over a lane that really reclaimed space, and the
    streak is exactly what the consecutive-void cap reads — a working
    lane could lock the house's only automated reclaim lever out.

    ``noop_threshold_bytes`` is RETAINED in the signature (the managed
    key is read by files outside this package and every call site
    passes it) but it is INERT here: the productivity gate is the
    MEASURED reclaim, never a byte floor.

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
    # The knob is retained for call compatibility only — it no longer
    # gates anything here (see the docstring).
    _ = noop_threshold_bytes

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


def is_house_activity(action: object) -> bool:
    """Is this action one of the S1-S6 ACTIVITY tokens?

    The house vocabulary (:data:`HOUSE_ACTIVITY_TOKENS`) is the
    reclaim-side instrument's own — a lane that closed or removed a tree
    under one of those ids means the same thing to the settle and to
    the instrument. The instrument writes the age INTO the abandoned
    token (``abandoned(age=8.3d>=7d)``), so the bare prefix counts.

    Never raises; a non-string action is compared by its text form.
    """
    token = str(action if action is not None else "").strip()
    if not token:
        return False
    if token in HOUSE_ACTIVITY_TOKENS:
        return True
    return any(
        token.startswith(f"{known}(") for known in HOUSE_ACTIVITY_TOKENS
    )


def classify_action_list(actions: list | None) -> str:
    """``"house"`` | ``"other"`` | ``"none"`` — what the action list proves.

    * ``"house"`` — the list carries at least one S1-S6 activity token
      (the reclaim-side instrument's vocabulary — the settle and the
      instrument mean the SAME thing by "productive");
    * ``"other"`` — a real but UNKNOWN action id. The PERMISSIVE case:
      the lane's own action ids are idempotent ids of its own choosing
      (``agents/maintenancer/skills-template/lane-disk-sweep.md``), so a
      lane that removed 2,010 paths under an id this module has never
      seen must NOT book a void — narrowing the rule to the four house
      tokens would re-break the cure and re-engage the void cap;
    * ``"none"`` — no action at all, or the ``["none"]`` sentinel (the
      lane ran nothing).
    """
    items = list(actions or [])
    if not items:
        return "none"
    if items == [NO_ACTION_SENTINEL]:
        return "none"
    if any(is_house_activity(item) for item in items):
        return "house"
    return "other"


def classify_outcome(
    reclaimed_bytes: int | None,
    actions_taken: list | None,
    *,
    noop_threshold_bytes: int,
) -> str:
    """``"productive"`` iff the lane ACTUALLY reclaimed something.

    THE KIND-OF-THING RULE (v0.33.21): the brake's definition of
    "nothing happened" must be the SAME KIND OF THING as what it
    measures. The brake measures RECLAIMED BYTES and REAL ACTIONS, so
    the void is defined in the same currency:

    * PRODUCTIVE — a byte figure is PRESENT, the figure is above ZERO,
      AND a real action ran. A real but SUB-1 GiB reclaim IS
      productive: the lane freed space and removed paths;
    * ``"no-op"`` (the void) — the lane reclaimed NOTHING (no byte
      figure at all, or zero bytes), or it ran no real action.

    The real action is judged by :func:`classify_action_list`: the S1-S6
    house activity vocabulary is RECOGNISED (the settle and the
    reclaim-side instrument mean the same thing by "productive"), and
    the rule stays PERMISSIVE — any other real action id counts too, so
    a lane that removed 2,010 paths under its own action id cannot book
    a void again.

    The old rule called every sub-``noop_threshold_bytes`` reclaim a
    void; the measured lane that removed 2,010 paths and 657,358,848 B
    was booked ``no-op`` that way, grew the consecutive-void streak and
    engaged the cap — the house's only automated reclaim lever locked
    itself out over a lane that WORKED.

    ``noop_threshold_bytes`` is RETAINED (the managed key, its name and
    its default are read by files outside this package) but it is INERT
    here: the byte floor is NO LONGER the productivity gate.
    """
    # The knob is retained for call compatibility only — it no longer
    # gates anything here (see the docstring).
    _ = noop_threshold_bytes
    if reclaimed_bytes is None:
        return "no-op"
    if int(reclaimed_bytes) <= 0:
        return "no-op"
    if classify_action_list(actions_taken) == "none":
        return "no-op"
    return "productive"


# ── the PD-4a STEP-0 self-check-stop classifier (M2) ─────────────────────

#: The self-check-stop kinds — the lane's own canonical summary prefixes
#: (``agents/maintenancer/skills-template/lane-disk-sweep.md``: a body
#: missing a protection marker fails CLOSED with
#: ``stale_delivery: missing <markers>; loaded version=<v> sha256=<sha>``;
#: a lane that ran no rm batch reports ``no_rm_batch``).
SELF_CHECK_STOP_KINDS: tuple[str, ...] = ("stale_delivery", "no_rm_batch")

#: The stale_delivery summary prefix (the colon is part of the form).
_STALE_DELIVERY_PREFIX = "stale_delivery:"
#: The no_rm_batch summary prefix (bare token).
_NO_RM_BATCH_PREFIX = "no_rm_batch"

#: The PD-4a ``status`` key carrying ``failed`` (JSON or prose shape).
_STATUS_FAILED_RE = re.compile(r"status[\"']?\s*[:=]\s*[\"']?failed\b")

#: The PD-4a ``summary`` key (JSON or prose shape) — the value runs to
#: the end of the line (the summary is a ONE-line summary by schema).
_SUMMARY_RE = re.compile(r"summary[\"']?\s*[:=]\s*(.*)")

#: The ``missing <marker list>`` segment — up to the loaded-version tail
#: (``; loaded version=…``) or the end of the line.
_MISSING_RE = re.compile(r"missing\s+(.+?)(?:;\s*loaded\b|$)")

#: The loaded body's identity tail: ``loaded version=<v>`` / ``sha256=<sha>``.
_LOADED_VERSION_RE = re.compile(r"loaded\s+version\s*=\s*([^\s;,]+)")
_SHA256_RE = re.compile(r"sha256\s*=\s*([0-9a-fA-F]{6,64})")

#: A quoted/backticked segment wrapper to strip from parsed markers.
_WRAPPER_CHARS = "\"'` "


@dataclass(frozen=True)
class SelfCheckStop:
    """The PD-4a STEP-0 self-check-stop signature (M2).

    ONE frozen value describing WHY the lane released its rule-6 anchor:
    ``kind`` is the summary token (``stale_delivery`` | ``no_rm_batch``),
    ``missing_markers`` the protection-marker list the lane named (empty
    when absent/unparseable), and ``loaded_version`` / ``loaded_sha256``
    the loaded body's identity when the summary carried it.
    """

    kind: str
    missing_markers: tuple[str, ...] = ()
    loaded_version: str = ""
    loaded_sha256: str = ""


@dataclass(frozen=True)
class RemovedNothing:
    """The typed "removed-nothing" outcome (FIX-1b)."""

    per_tree: tuple[str, ...] = ()


def _strip_wrappers(text: str) -> str:
    """Trim quotes/backticks/whitespace off a parsed segment."""
    return (text or "").strip(_WRAPPER_CHARS)


def _summary_kind(summary: str) -> str | None:
    """The self-check-stop kind a summary begins with (or None).

    Exact lowercase prefixes — a false positive here would VOID the
    anchor of a lane that did real work, so the signature is STRICT.
    """
    stripped = _strip_wrappers(summary)
    if stripped.startswith(_STALE_DELIVERY_PREFIX):
        return "stale_delivery"
    if stripped.startswith(_NO_RM_BATCH_PREFIX):
        return "no_rm_batch"
    return None


def _markers_from_summary(summary: str) -> tuple[str, ...]:
    """The missing-marker list a ``stale_delivery:`` summary named.

    The canonical form is ``stale_delivery: missing <marker list>;
    loaded version=…``; the marker separator is the lane's own choice,
    so the segment splits on comma AND semicolon, dropping empties and
    any ``loaded …`` / ``sha256=…`` tail fragment. Never raises.
    """
    match = _MISSING_RE.search(summary or "")
    if not match:
        return ()
    raw = match.group(1)
    markers: list[str] = []
    for part in re.split(r"[;,]", raw):
        part = _strip_wrappers(part)
        if not part:
            continue
        if re.match(r"^(loaded|sha256)\b", part):
            continue
        markers.append(part)
    return tuple(markers)


def _identity_from_summary(summary: str) -> tuple[str, str]:
    """``(loaded_version, loaded_sha256)`` from a summary (or ('',''))."""
    version = ""
    sha = ""
    match = _LOADED_VERSION_RE.search(summary or "")
    if match:
        version = match.group(1)
    match = _SHA256_RE.search(summary or "")
    if match:
        sha = match.group(1)
    return version, sha


def _status_failed_in_value(value) -> bool:
    """Is a parsed JSON ``status`` key set to ``failed``?"""
    if isinstance(value, dict):
        status = value.get("status")
        return isinstance(status, str) and status.strip().lower() == "failed"
    return False


def _regex_signals(text: str):
    """The prose-tier signals: (status_failed, summaries, credit, actions).

    The SAME tolerant grammar as :func:`parse_reclaimed_bytes` reads the
    bytes and the actions; the status and the summary are read with the
    key regexes above. Never raises.
    """
    summaries: list[str] = []
    for match in _SUMMARY_RE.finditer(text):
        summaries.append(match.group(1))
    status_failed = _STATUS_FAILED_RE.search(text) is not None
    deleted_m = _BYTES_DELETED_RE.search(text)
    archived_m = _BYTES_ARCHIVED_RE.search(text)
    reclaimed_m = _BYTES_RE.search(text)
    credit = None
    if deleted_m or archived_m or reclaimed_m:
        deleted = int(deleted_m.group(1)) if deleted_m else None
        archived = int(archived_m.group(1)) if archived_m else None
        reclaimed = int(reclaimed_m.group(1)) if reclaimed_m else None
        credit = _credit_from_values(deleted, archived, reclaimed)
    actions = _actions_from_text(text)
    return status_failed, summaries, credit, actions


def _json_signals(value):
    """Walk a parsed JSON value for the self-check-stop signals.

    Descends envelopes (``content`` / ``message`` / ``result`` / ``text``
    / ``output`` string values re-parsed as JSON or regex-scanned) the
    way :func:`_from_json_value` does. Returns ``(status_failed,
    summaries, credit, actions)``. Never raises.
    """
    status_failed = False
    summaries: list[str] = []
    credit: int | None = None
    actions: list = []
    if isinstance(value, str):
        inner = _try_json(value)
        if inner is not None:
            return _json_signals(inner)
        got = _regex_signals(value)
        return got
    if isinstance(value, dict):
        status_failed = _status_failed_in_value(value)
        summary = value.get("summary")
        if isinstance(summary, str):
            summaries.append(summary)
        deleted = _find_bytes_deleted(value)
        archived = _find_bytes_archived(value)
        reclaimed = _find_bytes(value)
        if deleted is not None or archived is not None or reclaimed is not None:
            credit = _credit_from_values(deleted, archived, reclaimed)
        actions = _find_actions(value)
        for key in ("content", "message", "result", "text", "output"):
            inner = value.get(key)
            if isinstance(inner, str):
                got = _json_signals(inner)
                status_failed = status_failed or got[0]
                summaries.extend(got[1])
                if credit is None:
                    credit = got[2]
                if not actions:
                    actions = got[3]
        for inner in value.values():
            if isinstance(inner, (dict, list)):
                got = _json_signals(inner)
                status_failed = status_failed or got[0]
                summaries.extend(got[1])
                if credit is None:
                    credit = got[2]
                if not actions:
                    actions = got[3]
        return status_failed, summaries, credit, actions
    if isinstance(value, list):
        for item in value:
            got = _json_signals(item)
            status_failed = status_failed or got[0]
            summaries.extend(got[1])
            if credit is None:
                credit = got[2]
            if not actions:
                actions = got[3]
        return status_failed, summaries, credit, actions
    return status_failed, summaries, credit, actions


def _build_stop(summaries, credit, actions) -> SelfCheckStop | None:
    """The SelfCheckStop when the signals agree, else None.

    The signature is a CONJUNCTION (never a disjunction): the block must
    say ``status: failed`` AND a summary beginning with one of the two
    canonical prefixes AND carry NO credited deleted bytes AND carry no
    real action (``none`` / absent / empty). A lane that deleted bytes
    can never match — a productive lane's anchor is never voided here.
    """
    if credit is not None and int(credit) > 0:
        return None
    if actions and list(actions) != ["none"]:
        return None
    for summary in summaries:
        kind = _summary_kind(summary)
        if kind is None:
            continue
        version, sha = _identity_from_summary(summary)
        return SelfCheckStop(
            kind=kind,
            missing_markers=_markers_from_summary(summary),
            loaded_version=version,
            loaded_sha256=sha,
        )
    return None


def classify_self_check_stop(content: object) -> SelfCheckStop | None:
    """Detect the lane's own PD-4a STEP-0 self-check-stop (M2).

    The lane hard-stopped BEFORE the census (no rm batch, no deletion)
    when its loaded skill body failed the delivery self-check: the
    canonical result block carries ``status: "failed"`` and a summary
    beginning ``stale_delivery:`` (missing protection markers) or
    ``no_rm_batch``, with ``bytes_reclaimed`` 0 (or absent) and
    ``actions_taken`` ``["none"]`` (or absent).

    The parser is TOLERANT — the same tiered grammar as
    :func:`parse_reclaimed_bytes` (the whole text as JSON, the fenced
    ```` ```json ```` block, embedded JSON objects, then the bare key
    regexes) — and NEVER raises: any surprise is ``None`` (the caller
    then classifies the lane as it always did).

    Returns :class:`SelfCheckStop` when the CONJUNCTIVE signature holds
    (failed status + canonical summary prefix + no credited deleted
    bytes + no real action) so a lane that deleted bytes can NEVER match;
    ``None`` otherwise — in particular for a plain no-op lane (0 B, no
    self-check block), which stays the existing ``"no-op"`` settle.
    """
    text = content if isinstance(content, str) else ""
    if not text.strip():
        return None
    try:
        # Tier 1: the whole text as JSON (envelopes descended).
        parsed = _try_json(text)
        if parsed is not None:
            status_failed, summaries, credit, actions = _json_signals(parsed)
            if status_failed:
                stop = _build_stop(summaries, credit, actions)
                if stop is not None:
                    return stop
        # Tier 2: fenced blocks (json or prose inside the fence).
        for fence in _FENCE_RE.finditer(text):
            body = fence.group(1).strip()
            if not body:
                continue
            inner = _try_json(body)
            if inner is not None:
                status_failed, summaries, credit, actions = _json_signals(
                    inner
                )
                if status_failed:
                    stop = _build_stop(summaries, credit, actions)
                    if stop is not None:
                        return stop
                    continue
            got = _regex_signals(body)
            if got[0]:
                stop = _build_stop(got[1], got[2], got[3])
                if stop is not None:
                    return stop
        # Tier 3: embedded JSON objects (string-aware spans).
        for span in _json_object_spans(text):
            inner = _try_json(span)
            if inner is None:
                continue
            status_failed, summaries, credit, actions = _json_signals(inner)
            if status_failed:
                stop = _build_stop(summaries, credit, actions)
                if stop is not None:
                    return stop
        # Tier 4: the bare regex over the whole text.
        got = _regex_signals(text)
        if got[0]:
            return _build_stop(got[1], got[2], got[3])
        return None
    except Exception:  # noqa: BLE001 — a detector NEVER raises
        return None


def classify_removed_nothing(content: object) -> "RemovedNothing | None":
    """Detect the lane's typed "removed-nothing" outcome (FIX-1b).

    A lane that RAN (it was not a STEP-0 self-check stop) but whose
    close gate removed NOTHING (every tree KEEP/REFUSE) carries a
    fenced PD-4a-style block naming the outcome token
    ``removed-nothing`` (plus the per-tree verdicts). This detector
    reads that token. It NEVER raises: any surprise is ``None``.

    Returns :class:`RemovedNothing` when the token is present, else
    ``None`` — in particular for a plain no-op lane (0 B, no typed
    block) and for a productive lane (real removal).
    """
    text = content if isinstance(content, str) else ""
    if not text.strip():
        return None
    low = text.lower()
    if "removed-nothing" not in low and "removed_nothing" not in low and "removed nothing" not in low:
        return None
    # Guard: a lane that actually deleted bytes is never "removed-nothing".
    try:
        reclaimed, _actions = parse_reclaimed_bytes(text)
    except Exception:  # noqa: BLE001
        reclaimed = None
    if reclaimed is not None and int(reclaimed or 0) > 0:
        return None
    return RemovedNothing()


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
