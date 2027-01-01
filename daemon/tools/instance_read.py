"""Instance READ tools — the ``instance_read`` privileged category (5 tools).

The five tools answer the questions the maintenancer could not answer
before this category existed: *what is in the fleet*, *what is this one
instance doing*, *what looks wedged*, and *how much capacity is left*.

Five tools
----------
``instance_list``            — fleet census (cheap rows, SQL-side filters)
``instance_get``             — deep detail for ONE instance (hydration)
``instance_health``          — wedge report (seven reporting predicates)
``fleet_capacity_summary``   — "how's the nest?" (counts, queue, pool, DLQ)
``instance_fleet_summary``   — ALIAS of ``fleet_capacity_summary`` (F1)

CENSUS AND DETAIL ARE COMPLEMENTARY, NOT NESTED
------------------------------------------------
A census over 200 rows must NOT hydrate the task-table join
(``current_task``) or the checkpoint read (``last_messages``) per row —
those are paid for ONCE, in ``instance_get``. The split is structural,
not a convenience.

THE FIELD MODEL IS ORTHOGONAL — NO NEW VOCABULARY (D-19)
----------------------------------------------------------
Four things are reported, and they are deliberately NOT collapsed into
one derived enum:

1. ``status``  — the instance's OWN 10-value domain, and the ONLY
   server-side filter (applied in SQL, never as a post-page Python
   filter — a Python-side status filter past one page silently returns
   an arbitrary pinned-ordered subset).
2. ``liveness`` — the canonical vocabulary, derived from
   ``_STATUS_CANONICAL_MAP`` (``daemon/services/work_status.py`` — "the
   single source of truth — no parallel vocabulary set is maintained").
   It is a RETURNED FIELD, never a filter.
3. ``stale`` / ``idle_seconds`` — the TIME axis, reported SEPARATELY.
   Never folded into the liveness enum.
4. ``pause_marker`` — reported alongside, so a ``paused`` row reads as
   "deliberately parked, 4h idle", not "stalled".

A caller that wants the old ``alive``/``stalled`` can compute it in one
line from ``status`` + ``stale``.

THE PARK/WEDGE DISTINCTION IS THE POINT
----------------------------------------
A deliberately parked instance (paused + the deliberate-pause
tombstone) has a FROZEN ``last_activity_at``, so past the staleness
threshold it is byte-identical to a genuinely wedged one under any
liveness derivation. The park marker exists precisely to keep the two
apart — the liveness value does NOT change with staleness.

Access posture — TWO layers, BOTH required
------------------------------------------
1. The ``instance_read`` category is PRIVILEGED, so it never joins the
   empty-allow default-grant universe.
2. A privileged category alone is NOT sufficient — a **literal tool
   name** in an allow list bypasses the category gate entirely. So
   every tool body ALSO calls the one shared module-level helper
   :func:`_is_instance_read_authorized`.

Both gates are required; neither substitutes for the other.

Tools NEVER raise — every failure returns a typed refusal string. The
audit ledger belongs to the ACT category only: a read has no side
effect and writes NO audit row.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ..chunking import chunked
from ..constants import INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT
from ..repositories.instance.models import InstanceStatus
from ..services.work_status import _STATUS_CANONICAL_MAP
from ._tool_registry import register_tool_category

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Instance Read"
CATEGORY_DOC = """
Read-only views over the instance fleet — the fleet census, one
instance's deep detail, the wedge report, and the capacity summary.

Tools in this category:
- ``instance_list``           — fleet census (one cheap row per instance)
- ``instance_get``            — deep detail for ONE instance
- ``instance_health``         — wedge report (seven detector classes)
- ``fleet_capacity_summary``  — counts, queue depth, worker pool, DLQ
- ``instance_fleet_summary``  — alias of fleet_capacity_summary

These tools READ. They never change anything, never write an audit
row, and never trigger a repair. They stay available even when the
matching act surface is switched off — you diagnose with the reads and
act only when the act surface is enabled.

The census is CHEAP by design: one row per instance, no task-table
join, no checkpoint read. ``instance_get`` is the expensive one — it
pays for the hydration of exactly ONE instance.

Filter the census by ``status`` (the instance's own status value).
Everything else you can filter on — staleness, agent, parent — is a
field on the returned rows.

``instance_health`` NEVER repairs anything. It reports what looks
sick so you can decide; the acts are separate tools.

MEASURES — read them for what they count (F5): `dlq_depth` is the row
count of the legacy `dead_letter_items` SNAPSHOT table (DLQ-service
writes only, retention-pruned); `dead_jobs_total` is the canonical
count of `job_queue_items` in the terminal `dead` admission state. A
dead job can exist with NO snapshot row, so `dlq_depth <=
dead_jobs_total` is expected — `dlq_depth = 0` with
`dead_jobs_total > 0` is NOT an error.
"""

#: The agents allowed to READ the instance fleet. The privileged
#: category gates VISIBILITY; this set gates AUTHORITY. Both are
#: required (a literal-tool-name allow entry bypasses the category
#: gate). user directive 2026-11-14 (commission ari-instance-stop-grant):
#: D-13 single-owner population amended to {ari, maintenancer}; the audit
#: ledger, protected-target two-tier policy, provenance gates and the fleet
#: terminate budget are UNCHANGED and bind every holder.
INSTANCE_READ_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari", "maintenancer"})

#: The maximum number of census rows one call may return.
MAX_LIST_LIMIT = 200
#: The default census page size.
DEFAULT_LIST_LIMIT = 50
#: Valid ``order`` values for ``instance_list``.
INSTANCE_LIST_ORDERS: tuple[str, ...] = ("pinned", "activity")
#: The default ``instance_health`` threshold, in minutes.
DEFAULT_STALE_MINUTES = 30
#: The default staleness threshold, in seconds — DERIVED from the one
#: minute constant so the two tools can never disagree (L3 fix).
DEFAULT_STALE_SECONDS = DEFAULT_STALE_MINUTES * 60

#: The minimum age (seconds) of a NEVER-ACTIVATED instance before the
#: husk detector reports it (nest-ops shakedown F3, D-1). 24h — four
#: times the longest legitimate spawn→dispatch horizon in the tree and
#: twelve times the age of the youngest known production husk, so
#: fixture age jitter cannot flip a verdict.
#:
#: It is deliberately NOT derived from ``stale_minutes``: that argument
#: answers "a RUNNING instance with no activity for N minutes" (a
#: turn-in-flight judgement); this constant answers "this instance
#: never had a turn AT ALL" (an evidence judgement). It is deliberately
#: NOT a tool argument either — the threshold moves by editing this
#: constant, never by widening the tool schema.
DEFAULT_HUSK_MIN_AGE_SECONDS: int = 86_400
#: The SPAWN-STAMP WINDOW (seconds) — the maximum distance between an
#: instance's ``created_at`` and its ``last_activity_at`` for that
#: activity stamp to count as the SPAWN's own stamp rather than as
#: evidence that the instance has been active since it was created.
#:
#: WHY A WINDOW AT ALL (the 2026-11-23 spawn-stamp blind spot): the
#: spawn/enqueue transaction stamps ``last_activity_at`` itself, so a
#: row that was SPAWNED but never DISPATCHED can carry a NON-NULL
#: ``last_activity_at`` (measured live: ``created_at`` +
#: 50.393 ms). The old ``last_activity_at IS NULL`` conjunct could not
#: see those rows — the detector was blind to a spawn that never
#: dispatched (measured: 1 such row, ``716908e7-b740-431f-9152-
#: 0e90ab64d9b0``, was alive in the fleet and unflagged).
#:
#: WHY 60 (the measured basis): across the LIVE fleet (5 637
#: instances, ``ensemble_prod``, 2026-11-23) every instance that was
#: never executed AND carries no evidence row has its stamp within
#: **0.043 s … 0.289 s** of its creation (32 rows; median 0.066 s).
#: 60 s is a ~208x margin over that maximum — jitter-proof.
#:
#: It is ALSO ~3x the p05 (20.835 s) of the LATER-DISPATCHED cohort
#: (4 498 instances carrying a task / message_queue / job_queue_items
#: row; min 0.026 s, p05 20.835 s, median 57.927 s, 2 325 of them
#: within 0 … 60 s). So the window is NOT an order of magnitude
#: below that cohort — it sits just above its p05, and it does not
#: separate the two classes on its own.
#:
#: NECESSARY BUT NOT SUFFICIENT — READ THIS BEFORE RELYING ON IT:
#: the window does NOT discriminate "never executed" from "executed
#: and dispatched at spawn". The SEPARATE conjunct that protects
#: against the later-dispatched class is the EVIDENCE legs — E1 no
#: task rows, E2 no message_queue rows (both via the shared
#: ``never_dispatched_evidence_expr``), E3 no job_queue_items rows —
#: and BOTH must hold. Do not read the window as telling the two
#: classes apart.
#:
#: THE RESIDUAL — CLOSED by the E7 leg (this lane): an
#: EXECUTED-but-evidence-free NON-TERMINAL row is admissible in
#: principle by this window — ``la_delta <= 60 s``, non-terminal, no
#: task / message_queue / job_queue_items rows — once its checkpoints
#: have aged past the 168 h retention, so the 24 h age gate and the
#: 168 h retention leave a reachable band [168 h, infinity). The E7
#: leg (zero rows in the ``checkpoints`` table for the thread) now
#: excludes any such row that has ever executed a turn, because a
#: turn that ran leaves a checkpoint row. It is EMPTY today: of
#: 1 121 executed + evidence-free rows, 0 are non-terminal. It is
#: seeded by the 11 non-terminal later-dispatched instances at
#: ``la_delta <= 5 s``, whose evidence rows age out
#: (message_queue.cleanup_old after 24 h; task rows on completion) —
#: those rows carry checkpoint rows and are therefore excluded by E7.
#: Graceful degradation: where the ``checkpoints`` table is absent
#: (SQLite unit-test fixtures), E7 cannot be evaluated and the
#: detector degrades (nothing flagged) rather than silently passing.
#:
#: The window is a ONE-SHOT gate: an instance whose first activity
#: stamp lands outside it can never re-enter the class, because the
#: window is measured from ``created_at``, which never moves.
#:
#: It is deliberately NOT a tool argument — like the age threshold, it
#: moves by editing this constant, never by widening the tool schema.
SPAWN_STAMP_WINDOW_SECONDS: int = 60
#: The maximum number of checkpoint messages ``instance_get`` returns.
MAX_LAST_MESSAGES = 20

#: The fleet scan ceiling for ``instance_health`` and
#: ``fleet_capacity_summary`` (M8): past this many instances the
#: OLDEST rows are invisible to the scan — both payloads surface
#: ``scan_truncated`` so the blind spot is VISIBLE, never silent.
FLEET_SCAN_LIMIT = 1000

#: The number of offset windows ``instance_health`` may walk before it
#: gives up (F4b). ``FLEET_SCAN_LIMIT`` is the WINDOW SIZE; this is the
#: window COUNT, so one report covers at most
#: ``FLEET_SCAN_LIMIT * FLEET_SCAN_MAX_WINDOWS`` rows (20 000 at the
#: shipped constants). The cap exists so a huge fleet cannot turn one
#: tool call into an unbounded walk — and when it fires, the payload
#: says so (``scan_truncated`` + ``scan_stop_reason``).
FLEET_SCAN_MAX_WINDOWS = 20

#: The wall-clock budget (seconds) for the ``instance_health`` fleet
#: scan (D-20). Checked BEFORE each window; on exhaustion the walk
#: breaks with ``scan_truncated=True`` and
#: ``scan_stop_reason="time_budget"``. A 20-second tool call would eat
#: a sixth of the LLM read window — the budget converts an unbounded
#: cost into a loud bounded one.
FLEET_SCAN_TIME_BUDGET_SECONDS = 10

#: The metadata keys that ``instance_get`` is allowed to surface. The
#: raw metadata blob is NEVER returned — the existing
#: ``get_instance_info`` tool returns it verbatim, and that is a
#: genuine improvement this category makes.
_INSTANCE_GET_METADATA_KEYS: tuple[str, ...] = (
    "title",
    "model",
    "model_override",
    "llm_model",
    "source_type",
    "watchover_enabled",
    "question_paused",
    # The act tools write DOTTED marker keys (instance_ops.py:151-152);
    # the old dead top-level "instance_ops" entry never matched them
    # (M2 fix) — the maintenancer could not read back its own marker.
    "instance_ops.protect",
    "instance_ops.suspect",
)


def _is_instance_read_authorized(agent_id: str) -> bool:
    """Is this agent allowed to read the instance fleet?

    ONE shared helper, called by ALL FOUR tool bodies — the set lives
    in exactly one place and the four bodies share it (the
    ``daemon/tools/views_auth.py`` / ``daemon/tools/board_tools.py``
    precedent).

    Fail-closed: a blank or non-``str`` ``agent_id`` is NEVER
    authorized.
    """
    if not isinstance(agent_id, str) or not agent_id:
        return False
    return agent_id in INSTANCE_READ_AUTHORIZED_AGENTS


def _refusal(label: str, token: str, message: str) -> str:
    """The house refusal envelope.

    ``Error: {label} REFUSED — reason={token}: {message}`` — the same
    shape the act category uses, so one parser reads both.
    """
    return f"Error: {label} REFUSED — reason={token}: {message}"


def _error(msg: str) -> str:
    """House error envelope — tools never raise."""
    return f"ERROR: {msg}"


def _liveness_for(status: str) -> str:
    """Canonical liveness for an instance status.

    Derived from ``_STATUS_CANONICAL_MAP`` — the single source of
    truth. NO parallel vocabulary set is maintained here; a status the
    canonical map does not know renders as ``"unknown"`` rather than
    inventing a value.
    """
    if not isinstance(status, str):
        return "unknown"
    return _STATUS_CANONICAL_MAP.get(status, "unknown")


def _parse_iso(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp defensively — ``None`` on garbage."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _seconds_since(value: Any, *, now: datetime) -> int | None:
    """Seconds between ``now`` and an ISO timestamp (``None`` if absent)."""
    parsed = _parse_iso(value)
    if parsed is None:
        return None
    return max(0, int((now - parsed).total_seconds()))


def _redact_metadata(metadata: Any) -> dict[str, Any]:
    """The REDACTED safe subset of ``instances.metadata``.

    The raw blob is NEVER returned — it can carry prompt payloads,
    credentials-adjacent values and internal plumbing. Only the keys
    on the allow list survive, and only scalar/JSON-safe values.
    """
    if not isinstance(metadata, dict):
        return {}
    out: dict[str, Any] = {}
    for key in _INSTANCE_GET_METADATA_KEYS:
        if key not in metadata:
            continue
        value = metadata.get(key)
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            continue
        out[key] = value
    return out


def _pause_marker_of(metadata: Any) -> dict[str, Any] | None:
    """The pause-cause marker of an instance row, or ``None``.

    The marker lives in ``instances.metadata["question_paused"]``:
    ``{"pack_id":…, "paused_at":…}`` for a question pause and
    ``{"deliberate": True, "cleared_at": …}`` for a deliberate park.
    """
    if not isinstance(metadata, dict):
        return None
    marker = metadata.get("question_paused")
    return marker if isinstance(marker, dict) else None


def _question_pack_of(manager: Any, instance_id: str) -> Any:
    """The instance's pending question pack, or ``None``.

    A cheap RAM-dict lookup — question packs live in memory
    (``daemon/services/question_manager.py``), so this NEVER touches
    the database.
    """
    qm = getattr(manager, "_question_manager", None)
    if qm is None:
        return None
    try:
        return qm.get_question_pack(instance_id)
    except Exception:  # noqa: BLE001 — read-only probe
        return None


def _pending_counts_by_instance(manager: Any) -> dict[str, int]:
    """ONE grouped query: pending message counts per instance.

    A per-row queue-stat call would be two queries per census row; the
    census is bounded at 200 rows, so the grouped read is the shape
    that keeps the census cheap. Defensive: a failure returns ``{}``
    (the rows then report ``pending_count`` as 0).
    """
    engine = getattr(manager, "engine", None)
    if engine is None:
        return {}
    try:
        from sqlalchemy import text

        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT instance_id, COUNT(*) FROM message_queue "
                    "WHERE status IN ('pending', 'ready', 'processing', "
                    "'retrying') GROUP BY instance_id"
                )
            ).all()
        return {str(r[0]): int(r[1]) for r in rows if r[0]}
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: pending-count read failed: %s", exc)
        return {}


def _live_heartbeats_by_instance(
    manager: Any, instance_ids: list[str]
) -> dict[str, Any]:
    """ONE grouped query over the page's live heartbeats (fail-open).

    Delegates to ``repo.max_live_heartbeat_by_instance``. Returns ``{}``
    on any failure (including a missing repository or a non-dict result)
    so fake managers in existing tests keep passing.
    """
    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        return {}
    try:
        result = repo.max_live_heartbeat_by_instance(list(instance_ids))
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: live-heartbeat read failed: %s", exc)
        return {}
    if not isinstance(result, dict):
        logger.debug("instance_read: live-heartbeat result not a dict: %r", result)
        return {}
    return result


def _lineage_max_activity(manager: Any, instance_id: str) -> str | None:
    """MAX(last_activity_at) across the instance's PERMANENT lineage.

    R4 (hard): ``last_activity_at`` FREEZES on a ``waiting_children``
    parent while a descendant streams mid-LLM, so a per-row staleness
    check false-positives on every live parent. The aggregate uses the
    existing primitive
    (``repo.get_max_last_activity_in_instances``) over the permanent
    lineage (``repo.get_tree_ids_permanent``) — the tree's semantics are
    already settled there and are NOT re-derived here.

    Returns the ISO timestamp of the aggregate, or ``None``.
    """
    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        return None
    try:
        tree_ids = repo.get_tree_ids_permanent(instance_id)
        if not tree_ids:
            tree_ids = [instance_id]
        stamp = repo.get_max_last_activity_in_instances(tree_ids)
        if stamp is None:
            return None
        if isinstance(stamp, datetime):
            return stamp.isoformat()
        return str(stamp)
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug(
            "instance_read: lineage-max read failed for %s: %s", instance_id, exc
        )
        return None


def _supersession_read(manager: Any, instance_id: str) -> dict[str, Any]:
    """The D12 per-instance supersession block (plan §6.5.1) — DERIVED.

    NEVER persisted as a second source of truth:

    * ``chat_binding`` — the instance's CURRENT chat binding, derived
      from its ``instance_mappings`` row(s) (the R10 carrier). A C1
      self-alarm arm (``mapping_metadata['bound_to_caller']`` truthy on
      the ``(source_id, source_id)`` key shape — plan §5.2) is NOT a
      chat binding and is skipped.
    * ``superseded_by`` / ``superseded_at`` / ``supersession_status`` —
      from the DEDICATED ``instance_supersessions`` record
      (``successor_instance_id`` / ``settled_at`` / ``status``). The
      standing-duty SKIP writes NO dedicated row (§2.7 / U-22), so a
      live armed instance renders ``superseded_by=None`` — never a
      fabricated successor.
    * ``superseded_at`` never null when a record exists: a ``pending``
      row (settle not yet written) falls back to the row's
      ``created_at`` (the moment the fence took effect), and BOTH
      timestamps are surfaced so a caller can tell in-flight
      (``settled_at`` null) from done.
    * ``error`` status STILL fences (the record is orthogonal to the
      status machine) — it is reported, never hidden.

    NEVER raises: a read failure yields the all-null shape + a debug log
    (the house defensive posture, plan §6.5 — the same posture as the
    ``audit_pending`` read).
    """
    block: dict[str, Any] = {
        "chat_binding": None,
        "superseded_by": None,
        "superseded_at": None,
        "supersession_status": None,
        "record_created_at": None,
        "record_settled_at": None,
    }
    engine = getattr(manager, "engine", None) or getattr(manager, "_engine", None)
    if engine is None:
        return block
    try:
        from ..repositories.source.repository import SQLModelSourceRepository

        source_repo = SQLModelSourceRepository(engine)
        mappings = source_repo.list_instance_mappings_for_instance(instance_id)
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug(
            "instance_read: chat-binding read failed for %s: %s", instance_id, exc
        )
        mappings = []
    for mapping in mappings or []:
        metadata = getattr(mapping, "mapping_metadata", None) or {}
        source_id = getattr(mapping, "source_id", None)
        external_user_id = getattr(mapping, "external_user_id", None)
        if not source_id or not external_user_id:
            continue
        if metadata.get("bound_to_caller") and external_user_id == source_id:
            continue  # the C1 self-alarm arm — not a chat binding (§5.2)
        block["chat_binding"] = {
            "source_id": source_id,
            "external_user_id": external_user_id,
        }
        break
    try:
        from ..repositories.supersession.repository import (
            InstanceSupersessionRepository,
        )

        record = InstanceSupersessionRepository(engine).get_for_predecessor(
            predecessor_instance_id=instance_id
        )
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug(
            "instance_read: supersession record read failed for %s: %s",
            instance_id,
            exc,
        )
        return block
    if record is not None:
        created_at = getattr(record, "created_at", None)
        settled_at = getattr(record, "settled_at", None)
        block["superseded_by"] = getattr(record, "successor_instance_id", None)
        block["superseded_at"] = settled_at or created_at
        block["supersession_status"] = getattr(record, "status", None)
        block["record_created_at"] = created_at
        block["record_settled_at"] = settled_at
    return block

# ═════════════════════════════════════════════════════════════════════
# The ONE-TIME CLEANUP CENSUS (chat-bound instance lifecycle, D13 / §12)
# ═════════════════════════════════════════════════════════════════════

#: The census row cap for one health report — an honest truncation, never
#: a silent drop (the per-row read set is bounded so the fleet walk's
#: wall-clock budget is not spent on the census alone).
SUPERSESSION_CENSUS_MAX_ROWS = 100

#: The chat-origin source types the census treats as chat-created when an
#: instance carries no ``original_source`` stamp yet. Kept LOCAL (a pure
#: literal) so this module pulls no registry/tool import for a read.
_CENSUS_CHAT_SOURCE_TYPES: frozenset[str] = frozenset(
    {"discord", "telegram", "slack", "whatsapp"}
)

#: The five-class labels (§5.4). ADVISORY only — never a destructive input.
_CENSUS_CLASS_SUPERSEDED = "superseded"
_CENSUS_CLASS_CURRENT = "current"
_CENSUS_CLASS_STANDING_DUTY = "standing-duty"
_CENSUS_CLASS_LEGACY_ZOMBIE = "legacy-zombie"
_CENSUS_CLASS_UNKNOWN = "unknown"



def _census_arm_view(source_repo: Any, arm: dict[str, Any]) -> dict[str, Any]:
    """Enrich one classifier arm into the census's ``arms[]`` row (§12.4).

    The classifier returns ``source_id`` / ``status`` / ``liveness`` /
    ``live_reason`` / ``binding_key``; the census's own surface adds
    ``label`` / ``recurrence`` / ``next_run_at_utc`` / ``armed``. Every
    derived value is labelled derived; ``recurrence`` is DISPLAY only —
    it is NEVER used to infer "recurring" (§5.6.1 — a self-re-arming
    one-shot stores ``recurrence='once'``).
    """
    view: dict[str, Any] = {
        "source_id": arm.get("source_id"),
        "label": arm.get("source_id"),
        "recurrence": None,
        "next_run_at_utc": None,
        "armed": True,
        "status": arm.get("status"),
        "liveness": arm.get("liveness", "proxy"),
        "live_reason": arm.get("live_reason"),
    }
    try:
        from daemon.services.scheduling_service import is_armed, row_next_run

        row = (
            source_repo.get_source_config(arm.get("source_id"))
            if source_repo
            else None
        )
        if row is not None:
            config = dict(getattr(row, "config", None) or {})
            view["label"] = config.get("label") or arm.get("source_id")
            view["recurrence"] = config.get("recurrence")
            view["armed"] = bool(is_armed(row.enabled, row.status))
            _local, utc_iso, _warn = row_next_run(
                config,
                enabled=bool(getattr(row, "enabled", False)),
                status=getattr(row.status, "value", row.status),
            )
            view["next_run_at_utc"] = utc_iso
    except Exception as exc:  # noqa: BLE001 — an arm view is advisory detail
        logger.debug(
            "instance_read: census arm view failed for %s: %s",
            arm.get("source_id"),
            exc,
        )
    return view


def _build_supersession_census(
    manager: Any,
    candidates: list[dict[str, Any]],
    *,
    now: datetime,
) -> dict[str, Any]:
    """The ``supersession-census`` detector row (§12.4) — ADVISORY.

    ONE projection of the §5 five-class read surface, plus the owner-level
    ARMS view the agent-facing schedule listing cannot provide. Read-only:
    it issues SELECTs only and NEVER repairs anything (the acts are
    separate tools — ``instance_retire`` in the ``instance_ops`` module).
    The row's classification is ADVISORY (§12.5): no automatic release,
    no automatic supersede.

    The detector is reported ONLY for an ``ari`` caller (the body gate in
    ``instance_health``); every other caller's payload is byte-identical
    to the fleet wedge report.

    Args:
        manager: The ``InstanceManager`` (its engine + repositories).
        candidates: the chat-origin rows collected during the fleet walk
            (cheap field checks only — no per-row DB reads in the walk).
        now: the report's wall-clock instant (for ``idle_seconds``).

    Returns:
        One detector row: ``{detector, instances, count, disagreement_pin,
        advisory, note}``. ``instances`` rows carry the census's own
        per-row payload (``class`` / ``binding`` / ``arms`` / ``evidence``
        / ``advisory`` / ``eligible_act``).
    """
    # The canonical terminal set (READ-only: it decides whether a
    # superseded row is still ALIVE for the one-time cleanup case). The
    # census never redefines it — one source of truth.
    from ..constants import TERMINAL_INSTANCE_STATUSES as _terminal_reads

    terminal_statuses = {str(v) for v in _terminal_reads}

    engine = getattr(manager, "engine", None) or getattr(manager, "_engine", None)

    rows: list[dict[str, Any]] = []
    truncated = False
    degraded_reason: str | None = None

    if engine is None:
        degraded_reason = "classification unavailable: no daemon engine"

    source_repo = None
    if engine is not None:
        try:
            from daemon.repositories.source.repository import (
                SQLModelSourceRepository,
            )

            source_repo = SQLModelSourceRepository(engine)
        except Exception as exc:  # noqa: BLE001 — read-only probe
            degraded_reason = f"classification unavailable: {type(exc).__name__}"

    for info in candidates[:SUPERSESSION_CENSUS_MAX_ROWS]:
        if degraded_reason:
            break
        instance_id = info.get("instance_id") or ""
        if not instance_id:
            continue
        metadata = info.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        status = info.get("status")
        d12 = _supersession_read(manager, instance_id)
        binding = d12.get("chat_binding")
        superseded_by = d12.get("superseded_by")
        evidence = {
            "original_source": metadata.get("original_source"),
            "source_type": metadata.get("source_type"),
            "supersession_status": d12.get("supersession_status"),
            "superseded_by": superseded_by,
        }
        arms: list[dict[str, Any]] = []
        if superseded_by:
            census_class = _CENSUS_CLASS_SUPERSEDED
        elif binding:
            census_class = _CENSUS_CLASS_CURRENT
        else:
            # Non-current, no record: standing-duty vs legacy-zombie vs
            # unknown — the classifier never authorizes a release, so an
            # UNKNOWN result is reported as its own class (no eligible act).
            from daemon.services.supersession import classify_standing_duty

            classification = classify_standing_duty(
                instance_id, engine=engine, source_repo=source_repo
            )
            if classification.classification_unknown:
                census_class = _CENSUS_CLASS_UNKNOWN
            elif classification.standing_duty:
                census_class = _CENSUS_CLASS_STANDING_DUTY
                arms = [
                    _census_arm_view(source_repo, arm)
                    for arm in classification.arms
                ]
            else:
                census_class = _CENSUS_CLASS_LEGACY_ZOMBIE

        # ``eligible_act`` — which act, if any, the census would permit
        # (§12.7). Only a DEAD-STOP target qualifies: a legacy zombie, or
        # a superseded row that is somehow still ALIVE (the one-time
        # cleanup case). Current sessions are ``/new`` territory; husks
        # belong to the husk lane (D-15); standing duty / unknown are
        # never retirable.
        eligible_act = None
        if census_class == _CENSUS_CLASS_LEGACY_ZOMBIE:
            eligible_act = "instance_retire"
        elif (
            census_class == _CENSUS_CLASS_SUPERSEDED
            and status not in terminal_statuses
        ):
            eligible_act = "instance_retire"

        row = _flagged_row(
            info,
            idle_seconds=_seconds_since(info.get("last_activity_at"), now=now),
            detail=(
                f"class={census_class} (advisory); "
                f"binding={'yes' if binding else 'no'}; "
                f"arms={len(arms)}; eligible_act={eligible_act or 'none'}"
            ),
        )
        row.update(
            {
                "class": census_class,
                "binding": binding,
                "arms": arms,
                "evidence": evidence,
                "advisory": True,
                "eligible_act": eligible_act,
            }
        )
        rows.append(row)

    if len(candidates) > SUPERSESSION_CENSUS_MAX_ROWS:
        truncated = True

    if degraded_reason is not None:
        note = (
            f"{degraded_reason} — the census cannot classify; advisory only, "
            "NO act is authorised"
        )
    else:
        note = (
            "ADVISORY ONLY (plan §12.5): this census never repairs anything. "
            "Classes: current / superseded / standing-duty / legacy-zombie / "
            "unknown (husk is the never-dispatched-husk detector's — out of "
            "this census's target scope, D-15). The act is separate "
            "(instance_retire, ari-only, dry-run by default)."
        )
    detector_row: dict[str, Any] = {
        "detector": "supersession-census",
        "instances": rows,
        "count": len(rows),
        # NO observable classify-only counterpart: the census is the only
        # read surface for the pre-ship superseded class (§12.1) — an
        # honest gap, declared.
        "disagreement_pin": None,
        "advisory": True,
        "degraded": degraded_reason is not None,
    }
    if truncated:
        detector_row["truncated"] = True
        note += f" [truncated at {SUPERSESSION_CENSUS_MAX_ROWS} rows]"
    detector_row["note"] = note
    return detector_row


# ─────────────────────────────────────────────────────────────────────
# Internal plumbing shared by the tools
# ─────────────────────────────────────────────────────────────────────
async def _resolve_target_readonly(
    manager: Any, instance_id: str, *, repo: Any = None
) -> tuple[str, Any]:
    """Resolve an instance id WITHOUT hydrating the instance (F8).

    Repo-only exact match, then the existing fuzzy matcher — and it
    RETURNS THE FETCHED ROW so the caller does not pay a second
    ``repo.get``. It NEVER calls ``manager.get_instance``: that path's
    cold branch runs ``ensure_mcp_preloaded`` (per-server
    ``get_schemas_for_server`` — external discovery, uncached on empty)
    and ``_restore_instance`` (whose re-elevation WRITES
    ``agent_tag``/``agent_dir`` on the row).

    Behaviour parity with the write-path resolver it replaces — all
    four refusal texts are reproduced BYTE-FOR-BYTE from
    ``daemon/tools/instance.py::_resolve_instance_id``, and the loud
    WARNING on an exact-miss is kept (that failure is otherwise silent:
    the tool surface renders it as a ``ToolMessage``, never a log line).
    The shared helper itself is NOT touched — it is pinned by
    ``tests/unit/test_find_near_instance.py`` and remains the write
    path's resolver.

    Args:
        manager: The ``InstanceManager`` — only its repository and
            ``find_near_instance`` are touched.
        instance_id: The id to resolve (short form accepted).
        repo: The instance repository, when the caller already has it
            (avoids a second ``getattr``); resolved from the manager
            otherwise.

    Returns:
        ``(resolved_id, row)`` — the row is the fetched ``Instance``
        (never ``None`` on success, so the caller need not re-read).

    Raises:
        ValueError: when the id is empty, unknown, or ambiguous — the
            caller maps it to the ``instance-not-found`` refusal.
    """
    if repo is None:
        repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        raise RuntimeError("instance repository unavailable")

    if not instance_id:
        raise ValueError("ERROR: instance_id cannot be empty")

    # Exact match — repository read only. NO hydration, NO MCP, NO write.
    #
    # The read is a PostgreSQL round-trip (SQLAlchemy), so it runs off
    # the event loop via ``asyncio.to_thread`` — the module's own
    # convention (cf. the ``repo.get`` calls further down this file and
    # ``daemon/graph.py``).
    try:
        row = await asyncio.to_thread(repo.get, instance_id)
    except Exception:
        logger.exception("instance_get exact read failed")
        raise
    if row is not None:
        return instance_id, row

    # WARNING parity with the write-path resolver: this failure is
    # otherwise silent (the tool wrapper renders it as a ToolMessage,
    # not a log line), and a just-spawned-but-unresolvable instance is
    # exactly the ghost-creation signature operators look for.
    logger.warning(
        "instance resolution failed (exact repo lookup miss): "
        "instance_id=%s — not in the instances table; "
        "check for a failed spawn / cold-load None-read "
        "(ghost-child risk for spawning parents)",
        instance_id,
        extra={"unresolved_instance_id": instance_id},
    )

    # Fuzzy match — ``manager.find_near_instance`` is repo-only (it
    # lists ids and computes edit distance in Python), so the fuzzy leg
    # hydrates nothing either.
    from ..utils import DEFAULT_FUZZY_MATCH_DISTANCE

    near_matches = await asyncio.to_thread(
        manager.find_near_instance,
        instance_id,
        max_distance=DEFAULT_FUZZY_MATCH_DISTANCE,
    )
    if near_matches:
        if len(near_matches) == 1:
            raise ValueError(
                f"ERROR: instance '{instance_id}' not found. "
                f"Did you mean '{near_matches[0]}'? Please retry with the corrected instance_id."
            )
        candidates = "', '".join(near_matches)
        raise ValueError(
            f"ERROR: instance '{instance_id}' not found. Multiple similar instances found: "
            f"'{candidates}'. Please retry with the correct instance_id."
        )
    raise ValueError(
        f"ERROR: instance '{instance_id}' not found and no similar instance found. "
        f"Please check the instance ID or spawn a new instance for your task."
    )


def _census_row(
    info: dict[str, Any],
    *,
    now: datetime,
    stale_seconds: int,
    pending_count: int,
    pack_present: bool,
    activity_iso: str | None,
    live_heartbeat: Any = None,
) -> dict[str, Any]:
    """Shape ONE census row from a ``manager.list_instances`` dict.

    The census shape is deliberately CHEAP — no ``current_task``, no
    ``last_messages``. Those belong to :func:`instance_get`.
    """
    status = info.get("status")
    metadata = info.get("metadata")
    marker = _pause_marker_of(metadata)
    children = info.get("children") or []
    age_seconds = _seconds_since(info.get("created_at"), now=now)
    # EFFECTIVE RECENCY = the freshest of the turn-boundary stamp
    # (``activity_iso`` for waiting_children rows via the R4 lineage MAX,
    # else ``info["last_activity_at"]``) and the row's own live-task
    # heartbeat (intra-turn witness). Compare parsed instants, never strings.
    base_value = (
        activity_iso if activity_iso is not None else info.get("last_activity_at")
    )

    def _to_instant(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value if value.tzinfo is not None else value.replace(
                tzinfo=timezone.utc
            )
        return _parse_iso(value)

    base_inst = _to_instant(base_value)
    hb_inst = _to_instant(live_heartbeat)
    if hb_inst is not None and (base_inst is None or hb_inst > base_inst):
        effective_inst = hb_inst
    else:
        effective_inst = base_inst
    if effective_inst is None:
        idle_seconds = None
    else:
        idle_seconds = max(0, int((now - effective_inst).total_seconds()))
    stale = idle_seconds is not None and idle_seconds > stale_seconds
    return {
        "instance_id": info.get("instance_id"),
        "agent_id": info.get("agent_id"),
        "agent_name": info.get("agent_name"),
        "status": status,
        "liveness": _liveness_for(status),
        "parent_id": info.get("parent_id") or None,
        "children_count": len(children),
        "age_seconds": age_seconds,
        "idle_seconds": idle_seconds,
        "stale": stale,
        "pause_marker": marker,
        "pending_question_pack": pack_present,
        "pending_count": pending_count,
        "project_id": info.get("project_id"),
        "title": info.get("title"),
        "waiting_on": (
            {"kind": "children"} if status == "waiting_children" else None
        ),
    }


class InstanceListInput(BaseModel):
    """Input schema for instance_list."""

    status: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "Exact instance status to filter on, applied in SQL: "
                "idle | running | waiting | paused | completed | error | "
                "terminated | queued | waiting_children | failed. Omit for "
                "all statuses. Any other value is refused with "
                "reason=unknown-status-value."
            ),
        ),
    ]
    order: Annotated[
        str,
        Field(
            default="activity",
            description=(
                "Ordering: 'pinned' or 'activity' (default 'activity'). "
                "Any other value is refused with "
                "reason=unknown-order-value."
            ),
        ),
    ]
    limit: Annotated[
        int,
        Field(
            default=DEFAULT_LIST_LIMIT,
            description=(
                f"Max rows to return (1-{MAX_LIST_LIMIT}, default "
                f"{DEFAULT_LIST_LIMIT}). Out-of-range values are refused "
                "with reason=invalid-limit."
            ),
        ),
    ]
    offset: Annotated[
        int,
        Field(
            default=0,
            description=(
                "Rows to skip (SQL offset). A negative value is clamped to "
                "0 and the clamp is reported in filters_applied."
            ),
        ),
    ]


class InstanceGetInput(BaseModel):
    """Input schema for instance_get."""

    id: Annotated[
        str,
        Field(
            description=(
                "Instance id (short form accepted — typos are resolved by "
                "fuzzy match). Required."
            )
        ),
    ]


class InstanceHealthInput(BaseModel):
    """Input schema for instance_health."""

    stale_minutes: Annotated[
        int,
        Field(
            default=DEFAULT_STALE_MINUTES,
            description=(
                "Staleness threshold in minutes (>= 1, default 30). A "
                "non-positive value is refused with "
                "reason=invalid-stale-minutes."
            ),
        ),
    ]


class FleetCapacitySummaryInput(BaseModel):
    """Input schema for fleet_capacity_summary (no arguments)."""


class InstanceFleetSummaryInput(BaseModel):
    """Input schema for instance_fleet_summary (no arguments)."""


def create_instance_read_tools(
    manager: Any,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Build the five ``instance_read`` tools for one instance/agent.

    Args:
        manager: The ``InstanceManager`` — the tools read through its
            repositories and services; they never write.
        current_instance_id: The caller's instance id (unused by the
            reads themselves; kept so the factory signature matches the
            other per-instance factories).
        agent_id: The caller's agent id. Captured at factory time and
            checked by :func:`_is_instance_read_authorized` in every
            tool body. An agent rename invalidates the closure at the
            next daemon restart (documented, acceptable).
        agent_tag: The caller's version tag (unused; signature parity).

    Returns:
        A list of the five ``@tool``-decorated callables (four reads +
        the ``instance_fleet_summary`` alias, F1).
    """
    caller_agent_id = agent_id or ""

    # ── instance_list ────────────────────────────────────────────────

    @register_tool_category("instance_read")
    @tool(args_schema=InstanceListInput)
    async def instance_list(
        status: str | None = None,
        limit: int = DEFAULT_LIST_LIMIT,
        offset: int = 0,
        order: str = "activity",
    ) -> str:
        """Fleet census — one cheap row per instance. Use tool_help("instance_list") for details."""
        if not _is_instance_read_authorized(caller_agent_id):
            return _error("instance_read operation not permitted for this agent")

        if status is not None and not InstanceStatus.is_valid(status):
            return _refusal(
                "INSTANCE_LIST",
                "unknown-status-value",
                (
                    f"{status!r} is not an instance status. Valid values: "
                    + ", ".join(s.value for s in InstanceStatus)
                ),
            )
        if order not in INSTANCE_LIST_ORDERS:
            return _refusal(
                "INSTANCE_LIST",
                "unknown-order-value",
                f"{order!r} is not an ordering. Valid values: pinned, activity",
            )
        if not isinstance(limit, int) or isinstance(limit, bool):
            return _refusal(
                "INSTANCE_LIST",
                "invalid-limit",
                f"limit must be an integer between 1 and {MAX_LIST_LIMIT}",
            )
        if limit < 1 or limit > MAX_LIST_LIMIT:
            return _refusal(
                "INSTANCE_LIST",
                "invalid-limit",
                f"limit must be between 1 and {MAX_LIST_LIMIT} (got {limit})",
            )

        clamped_offset = False
        applied_offset = offset
        if not isinstance(applied_offset, int) or isinstance(applied_offset, bool):
            applied_offset = 0
            clamped_offset = True
        elif applied_offset < 0:
            applied_offset = 0
            clamped_offset = True

        try:
            rows, total, _repo_truncated = await asyncio.to_thread(
                manager.list_instances,
                limit=limit,
                offset=applied_offset,
                status=status,
                order=order,
            )
        except Exception as exc:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("instance_list failed")
            return _error(f"instance_list failed: {type(exc).__name__}")

        pending_counts = await asyncio.to_thread(_pending_counts_by_instance, manager)
        now = datetime.now(timezone.utc)

        # Page's live heartbeats in ONE query (fail-open). Used to compute
        # effective recency per row (intra-turn witness).
        page_ids = [ (info.get("instance_id") or "") for info in rows ]
        live_hbs = await asyncio.to_thread(
            _live_heartbeats_by_instance, manager, page_ids
        )

        census: list[dict[str, Any]] = []
        for info in rows:
            instance_id = info.get("instance_id") or ""
            activity_iso = None
            if info.get("status") == "waiting_children":
                # R4: the parent's own last_activity_at FREEZES while a
                # descendant streams — aggregate the lineage MAX instead.
                activity_iso = await asyncio.to_thread(
                    _lineage_max_activity, manager, instance_id
                )
            census.append(
                _census_row(
                    info,
                    now=now,
                    stale_seconds=DEFAULT_STALE_SECONDS,
                    pending_count=pending_counts.get(instance_id, 0),
                    pack_present=_question_pack_of(manager, instance_id) is not None,
                    activity_iso=activity_iso,
                    live_heartbeat=live_hbs.get(instance_id),
                )
            )

        # F4a: an HONEST truncation flag.
        #
        # The repository's flat path returns a CONSTANT ``False``
        # (``daemon/repositories/instance/repository.py`` — the flat path
        # never runs the descendant BFS), so copying that flag verbatim
        # made ``truncated`` dead: a census that stopped at the page
        # boundary read as "complete". The tool computes the flag from the
        # numbers it already has:
        #
        #   total_matching — the COUNT(*) over the SAME WHERE (all matching
        #                   rows, NOT the remaining-after-offset count);
        #   applied_offset — the clamped offset the page was taken at;
        #   len(census)   — the rows actually returned in THIS page.
        #
        # ``offset + len(rows)`` is therefore the number of matching rows
        # consumed so far, and the comparison is EXACT. The empty page
        # case reads ``True`` ONLY when ``total > offset`` — the
        # exhausted case (``len(rows) == 0 and total <= offset``) reads
        # ``False``, because nothing exists past the caller's offset.
        #
        # ``_repo_truncated`` is the repository's descendant-cap flag; it
        # is False on the flat path this tool always uses
        # (``include_descendants`` is never set here), so it carries no
        # signal the formula above does not already express.
        truncated = bool(total > applied_offset + len(census))

        payload = {
            "rows": census,
            "count": len(census),
            "total_matching": total,
            "truncated": truncated,
            "filters_applied": {
                "status": status,
                "limit": limit,
                "offset": applied_offset,
                "offset_clamped": clamped_offset,
                "stale_threshold_seconds": DEFAULT_STALE_SECONDS,
                "order": order,
            },
        }
        return json.dumps(payload, default=str)

    instance_list._full_doc_ = f"""Fleet census — one cheap row per instance.

This is the CENSUS, not the detail view. It deliberately does NOT
include `current_task` or `last_messages` — those are paid for once, in
`instance_get`, because hydrating them per row would turn a 200-row
census into 400 extra queries.

Args:
    status: Exact instance status to filter on. The filter is applied in
        SQL, so a fleet larger than one page still returns a CORRECT
        filtered result (never an arbitrary pinned-ordered subset of the
        first page). Valid values: idle, running, waiting, paused,
        completed, error, terminated, queued, waiting_children, failed.
        Omit for all statuses. Any other value is refused with
        `reason=unknown-status-value`.
        F12 (2026-10-24): the filter used to be dropped on the way to
        the repository, so this paragraph was FALSE — the rows came back
        unfiltered while `total_matching` counted only the matching
        population. The filter now reaches SQL, and `total_matching`
        counts exactly the population the returned rows are drawn from.
    limit: Max rows to return (1-{MAX_LIST_LIMIT}, default
        {DEFAULT_LIST_LIMIT}). Out of range is refused with
        `reason=invalid-limit`.
    offset: Rows to skip. SQL offset — this is real pagination, so
        `offset=limit` continues where the previous page ended. A
        negative value is clamped to 0 and the clamp is VISIBLE in
        `filters_applied.offset_clamped`.
    order: Ordering of the census rows. 'pinned' (historical pinned-first)
        or 'activity' (DEFAULT for this tool). 'activity' puts live
        (non-terminal) rows first; within a tier, most-recently-active
        first, where a row's activity is its EFFECTIVE recency = the
        freshest of its last turn-boundary stamp (`last_activity_at`), its
        live-task heartbeat (intra-turn, at most
        `task_heartbeat_interval_seconds` = 30 s fresh while a turn runs)
        and — for `waiting_children` rows — the R4 lineage MAX; then
        `updated_at`, then `created_at`, then `instance_id`.
        `instances.last_activity_at` itself still freezes (it is a
        turn-boundary stamp) and per-row ordering does NOT aggregate a
        `waiting_children` row's lineage (its children are their own rows
        in the flat census). Any other value is refused with
        `reason=unknown-order-value`.

        BEHAVIOUR CHANGE (stated, not silent): this tool's default order
        is 'activity', so the ROWS `instance_list` RETURNS change — they
        are now live-first / recency-ordered instead of pinned-first.
        The REPOSITORY's default stays 'pinned' and its flat-path default
        branch is byte-identical to the pre-change statement, so the
        internal flat-pagination callers (maintenance, project delete,
        fuzzy match, cache cleanup) and the API route's flat poll are
        UNCHANGED.

Returns:
    One JSON string: `rows` (the census), `count` (rows in THIS page),
    `total_matching` (all rows matching the status filter), `truncated`,
    and `filters_applied`.

    `truncated` is HONEST and re-derivable from this payload alone:
    `truncated == (total_matching > filters_applied.offset + count)`.
    It is `true` when more matching rows exist past this page, and
    `false` on an exhausted page (nothing matches past your offset).
    It was a constant `false` before 2026-10-24 (F4a) — a census that
    stopped at the page boundary used to read as "complete".

    Each row: `instance_id`, `agent_id`, `agent_name`, `status` (the
    raw 10-value instance status), `liveness` (the canonical vocabulary,
    a RETURNED FIELD — never a filter), `parent_id`, `children_count`,
    `age_seconds`, `idle_seconds`, `stale`, `pause_marker`,
    `pending_question_pack`, `pending_count`, `project_id`, `title`,
    `waiting_on`.

    `pause_marker` distinguishes a DELIBERATELY PARKED instance from a
    wedged one: a parked row reads as "deliberately parked, N seconds
    idle", never as "stalled". `stale` is a separate field for exactly
    that reason — do not fold it into `liveness`.

Side effects:
    NONE. Read-only; no audit row. The census issues SELECTs only (the
    per-row pending-count probe is one grouped query, never one per
    row). The `truncated` flag is computed from the page numbers the
    payload already carries.

Examples:
    instance_list(status="running", limit=100)          # live fleet
    instance_list(status="paused")                       # parked / paused
    instance_list(limit=50, offset=50)                    # page 2
"""

    # ── instance_get ─────────────────────────────────────────────────

    @register_tool_category("instance_read")
    @tool(args_schema=InstanceGetInput)
    async def instance_get(id: str) -> str:
        """Deep detail for ONE instance (hydration). Use tool_help("instance_get") for details."""
        if not _is_instance_read_authorized(caller_agent_id):
            return _error("instance_read operation not permitted for this agent")

        repo = getattr(manager, "_instance_repository", None)
        if repo is None:
            return _error("instance_get: instance repository unavailable")

        try:
            # F8: the READ-scoped resolver — repo exact match + the
            # repo-only fuzzy matcher. It NEVER calls
            # ``manager.get_instance``, so a read triggers no MCP schema
            # discovery and never takes the ``_restore_instance`` path
            # that writes the row. The fetched row comes back with the
            # id, so the caller does not re-read it.
            instance_id, row = await _resolve_target_readonly(
                manager, id, repo=repo
            )
        except ValueError as exc:
            return _refusal("INSTANCE_GET", "instance-not-found", str(exc))
        except Exception as exc:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("instance_get resolve failed")
            return _error(f"instance_get failed: {type(exc).__name__}")
        info = row.to_dict()
        now = datetime.now(timezone.utc)

        # Children + descendants from the PERMANENT parent_id record (the
        # instance_hierarchy working set deletes rows on completion).
        try:
            children = await asyncio.to_thread(
                repo.list_child_ids_permanent, instance_id
            )
        except Exception:  # noqa: BLE001 — read-only probe
            children = []
        try:
            tree_ids = await asyncio.to_thread(
                repo.get_tree_ids_permanent, instance_id
            )
        except Exception:  # noqa: BLE001 — read-only probe
            tree_ids = []
        descendants = [i for i in (tree_ids or []) if i != instance_id]

        # Ancestors: walk the permanent parent chain (bounded).
        ancestors: list[str] = []
        direct_parent_agent_id: str | None = None
        cursor = info.get("parent_id")
        seen: set[str] = set()
        while cursor and cursor not in seen and len(ancestors) < 64:
            seen.add(cursor)
            ancestors.append(cursor)
            try:
                parent_row = await asyncio.to_thread(repo.get, cursor)
            except Exception:  # noqa: BLE001 — read-only probe
                break
            if parent_row is None:
                break
            if direct_parent_agent_id is None:
                # H1: the DIRECT parent's agent — the SPAWNER. NEVER
                # fall back to the target's own agent id here.
                direct_parent_agent_id = getattr(parent_row, "agent_id", None)
            cursor = parent_row.parent_id
        ancestors.reverse()  # root -> parent
        if direct_parent_agent_id is None and info.get("parent_id"):
            # The walk broke before the direct parent resolved — ONE
            # bounded fallback fetch (still never the target's own agent).
            try:
                _prow = await asyncio.to_thread(repo.get, info["parent_id"])
            except Exception:  # noqa: BLE001 — read-only probe
                _prow = None
            if _prow is not None:
                direct_parent_agent_id = getattr(_prow, "agent_id", None)
        if not info.get("parent_id"):
            spawned_by_note = "no-parent"  # a root instance — no spawner
        elif direct_parent_agent_id is None:
            spawned_by_note = "parent-agent-unresolved"
        else:
            spawned_by_note = None

        # Hydration 1: the task-table row (the census never pays for this).
        current_task = None
        task_repo = getattr(manager, "_task_repo", None)
        if task_repo is not None:
            try:
                tasks = await asyncio.to_thread(
                    task_repo.get_by_instance, instance_id
                )
            except Exception:  # noqa: BLE001 — read-only probe
                tasks = []
            terminal_task_statuses = {"completed", "failed", "cancelled"}
            live = [t for t in tasks if getattr(t, "status", None) not in terminal_task_statuses]
            chosen = live[-1] if live else (tasks[-1] if tasks else None)
            if chosen is not None:
                current_task = {
                    "id": getattr(chosen, "id", None),
                    "work_id": getattr(chosen, "work_id", None),
                    "task_type": getattr(chosen, "task_type", None),
                    "status": getattr(chosen, "status", None),
                    "created_at": getattr(chosen, "created_at", None),
                }

        # Hydration 2: the last N checkpoint messages (bounded).
        last_messages: list[dict[str, Any]] = []
        try:
            state = await manager.checkpointer.raw_saver.aget(
                {"configurable": {"thread_id": instance_id}}
            )
            messages = (
                (state or {}).get("channel_values", {}).get("messages", []) or []
            )
            for msg in messages[-MAX_LAST_MESSAGES:]:
                content = getattr(msg, "content", "")
                if not isinstance(content, str):
                    content = str(content)
                last_messages.append(
                    {
                        "type": getattr(msg, "type", type(msg).__name__),
                        "id": getattr(msg, "id", None),
                        "content": content[:2000],
                    }
                )
        except Exception as exc:  # noqa: BLE001 — checkpoint read is optional
            logger.debug(
                "instance_get: checkpoint read failed for %s: %s", instance_id, exc
            )

        pack = _question_pack_of(manager, instance_id)
        pack_payload = None
        if pack is not None:
            try:
                from ..services.question_manager import pack_to_dict

                pack_payload = pack_to_dict(pack)
            except Exception:  # noqa: BLE001 — read-only probe
                pack_payload = {"status": getattr(pack, "status", None)}

        metadata = info.get("metadata")
        marker = _pause_marker_of(metadata)
        activity_iso = None
        if info.get("status") == "waiting_children":
            activity_iso = await asyncio.to_thread(
                _lineage_max_activity, manager, instance_id
            )
        idle_seconds = _seconds_since(
            activity_iso if activity_iso is not None else info.get("last_activity_at"),
            now=now,
        )

        # M1: the old mission_ref probe getattr'd two resolver methods
        # that exist nowhere in the tree — a permanently-null field.
        # Deleted rather than wired (the smaller fix, review 2026-10-21).

        # D12 (plan §6.5.1): the per-instance supersession surface —
        # the chat binding + the superseded/successor facts, DERIVED
        # (never a second source of truth). Defensive + read-only.
        supersession = await asyncio.to_thread(
            _supersession_read, manager, instance_id
        )

        payload = {
            "instance_id": info.get("instance_id"),
            "agent_id": info.get("agent_id"),
            "agent_name": info.get("agent_name"),
            "agent_tag": info.get("agent_tag"),
            "status": info.get("status"),
            "liveness": _liveness_for(info.get("status")),
            # REDACTED safe subset — never the raw blob.
            "instance_metadata": _redact_metadata(metadata),
            "project_id": info.get("project_id"),
            "parent_id": info.get("parent_id") or None,
            "children": children,
            "children_count": len(children),
            "ancestors": ancestors,
            "descendants": descendants,
            "created_at": info.get("created_at"),
            "updated_at": info.get("updated_at"),
            "last_activity_at": info.get("last_activity_at"),
            "age_seconds": _seconds_since(info.get("created_at"), now=now),
            "idle_seconds": idle_seconds,
            "stale": idle_seconds is not None
            and idle_seconds > DEFAULT_STALE_SECONDS,
            "paused_at": info.get("paused_at"),
            "pause_marker": marker,
            "pending_question_pack": pack_payload,
            "current_task": current_task,
            "last_messages": last_messages,
            "spawned_by": {
                "parent_id": info.get("parent_id") or None,
                # H1: the SPAWNER's (direct parent's) agent id — NEVER
                # the target's own. `note` states why it may be null.
                "agent_id": direct_parent_agent_id,
                "note": spawned_by_note,
            },
            # M1: no canonical per-instance mission projection exists —
            # the permanently-null probe was deleted; key kept for shape.
            "mission_ref": None,
            # D12 (plan §6.5.1): chat_binding / superseded_by /
            # superseded_at / supersession_status (+ both record
            # timestamps) — DERIVED from the mapping row and the
            # dedicated supersession record; all-null when neither exists.
            "supersession": supersession,
        }
        return json.dumps(payload, default=str)

    instance_get._full_doc_ = """Deep detail for ONE instance — the HYDRATION tool.

It earns its slot by paying for exactly what the census must not:
`current_task` (a task-table read) and `last_messages` (a checkpoint
read) are hydrated here, for ONE instance.

Args:
    id: Instance id. Required. The short form is accepted — a typo is
        resolved by fuzzy match. An unknown or ambiguous id is refused
        with `reason=instance-not-found`.

Returns:
    One JSON string: `instance_id`, `agent_id`, `agent_name`,
    `agent_tag`, `status` (raw), `liveness` (canonical),
    `instance_metadata` (a REDACTED safe subset — never the raw blob),
    `project_id`, `parent_id`, `children` (ids), `children_count`,
    `ancestors` (root -> parent), `descendants` (ids), `created_at`,
    `updated_at`, `last_activity_at`, `age_seconds`, `idle_seconds`,
    `stale`, `paused_at`, `pause_marker`, `pending_question_pack` (the
    pack OBJECT, not just a bool), `current_task`, `last_messages`,
    `spawned_by` (the PARENT's agent id — never the target's own;
    `note` states why the agent id may be null), `supersession`.

    `supersession` is the D12 per-instance lifecycle block, DERIVED
    (never a second source of truth): `chat_binding` (the
    `(source_id, external_user_id)` of the instance's current chat
    binding, or null), `superseded_by` (the successor instance id, or
    null), `superseded_at` (ISO timestamp — the settle time, or the
    record's creation time while in flight; null when no record),
    `supersession_status` (`pending` / `committed` / `error`, or null),
    plus `record_created_at` / `record_settled_at`. The standing-duty
    SKIP writes no record, so a live armed instance renders
    `superseded_by=null` — never a fabricated successor.

    `pending_question_pack` is `null` after a daemon restart — question
    packs live in memory only, and the honest rendering of that is a
    null, never a fabricated pack.

Side effects:
    NONE. Read-only; no audit row. A read never triggers MCP schema discovery and never restores the instance into memory — a cold instance stays cold.

    RESIDUALS of that purity (2026-10-24, F8): reads no longer warm the instance cache, so the next real operation on a cold instance pays the restore cost then; cold reads no longer PROMOTE `agent_tag` / `agent_dir`, so a row whose versioned agent dir reappeared after a fallback now reports its STORED fallback tag (payload-visible, and the correct read-pure behaviour); and a restore that used to ERROR now becomes a successful plain read.

Examples:
    instance_get(id="a1b2c3d4")     # short form accepted
"""

    # ── instance_health ──────────────────────────────────────────────

    @register_tool_category("instance_read")
    @tool(args_schema=InstanceHealthInput)
    async def instance_health(stale_minutes: int = DEFAULT_STALE_MINUTES) -> str:
        """Wedge report — seven read-only detectors. Use tool_help("instance_health") for details."""
        if not _is_instance_read_authorized(caller_agent_id):
            return _error("instance_read operation not permitted for this agent")

        if (
            not isinstance(stale_minutes, int)
            or isinstance(stale_minutes, bool)
            or stale_minutes < 1
        ):
            return _refusal(
                "INSTANCE_HEALTH",
                "invalid-stale-minutes",
                f"stale_minutes must be an integer >= 1 (got {stale_minutes!r})",
            )

        threshold_seconds = stale_minutes * 60
        # The ONE-TIME CLEANUP CENSUS detector (D13 / §12.2) is reported
        # ONLY for an ari caller — the body layer of the house's two-layer
        # rule (a literal tool name in an allow list bypasses the category
        # gate). Every other caller's payload is unchanged.
        from .supersession_census_auth import _is_supersession_census_authorized

        include_census = _is_supersession_census_authorized(caller_agent_id)
        try:
            (
                report,
                scan_truncated,
                scan_stop_reason,
                evidence_legs,
            ) = await asyncio.to_thread(
                _build_health_report,
                manager,
                threshold_seconds,
                include_census=include_census,
            )
        except Exception as exc:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("instance_health failed")
            return _error(f"instance_health failed: {type(exc).__name__}")

        payload = {
            "stale_minutes": stale_minutes,
            "detectors": report,
            "total_flagged": sum(d["count"] for d in report),
            # M8: a VISIBLE blind spot — the scan walks the whole fleet
            # in offset windows, so the blind spot is now the WINDOW CAP
            # (or the wall-clock budget), not "the newest 1000 rows".
            "scan_truncated": bool(scan_truncated),
            # F4b: WHY the walk stopped — `end_of_set` (the whole fleet
            # was covered), `window_cap` (too many windows) or
            # `time_budget` (the walk ran out of wall-clock).
            "scan_stop_reason": scan_stop_reason,
            # The husk detector's evidence-leg state — "ok" or
            # "degraded". "degraded" means an evidence leg COULD NOT
            # RUN, so the husk count is a LOWER BOUND, not the truth.
            # Without this field a failed probe and a genuinely empty
            # husk set are indistinguishable (both read "count: 0").
            "evidence_legs": evidence_legs,
        }
        return json.dumps(payload, default=str)

    instance_health._full_doc_ = """Wedge report — seven read-only detector classes.

This NEVER repairs anything. It reports what looks sick so you can
decide what to do; the acts are separate tools.

Args:
    stale_minutes: Staleness threshold in minutes (>= 1, default 30).
        A non-positive value is refused with
        `reason=invalid-stale-minutes`.

Returns:
    One JSON string: `stale_minutes`, `detectors` (a list), and
    `total_flagged`.

    Each detector row: `detector` (the class name), `instances` (the
    flagged rows with `instance_id`, `agent_id`, `status`,
    `idle_seconds`, `pause_marker`, `detail`), `count`, and
    `disagreement_pin` — the observable sweep counterpart the detector
    is pinned against, or `null` where no observable counterpart
    exists (an honest gap, not a pretend one).

    The seven classes: `stale-running`, `waiting-on-a-dead-parent`,
    `question-paused-without-task-row`, `zombie-pending`, `orphans`,
    `failed-with-unreported-result`, `never-dispatched-husk`.

    FOR AN `ari` CALLER ONLY, an EIGHTH, ADVISORY detector row is
    appended: `supersession-census` (chat-bound instance lifecycle D13,
    plan §12). It projects the five-class supersession read surface
    (`current` / `superseded` / `standing-duty` / `legacy-zombie` /
    `unknown`) with an owner-level `arms[]` view, and it carries NO
    authority: `advisory: true`, it writes NOTHING, and the only writer
    remains the separate `instance_retire` act (ari-only, dry-run by
    default). The census's output carries NO `kind=` token — only an
    ACT does (§12.3). Every other caller's payload is unchanged.

    `never-dispatched-husk` is the SEVENTH detector (added 2026-10-24,
    F3): a row that was SPAWNED but never received any work at all —
    no task, no job item, no message, no child, no pending question,
    no pause marker, and no activity beyond its SPAWN stamp
    (`last_activity_at` is null, or it lies inside
    `SPAWN_STAMP_WINDOW_SECONDS` of `created_at` — the spawn/enqueue
    transaction stamps it itself, so a spawn that never dispatched is
    NOT invisible to this detector) — aged past 24h
    (`DEFAULT_HUSK_MIN_AGE_SECONDS`). For a husk,
    `idle_seconds` is the AGE since `created_at`, because "how long
    since it last did anything" has no answer: it never did anything.
    The `detail` string names the mechanism, so a husk row is never
    mistaken for an activity-derived idle.

    `scan_truncated` says whether the fleet was covered COMPLETELY;
    `scan_stop_reason` says WHY the walk stopped —
    `end_of_set` (the whole fleet was read), `window_cap` (the walk hit
    its window ceiling) or `time_budget` (the walk hit its wall-clock
    budget).

    THE SCAN IS AN OFFSET WINDOW LOOP over a LIVE fleet: rows created
    or pinned mid-scan may be counted twice or missed, and
    `scan_truncated=true` means the OLDEST rows may not be covered.
    Read the flag as "this report may not see everything", never as
    "the fleet is healthy".

    IMPORTANT — a deliberately parked instance is NOT wedged. The
    `pause_marker` on a flagged row tells you which one you are looking
    at. The `stale-running` detector aggregates activity across the
    instance's LINEAGE, so a live parent waiting on a streaming child is
    never flagged.

Side effects:
    NONE. A health report never triggers a repair. The scan issues
    SELECTs only — the fleet walk, the per-candidate evidence probes
    (two batched round trips) and the job-active census are all reads.

Examples:
    instance_health()                 # 30-minute threshold
    instance_health(stale_minutes=90)  # only long-idle wedges
"""

    # ── fleet_capacity_summary ───────────────────────────────────────

    @register_tool_category("instance_read")
    @tool(args_schema=FleetCapacitySummaryInput)
    async def fleet_capacity_summary() -> str:
        """How's the nest — counts, queue depth, pool, DLQ. Use tool_help("fleet_capacity_summary") for details."""
        if not _is_instance_read_authorized(caller_agent_id):
            return _error("instance_read operation not permitted for this agent")

        try:
            payload = await asyncio.to_thread(_build_capacity_summary, manager)
        except Exception as exc:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("fleet_capacity_summary failed")
            return _error(f"fleet_capacity_summary failed: {type(exc).__name__}")
        return json.dumps(payload, default=str)

    fleet_capacity_summary._full_doc_ = """How's the nest — the fleet and system capacity in one view.

Two thirds of this payload is SYSTEM capacity (queue depth, worker
pool, dead-letter depth), not instances — that is why the tool is named
for the fleet's capacity rather than for an instance.

`instance_fleet_summary` is an alias of this tool; both return the same
payload.

Args:
    (none)

Returns:
    One JSON string: `counts_by_agent`, `counts_by_status`,
    `counts_by_liveness`, `queue_depth` (one row per queue with
    `queue_name`, `pending`, `active`, `dead`), `worker_pool` (`size`,
    `busy`, `idle`, `saturated`), `dlq_depth`, `dead_jobs_total`,
    `dlq_note`, `totals` (`total_rows`, `counted_rows`,
    `scan_truncated`, `reconciled`, `note`), `audit_pending`
    (`count` + `oldest_age_seconds`), `generated_at`.

    `dead_jobs_total` — the canonical count of jobs in the terminal
    `dead` admission state (summed from the per-queue `dead` column).
    `dlq_depth` is a **different** measure: the row count of the legacy
    `dead_letter_items` snapshot table, written only when a job is moved
    to the dead-letter queue through the DLQ service and pruned by the
    retention sweep. A dead job can exist with **no** snapshot row (the
    drift-recovery path finalizes to `dead` directly), so
    `dlq_depth <= dead_jobs_total` is expected and `dlq_depth = 0` with
    `dead_jobs_total > 0` is **not** an error. The same text rides the
    payload as `dlq_note`.

    `totals` is the reconciliation surface: `total_rows` is the
    independent COUNT(*) over the census WHERE, `counted_rows` is the
    sum of `counts_by_status`, and `reconciled` is their agreement flag.
    The census covers the WHOLE fleet (one GROUP BY, no scan window), so
    for an UNFILTERED `instance_list` call `totals.total_rows` equals
    that tool's `total_matching`. A FILTERED page is a different
    population — see the note in the payload.

    `audit_pending` is the reconciliation surface: a row stuck in
    `pending` means an ACT's intent was recorded but its outcome was
    never settled (a crash mid-act). When that happens, read the TRUE
    outcome from the INSTANCE STATE, not from the ledger — the row
    records the intent, the instance records the fact.

Side effects:
    NONE. Read-only. The census is one grouped COUNT/GROUP BY over the
    instances table plus SELECTs on the queue, worker-pool (in-memory
    stats) and audit surfaces.

Examples:
    fleet_capacity_summary()
"""

    # ── instance_fleet_summary (ALIAS of fleet_capacity_summary) ─────
    # F1 (nest-ops shakedown): the ratified rename specified
    # ``instance_fleet_summary``; the shipped surface is
    # ``fleet_capacity_summary``. BOTH names resolve. This is a SECOND
    # LITERAL ``@tool`` closure — a distinct named def, NOT
    # code-generated: the registry's AST discovery scans ``@tool`` at
    # any nesting depth (_tool_registry.py), so a loop/partial/helper
    # generated alias would be SILENTLY INVISIBLE to registration and
    # to the bidirectional name-drift pin.
    #
    # The LIVE name is untouched — same function, same decorator, same
    # payload (ONE builder), same doc (bar the one-sentence alias
    # mention). This is an ADDITIVE alias, never a rename. Its own
    # ``_full_doc_`` is mandatory: full docs are keyed by the tool
    # NAME, so without one the alias would show up in ``tool_help``
    # with an empty body.

    @register_tool_category("instance_read")
    @tool(args_schema=InstanceFleetSummaryInput)
    async def instance_fleet_summary() -> str:
        """Alias of fleet_capacity_summary — same payload. Use tool_help("fleet_capacity_summary") for details."""
        if not _is_instance_read_authorized(caller_agent_id):
            return _error("instance_read operation not permitted for this agent")

        try:
            payload = await asyncio.to_thread(_build_capacity_summary, manager)
        except Exception as exc:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("instance_fleet_summary failed")
            return _error(f"instance_fleet_summary failed: {type(exc).__name__}")
        return json.dumps(payload, default=str)

    instance_fleet_summary._full_doc_ = """Alias of `fleet_capacity_summary` — the SAME payload, ONE builder.

The ratified rename (the nest-ops planning set specified
`instance_fleet_summary`) shipped as `fleet_capacity_summary`; both
names resolve to the same view and cannot drift, because both delegate
to the same builder. Use whichever name you already know.

Args:
    (none)

Returns:
    Identical to `fleet_capacity_summary` — see
    tool_help("fleet_capacity_summary") for the full field reference.

Side effects:
    NONE. Read-only; no audit row.

Examples:
    instance_fleet_summary()
    fleet_capacity_summary()   # the same payload, the live name
"""

    return [
        instance_list,
        instance_get,
        instance_health,
        fleet_capacity_summary,
        instance_fleet_summary,
    ]


# ─────────────────────────────────────────────────────────────────────
# The report builders — REPORTING PREDICATES, not composition (D-19)
#
# GT-4 established that the six wedge sweeps expose NO reusable
# read-only predicates: their classify steps are private, and the one
# public method on the job-recovery service is a RECONCILER (mutating).
# So the detectors below are written HERE as cheap, read-only,
# explicitly labelled PROJECTIONS. Where an observable sweep
# counterpart exists, the detector names it in `disagreement_pin` and a
# test pins the two code paths against each other on a labelled corpus.
# Where no observable counterpart exists, the row says `null` — an
# honest gap, not a pretend one.
# ─────────────────────────────────────────────────────────────────────
def _flagged_row(
    info: dict[str, Any],
    *,
    idle_seconds: int | None,
    detail: str,
) -> dict[str, Any]:
    """Shape one flagged row in a detector's `instances` list."""
    return {
        "instance_id": info.get("instance_id"),
        "agent_id": info.get("agent_id"),
        "status": info.get("status"),
        "idle_seconds": idle_seconds,
        "pause_marker": _pause_marker_of(info.get("metadata")),
        "detail": detail,
    }


def _parent_status_of(
    repo: Any,
    status_by_id: dict[str, str],
    parent_id: str | None,
    cache: dict[str, str | None] | None = None,
) -> str | None:
    """The parent's status, or ``None`` when the parent row is gone.

    ``status_by_id`` is the COMPACT ``instance_id -> status`` map the
    streaming scan keeps (the fleet's rows are never materialized, so
    the map is the only cross-row state). A parent that is not in the
    map is fetched from the repository — the cost is paid ONCE per
    distinct parent because the resolved value is memoized in ``cache``.

    THE CACHE DISCIPLINE (tidier fold): the cache holds RESOLVED
    FACTS only. A parent that was found (its status) and a parent whose
    row is genuinely ABSENT (a stable fact — the row is gone) are both
    cached. A PROBE FAILURE is NOT cached: the repository raised, so
    the parent's liveness is UNKNOWN, and a failed probe is
    indistinguishable from "the parent is gone" to the detectors. Memoizing
    it poisoned EVERY child of that parent with a false orphan /
    dead-parent flag for the rest of the scan. The failure is logged
    instead, and the next child re-probes.
    """
    if not parent_id:
        return None
    if cache is not None and parent_id in cache:
        return cache[parent_id]
    status = status_by_id.get(parent_id)
    if status is None:
        try:
            prow = repo.get(parent_id)
        except Exception as exc:  # noqa: BLE001 — read-only probe
            # NOT cached — see the cache discipline above. The caller
            # sees ``None`` for this row only; the next child of the
            # same parent re-probes and gets the truth.
            logger.warning(
                "instance_read: parent-status probe failed for %s: %s",
                parent_id,
                exc,
            )
            return None
        status = getattr(prow, "status", None) if prow is not None else None
    if cache is not None:
        cache[parent_id] = status
    return status


def _has_live_task(task_repo: Any, instance_id: str) -> bool:
    """True when the instance owns a non-terminal task row."""
    if task_repo is None:
        return False
    try:
        tasks = task_repo.get_by_instance(instance_id)
    except Exception:  # noqa: BLE001 — read-only probe
        return False
    terminal = {"completed", "failed", "cancelled"}
    return any(getattr(t, "status", None) not in terminal for t in tasks)


#: The bind-parameter chunk size for the husk detector's batched
#: JobItem probe. SQLite's ``SQLITE_MAX_VARIABLE_NUMBER`` is 999; 500
#: leaves headroom and matches the repository's evidence-probe chunk.
_HUSK_PROBE_CHUNK = 500


def _job_item_counts_by_instance(
    manager: Any, instance_ids: list[str]
) -> dict[str, int] | None:
    """ONE batched grouped query: JobItem rows per instance, ANY state.

    E3 of the husk predicate (nest-ops shakedown F3). A ``job_queue_items``
    row is real evidence that a dispatch was attempted and mirrored —
    in ANY admission state, soft-deleted included (a soft-deleted job
    still proves a dispatch happened), so there is deliberately NO
    ``deleted_at`` filter. The repository's own helpers cannot answer
    "any row, any state" (``JobRepository.get_by_instance`` filters
    ``deleted_at IS NULL`` and returns only the newest;
    ``find_jobs_by_instance`` filters to the ACTIVE admission states).

    Chunked so the rendered ``IN (...)`` stays inside SQLite's bind
    limit.

    Returns the ``{instance_id: count}`` mapping, or ``None`` when the
    probe could not run — the caller must then NOT flag (a husk verdict
    must not rest on an unavailable leg).
    """
    engine = getattr(manager, "engine", None)
    if engine is None or not instance_ids:
        return None
    counts: dict[str, int] = {}
    try:
        from sqlalchemy import bindparam, text

        stmt = text(
            "SELECT instance_id, COUNT(*) FROM job_queue_items "
            "WHERE instance_id IN :ids GROUP BY instance_id"
        ).bindparams(bindparam("ids", expanding=True))
        with engine.connect() as conn:
            for chunk in chunked(list(instance_ids), _HUSK_PROBE_CHUNK):
                if not chunk:
                    continue
                rows = conn.execute(stmt, {"ids": list(chunk)}).all()
                for instance_id, count in rows:
                    if instance_id:
                        counts[str(instance_id)] = int(count or 0)
    except Exception as exc:  # noqa: BLE001 — read-only probe
        # WARNING, not DEBUG: this leg's failure DEGRADES the husk
        # detector's verdict (it cannot clear a candidate), and the
        # operator must be able to see that in the payload (see
        # ``_husk_flagged_rows`` and the ``evidence_legs`` field).
        logger.warning(
            "instance_read: job-item evidence read failed — the husk "
            "detector's evidence legs are DEGRADED: %s",
            exc,
        )
        return None
    return counts


def _checkpoint_thread_ids(
    manager: Any, instance_ids: list[str]
) -> set[str] | None:
    """Return the set of ``instance_id``s (threads) that HAVE at least
    one row in the ``checkpoints`` table.

    E7 of the husk predicate (never-dispatched husk detector, D1). A
    checkpoint row is the LangGraph evidence that a turn actually
    executed — even when the ``message_queue`` / ``task`` / ``job_queue_items``
    evidence has aged out (the [168 h, infinity) residual band), the
    checkpoint row survives only until the 168 h retention sweep, and a
    row that has EVER run a turn carries one. So "zero checkpoints rows"
    is the third evidence leg: a husk must have NONE.

    Returns the SET of threads with >= 1 checkpoint row (so the caller
    can exclude them), or ``None`` when the leg could not be evaluated
    — the checkpoints table is absent (SQLite unit-test fixtures do not
    create it; graceful degradation, fail-closed: a missing proof never
    produces a flag) OR the probe failed. The caller must then NOT flag
    and must surface the degradation.

    Detection of absence: SQLAlchemy's ``inspect(engine).has_table`` —
    engine-agnostic (works on both SQLite and PostgreSQL), no exception
    is relied on to signal "table missing". A genuine query failure
    (any exception) ALSO returns ``None`` so a broken probe degrades
    instead of silently passing.

    Scope note: only the ``checkpoints`` table is probed. The companion
    ``checkpoint_blobs`` table was measured on the live fleet
    (2026-11-23, ``ensemble_prod``): 1 442 distinct threads carry
    blobs and ALL 1 442 also carry a ``checkpoints`` row — 0 threads
    have blobs without a checkpoints row. The blobs are therefore a
    strict subset of the checkpoints threads, and probing ``checkpoints``
    alone is sound; adding a blobs probe would add no coverage. If a
    future write path ever decouples them, this leg must be revisited.
    """
    engine = getattr(manager, "engine", None)
    if engine is None:
        return None
    if not instance_ids:
        return set()
    try:
        from sqlalchemy import inspect as _sa_inspect

        if not _sa_inspect(engine).has_table("checkpoints"):
            return None
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.warning(
            "instance_read: checkpoint evidence probe could not inspect "
            "the schema — the husk detector's evidence legs are DEGRADED: %s",
            exc,
        )
        return None
    thread_ids: set[str] = set()
    try:
        from sqlalchemy import text, bindparam

        stmt = text(
            "SELECT DISTINCT thread_id FROM checkpoints "
            "WHERE thread_id IN :ids"
        ).bindparams(bindparam("ids", expanding=True))
        with engine.connect() as conn:
            for chunk in chunked(list(instance_ids), _HUSK_PROBE_CHUNK):
                if not chunk:
                    continue
                rows = conn.execute(stmt, {"ids": list(chunk)}).all()
                for (thread_id,) in rows:
                    if thread_id:
                        thread_ids.add(str(thread_id))
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.warning(
            "instance_read: checkpoint evidence read failed — the husk "
            "detector's evidence legs are DEGRADED: %s",
            exc,
        )
        return None
    return thread_ids


def _activity_is_spawn_stamp_only(
    info: dict[str, Any],
    *,
    window_seconds: int = SPAWN_STAMP_WINDOW_SECONDS,
) -> bool:
    """True when the instance's ONLY activity stamp is its SPAWN stamp.

    The REPLACEMENT for the old ``last_activity_at IS NULL`` conjunct
    (2026-11-23 spawn-stamp blind spot). Two shapes qualify:

    * ``last_activity_at`` is ``None`` — the row was never stamped, so
      it was never enqueued. (The pre-fix shape, unchanged.)
    * ``last_activity_at`` falls inside the spawn-stamp window —
      ``created_at`` ≤ stamp ≤ ``created_at + window_seconds`` — so the
      stamp was written by the spawn/enqueue transaction ITSELF, not by
      anything the instance did afterwards.

    Every other shape means the instance HAS been active since it was
    created: a later dispatch, a turn, a revive. Those rows are not
    never-dispatched husks and this predicate keeps excluding them.

    The comparison is done on the ALREADY-NORMALISED ISO strings the
    row carries (``Instance.to_dict()`` renders ``last_activity_at``
    through ``to_utc_iso`` — a tz-naive column value read back as an
    aware UTC ISO string — and ``created_at`` is stored as a VARCHAR
    ISO-8601 string). No SQL cast is involved, so the VARCHAR/TIMESTAMP
    frame mismatch (a naive-UTC column vs an offset-carrying string)
    cannot silently mis-compare: both sides are parsed as ISO-8601 and
    a naive value is read as UTC, the same policy ``_parse_iso``
    applies everywhere else in this module.

    Fail-closed: an unparseable timestamp is NOT treated as a spawn
    stamp (the row is simply not a candidate) — a widened conjunct
    must never rest on a value the scanner could not read.
    """
    activity = info.get("last_activity_at")
    if activity is None:
        return True
    created = _parse_iso(info.get("created_at"))
    stamped = _parse_iso(activity)
    if created is None or stamped is None:
        return False
    delta = (stamped - created).total_seconds()
    # A stamp that PREDATES the creation is not a spawn stamp (it is a
    # clock-skew artefact); it must not widen the conjunct.
    return 0.0 <= delta <= float(window_seconds)


def _husk_gate0(info: dict[str, Any]) -> tuple[str, str]:
    """Gate 0 of the husk detector — returns ``(intent, by_design)``.

    ORDER IS LOAD-BEARING (R7, cycle-2 correction):

    * a PRESENT stamp DECIDES — ``none-by-design`` ⇒ ``stamped`` (exempt);
      an actionable kind ⇒ ``none`` (proceed, even on a conversation
      root — that is how a lost Discord inbound is told apart from
      ``/new``);
    * an ABSENT stamp ⇒ the STRUCTURAL test
      ``_is_user_facing_root(parent_id, source_type)`` — conversation ⇒
      ``inferred`` (exempt, reported separately), work ⇒ ``none``.

    Fail-closed: a missing / non-chat ``source_type`` is WORK. The
    Discord mapping-id signal is DROPPED — it is the normal state, not
    a discriminator.
    """
    # Lazy import: daemon/tools/instance.py imports this module, so a
    # module-level import back into it would close an import cycle.
    from .instance import _is_user_facing_root

    from ..services.dispatch_intent import intent_kind

    metadata = info.get("metadata")
    intent = intent_kind(metadata)
    if intent != "unknown":
        return intent, "stamped" if intent == "none-by-design" else "none"
    source_type = metadata.get("source_type") if isinstance(metadata, dict) else None
    structural = _is_user_facing_root(
        parent_id=info.get("parent_id"), source_type=source_type
    )
    return intent, "inferred" if structural else "none"


def _by_design_row(
    info: dict[str, Any], *, intent: str, by_design: str, age: int
) -> dict[str, Any]:
    """One observed by-design row — evidence for an operator disagreement."""
    from .instance import _is_user_facing_root

    metadata = info.get("metadata")
    source_type = metadata.get("source_type") if isinstance(metadata, dict) else None
    row = _flagged_row(
        info,
        idle_seconds=age,
        detail=(
            f"by-design idle ({by_design}); intent={intent}; "
            "excluded from the husk list and count"
        ),
    )
    row.update(
        {
            "intent": intent,
            "by_design": by_design,
            "parent_id": info.get("parent_id"),
            "source_type": source_type,
            "structural_user_facing_root": _is_user_facing_root(
                parent_id=info.get("parent_id"), source_type=source_type
            ),
        }
    )
    return row


def _husk_row_local_candidate(
    manager: Any,
    info: dict[str, Any],
    *,
    now: datetime,
    terminal_statuses: Any,
    threshold: int,
    gate: tuple[str, str] | None = None,
) -> int | None:
    """The row-local legs of the husk predicate — the candidate's AGE.

    Non-terminal ∧ "the only activity stamp is the SPAWN stamp"
    (``last_activity_at`` is NULL, or it lies inside
    :data:`SPAWN_STAMP_WINDOW_SECONDS` of ``created_at`` — see
    :func:`_activity_is_spawn_stamp_only`) ∧ no children (E4, the
    per-row attach) ∧ no question pack (E5, RAM) ∧ no pause marker (E6)
    ∧ age > threshold. ``None`` means "not a candidate". Gate 0
    (:func:`_husk_gate0`) runs FIRST: a by-design row is never a candidate,
    whatever its other legs. The BATCHED evidence legs (E1/E2/E3) are
    resolved later, for the whole candidate set at once — see
    :func:`_husk_flagged_rows`.

    The activity conjunct used to be ``last_activity_at IS NULL``, which
    was BLIND to the spawned-but-never-dispatched class: the
    spawn/enqueue transaction stamps ``last_activity_at`` itself, so a
    spawn that never dispatched carries a non-NULL stamp and the old
    conjunct could not see it. The replacement keeps the SAME meaning
    ("this instance has never had a turn") while covering both the
    never-enqueued and the spawned-then-swept shapes.
    """
    if info.get("status") in terminal_statuses:
        return None
    _, by_design = gate if gate is not None else _husk_gate0(info)
    if by_design != "none":
        # Stamped / inferred by-design idles are exempt — excluded by
        # NARROWING H, never by widening the evidence expression E.
        return None
    if not _activity_is_spawn_stamp_only(info):
        return None
    age = _seconds_since(info.get("created_at"), now=now)
    if age is None or age <= threshold:
        return None
    if info.get("children"):
        return None
    if _question_pack_of(manager, info.get("instance_id") or "") is not None:
        return None
    if _pause_marker_of(info.get("metadata")) is not None:
        return None
    return age


def _husk_flagged_rows(
    manager: Any,
    candidates: list[tuple[dict[str, Any], int]],
    *,
    threshold: int,
) -> list[dict[str, Any]]:
    """Resolve the BATCHED evidence legs over the husk candidates.

    The candidate list is the output of the row-local filter, run
    per-window while the fleet streamed past. Two batched round trips
    settle it, independent of the candidate count:

    1. ``repo.filter_without_any_evidence_ids`` — the SINGLE-HOMED
       evidence expression (E1 no task rows, E2 no message rows). The
       detector NEVER calls ``filter_never_dispatched_ids``: that
       method's ``idle ∧ version == 1`` conjuncts are a STATE
       signature, not an evidence signature, and would silently
       false-negative a ``running``/``version>1`` evidence-free row
       (D-1 amendment, arch §1.1-§1.2).
    2. the grouped JobItem probe (E3) over the surviving ids.
    3. the ``checkpoints`` table probe (E7) over the surviving ids —
       a thread with ANY checkpoint row has executed a turn and is
       therefore NOT a never-dispatched husk, even in the
       [168 h, infinity) residual band where the other evidence has
       aged out.

    Either leg being UNAVAILABLE (a probe failure, or the checkpoints
    table being absent — SQLite unit-test fixtures do not create it)
    suppresses the verdict for that run: a husk report must never rest
    on a leg the scanner could not actually evaluate.

    Returns ``(flagged, degraded)``:

    * ``flagged`` — the husk rows (unchanged semantics).
    * ``degraded`` — ``True`` when an evidence leg COULD NOT RUN, so
      the reported count is a LOWER BOUND, not the truth. The
      pre-fix shape swallowed the failure into an empty list, and an
      empty husk list is indistinguishable from "there are no husks"
      — a clean ``count: 0`` on a scan that never actually looked.
      The caller surfaces this as the additive ``evidence_legs`` field.
    """
    if not candidates:
        # Nothing to probe — "0 husks" is TRUE, not degraded.
        return [], False
    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        logger.warning(
            "instance_read: husk evidence legs are DEGRADED — no instance "
            "repository is available, so the evidence legs could not run"
        )
        return [], True

    candidate_ids = [
        (info.get("instance_id") or "") for info, _age in candidates
    ]
    try:
        evidence_free = repo.filter_without_any_evidence_ids(candidate_ids)
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.warning(
            "instance_read: husk evidence probe failed — the husk "
            "detector's evidence legs are DEGRADED: %s",
            exc,
        )
        return [], True

    surviving = [iid for iid in candidate_ids if iid in evidence_free]
    if not surviving:
        # E1/E2 cleared EVERY candidate — there is nothing left for the
        # E3/E7 probes to check. "0 husks" is TRUE, not degraded.
        return [], False
    job_counts = _job_item_counts_by_instance(manager, surviving)
    if job_counts is None:
        # The E3 leg could not run — the count is a LOWER BOUND.
        return [], True

    job_free = [iid for iid in surviving if not job_counts.get(iid, 0)]
    if not job_free:
        # E3 cleared EVERY surviving candidate — nothing left for E7.
        # "0 husks" is TRUE, not degraded.
        return [], False
    checkpoint_threads = _checkpoint_thread_ids(manager, job_free)
    if checkpoint_threads is None:
        # The E7 leg could not run — the count is a LOWER BOUND.
        return [], True

    flagged: list[dict[str, Any]] = []
    for info, age in candidates:
        instance_id = info.get("instance_id") or ""
        if instance_id not in evidence_free:
            continue
        if job_counts.get(instance_id, 0):
            continue
        # E7: a thread with ANY checkpoint row has executed a turn —
        # not a never-dispatched husk, even if every other evidence
        # leg is satisfied (the [168 h, infinity) residual band).
        if instance_id in checkpoint_threads:
            continue
        row = _flagged_row(
            info,
            idle_seconds=age,
            detail=(
                "never dispatched: no activity beyond the spawn stamp "
                "(last_activity_at is null, or it lies inside the "
                "spawn-stamp window of created_at), no task, no job "
                "item, no messages, no children, no question pack, no "
                "pause marker, no checkpoint rows; "
                f"age {age}s (threshold {threshold}s)"
            ),
        )
        # Render fields (B-2): the stamp kind and the Gate-0 verdict.
        # Actionable-stamped rows keep their kind; unstamped WORK rows
        # render 'unknown'/'none'.
        row["intent"], row["by_design"] = _husk_gate0(info)
        flagged.append(row)
    return flagged, False


def _build_health_report(
    manager: Any, threshold_seconds: int, *, include_census: bool = False
) -> tuple[list[dict[str, Any]], bool, str, str]:
    """Build the detector rows, the scan-truncated flag and the stop reason.

    NEVER repairs anything.

    ``include_census`` gates the ONE-TIME CLEANUP CENSUS detector (D13 /
    §12). It is TRUE only for an ``ari`` caller (the body gate in
    ``instance_health``); every other caller's payload carries the same
    seven wedge detectors it always did, byte-identically.

    THE SCAN IS AN OFFSET WINDOW LOOP (F4b)
    ---------------------------------------
    The old shape read ONE window (``limit=FLEET_SCAN_LIMIT``) of the
    NEWEST rows and threw the rest away: the OLDEST rows — the day-scale
    never-dispatched husks — were invisible, and the blind spot was
    reported as a constant ``False``. The walk now covers the whole
    fleet, window by window, and says WHY it stopped.

    Invariants (each one is pinned):

    * ``total`` is captured from the FIRST window ONLY and is never
      reassigned. A concurrent INSERT at the front of the
      ``created_at DESC`` order shifts every later row down, so a
      recomputed total would make the walk stop early and silently skip
      the tail — the exact rows the husks live in.
    * The walk breaks ONLY on an EMPTY window (end of set) or a cap
      (window count / wall-clock). It NEVER breaks on
      ``len(read) >= total``.
    * Rows are consumed PER WINDOW: only the FLAGGED rows, a compact
      ``instance_id -> status`` map and the job-active rows survive the
      loop. The whole fleet is never materialized.
    * ``scan_stop_reason`` says why the walk stopped —
      ``end_of_set`` / ``window_cap`` / ``time_budget``.

    Returns:
        ``(detectors, scan_truncated, scan_stop_reason, evidence_legs)``.

        ``evidence_legs`` is ``"ok"`` or ``"degraded"`` — the state of
        the husk detector's batched EVIDENCE legs (the E1/E2 message +
        task probe and the E3 JobItem probe). ``"degraded"`` means a
        leg COULD NOT RUN, so the husk count is a LOWER BOUND rather
        than the truth; the pre-fix shape swallowed the failure into
        an empty list and the operator could not tell "0 husks" from
        "the scan never looked".
    """
    from ..constants import ALIVE_INSTANCE_STATUSES, TERMINAL_INSTANCE_STATUSES

    now = datetime.now(timezone.utc)
    deadline = time.monotonic() + FLEET_SCAN_TIME_BUDGET_SECONDS
    repo = getattr(manager, "_instance_repository", None)
    task_repo = getattr(manager, "_task_repo", None)

    # ── the job-active instance ids (detector 4's global query) ──────
    # Taken ONCE, before the walk: the detector needs the set of
    # instances owning an ACTIVE job item — including ids that are NOT
    # in the fleet at all (a deleted instance with a live job row is
    # still a zombie). The rows that ARE in the fleet are picked up
    # during the walk (the detail map below); the ids that are NOT are
    # reported as "missing" — the pre-existing semantics.
    job_active_ids: set[str] = set()
    job_active_rows: dict[str, dict[str, Any]] = {}
    try:
        from sqlalchemy import text

        engine = getattr(manager, "engine", None)
        if engine is not None:
            with engine.connect() as conn:
                active_rows = conn.execute(
                    text(
                        "SELECT DISTINCT instance_id FROM job_queue_items "
                        "WHERE admission_state = 'active' "
                        "AND instance_id IS NOT NULL"
                    )
                ).all()
            job_active_ids = {str(r[0]) for r in active_rows if r[0]}
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: zombie-pending scan failed: %s", exc)

    # ── the per-detector accumulators ───────────────────────────────
    # Only FLAGGED rows are retained — the fleet itself is never kept.
    stale_running: list[dict[str, Any]] = []
    dead_parent: list[dict[str, Any]] = []
    paused_no_task: list[dict[str, Any]] = []
    zombie_pending: list[dict[str, Any]] = []
    orphans: list[dict[str, Any]] = []
    failed_unreported: list[dict[str, Any]] = []
    # The husk detector's row-local candidates: (row, age-since-created).
    # The id list is the ONLY thing that survives the walk — the batched
    # evidence legs are resolved once, after the loop.
    husk_candidates: list[tuple[dict[str, Any], int]] = []
    # The census's chat-origin candidates (cheap field checks only during
    # the walk; the per-row classification reads run ONCE after the loop).
    census_candidates: list[dict[str, Any]] = []
    # Gate-0 exemptions are OBSERVED but never counted as husks (R6):
    # stamped none-by-design vs pre-stamp structural conversation.
    by_design_stamped: list[dict[str, Any]] = []
    by_design_inferred: list[dict[str, Any]] = []

    # Compact cross-row state: the ONLY per-row field a detector needs
    # from another row is the parent's STATUS.
    status_by_id: dict[str, str] = {}
    # A parent's status is resolved at most ONCE per report.
    parent_status_cache: dict[str, str | None] = {}
    # The rows the detectors have already PROCESSED (the tidier fold).
    #
    # A concurrent INSERT at the front of the ``created_at DESC`` order
    # shifts every later row down, so the LAST row of window N is
    # served AGAIN at the head of window N+1. The id-keyed maps
    # (``status_by_id`` / ``job_active_rows`` / ``parent_status_cache``)
    # dedupe on their own — they are keyed by id. The LIST-backed
    # accumulators (``stale_running`` / ``dead_parent`` /
    # ``paused_no_task`` / ``orphans`` / ``failed_unreported`` /
    # ``husk_candidates``) do NOT: a row served twice was APPENDED
    # twice, so the payload's counts and ``total_flagged`` were
    # inflated by exactly the drift the F4b walk exists to survive.
    # This set closes the gap for EVERY accumulator at once.
    seen_ids: set[str] = set()

    total_first: int | None = None
    reached_end_of_set = False
    stop_reason = "end_of_set"
    window_index = 0
    while window_index < FLEET_SCAN_MAX_WINDOWS:
        if time.monotonic() >= deadline:
            stop_reason = "time_budget"
            break
        rows, total, _repo_truncated = manager.list_instances(
            limit=FLEET_SCAN_LIMIT, offset=window_index * FLEET_SCAN_LIMIT,
            include_descendants=INSTANCE_LIST_INTERNAL_INCLUDE_DESCENDANTS_DEFAULT,
        )
        if total_first is None:
            # FIRST window only — never reassigned (see the docstring).
            total_first = total
        if not rows:
            reached_end_of_set = True
            stop_reason = "end_of_set"
            break

        # Pass 1 — the window's statuses, so a child can resolve a
        # parent that sits in the SAME window (the common case).
        for info in rows:
            instance_id = info.get("instance_id")
            if instance_id:
                status_by_id[instance_id] = info.get("status")

        # Pass 2 — the detectors, per row, streaming.
        for info in rows:
            instance_id = info.get("instance_id") or ""
            if instance_id:
                if instance_id in seen_ids:
                    # This row was already processed in an EARLIER
                    # window (the concurrent-insert drift shape). The
                    # detectors below are all list-backed, so without
                    # this guard the row would be counted TWICE.
                    continue
                seen_ids.add(instance_id)
            status = info.get("status")

            # ── 1. stale-running ────────────────────────────────────
            # The LINEAGE-MAX aggregate (R4, hard): `last_activity_at`
            # FREEZES on a waiting_children parent while a descendant
            # streams mid-LLM, so a per-row check false-positives on
            # every live parent.
            if status == "running":
                activity = _lineage_max_activity(manager, instance_id)
                idle = _seconds_since(
                    activity if activity else info.get("last_activity_at"), now=now
                )
                if idle is not None and idle > threshold_seconds:
                    stale_running.append(
                        _flagged_row(
                            info,
                            idle_seconds=idle,
                            detail=(
                                f"no activity in the lineage for {idle}s "
                                f"(threshold {threshold_seconds}s)"
                            ),
                        )
                    )

            # ── 2. waiting-on-a-dead-parent ──────────────────────────
            if status == "waiting_children":
                parent_id = info.get("parent_id") or None
                if parent_id:
                    parent_status = _parent_status_of(
                        repo, status_by_id, parent_id, parent_status_cache
                    )
                    if parent_status not in ALIVE_INSTANCE_STATUSES:
                        idle = _seconds_since(info.get("last_activity_at"), now=now)
                        if idle is None or idle > threshold_seconds:
                            dead_parent.append(
                                _flagged_row(
                                    info,
                                    idle_seconds=idle,
                                    detail=(
                                        f"waiting on children; parent {parent_id} is "
                                        f"{parent_status or 'missing'}"
                                    ),
                                )
                            )

            # ── 3. question-paused-without-task-row ──────────────────
            if status == "paused":
                idle = _seconds_since(info.get("last_activity_at"), now=now)
                if idle is not None and idle > threshold_seconds:
                    if _question_pack_of(manager, instance_id) is None:
                        if not _has_live_task(task_repo, instance_id):
                            marker = _pause_marker_of(info.get("metadata"))
                            deliberate = bool(marker) and marker.get("deliberate") is True
                            paused_no_task.append(
                                _flagged_row(
                                    info,
                                    idle_seconds=idle,
                                    detail=(
                                        "paused, aged, no live turn and no pending question"
                                        + (
                                            " (DELIBERATE PARK — not a wedge)"
                                            if deliberate
                                            else ""
                                        )
                                    ),
                                )
                            )

            # ── 4. zombie-pending (the row half) ─────────────────────
            # The OTHER half — instances with an active job row that
            # are NOT in the fleet at all — is settled after the walk.
            if instance_id and instance_id in job_active_ids:
                job_active_rows[instance_id] = info

            # ── 5. orphans ───────────────────────────────────────────
            if status != "waiting_children" and status not in TERMINAL_INSTANCE_STATUSES:
                parent_id = info.get("parent_id") or None
                if parent_id:
                    parent_status = _parent_status_of(
                        repo, status_by_id, parent_id, parent_status_cache
                    )
                    if parent_status not in ALIVE_INSTANCE_STATUSES:
                        orphans.append(
                            _flagged_row(
                                info,
                                idle_seconds=_seconds_since(
                                    info.get("last_activity_at"), now=now
                                ),
                                detail=(
                                    f"parent {parent_id} is {parent_status or 'missing'}; "
                                    "this instance is still live"
                                ),
                            )
                        )

            # ── 6. failed-with-unreported-result ─────────────────────
            if status in ("failed", "error"):
                children = info.get("children") or []
                if children:
                    failed_unreported.append(
                        _flagged_row(
                            info,
                            idle_seconds=_seconds_since(
                                info.get("last_activity_at"), now=now
                            ),
                            detail=(
                                f"failed with {len(children)} descendant(s); the child's "
                                "report may never have been delivered"
                            ),
                        )
                    )

            # ── 7. never-dispatched-husk (the ROW-LOCAL legs) ────────
            # Only the cheap legs run here (F3, D-1): non-terminal,
            # never active, aged, no children, no pending question, no
            # pause marker. The BATCHED evidence legs (E1/E2/E3) are
            # settled once, after the walk, over the whole candidate
            # set — two round trips for the whole report, independent
            # of the fleet size.
            gate = _husk_gate0(info)
            candidate_age = _husk_row_local_candidate(
                manager,
                info,
                now=now,
                terminal_statuses=TERMINAL_INSTANCE_STATUSES,
                threshold=DEFAULT_HUSK_MIN_AGE_SECONDS,
                gate=gate,
            )
            if candidate_age is not None:
                husk_candidates.append((info, candidate_age))

            # ── the CENSUS candidate prefilter (D13) ─────────────────
            # Cheap ONLY: a chat-origin marker on the row (no per-row DB
            # read inside the walk). Classification runs post-loop.
            if include_census:
                _meta = info.get("metadata")
                _meta = _meta if isinstance(_meta, dict) else {}
                if _meta.get("original_source") or (
                    _meta.get("source_type") in _CENSUS_CHAT_SOURCE_TYPES
                ):
                    census_candidates.append(info)
            elif gate[1] != "none":
                # Only report a by-design row if it would OTHERWISE have
                # been a husk candidate — the exemption is the only thing
                # that removed it. Re-run the row-local legs with the
                # gate forced to WORK (no DB writes, cheap probes).
                otherwise_age = _husk_row_local_candidate(
                    manager,
                    info,
                    now=now,
                    terminal_statuses=TERMINAL_INSTANCE_STATUSES,
                    threshold=DEFAULT_HUSK_MIN_AGE_SECONDS,
                    gate=("unknown", "none"),
                )
                if otherwise_age is not None:
                    observed = _by_design_row(
                        info,
                        intent=gate[0],
                        by_design=gate[1],
                        age=otherwise_age,
                    )
                    if gate[1] == "inferred":
                        by_design_inferred.append(observed)
                    else:
                        by_design_stamped.append(observed)

        window_index += 1
    else:
        # The window cap fired without ever seeing an empty window.
        stop_reason = "window_cap"

    # ── 4. zombie-pending (the missing-instance half) ───────────────
    for instance_id in sorted(job_active_ids):
        info = job_active_rows.get(instance_id)
        status = info.get("status") if info else None
        if status in ALIVE_INSTANCE_STATUSES:
            continue
        if _has_live_task(task_repo, instance_id):
            continue
        zombie_pending.append(
            _flagged_row(
                info
                or {
                    "instance_id": instance_id,
                    "agent_id": None,
                    "status": status,
                    "metadata": {},
                },
                idle_seconds=None,
                detail=(
                    "job item is ACTIVE but the instance is "
                    f"{status or 'missing'} and owns no task row"
                ),
            )
        )

    detectors: list[dict[str, Any]] = [
        {
            "detector": "stale-running",
            "instances": stale_running,
            "count": len(stale_running),
            # NO observable classify-only counterpart on the stale-task
            # recovery sweep — an honest gap, declared.
            "disagreement_pin": None,
        },
        {
            "detector": "waiting-on-a-dead-parent",
            "instances": dead_parent,
            "count": len(dead_parent),
            # OBSERVABLE counterpart — the disagreement test runs two
            # independent code paths over one labelled corpus.
            "disagreement_pin": "WaitingChildrenWatchdog.wedge_episodes()",
        },
        {
            "detector": "question-paused-without-task-row",
            "instances": paused_no_task,
            "count": len(paused_no_task),
            # The sweep's predicate is DOCUMENTED in its docstring but its
            # selectors are private — the pin is fixture-labelled, which
            # is materially weaker than an executable counterpart.
            "disagreement_pin": "stale_pause_sweep (documented classification)",
        },
        {
            "detector": "zombie-pending",
            "instances": zombie_pending,
            "count": len(zombie_pending),
            # The one public method is a RECONCILER (mutating); the
            # predicate is documented — the pin is fixture-labelled.
            "disagreement_pin": (
                "job_recovery_service.reconcile_drift_states "
                "(documented classification)"
            ),
        },
        {
            "detector": "orphans",
            "instances": orphans,
            "count": len(orphans),
            # OBSERVABLE counterpart.
            "disagreement_pin": "OrphanWatcherSweepService.counters()",
        },
        {
            "detector": "failed-with-unreported-result",
            "instances": failed_unreported,
            "count": len(failed_unreported),
            # NO observable classify-only counterpart — an honest gap.
            "disagreement_pin": None,
        },
    ]

    # ── 7. never-dispatched-husk (the BATCHED evidence legs) ────────
    # Appended LAST: a pure addition, so the six existing detector
    # indices stay stable for any consumer that reads them positionally.
    husk_flagged, evidence_degraded = _husk_flagged_rows(
        manager, husk_candidates, threshold=DEFAULT_HUSK_MIN_AGE_SECONDS
    )
    # The payload speaks the STRING vocabulary; the helper speaks
    # booleans. One conversion, one seam.
    evidence_legs = "degraded" if evidence_degraded else "ok"
    detectors.append(
        {
            "detector": "never-dispatched-husk",
            "instances": husk_flagged,
            "count": len(husk_flagged),
            # Gate-0 exemptions are reported separately — never in the
            # husk list or its count (R6). Stamped = positive declaration;
            # inferred = pre-stamp structural conversation.
            "by_design_stamped": by_design_stamped,
            "by_design_inferred": by_design_inferred,
            # The evidence-leg state, ON THE ROW THAT CARRIES THE COUNT:
            # "degraded" means an evidence leg could not run, so this
            # count is a LOWER BOUND. Without it, a failed probe and a
            # genuinely empty husk set look identical.
            "evidence_legs": evidence_legs,
            # D-1 amendment (arch §1.2 item 6): the containment holds on
            # the EVIDENCE conjuncts only. The canonical twins carry a
            # STATE signature (idle ∧ version==1) on top of the same
            # evidence, so "husk ⊆ canonical ghost set" would be FALSE —
            # a paused evidence-free row is a husk and not a canonical
            # ghost.
            "disagreement_pin": (
                "ChildReportsService._ghost_child_filter / "
                "InstanceRepository.filter_never_dispatched_ids "
                "(both compose the single-homed strict-state factory "
                "never_dispatched_state_expr; the EVIDENCE signature — zero "
                "message_queue rows, zero task rows, comes from the "
                "single-homed expression never_dispatched_evidence_expr). "
                "EVIDENCE-CONJUNCT CONTAINMENT ONLY: every husk-flagged "
                "row satisfies no-message-rows AND no-task-rows (via "
                "that shared expression) AND non-terminal AND "
                "spawn-stamp-only activity (last_activity_at IS NULL OR "
                "last_activity_at within SPAWN_STAMP_WINDOW_SECONDS of "
                "created_at) AND age > "
                "DEFAULT_HUSK_MIN_AGE_SECONDS. The husk set is NOT a "
                "subset of the canonical ghost set — that set adds the "
                "idle ∧ version==1 state conjuncts, which are not "
                "evidence."
            ),
        }
    )

    # ── 8. supersession-census (D13; ARIs-only, ADVISORY) ───────────
    # Appended LAST for the same positional-stability reason as the husk
    # detector, and ONLY for the ari caller (include_census). Read-only.
    if include_census:
        detectors.append(
            _build_supersession_census(manager, census_candidates, now=now)
        )

    # F4b: the flag is TRUE when the walk did NOT cover the fleet —
    # either fewer distinct rows than the count promised, or the walk
    # stopped on a cap without ever seeing the end of the set.
    distinct_read = len(status_by_id)
    scan_truncated = bool(
        (total_first is not None and distinct_read < total_first)
        or (not reached_end_of_set)
    )

    return detectors, scan_truncated, stop_reason, evidence_legs


def _marginalize_census(census: Any) -> tuple[
    dict[str, int], dict[str, int], dict[str, int], int, int, bool
]:
    """Marginalize the fleet census into the three count maps.

    ONE place for the marginalization (the tidier fold): the agent
    buckets, the status buckets and the liveness buckets, plus the
    reconciliation triple (``total_rows`` / ``counted_rows`` /
    ``reconciled``).

    A NULL group key lands in the ``"unknown"`` bucket — the
    repository hands the key over AS ``None`` (never the literal
    string ``"None"``, which would be a TRUTHY key and would defeat
    the ``or "unknown"`` fallback).

    Liveness is a pure function of status — the canonical map, no fork,
    no extra query. NOTE (F2): ``idle`` is a STATUS bucket only.
    ``_STATUS_CANONICAL_MAP`` maps idle → "processing", so
    ``counts_by_liveness`` deliberately has NO ``idle`` key.

    Returns:
        ``(counts_by_agent, counts_by_status, counts_by_liveness,
        total_rows, counted_rows, reconciled)``.
    """
    counts_by_agent: dict[str, int] = {}
    counts_by_status: dict[str, int] = {}
    for status, agent_id, count in census.groups:
        agent_key = agent_id or "unknown"
        status_key = status or "unknown"
        counts_by_agent[agent_key] = counts_by_agent.get(agent_key, 0) + count
        counts_by_status[status_key] = counts_by_status.get(status_key, 0) + count

    counts_by_liveness: dict[str, int] = {}
    for status_key, count in counts_by_status.items():
        liveness = _liveness_for(status_key)
        counts_by_liveness[liveness] = counts_by_liveness.get(liveness, 0) + count

    total_rows = int(census.total)
    counted_rows = sum(counts_by_status.values())
    reconciled = counted_rows == total_rows
    return (
        counts_by_agent,
        counts_by_status,
        counts_by_liveness,
        total_rows,
        counted_rows,
        reconciled,
    )


def _build_capacity_summary(manager: Any) -> dict[str, Any]:
    """Build the capacity payload — counts, queue depth, pool, DLQ.

    The census half is ONE grouped query over the WHOLE fleet (F2): the
    old shape counted a bounded window in Python, so its
    ``counts_by_status`` summed to the window size while
    ``instance_list.total_matching`` reported the real fleet — two true
    numbers that could not reconcile. See
    ``SQLModelInstanceRepository.count_fleet_by_status_and_agent`` for
    the query shape and the KB-exclusion contract.

    Worker-pool busy count is derived via ``count_busy_workers``; if the
    binding is unreadable, ``worker_pool["busy"]`` is ``None`` (unknown)
    — never a fabricated 0.
    """
    repo = getattr(manager, "_instance_repository", None)
    if repo is None or not hasattr(repo, "count_fleet_by_status_and_agent"):
        raise RuntimeError(
            "fleet census unavailable: the instance repository does not "
            "expose count_fleet_by_status_and_agent"
        )
    census = repo.count_fleet_by_status_and_agent(exclude_kb=True)

    (
        counts_by_agent,
        counts_by_status,
        counts_by_liveness,
        total_rows,
        counted_rows,
        reconciled,
    ) = _marginalize_census(census)

    # Queue depth — one grouped query across queues and admission states.
    queue_depth: list[dict[str, Any]] = []
    try:
        from sqlalchemy import text

        engine = getattr(manager, "engine", None)
        if engine is not None:
            with engine.connect() as conn:
                qrows = conn.execute(
                    text(
                        "SELECT COALESCE(q.queue_name, 'default') AS qname, "
                        "SUM(CASE WHEN i.admission_state = 'queued' THEN 1 "
                        "ELSE 0 END) AS pending, "
                        "SUM(CASE WHEN i.admission_state = 'active' THEN 1 "
                        "ELSE 0 END) AS active, "
                        "SUM(CASE WHEN i.admission_state = 'dead' THEN 1 "
                        "ELSE 0 END) AS dead "
                        "FROM job_queue_items i "
                        "LEFT JOIN job_queues q ON q.queue_id = i.queue_id "
                        "GROUP BY COALESCE(q.queue_name, 'default') "
                        "ORDER BY COALESCE(q.queue_name, 'default')"
                    )
                ).all()
            queue_depth = [
                {
                    "queue_name": str(r[0]),
                    "pending": int(r[1] or 0),
                    "active": int(r[2] or 0),
                    "dead": int(r[3] or 0),
                }
                for r in qrows
            ]
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: queue-depth read failed: %s", exc)

    # Worker pool — size / busy / idle / saturated.
    worker_pool: dict[str, Any] = {
        "size": 0,
        "busy": 0,
        "idle": 0,
        "saturated": False,
    }
    pool = getattr(manager, "_worker_pool", None)
    if pool is not None:
        try:
            stats = pool.get_stats()
            size = int(stats.get("num_workers") or 0)
            # Read ONCE; absent OR empty `_workers` is UNKNOWN, not 0 —
            # agreeing with the metric site (_busy_count returns None).
            workers = getattr(pool, "_workers", None)
            busy = None
            if workers:
                try:
                    from ..services.worker_busy import count_busy_workers

                    busy = count_busy_workers(workers)
                except Exception as exc:  # noqa: BLE001 — unreadable binding
                    logger.error(
                        "instance_read: worker-pool busy derivation failed: %s",
                        exc,
                    )
                    busy = None
            worker_pool = {
                "size": size,
                "busy": busy,
                "idle": (max(0, size - busy) if busy is not None else None),
                "saturated": (bool(size) and busy >= size)
                if busy is not None
                else None,
            }
        except Exception as exc:  # noqa: BLE001 — read-only probe
            logger.debug("instance_read: worker-pool read failed: %s", exc)

    # DLQ depth.
    dlq_depth = 0
    try:
        from ..services.dead_letter_service import get_dead_letter_service

        dlq_depth = int(get_dead_letter_service().count_dlq())
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: dlq depth read failed: %s", exc)

    # F5: the CANONICAL dead-job measure, derived from data already in
    # hand — zero extra queries. `dlq_depth` and the per-queue `dead`
    # column are TWO TRUE FACTS ABOUT TWO DIFFERENT TABLES, not a
    # contradiction: `dlq_depth` counts the legacy `dead_letter_items`
    # SNAPSHOT rows (DLQ-service writes only, retention-pruned) while
    # `dead` counts `job_queue_items` in the terminal `dead` admission
    # state (canonical — a dead job can exist with no snapshot row, the
    # drift-recovery path finalizes to `dead` directly). The payload
    # carries both plus a one-line note so an operator reading raw JSON
    # does not have to consult the docstring.
    dead_jobs_total = sum(int(row.get("dead") or 0) for row in queue_depth)

    # The Tier-2 reconciliation surface (W4).
    audit_pending = {"count": 0, "oldest_age_seconds": None}
    try:
        from ..repositories.instance_ops.repository import InstanceOpsAuditRepository

        engine = getattr(manager, "engine", None)
        if engine is not None:
            audit_repo = InstanceOpsAuditRepository(engine)
            audit_pending = {
                "count": audit_repo.count_pending(),
                "oldest_age_seconds": audit_repo.oldest_pending_age_seconds(),
            }
    except Exception as exc:  # noqa: BLE001 — read-only probe
        logger.debug("instance_read: audit_pending read failed: %s", exc)

    return {
        "counts_by_agent": counts_by_agent,
        "counts_by_status": counts_by_status,
        "counts_by_liveness": counts_by_liveness,
        "queue_depth": queue_depth,
        "worker_pool": worker_pool,
        "dlq_depth": dlq_depth,
        "dead_jobs_total": dead_jobs_total,
        "dlq_note": (
            "dlq_depth counts dead_letter_items snapshot rows "
            "(DLQ-service writes only, retention-pruned); "
            "dead_jobs_total counts job_queue_items in the 'dead' "
            "admission state (canonical). They measure different tables."
        ),
        "audit_pending": audit_pending,
        # F2: the reconciliation block. `counted_rows` and `total_rows`
        # are two INDEPENDENT computations of the same number over the
        # same WHERE; `reconciled` is their explicit agreement flag.
        "totals": {
            "total_rows": total_rows,
            "counted_rows": counted_rows,
            # The census no longer reads a bounded window, so this key
            # is False BY CONSTRUCTION. It stays for shape stability —
            # consumers (and the _full_doc_ contract) read it.
            "scan_truncated": False,
            "reconciled": reconciled,
            "note": (
                "counts_by_status is computed over the FULL fleet with one "
                "GROUP BY query (no scan window). total_rows is the COUNT(*) "
                "over the same WHERE (KB agents excluded) — the same number "
                "instance_list reports as total_matching for an UNFILTERED "
                "call. counted_rows is the sum of counts_by_status; "
                "reconciled = (counted_rows == total_rows). A FILTERED "
                "instance_list page is a different population: with a "
                "status filter its total_matching counts only the matching "
                "rows, so do not compare it to these totals. reconciled="
                "false can transiently reflect a write landing between the "
                "two statements of this scan."
            ),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        # F2: the census no longer scans a bounded window — the flag is
        # False by construction, never a copied constant.
        "scan_truncated": False,
    }
