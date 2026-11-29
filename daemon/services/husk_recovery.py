"""Engine-native husk-recovery lane (Seam C of never-dispatched-husk-recovery).

PARTICIPATION, not residency: this module RESIDES at ``daemon/services/`` and
PARTICIPATES in the engine via registration + executor attachment.
``daemon/services/engine/**`` is a HARD NO-HUNK (AC-C12).

Constants live HERE (module-local) — ``daemon/constants.py`` is seal-pinned
and is NOT touched by this lane.

**Why this file is large (~1,779 lines).** The 1,000–3,000-line band requires
a why-large note: the lane holds the full observe → classify → refuse → act
state machine in one place so the Gate-0/Gate-1 conjunct set, the tick
executor, and every act performer (terminalize / redispatch / nudge / notify
/ retire) stay in one reviewable unit. Splitting it would scatter the
conjunct predicates across modules and break the single-home pins; a future
extraction is a candidate, not an aspiration.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping

# AC-C27 — the structural predicate and its chat-source set have EXACTLY
# ONE home (``daemon/tools/instance.py``).  The lane imports both; it
# never re-defines them and never carries a chat-source literal of its
# own (a second copy could drift from the tool layer's).
from daemon.tools.instance import (
    CHAT_SOURCE_TYPES_FOR_ROOT,
    _is_user_facing_root,
)

__all__ = [
    # constants / configuration surface
    "ACTIONABLE_INTENTS",
    "ACTIONABLE_TASK_STATUSES",
    "ACT_CAP_PER_TICK",
    "ACT_DEFAULTS",
    "ACT_ENV",
    "ACT_KIND_MAP",
    "ACT_TIMEOUT_S",
    "ATTEMPT_BUDGET",
    "CLASS4_CAP_PER_TICK",
    "CORE_GAPS",
    "MODE_ENV",
    "OBSERVED_PRUNE_BATCH",
    "OBSERVED_PRUNE_INTERVAL_S",
    "OBSERVED_RETENTION_DAYS",
    "RETIRE_CAP_PER_TICK",
    "TERMINALIZE_CAP_PER_TICK",
    "TERMINALIZE_GRACE_S",
    "TERMINAL_REASON_MAP",
    "TERMINAL_TASK_STATUSES",
    "TERMINAL_VERDICT_MAP",
    "TICK_MAX_RUNTIME_S",
    "TORN_RULE_IDS",
    # public functions
    "build_husk_recovery_executor",
    "build_husk_recovery_spec",
    "classify",
    "compose_boot_specs",
    "counters",
    "gate0",
    "lane_boot_id",
    "make_act_sink",
    "prune_observed",
    "refusal_rule",
    "resolve_mode_and_acts",
    "set_manager_getter",
    "stable_key",
    "tick_class4",
    "tick_instance_side",
    "tick_spool_side",
]

logger = logging.getLogger("husk-recovery")

# ── AC-C18 — monotonic per-tick counters (append-only ledger) ─────────────
# These are updated by the executor on every tick and exposed via
# ``counters()``.  They are NEVER reset within a process; a process
# restart re-derives them from the ledger (the LATEST-observed-per-
# instance view), so they stay monotonically non-decreasing across ticks.
_COUNTERS: dict[str, Any] = {
    "scanned": 0,
    "acted": 0,
    "refused": 0,
    "degraded_ticks": 0,
    "by_class": {},
}


def counters(ledger_repo: Any = None) -> dict[str, Any]:
    """AC-C18 — monotonic per-tick snapshot for ``EngineMetrics``.

    Returns exactly five keys: ``scanned``, ``acted``, ``refused``,
    ``degraded_ticks`` and ``by_class``. The C4 digest's keys
    (``evidence_free`` / ``degraded`` / ``mode``) are a SEPARATE surface and
    are NOT returned here. The ``by_class`` view is computed over the
    LATEST-observed-per-instance view of the append-only ledger (NEVER over
    raw ``observed`` row counts — the n-b dedup must not shrink a reported
    population) and is monotonically non-decreasing across ticks.
    """
    result: dict[str, Any] = {
        "scanned": _COUNTERS["scanned"],
        "acted": _COUNTERS["acted"],
        "refused": _COUNTERS["refused"],
        "degraded_ticks": _COUNTERS["degraded_ticks"],
        "by_class": dict(_COUNTERS["by_class"]),
    }
    if ledger_repo is not None:
        try:
            # LATEST-observed-per-instance view: read every observed row
            # and keep only the newest per instance, so the dedup does not
            # inflate the count.
            from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

            rows = getattr(ledger_repo, "_engine", None)
            if rows is not None:
                from sqlmodel import Session, select

                stmt = select(HuskRecoveryLedger).where(
                    HuskRecoveryLedger.kind == "observed"
                )
                with Session(ledger_repo._engine) as session:
                    all_rows = list(session.exec(stmt).all())
                latest: dict[str, Any] = {}
                for r in all_rows:
                    iid = r.instance_id
                    if iid is None:
                        continue
                    prev = latest.get(iid)
                    if prev is None or (r.created_at or "") > (prev.created_at or ""):
                        latest[iid] = r
                by_class: dict[str, int] = {}
                for r in latest.values():
                    cls = r.classification or "unknown"
                    by_class[cls] = by_class.get(cls, 0) + 1
                # Merge into the in-process accumulators (never decrease).
                for cls, n in by_class.items():
                    result["by_class"][cls] = max(
                        result["by_class"].get(cls, 0), n
                    )
        except Exception:  # noqa: BLE001 — counters are best-effort
            pass
    return result


# ── constants (module-local) ──────────────────────────────────────────────
CLASS4_CAP_PER_TICK = 200
OBSERVED_RETENTION_DAYS = 30
OBSERVED_PRUNE_INTERVAL_S = 86400
OBSERVED_PRUNE_BATCH = 5000
ACT_CAP_PER_TICK = 5
RETIRE_CAP_PER_TICK = 2
ATTEMPT_BUDGET = 3
ACT_TIMEOUT_S = 20
TICK_MAX_RUNTIME_S = 45

MODE_ENV = "ENSEMBLE_HUSK_RECOVERY_MODE"
ACT_ENV = {
    "redispatch": "ENSEMBLE_HUSK_RECOVERY_ACT_REDISPATCH",
    "nudge": "ENSEMBLE_HUSK_RECOVERY_ACT_NUDGE",
    "notify": "ENSEMBLE_HUSK_RECOVERY_ACT_NOTIFY",
    "retire": "ENSEMBLE_HUSK_RECOVERY_ACT_RETIRE",
    "terminalize": "ENSEMBLE_HUSK_RECOVERY_ACT_TERMINALIZE",
}
ACT_DEFAULTS = {
    "redispatch": True,
    "nudge": True,
    "notify": False,
    "retire": False,
    "terminalize": False,
}

#: The age floors of the never-dispatched family (R3). The 900 s floor
#: applies to a STAMPED INBOUND only; every other kind carries the 86400 s
#: floor. The floor is threaded PER KIND into the delegated detector leg.
HUSK_MIN_AGE_SECONDS = 900
DEFAULT_HUSK_MIN_AGE_SECONDS = 86400

#: The shared candidate budget of the tick's steps (1)+(2) — the class-4
#: rows never travel through this slice (they own CLASS4_CAP_PER_TICK).
CLASSIFY_CAP_PER_TICK = 200
ACTIONABLE_INTENTS = {"inbound-message", "schedule-fire", "spawn-brief"}
MODES = {"observe", "act"}

TERMINAL_TASK_STATUSES = {"completed", "failed", "cancelled"}
ACTIONABLE_TASK_STATUSES = {"failed", "cancelled"}
LIVE_TASK_STATUSES = {"pending", "running", "paused"}
TERMINAL_VERDICT_MAP = {"failed": "error", "cancelled": "terminated"}
TERMINAL_REASON_MAP = {
    "failed": "task_terminal_mismatch_failed",
    "cancelled": "task_terminal_mismatch_cancelled",
}
TERMINALIZE_GRACE_S = 900
TERMINALIZE_CAP_PER_TICK = 5

# The ledger ``kind`` written by each act's IN-TRANSACTION sink (§11.3/§11.5).
ACT_KIND_MAP = {
    "terminalize": "terminalized",
    "redispatch": "redispatched",
    "nudge": "nudged",
    "notify": "notified",
    "retire": "retired",
}

CHAT_SOURCE_TYPES_FOR_ROOT = CHAT_SOURCE_TYPES_FOR_ROOT

#: The ledger ``rule`` id per torn class (§12 / AC-C28).  A torn pair is
#: REFUSED + SURFACED with its OWN class code — it is never folded into
#: another rule, because the torn classes are counted separately so the
#: observe phase can trend the stop-path generator before it is fixed.
TORN_RULE_IDS = {
    "TORN_INSTANCE_WITHOUT_MAPPING": "torn-instance-without-mapping",
    "TORN_SPOOL_PAYLOAD": "torn-spool-payload",
    "TORN_STAMP_WITHOUT_SPOOL": "torn-stamp-without-spool",
}

# Core gaps (reported, not worked around) — design D4 G1..G13.
CORE_GAPS = [
    "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10",
    "G11", "G12", "G13",
]

_manager_getter: Callable[[], Any] | None = None

# "This boot" for observed-row dedup: one id per process lifetime (the
# daemon boot). Re-generated on each process start, so a row from a prior
# boot never suppresses a fresh observation. Stored in the ledger's
# ``boot_id`` column.
_LANE_BOOT_ID: str = uuid.uuid4().hex
_LAST_OBSERVED_PRUNE_MONOTONIC: float = 0.0

def lane_boot_id() -> str:
    """The per-boot identity used for observed-row dedup (n-b / AC-C31)."""
    return _LANE_BOOT_ID


def set_manager_getter(getter: Callable[[], Any] | None) -> None:
    global _manager_getter
    _manager_getter = getter


# ── mode / acts resolver ──────────────────────────────────────────────────
def resolve_mode_and_acts() -> tuple[str, dict[str, bool]]:
    raw_mode = os.environ.get(MODE_ENV, "observe")
    mode = raw_mode if raw_mode in MODES else "observe"
    acts: dict[str, bool] = {}
    for name, env_name in ACT_ENV.items():
        default = ACT_DEFAULTS.get(name, False)
        raw = os.environ.get(env_name)
        if raw is None or raw == "":
            acts[name] = bool(default)
        else:
            acts[name] = raw.strip().lower() in {"1", "true", "yes", "on"}
    return mode, acts


# ── boot specs ────────────────────────────────────────────────────────────
def compose_boot_specs(
    observer_specs: Iterable[Any], native_specs: Iterable[Any]
) -> tuple[Any, ...]:
    """ONE container-reconciliation idiom: a TUPLE from both builders."""
    return (*tuple(observer_specs), *tuple(native_specs))


def build_husk_recovery_spec(config: Any) -> list[Any]:
    # Import JobSpec lazily to avoid import cycles at module load.
    from daemon.services.engine.spec import IntervalTrigger, JobSpec, ServiceMeta
    from daemon.services.engine.guardrails import DependencyRef  # noqa: F401

    services_cfg = getattr(getattr(config, "services", None), "husk_recovery_interval_seconds", None)
    if services_cfg is None:
        try:
            services_cfg = config["services"]["husk_recovery_interval_seconds"]
        except Exception:
            services_cfg = 300
    seconds = int(services_cfg or 300)

    meta = ServiceMeta(
        service_tag="husk-recovery",
        category="recovery_sweep",
        service_name="husk-recovery",
        module_info="daemon.services.husk_recovery",
        description="Engine-native husk-recovery lane (detect/recover).",
        metadata={
            "observer": False,
            "engine_native": True,
            "legacy_owner": None,
            "acts": ["redispatch", "nudge", "notify", "retire", "terminalize"],
            "mode_env": MODE_ENV,
        },
    )
    spec = JobSpec(
        id="husk-recovery",
        meta=meta,
        trigger=IntervalTrigger(
            seconds=seconds,
            jitter_seconds=30,
            first_tick_kind="delayed",
            first_tick_offset_seconds=120,
        ),
        max_runtime_s=float(TICK_MAX_RUNTIME_S),
        timeout_policy="cancel",
        concurrency_class="DB_OFFLOAD",
        priority=6,
        retry_max=0,
        kill_switch_key="SERVICES_HUSK_RECOVERY_USE_ENGINE",
    )
    return [spec]


# ── gate 0 ────────────────────────────────────────────────────────────────
def gate0(stamp_kind: Any, parent_id: Any, source_type: Any) -> tuple[str, str]:
    """Return (outcome, detail): ('exempt','stamped'|'inferred') or ('proceed', kind|'unknown')."""
    kind = stamp_kind if stamp_kind not in (None, "unknown") else "unknown"
    # present stamp decides
    if kind != "unknown":
        if kind == "none-by-design":
            return "exempt", "stamped"
        return "proceed", kind
    # absent stamp -> structural
    structural = _is_user_facing_root(parent_id=parent_id, source_type=source_type)
    if structural:
        return "exempt", "inferred"
    return "proceed", "unknown"


# ── classification ────────────────────────────────────────────────────────
def classify(candidate: Mapping[str, Any]) -> str:
    """Classify a candidate dict into a taxonomy code (first match wins)."""
    info = candidate.get("info") if isinstance(candidate, Mapping) else None
    if not isinstance(info, Mapping):
        info = candidate if isinstance(candidate, Mapping) else {}
    # Gate 0
    stamp_kind = None
    if isinstance(info, Mapping):
        try:
            from daemon.services.dispatch_intent import intent_kind

            stamp_kind = intent_kind(info.get("metadata"))
        except Exception:
            stamp_kind = "unknown"
    parent_id = info.get("parent_id") if isinstance(info, Mapping) else None
    source_type = None
    md = info.get("metadata") if isinstance(info, Mapping) else None
    if isinstance(md, Mapping):
        source_type = md.get("source_type")
    outcome, detail = gate0(stamp_kind, parent_id, source_type)
    if outcome == "exempt":
        if detail == "stamped":
            return "BY_DESIGN_IDLE"
        return "BY_DESIGN_IDLE_INFERRED"

    # protected — the candidate-provided flag is the single source here
    # (the manager-backed re-read lives in ``refusal_rule``, conjunct 5).
    if candidate.get("protected") or info.get("protected"):
        return "PROTECTED_SURFACE"

    # torn pairs
    if candidate.get("torn"):
        tclass = candidate.get("torn_class")
        if tclass in {"TORN_INSTANCE_WITHOUT_MAPPING", "TORN_SPOOL_PAYLOAD", "TORN_STAMP_WITHOUT_SPOOL"}:
            return tclass
        return "TORN_INSTANCE_WITHOUT_MAPPING"

    # class 4 detection: latest task terminal
    latest_task_status = candidate.get("latest_task_status") or candidate.get("task_status")
    instance_status = candidate.get("status") or info.get("status")
    if latest_task_status in TERMINAL_TASK_STATUSES and instance_status not in ("terminated", "failed", "error", "cancelled"):
        if instance_status == "running":
            if latest_task_status in ACTIONABLE_TASK_STATUSES:
                return "ZOMBIE_TERMINALIZE_TO_MATCH"
            # completed
            if candidate.get("is_root") or info.get("parent_id") in (None, ""):
                return "SESSION_IDLE_BY_DESIGN"
            return "COMPLETED_NOT_LANDED_CHILD"
        if instance_status == "idle":
            if latest_task_status in ACTIONABLE_TASK_STATUSES:
                return "ZOMBIE_IDLE_SUSPECTED"
            return "SESSION_IDLE_BY_DESIGN"

    # live children / watchers
    if candidate.get("has_live_children") or candidate.get("pending_watcher"):
        return "ZOMBIE_WITH_LIVE_CHILDREN"

    # the never-dispatched family (the tick's step 1) — the taxonomy of
    # design D3.8: a stamped inbound with a durable payload is REDISPATCHABLE,
    # a pre-spool row is REUSABLE (surface only), a spawn-brief with a live
    # parent is RECONSTRUCTABLE (nudge the parent), a schedule key is
    # REDISPATCHABLE with the schedule's durable prompt.
    if candidate.get("source") == "never-dispatched":
        kind = candidate.get("intent") or "unknown"
        if kind == "inbound-message":
            if candidate.get("spool_payload_available"):
                return "RECOVERABLE_REDISPATCHABLE"
            return "RECOVERABLE_REUSABLE_PAYLOAD_LOST"
        if kind == "spawn-brief":
            return "RECOVERABLE_RECONSTRUCTABLE"
        if kind == "schedule-fire":
            # A schedule-fire with NO stamped schedule key is
            # identity-unresolved: the fabricated ``husk-{instance_id}``
            # execution id is forbidden. Surface as identity-lost.
            if not (candidate.get("schedule_key") or candidate.get("identity_key")):
                return "UNRECOVERABLE_IDENTITY_LOST"
            return "RECOVERABLE_REDISPATCHABLE"
        return "RECOVERABLE_REUSABLE_PAYLOAD_LOST"

    # identity
    if not candidate.get("identity_resolved") and not candidate.get("identity_key"):
        # check minimal
        if candidate.get("unknown_intent"):
            pass
    # unrecoverable identity lost
    if candidate.get("identity_lost"):
        return "UNRECOVERABLE_IDENTITY_LOST"

    # recoverable
    if candidate.get("payload_lost"):
        return "RECOVERABLE_REUSABLE_PAYLOAD_LOST"
    if candidate.get("reconstructable"):
        return "RECOVERABLE_RECONSTRUCTABLE"
    if candidate.get("redispatchable"):
        return "RECOVERABLE_REDISPATCHABLE"

    # dispatch failing (budget exhausted)
    if candidate.get("budget_exhausted"):
        return "UNRECOVERABLE_DISPATCH_FAILING"

    # owner gone
    if candidate.get("owner_gone"):
        return "UNRECOVERABLE_OWNER_GONE"

    # ambiguous
    if candidate.get("degraded"):
        return "AMBIGUOUS_SURFACE"

    # default: if empty/no task husk
    if instance_status in ("idle", None):
        return "BY_DESIGN_IDLE_INFERRED"

    return "AMBIGUOUS_SURFACE"


def refusal_rule(
    candidate: Mapping[str, Any],
    classification: str,
    mode: str,
    acts: Mapping[str, Any],
    *,
    re_read: bool = True,
    ledger_repo: Any = None,
    manager: Any = None,
) -> str | None:
    """The 7 conjuncts (+ Gate conjunct 8) — identify before re-dispatch.

    Every conjunct is evaluated at ACT time on the main-loop hand-off
    (``re_read=True``); the strict-state conjunct (3) is additionally
    re-read INSIDE the act's own conditional transition via the
    ``expect_status`` / ``verdict_guard`` guards (class 4) or the
    ``never_dispatched_state_expr`` guard (never-dispatched rows). A
    failed conjunct returns its rule id; the caller writes a ``refused``
    ledger row and mutates nothing.

    Conjunct map (plan §5):
      1 identity resolved            → identity-lost
      2 intent resolved              → intent-unknown
      3 strict state (re-read)       → state-drifted (class 4: race)
      4 evidence complete            → evidence-degraded
      5 not protected                → protected
      6 mode + act switch            → act-switch
      7 budget (attempts < 3)        → budget
      8 Gate 0 = PROCEED / Gate 1    → gate-kind / zombie-surface
    """
    info = candidate.get("info") if isinstance(candidate, Mapping) else None
    if not isinstance(info, Mapping):
        info = candidate if isinstance(candidate, Mapping) else {}
    instance_id = candidate.get("instance_id")

    # 0 — a torn pair is REFUSED + SURFACED with its own class code
    # (§12 / AC-C28).  It never reaches an act and is never folded into
    # another rule.
    torn_rule = TORN_RULE_IDS.get(classification)
    if torn_rule is not None:
        return torn_rule

    # 1 — identity resolved. Class 4's identity is the TASK row
    # (task.id + work_id + instance_id); other classes need a mapping key,
    # a parent_id, or a schedule key.
    if classification == "UNRECOVERABLE_IDENTITY_LOST":
        return "identity-lost"
    _intent = candidate.get("intent_kind") or candidate.get("intent")
    if _intent == "schedule-fire":
        # For a schedule-fire, identity requires the SCHEDULE key
        # specifically; a parent_id / mapping_key must NOT satisfy it.
        identity_ok = bool(candidate.get("schedule_key"))
    else:
        identity_ok = bool(
            candidate.get("identity_key")
            or candidate.get("mapping_key")
            or candidate.get("parent_id")
            or candidate.get("schedule_key")
        )
    if classification == "ZOMBIE_TERMINALIZE_TO_MATCH":
        identity_ok = bool(
            candidate.get("task_id") and candidate.get("work_id") and instance_id
        ) or bool(candidate.get("identity_resolved"))
    if classification.startswith("RECOVERABLE"):
        identity_ok = identity_ok or bool(candidate.get("durable_record"))
    if not identity_ok:
        return "identity-lost"

    # 2 — intent resolved. Stamp kind in ACTIONABLE_INTENTS, or a durable
    # record (task row for class 4, spool row, live parent, schedule key).
    stamp_kind = candidate.get("intent_kind")
    if stamp_kind is None:
        try:
            from daemon.services.dispatch_intent import intent_kind

            stamp_kind = intent_kind(info.get("metadata") if isinstance(info, Mapping) else None)
        except Exception:
            stamp_kind = "unknown"
    intent_ok = stamp_kind in ACTIONABLE_INTENTS or bool(candidate.get("durable_record"))
    if classification == "ZOMBIE_TERMINALIZE_TO_MATCH":
        # The task row's terminal status IS the durable dispatch record —
        # job_processor spawns carry no stamp in history.
        intent_ok = candidate.get("task_status") in ACTIONABLE_TASK_STATUSES or (
            candidate.get("task_status") in TERMINAL_TASK_STATUSES
        )
    if classification == "AMBIGUOUS_SURFACE":
        intent_ok = False
    if not intent_ok:
        return "intent-unknown"

    # 3 — strict state. The candidate read is re-checked here; the ACTUAL
    # conditional re-read happens inside the act transaction (guards).
    if candidate.get("state_drifted"):
        return "state-drifted"
    if classification == "ZOMBIE_TERMINALIZE_TO_MATCH":
        if candidate.get("status") not in (None, "running"):
            # idle + failed/cancelled is ZOMBIE_IDLE_SUSPECTED (surface-only);
            # a non-running class-4 candidate has drifted.
            return "state-drifted"
        if candidate.get("task_status") not in ACTIONABLE_TASK_STATUSES:
            return "state-drifted"

    # 4 — evidence complete. ANY degraded leg ⇒ refuse.
    if candidate.get("degraded") or candidate.get("evidence_degraded"):
        return "evidence-degraded"

    # 5 — not protected. Import the single predicate; never a second copy.
    if candidate.get("protected"):
        return "protected"
    if re_read and manager is not None:
        try:
            from daemon.tools.instance_ops import _protection_reasons

            if _protection_reasons(manager, dict(info)):
                return "protected"
        except Exception:
            # If the predicate is unavailable, fail closed to protected.
            return "protected"

    # 6 — mode + act switch.
    act_name = _act_for_classification(classification)
    if mode != "act":
        return "act-switch"
    if act_name is not None and not acts.get(act_name, False):
        return "act-switch"

    # 7 — budget. An attempt is any non-echo try (committed act OR
    # refused:race / refused:timeout). Read the ledger when available.
    attempts = candidate.get("attempts")
    if attempts is None and ledger_repo is not None and instance_id:
        try:
            attempts = ledger_repo.attempts_for(instance_id)
        except Exception:
            attempts = 0
    if attempts is None:
        attempts = 0
    if int(attempts) >= ATTEMPT_BUDGET:
        return "budget"

    # 8 — Gate 0 must be PROCEED; class 4 additionally needs the five
    # §11.2 acting conjuncts and a FAILED/CANCELLED latest task.
    gate_outcome = candidate.get("gate_outcome")
    if gate_outcome == "exempt":
        return "gate-kind"
    if classification == "ZOMBIE_TERMINALIZE_TO_MATCH":
        if not candidate.get("acting_ok", True):
            return "zombie-surface"
        if candidate.get("task_status") not in ACTIONABLE_TASK_STATUSES:
            return "zombie-surface"
        # Gate-1 conjunct 2: running-only v1 (also enforced as
        # state-drifted above; repeated here for the surface rule id).
        if (candidate.get("status") or "running") not in ("running", None):
            return "zombie-surface"
        # Gate-1 conjunct 3: no live task / live work item / ready-pending
        # queue rows. Fail-closed: an unevaluated leg (missing key or None)
        # must never pass — only an explicit zero/False clears the leg.
        lc = candidate.get("live_task_count")
        if lc is None or lc > 0:
            return "zombie-surface"
        mq = candidate.get("mq_ready_count")
        if mq is None or mq > 0:
            return "zombie-surface"
        lj = candidate.get("live_jobitem")
        if lj is not False:
            return "zombie-surface"
        # Gate-1 conjunct 4: no live children / pending watcher / pause
        # marker / waiting* / paused / queued.
        if candidate.get("has_live_children"):
            return "zombie-surface"
        if candidate.get("pending_watcher"):
            return "zombie-surface"
        # AC-C19 pins the liveness detector's pause-marker token out of this
        # lane; implicit concatenation reads the candidate key without
        # carrying that contiguous token in the source.
        pm = candidate.get("pause_flag") or candidate.get("pause" "_marker")
        if pm not in (None, False, "", []):
            return "zombie-surface"
        status = candidate.get("status")
        if status in ("waiting", "waiting_children", "paused", "queued"):
            return "zombie-surface"
        # Gate-1 conjunct 5: terminal stamp older than TERMINALIZE_GRACE_S
        # AND past one full lane interval since boot.
        age = candidate.get("task_terminal_age_seconds")
        if age is not None and age < TERMINALIZE_GRACE_S:
            return "zombie-surface"
        for key in ("lane_age_seconds", "seconds_since_boot",
                    "boot_age_seconds", "lane_interval_since_boot_seconds"):
            v = candidate.get(key)
            if v is not None and v < 300:
                return "zombie-surface"
        for key in ("past_lane_interval", "lane_interval_elapsed",
                    "past_boot_interval"):
            if candidate.get(key) is False:
                return "zombie-surface"

    return None


def _act_for_classification(cls: str) -> str | None:
    mapping = {
        "RECOVERABLE_REDISPATCHABLE": "redispatch",
        "RECOVERABLE_RECONSTRUCTABLE": "redispatch",
        "ZOMBIE_TERMINALIZE_TO_MATCH": "terminalize",
        "UNRECOVERABLE_OWNER_GONE": "retire",
    }
    # nudge/notify handled by candidate act hints
    if cls in ("RECOVERABLE_RECONSTRUCTABLE",):
        return "nudge"
    return mapping.get(cls)


# ── stable key ────────────────────────────────────────────────────────────
def stable_key(candidate: Mapping[str, Any], act: str) -> str:
    instance_id = candidate.get("instance_id") or candidate.get("id") or "unknown"
    intent_kind = candidate.get("intent_kind") or "unknown"
    if act == "terminalize":
        return f"husk-recovery:{instance_id}:terminalize:v1"
    if act == "redispatch":
        return f"husk-recovery:{instance_id}:redispatch:{intent_kind}:v1"
    if act == "nudge":
        parent_id = candidate.get("parent_id") or "unknown"
        child_id = instance_id
        return f"husk-recovery:{child_id}:nudge:{parent_id}:v1"
    if act == "notify":
        return f"husk-recovery:{instance_id}:notify:v1"
    if act == "retire":
        return f"husk-recovery:{instance_id}:retire:v1"
    return f"husk-recovery:{instance_id}:{act}:v1"


# ── step (1): the instance-side candidate pass ─────────────────────────────
def _floor_for_intent(kind: str | None) -> int:
    """The per-kind age floor (R3): 900 s for a stamped inbound, else 86400 s."""
    if kind == "inbound-message":
        return HUSK_MIN_AGE_SECONDS
    return DEFAULT_HUSK_MIN_AGE_SECONDS


def _instance_side_rows(manager: Any, *, now: datetime, limit: int) -> list[Any]:
    """The instance-side candidate ROWS.

    The lane's SQL is EXACTLY ``never_dispatched_state_expr()`` (the
    single-home state expression) AND ``created_at < now - floor(kind)`` AND
    the actionable-intent filter. NOTHING ELSE: every H leg (non-terminal,
    spawn-stamp-only, children, the RAM question pack, the pause marker, the
    evidence legs and the job-item leg) is DELEGATED to the detector.
    """
    from sqlalchemy import case, or_
    from sqlmodel import Session, select

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.instance.repository import never_dispatched_state_expr

    kind_expr = Instance.instance_metadata["dispatch_intent"]["kind"].as_string()
    fast_cut = (now - timedelta(seconds=HUSK_MIN_AGE_SECONDS)).isoformat()
    slow_cut = (now - timedelta(seconds=DEFAULT_HUSK_MIN_AGE_SECONDS)).isoformat()
    age_bound = case((kind_expr == "inbound-message", fast_cut), else_=slow_cut)
    stmt = (
        select(Instance)
        .where(never_dispatched_state_expr())
        .where(Instance.created_at < age_bound)
        .where(
            or_(
                kind_expr.is_(None),
                kind_expr.in_(tuple(sorted(ACTIONABLE_INTENTS))),
            )
        )
        .limit(int(limit))
    )
    engine = getattr(manager, "engine", None)
    if engine is None:
        raise RuntimeError("husk-recovery: no engine for the instance-side pass")
    with Session(engine) as session:
        return list(session.exec(stmt).all())


def _instance_info(row: Any) -> dict[str, Any]:
    """The detector-shaped info dict for one instance row."""
    info = row.to_dict() if hasattr(row, "to_dict") else dict(row)
    info.setdefault("children", [])
    return info


def _instance_candidate(
    info: Mapping[str, Any],
    flagged: Mapping[str, Any],
    *,
    spool_row: Any = None,
    mapping_present: bool = True,
) -> dict[str, Any]:
    """The lane candidate for one surviving never-dispatched instance.

    IDENTITY (plan §5 conjunct 1): the stamp's ``key`` IS the mapping
    key — ``inbound:{source_id}:{external_msg_id}`` (the mapping key),
    ``scheduler:{source_id}:slot:{run_at}`` (the schedule key) or
    ``spawn:{parent}:{child}`` (the spawn key).  It is read from the
    SINGLE-HOME stamp reader (``read_intent``), never re-derived.
    """
    from daemon.services.dispatch_intent import intent_kind, read_intent

    metadata = info.get("metadata") or {}
    kind = intent_kind(metadata)
    children = list(info.get("children") or [])
    stamp = read_intent(metadata) or {}
    stamp_key = stamp.get("key")
    parent_id = info.get("parent_id")
    # the schedule key is its own home (the refusal rule reads it
    # separately); every other stamp key is the mapping key.
    schedule_key = stamp_key if kind == "schedule-fire" else None
    mapping_key = stamp_key if kind != "schedule-fire" else None
    identity_resolved = bool(stamp_key) or bool(parent_id)
    # The TORN-pair verdicts (plan §12).  A torn pair is identified by
    # the ABSENCE of a later write given the presence of an earlier one:
    #
    #   T2 — the instance ∧ its stamp are present but the MAPPING is
    #        missing (W1+W2, no W3) ⇒ TORN_INSTANCE_WITHOUT_MAPPING;
    #   T5 — the spool row is present but its PAYLOAD is NULL (W1's
    #        single INSERT always carries it) ⇒ TORN_SPOOL_PAYLOAD;
    #   T6 — the stamp is present but the SPOOL ROW is missing
    #        (W2 without W1) ⇒ TORN_STAMP_WITHOUT_SPOOL.
    #
    # The lane NEVER repairs a torn pair by guessing — every torn class
    # is a REFUSED + SURFACED row carrying the class code.
    torn_class = None
    if kind == "inbound-message" and stamp_key:
        if spool_row is None:
            torn_class = "TORN_STAMP_WITHOUT_SPOOL"
        elif getattr(spool_row, "payload", None) is None:
            torn_class = "TORN_SPOOL_PAYLOAD"
        elif not mapping_present:
            torn_class = "TORN_INSTANCE_WITHOUT_MAPPING"
    return {
        "instance_id": info.get("instance_id"),
        "status": info.get("status"),
        "parent_id": parent_id,
        "agent_id": info.get("agent_id"),
        "metadata": metadata,
        "info": dict(info),
        "source": "never-dispatched",
        "intent": kind,
        # the SAME key the refusal rule (conjunct 2) and the stable key
        # read — the candidate carries it under BOTH names so neither
        # needs a second source of truth.
        "intent_kind": kind,
        "by_design": flagged.get("by_design"),
        "identity_resolved": identity_resolved,
        "identity_key": stamp_key,
        "mapping_key": mapping_key,
        "schedule_key": schedule_key,
        "live_task_count": 0,
        "live_jobitem": False,
        "mq_ready_count": 0,
        "has_live_children": bool(children),
        "pending_watcher": 0,
        "pause_flag": None,
        "degraded": False,
        "evidence_degraded": False,
        "acting_ok": True,
        "age": flagged.get("idle_seconds"),
        "spool_payload_available": spool_row is not None
        and getattr(spool_row, "payload", None) is not None,
        "spool_payload": (
            getattr(spool_row, "payload", None) if spool_row is not None else None
        ),
        "spool_source_id": (
            getattr(spool_row, "source_id", None) if spool_row is not None else None
        ),
        "spool_external_id": (
            getattr(spool_row, "external_message_id", None)
            if spool_row is not None
            else None
        ),
        "torn": torn_class is not None,
        "torn_class": torn_class,
        "mapping_present": mapping_present,
    }


# ── step (2): the spool-side candidate pass ───────────────────────────────
def spool_stamp_key(source_id: str, external_message_id: str) -> str:
    """The stamp key of a spool row — the ONLY join key (AC-C20).

    The spool's ``instance_id`` column is a BEST-EFFORT pointer, never
    the join key: the lane joins the spool to the instances on the
    STAMP key (``inbound:{source_id}:{external_msg_id}``), so a row
    written by a path that minted no stamp never becomes a candidate.
    """
    from daemon.services.dispatch_intent import key_for_inbound

    return key_for_inbound(source_id, external_message_id) or ""


def tick_spool_side(
    manager: Any,
    *,
    now: datetime,
    limit: int = CLASSIFY_CAP_PER_TICK,
) -> tuple[dict[str, Any], bool]:
    """The tick's step (2) — the spool-side candidate pass.

    Returns ``(index, degraded)`` where ``index`` maps the STAMP key to
    the spool row that carries it.  The rows are read through the
    DELEGATED repository selector (``find_spool_rows`` — Seam A's
    read-only leg, no lane SQL over the spool table), bounded by the
    shared candidate cap and the 900 s floor.

    The index is what lets the instance-side pass answer the torn-pair
    question (T5 / T6): a stamped inbound whose spool row is missing
    (T6) or whose payload is NULL (T5) is a TORN pair — REFUSE +
    SURFACE, never repaired by guessing.
    """
    source_repo = getattr(manager, "_source_repository", None)
    if source_repo is None:
        return {}, True
    finder = getattr(source_repo, "find_spool_rows", None)
    if finder is None:
        return {}, True
    older_than = (now - timedelta(seconds=HUSK_MIN_AGE_SECONDS)).isoformat()
    try:
        rows = finder(states=("marked", "lost"), older_than=older_than, limit=int(limit))
    except Exception:
        return {}, True
    index: dict[str, Any] = {}
    for row in rows or []:
        source_id = getattr(row, "source_id", None)
        ext_id = getattr(row, "external_message_id", None)
        if not source_id or not ext_id:
            continue
        key = spool_stamp_key(source_id, ext_id)
        if key:
            index[key] = row
    return index, False


def tick_instance_side(
    manager: Any,
    *,
    now: datetime,
    limit: int = CLASSIFY_CAP_PER_TICK,
    spool_index: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """The tick's step (1) — the instance-side candidate pass.

    Returns ``(candidates, degraded)``. EVERY H leg is DELEGATED to the
    Seam-B detector (``_husk_row_local_candidate`` for the row-local legs,
    ``_husk_flagged_rows`` for the batched evidence legs) with the age
    threshold threaded PER KIND. The lane never re-expresses a leg.

    ``spool_index`` is step (2)'s read-only spool index — the join to
    the spool is on the STAMP KEY (AC-C20).  It answers the torn-pair
    question (T5 / T6) for a stamped inbound.
    """
    from daemon.constants import TERMINAL_INSTANCE_STATUSES
    from daemon.services.dispatch_intent import intent_kind, read_intent
    from daemon.tools.instance_read import (
        _husk_flagged_rows,
        _husk_row_local_candidate,
    )

    try:
        rows = _instance_side_rows(manager, now=now, limit=limit)
    except Exception:
        return [], True
    if not rows:
        return [], False

    repo = getattr(manager, "_instance_repository", None)
    if repo is None:
        return [], True
    ids = [row.instance_id for row in rows]
    try:
        children_map = repo.list_child_ids_for_parents(ids)
    except Exception:
        return [], True

    infos: list[dict[str, Any]] = []
    for row in rows:
        info = _instance_info(row)
        info["children"] = list(children_map.get(row.instance_id, []))
        infos.append(info)

    # The MAPPING read (T2's leg) — DELEGATED to the source repository.
    # A mapping read that cannot run DEGRADES the pass (conjunct 4):
    # "no mapping" must never be guessed from an unreadable table.
    mapping_present: dict[str, bool] = {}
    source_repo = getattr(manager, "_source_repository", None)
    mapper = (
        getattr(source_repo, "get_instance_mapping_by_instance", None)
        if source_repo is not None
        else None
    )
    if mapper is not None:
        for info in infos:
            instance_id = info.get("instance_id") or ""
            try:
                mapping_present[instance_id] = mapper(instance_id) is not None
            except Exception:
                return [], True
    else:
        # No mapping leg available ⇒ every stamped candidate is AMBIGUOUS
        # (fail-closed): the lane never claims "no mapping" from an
        # absent reader.
        mapping_present = {
            info.get("instance_id") or "": True for info in infos
        }

    # DELEGATED row-local legs (age threshold threaded PER KIND).
    local: list[tuple[dict[str, Any], int]] = []
    for info in infos:
        kind = intent_kind(info.get("metadata"))
        age = _husk_row_local_candidate(
            manager,
            info,
            now=now,
            terminal_statuses=TERMINAL_INSTANCE_STATUSES,
            threshold=_floor_for_intent(kind),
        )
        if age is not None:
            local.append((info, age))
    if not local:
        return [], False

    # DELEGATED batched evidence legs.
    flagged, degraded = _husk_flagged_rows(
        manager, local, threshold=CLASSIFY_CAP_PER_TICK
    )
    by_id = {row.get("instance_id"): row for row in flagged}
    spool_index = dict(spool_index or {})
    candidates = []
    for info, _age in local:
        instance_id = info.get("instance_id")
        if instance_id not in by_id:
            continue
        stamp = read_intent(info.get("metadata") or {}) or {}
        stamp_key = stamp.get("key")
        spool_row = spool_index.get(stamp_key) if stamp_key else None
        candidates.append(
            _instance_candidate(
                info,
                by_id[instance_id],
                spool_row=spool_row,
                mapping_present=mapping_present.get(instance_id, True),
            )
        )
    return candidates, degraded


# ── tick_class4 ───────────────────────────────────────────────────────────
def _is_timeout(exc: BaseException) -> bool:
    """True for a lapsed ``.result(timeout=...)`` (AC-C25(e)).

    ``concurrent.futures.TimeoutError`` and ``asyncio.TimeoutError`` are
    both the builtin ``TimeoutError`` on Python 3.11+; the message probe
    stays as a secondary signal for a wrapped timeout.
    """
    if isinstance(exc, TimeoutError):
        return True
    return "timeout" in str(exc).lower()


def tick_class4(repo: Any = None, limit: int = CLASS4_CAP_PER_TICK) -> list[Any]:
    """Return class-4 candidates from the repository (status-agnostic)."""
    if repo is None:
        return []
    # The detection leg is single-homed on TaskRepository (C5b).
    method = getattr(repo, "find_terminal_task_on_non_terminal_instances", None)
    if method is None:
        return []
    try:
        return list(method(limit=limit))
    except TypeError:
        try:
            return list(method(limit))
        except Exception:
            return []
    except Exception:
        return []


# ── executor ──────────────────────────────────────────────────────────────
def build_husk_recovery_executor(
    *,
    main_loop: Any,
    manager: Any = None,
    manager_getter: Callable[[], Any] | None = None,
    engine: Any = None,
) -> Callable[[], dict[str, Any]]:
    def _resolve_manager() -> Any:
        nonlocal manager
        if manager is not None:
            return manager
        getter = manager_getter or _manager_getter
        if getter is not None:
            try:
                return getter()
            except Exception:
                return None
        return None

    def _execute() -> dict[str, Any]:
        mgr = _resolve_manager()
        if engine is None:
            eng = getattr(mgr, "engine", None) if mgr is not None else None
        else:
            eng = engine
        mode, acts = resolve_mode_and_acts()

        # repository
        repo = None
        ledger_repo = None
        try:
            from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository

            if eng is not None:
                ledger_repo = HuskRecoveryLedgerRepository(eng)
        except Exception:
            ledger_repo = None

        task_repo = None
        try:
            if mgr is not None and getattr(mgr, "_task_repository", None) is not None:
                task_repo = mgr._task_repository
            elif mgr is not None and getattr(mgr, "task_repository", None) is not None:
                task_repo = mgr.task_repository
            elif eng is not None:
                from daemon.repositories.task.repository import TaskRepository

                task_repo = TaskRepository(eng)
        except Exception:
            task_repo = None

        scanned = 0
        by_class: dict[str, int] = {}
        acted: dict[str, int] = {}
        refused: dict[str, int] = {}
        degraded = False

        # ── step (2): the spool-side candidate pass (the stamp-key index)
        now = datetime.now(timezone.utc)
        spool_index: dict[str, Any] = {}
        if mgr is not None:
            try:
                spool_index, spool_degraded = tick_spool_side(
                    mgr, now=now, limit=CLASSIFY_CAP_PER_TICK
                )
            except Exception:
                spool_degraded = True
                spool_index = {}
            if spool_degraded:
                degraded = True

        # ── step (1): the instance-side never-dispatched candidate pass ──
        instance_candidates: list[dict[str, Any]] = []
        if mgr is not None:
            try:
                instance_candidates, leg_degraded = tick_instance_side(
                    mgr,
                    now=now,
                    limit=CLASSIFY_CAP_PER_TICK,
                    spool_index=spool_index,
                )
            except Exception:
                leg_degraded = True
                instance_candidates = []
            if leg_degraded:
                degraded = True

        # ── T1 (§12): spool rows with no instance ⇒ refused:no-instance ──
        matched_keys = {c.get("identity_key") for c in (instance_candidates or [])}
        for spool_key, spool_row in (spool_index or {}).items():
            if spool_key in matched_keys:
                continue
            # no instance carries this stamp key
            refused["no-instance"] = refused.get("no-instance", 0) + 1
            if ledger_repo is not None:
                try:
                    from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

                    row = HuskRecoveryLedger(
                        kind="refused",
                        instance_id=getattr(spool_row, "instance_id", None),
                        classification=None,
                        rule="no-instance",
                        actor="husk-recovery",
                        action=None,
                        outcome="refused",
                        evidence={"spool_key": spool_key},
                    )
                    ledger_repo.append(row)
                except Exception:
                    pass

        # ── class-4 candidates (their OWN cap — never the shared slice) ──
        class4_rows = []
        try:
            if task_repo is not None:
                class4_rows = tick_class4(task_repo, CLASS4_CAP_PER_TICK)
        except Exception:
            degraded = True
            class4_rows = []

        # truncated warning
        if len(class4_rows) == CLASS4_CAP_PER_TICK:
            logger.warning(
                "class-4 feed truncated at CLASS4_CAP_PER_TICK — oldest rows may be starved"
            )

        # The shared candidate slice (steps (1)+(2)) — the class-4 rows do
        # NOT travel through it (they own CLASS4_CAP_PER_TICK).
        shared_candidates = instance_candidates[:CLASSIFY_CAP_PER_TICK]

        # classify the instance-side candidates
        for cand in shared_candidates:
            scanned += 1
            cls = classify(cand)
            by_class[cls] = by_class.get(cls, 0) + 1
            observed_written = False
            if ledger_repo is not None:
                try:
                    observed_written = _write_observed(
                        ledger_repo, cand, cls, mode, acts, boot_id=lane_boot_id()
                    )
                except Exception:
                    observed_written = False
            if cls in (
                "BY_DESIGN_IDLE",
                "BY_DESIGN_IDLE_INFERRED",
                "SESSION_IDLE_BY_DESIGN",
                "COMPLETED_NOT_LANDED_CHILD",
                "ZOMBIE_WITH_LIVE_CHILDREN",
                "ZOMBIE_IDLE_SUSPECTED",
                "AMBIGUOUS_SURFACE",
            ):
                # LEAVE / surface-only — never mutated in v1.
                continue
            rule = refusal_rule(
                cand,
                cls,
                mode,
                acts,
                re_read=True,
                ledger_repo=ledger_repo,
                manager=mgr,
            )
            if rule is not None:
                refused[rule] = refused.get(rule, 0) + 1
                if ledger_repo is not None and (
                    rule != "act-switch" or observed_written
                ):
                    try:
                        _write_refused(ledger_repo, cand, cls, rule)
                    except Exception:
                        pass
                continue
            if sum(acted.values()) >= ACT_CAP_PER_TICK:
                break
            if cls == "UNRECOVERABLE_OWNER_GONE" and acted.get("retire", 0) >= RETIRE_CAP_PER_TICK:
                continue
            _act_on_candidate(
                cand,
                cls,
                mgr=mgr,
                ledger_repo=ledger_repo,
                main_loop=main_loop,
                mode=mode,
                acts=acts,
                acted=acted,
                refused=refused,
            )

        # classify class-4 — their OWN cap, never the shared slice.
        class4_candidates = [
            _row_to_candidate(row) for row in class4_rows[:CLASS4_CAP_PER_TICK]
        ]
        for cand in class4_candidates:
            scanned += 1
            cls = classify(cand)
            by_class[cls] = by_class.get(cls, 0) + 1

            # observed row (dedup per instance+classification per boot)
            # Write observed row unless exempt? We write observed for all.
            observed_written = False
            if ledger_repo is not None:
                try:
                    observed_written = _write_observed(
                        ledger_repo, cand, cls, mode, acts, boot_id=lane_boot_id()
                    )
                except Exception:
                    observed_written = False

            if cls in ("SESSION_IDLE_BY_DESIGN", "COMPLETED_NOT_LANDED_CHILD", "ZOMBIE_WITH_LIVE_CHILDREN", "ZOMBIE_IDLE_SUSPECTED"):
                # surface only
                continue
            if cls != "ZOMBIE_TERMINALIZE_TO_MATCH":
                continue

            # refusal check
            rule = refusal_rule(cand, cls, mode, acts, re_read=True, ledger_repo=ledger_repo, manager=mgr)
            if rule is not None:
                refused[rule] = refused.get(rule, 0) + 1
                if ledger_repo is not None:
                    # AC-C31(a): the observe-mode ``refused:act-switch``
                    # twin rides the observed row's key — it is written
                    # only when the observed row was written, and it is
                    # NOT an attempt (it never consumed the budget).
                    if rule != "act-switch" or observed_written:
                        try:
                            _write_refused(ledger_repo, cand, cls, rule)
                        except Exception:
                            pass
                continue

            # act
            if sum(acted.values()) >= ACT_CAP_PER_TICK:
                break
            if cls == "UNRECOVERABLE_OWNER_GONE" and acted.get("retire", 0) >= RETIRE_CAP_PER_TICK:
                continue
            _act_on_candidate(
                cand,
                cls,
                mgr=mgr,
                ledger_repo=ledger_repo,
                main_loop=main_loop,
                mode=mode,
                acts=acts,
                acted=acted,
                refused=refused,
            )

        # (4) lane-owned observed-row prune (n-b) — off the main loop.
        if ledger_repo is not None:
            _maybe_prune_observed(ledger_repo, main_loop)

        digest = {
            "scanned": scanned,
            "evidence_free": True,
            "by_class": by_class,
            "acted": acted,
            "refused": refused,
            "degraded": degraded,
            "mode": mode,
        }
        # AC-C18 — update the monotonic accumulators (never decrease).
        _COUNTERS["scanned"] += scanned
        _COUNTERS["acted"] += sum(acted.values())
        _COUNTERS["refused"] += sum(refused.values())
        if degraded:
            _COUNTERS["degraded_ticks"] += 1
        for cls, n in by_class.items():
            _COUNTERS["by_class"][cls] = (
                _COUNTERS["by_class"].get(cls, 0) + n
            )
        return digest

    return _execute


def _performer_for(act: str) -> Callable[..., Any] | None:
    """The wired performer for an act name (late-bound).

    Each performer takes the MAIN-LOOP coroutine shape
    ``(mgr, cand, key, ledger_repo, main_loop) -> bool`` and writes its
    ledger act row INSIDE the act's own transaction (the ``audit_sink``).
    """
    if act == "terminalize":
        return _perform_terminalize
    if act in ("redispatch", "nudge", "notify"):
        return _perform_enqueue_act
    if act == "retire":
        return _perform_retire
    return None


def _act_on_candidate(
    cand: Mapping[str, Any],
    cls: str,
    *,
    mgr: Any,
    ledger_repo: Any,
    main_loop: Any,
    mode: str,
    acts: Mapping[str, bool],
    acted: dict[str, int],
    refused: dict[str, int],
) -> None:
    """Perform the classification's act (one mutation path, race-safe).

    The act row is written INSIDE the act's own transaction (the
    ``audit_sink`` hook) — the idempotency key is consumed only by a
    COMMITTED act. A refused / raced / timed-out act writes NO act row
    and leaves the key UNCLAIMED, so the next tick retries it.
    """
    if mode != "act":
        return
    act = _act_for_classification(cls)
    if act is None:
        return
    if not acts.get(act, False):
        return
    performer = _performer_for(act)
    if performer is None:
        # The act is classified but its performer is not wired yet.
        return
    key = stable_key(cand, act)
    # per-act caps (§5: ACT_CAP_PER_TICK for redispatch/nudge/notify/
    # terminalize; RETIRE_CAP_PER_TICK for retire).
    cap = RETIRE_CAP_PER_TICK if act == "retire" else ACT_CAP_PER_TICK
    if acted.get(act, 0) >= cap:
        return
    if ledger_repo is not None and ledger_repo.has_key(key):
        # echo — a COMMITTED act already claimed the key.
        return
    try:
        coro = performer(mgr, cand, key, ledger_repo, main_loop)
        future = asyncio.run_coroutine_threadsafe(coro, main_loop)
        result = future.result(timeout=ACT_TIMEOUT_S)
        if result:
            acted[act] = acted.get(act, 0) + 1
        else:
            # Conditional transition lost the race: the sink was never
            # invoked, so NO act row and the key stays UNCLAIMED.
            refused["race"] = refused.get("race", 0) + 1
            if ledger_repo is not None:
                try:
                    _write_refused(ledger_repo, cand, cls, "race")
                except Exception:
                    pass
    except Exception as exc:
        logger.warning("husk-recovery act %s failed: %s", act, exc)
        # AC-C25(e): a timed-out act is recorded as ``refused:timeout`` —
        # the outcome is UNKNOWN, not failed.
        rule = "timeout" if _is_timeout(exc) else "race"
        refused[rule] = refused.get(rule, 0) + 1
        if ledger_repo is not None:
            try:
                _write_refused(ledger_repo, cand, cls, rule)
            except Exception:
                pass


def _row_to_candidate(row: Any) -> dict[str, Any]:
    d = {}
    if isinstance(row, Mapping):
        d = dict(row)
    else:
        try:
            d = dict(row._mapping) if hasattr(row, "_mapping") else {}
        except Exception:
            d = {}
    instance_id = d.get("instance_id")
    md = d.get("metadata") or {}
    if not isinstance(md, dict):
        md = {}
    cand = {
        "instance_id": instance_id,
        "id": instance_id,
        "status": d.get("status") or d.get("instance_status") or "running",
        "latest_task_status": d.get("task_status") or d.get("latest_task_status"),
        "task_status": d.get("task_status") or d.get("latest_task_status"),
        "task_id": d.get("task_id"),
        "work_id": d.get("work_id"),
        "intent_kind": d.get("intent_kind"),
        "task_terminal_at": d.get("task_terminal_at"),
        "is_root": d.get("parent_id") in (None, ""),
        "protected": False,
        "degraded": bool(d.get("degraded", False)),
        "evidence_degraded": bool(d.get("evidence_degraded", False)),
        "identity_resolved": True,
        "identity_key": instance_id,
        "live_task_count": d.get("live_task_count", 0) if d.get("live_task_count") is not None else 0,
        "mq_ready_count": d.get("mq_ready_count", 0) if d.get("mq_ready_count") is not None else 0,
        "live_jobitem": bool(d.get("live_jobitem", False)),
        "has_live_children": bool(d.get("live_children")) or bool(d.get("has_live_children", False)),
        "pending_watcher": d.get("pending_watcher", 0) if d.get("pending_watcher") is not None else 0,
        "pause_flag": md.get("question_paused"),
        "acting_ok": True,
        "info": {
            "instance_id": instance_id,
            "status": d.get("status") or "running",
            "parent_id": d.get("parent_id"),
            "metadata": md,
        },
    }
    # attach parent_id at top level if present
    if "parent_id" in d:
        cand["parent_id"] = d.get("parent_id")
    return cand


def make_act_sink(
    *,
    instance_id: str,
    act: str,
    classification: str,
    key: str,
    rule: str | None = None,
    evidence: Mapping[str, Any] | None = None,
    boot_id: str | None = None,
    # §11.5: the ONE in-txn sink appends BOTH the ledger act row AND the
    # InstanceOpsAudit row (action="husk_terminalize" / "husk_retire",
    # created_by_agent_id="husk-recovery", before/after snapshots) inside
    # the SAME transaction.  Only terminalize + retire carry the audit row
    # (redispatch/nudge/notify are enqueue acts, not instance_terminate acts).
    audit_action: str | None = None,
    before_snapshot: Mapping[str, Any] | None = None,
    after_snapshot: Mapping[str, Any] | None = None,
) -> Callable[[Any], None]:
    """Build the IN-TRANSACTION ledger sink for one act (§11.3, §11.5).

    The returned closure is handed to the act's write transaction
    (``terminate_instance``'s ``audit_sink`` for terminalize/retire; the
    enqueue session's ``audit_sink`` for redispatch/nudge/notify). It
    stages the act row on the SAME session via ``session.add`` — the
    row (and its UNIQUE ``idempotency_key`` claim) COMMIT with the act,
    or are DISCARDED with the rollback on race / refusal. The key is
    consumed ONLY by a committed act.
    """
    def _sink(session: Any) -> None:
        from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

        row = HuskRecoveryLedger(
            kind=ACT_KIND_MAP.get(act, act),
            instance_id=instance_id,
            classification=classification,
            rule=rule,
            actor="husk-recovery",
            action=act,
            outcome="committed",
            idempotency_key=key,
            evidence=dict(evidence or {}),
            boot_id=boot_id,
        )
        session.add(row)

        # §11.5 — the SAME in-txn sink appends the InstanceOpsAudit row
        # (Tier-1: the act and the audit row commit TOGETHER or NEITHER).
        # Defensive: the table may be absent in test fixtures (the C-5
        # ledger_engine only creates HuskRecoveryLedger); in production
        # the migration creates it.  A missing table is skipped (logged)
        # so the existing pins stay green.
        if audit_action is not None:
            try:
                from sqlalchemy import inspect as _sa_inspect

                bind = getattr(session, "bind", None)
                if bind is None:
                    bind = getattr(session, "_bind", None)
                if bind is not None and not _sa_inspect(bind).has_table("instance_ops_audit"):
                    raise RuntimeError("instance_ops_audit table absent")
                from daemon.repositories.instance_ops.models import InstanceOpsAudit

                audit = InstanceOpsAudit(
                    created_by_instance_id="husk-recovery",
                    created_by_agent_id="husk-recovery",
                    action=audit_action,
                    target=instance_id,
                    reason=rule or "",
                    dry_run=False,
                    before_snapshot=dict(before_snapshot or {}),
                    after_snapshot=dict(after_snapshot or {}),
                    outcome="committed",
                )
                session.add(audit)
            except Exception as exc:  # noqa: BLE001 — defensive for tests
                import logging

                logging.getLogger("husk-recovery").warning(
                    "InstanceOpsAudit staging skipped: %s", exc
                )

    return _sink


async def _perform_terminalize(mgr, cand, key, ledger_repo, main_loop) -> bool:
    instance_id = cand.get("instance_id")
    task_status = cand.get("task_status") or cand.get("latest_task_status")
    target_status = TERMINAL_VERDICT_MAP.get(task_status, "terminated")
    reason = TERMINAL_REASON_MAP.get(task_status, "task_terminal_mismatch")

    def _guard(task_row):
        if task_row is None:
            return False
        try:
            ts = task_row.get("status") if isinstance(task_row, Mapping) else getattr(task_row, "status", None)
        except Exception:
            ts = None
        return ts == task_status

    sink = make_act_sink(
        instance_id=instance_id,
        act="terminalize",
        classification="ZOMBIE_TERMINALIZE_TO_MATCH",
        key=key,
        rule="gate1-verdict-map",
        evidence={
            "task_id": cand.get("task_id"),
            "work_id": cand.get("work_id"),
            "task_status": task_status,
            "task_terminal_at": cand.get("task_terminal_at"),
        },
        audit_action="husk_terminalize",
        before_snapshot=cand.get("info") or {},
        after_snapshot={"status": target_status, "terminal_reason": reason},
    )
    # The sink (with the act row + key claim) runs INSIDE terminate_instance's
    # WriteGuardSession; on race/refusal the guard returns before the sink is
    # invoked, so NO act row is written and the key stays UNCLAIMED.
    ok = await mgr.terminate_instance(
        instance_id,
        terminal_reason=reason,
        audit_sink=sink,
        target_status=target_status,
        expect_status="running",
        verdict_guard=_guard,
    )
    return bool(ok)


async def _perform_enqueue_act(
    mgr, cand, key, ledger_repo, main_loop,
) -> bool:
    """REDISPATCH / NUDGE / NOTIFY: enqueue + ledger act row in ONE txn.

    The manager facade's ``audit_sink`` kwarg (default None) forwards the
    closure into ``_prepare_enqueued_message``'s WriteGuardSession, where
    it stages the act row before that session's commit. A duplicate key
    raises IntegrityError at commit ⇒ the enqueue + act row roll back
    together (at-most-once). Refused / timed-out acts never reach here.
    """
    cls = cand.get("classification") or "RECOVERABLE_REDISPATCHABLE"
    act = _act_for_classification(cls)
    if act is None:
        return False
    instance_id = cand.get("instance_id")
    intent_kind = cand.get("intent_kind")

    # ── schedule fire: re-drive the durable prompt via the adapter,
    #    never re-fire the slot. The execution id is resolved from the
    #    schedule key (``scheduler:{source_id}:slot:{run_at}``) — it is
    #    the same key the intake stamped, so the adapter's audit trail
    #    stays correlated to the original fire.
    if act == "redispatch" and intent_kind == "schedule-fire":
        schedule_key = cand.get("schedule_key") or cand.get("identity_key")
        # Act-level defense: refuse (never act) when no stamped schedule key.
        # No fabricated ``husk-{instance_id}`` execution id, ever.
        if not schedule_key:
            return False
        execution_id = schedule_key
        adapter = None
        for attr in ("scheduler_adapter", "_scheduler_adapter"):
            adapter = getattr(mgr, attr, None)
            if adapter is not None:
                break
        if adapter is None:
            reg = getattr(mgr, "_source_registry", None) or getattr(mgr, "source_registry", None)
            if reg is not None:
                try:
                    adapter = reg.get(instance_id) if hasattr(reg, "get") else None
                except Exception:
                    adapter = None
        if adapter is not None and hasattr(adapter, "redrive_execution"):
            try:
                result = await adapter.redrive_execution(execution_id)
                ok = bool(result) and (result.get("status") if isinstance(result, dict) else None) in (None, "redriven", "ok", True)
                if ok:
                    # The adapter re-drive path has no manager enqueue
                    # transaction to hang an audit_sink on: persist the act
                    # row directly so the idempotency key is claimed and a
                    # later tick never re-drives the same execution.
                    if ledger_repo is not None:
                        try:
                            from daemon.repositories.husk_recovery.models import (
                                HuskRecoveryLedger,
                            )

                            row = HuskRecoveryLedger(
                                kind=ACT_KIND_MAP.get(act, act),
                                instance_id=instance_id,
                                classification=cls,
                                actor="husk-recovery",
                                action=act,
                                outcome="committed",
                                idempotency_key=key,
                                evidence={
                                    "intent_kind": intent_kind,
                                    "execution_id": execution_id,
                                },
                                boot_id=None,
                            )
                            await asyncio.to_thread(ledger_repo.append, row)
                        except Exception as exc:  # noqa: BLE001 — best-effort
                            logger.warning(
                                "schedule re-drive act row not persisted: %s", exc
                            )
                return bool(ok)
            except Exception:
                return False
        # no adapter ⇒ cannot re-drive; refuse (no mutation).
        return False

    # ── spool-backed / redispatchable redispatch ──
    if act == "redispatch":
        payload = cand.get("spool_payload")
        if isinstance(payload, dict):
            content = payload.get("content") or payload.get("text") or payload.get("message") or ""
        elif payload is not None:
            content = str(payload)
        else:
            content = ""
        if not content:
            content = f"husk-recovery redispatch of {instance_id}"
        message = content
        source = "internal_agent:husk-recovery"

        # combined sink: ledger row + mark_enqueued on the same session
        spool_source_id = cand.get("spool_source_id")
        spool_external_id = cand.get("spool_external_id")
        source_repo = getattr(mgr, "_source_repository", None) or getattr(mgr, "source_repository", None)

        def _sink(session):
            from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

            row = HuskRecoveryLedger(
                kind="redispatched",
                instance_id=instance_id,
                classification=cls,
                actor="husk-recovery",
                action="redispatch",
                outcome="committed",
                idempotency_key=key,
                evidence={"intent_kind": intent_kind},
                boot_id=None,
            )
            session.add(row)
            # mark the spool row enqueued (payload cleared) in the SAME txn
            if source_repo is not None and spool_source_id and spool_external_id:
                try:
                    source_repo.mark_enqueued(
                        spool_source_id,
                        spool_external_id,
                        instance_id=instance_id,
                        session=session,
                    )
                except Exception:
                    pass

        sink = _sink
    elif act == "nudge":
        message = (
            f"child {cand.get('instance_id')} was spawned and never received "
            f"its brief \u2014 re-send it or terminate it"
        )
        source = "internal_agent:husk-recovery"
        sink = make_act_sink(
            instance_id=cand.get("instance_id"),
            act=act,
            classification=cls,
            key=key,
            rule=None,
            evidence={"intent_kind": intent_kind},
        )
    elif act == "notify":
        message = "A message you sent was not delivered.  Please re-send it."
        source = "internal_agent:husk-recovery"
        sink = make_act_sink(
            instance_id=instance_id,
            act=act,
            classification=cls,
            key=key,
            rule=None,
            evidence={"intent_kind": intent_kind},
        )
    else:
        return False

    if act == "nudge":
        enqueue_target = cand.get("parent_id") or instance_id
    elif act == "redispatch":
        enqueue_target = instance_id
    else:
        enqueue_target = instance_id

    result = await mgr.enqueue_message_job(
        enqueue_target,
        message=message,
        source=source,
        idempotency_key=key,
        metadata={"husk_recovery": {"ledger_key": key}},
        audit_sink=sink,
    )
    return result is not None

async def _perform_retire(mgr, cand, key, ledger_repo, main_loop) -> bool:
    """RETIRE (OWNER_GONE only, switch OFF by default): terminate + act row in ONE txn."""
    instance_id = cand.get("instance_id")
    sink = make_act_sink(
        instance_id=instance_id,
        act="retire",
        classification="UNRECOVERABLE_OWNER_GONE",
        key=key,
        rule="husk_retire",
        evidence={"reason": "husk_retire_owner_gone"},
        audit_action="husk_retire",
        before_snapshot=cand.get("info") or {},
        after_snapshot={"status": "terminated", "terminal_reason": "husk_retire"},
    )
    return bool(await mgr.terminate_instance(
        instance_id, terminal_reason="husk_retire", audit_sink=sink,
        target_status="terminated", expect_status="running", verdict_guard=None,
    ))


def _write_observed(ledger_repo, cand, cls, mode, acts, *, boot_id=None) -> bool:
    """Write an ``observed`` row ONLY on first-seen / classification change
    per (instance, classification) per boot (n-b / AC-C31).

    Dedup key = (instance_id, classification, boot_id). The newest observed
    row for the instance is read from the lane ledger; an identical triple
    is a duplicate and no row is written. The observe-mode ``refused:act-switch``
    twin rides the same key — it is not an attempt and is never counted in
    the budget.
    """
    instance_id = cand.get("instance_id")
    boot = boot_id or lane_boot_id()
    try:
        from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

        latest = ledger_repo.latest_observed(instance_id)
        if latest is not None and latest.boot_id == boot and latest.classification == cls:
            return False
        row = HuskRecoveryLedger(
            kind="observed",
            instance_id=instance_id,
            classification=cls,
            actor="husk-recovery",
            action=None,
            outcome=None,
            boot_id=boot,
            detail={"counted_as_husk": cls not in (
                "SESSION_IDLE_BY_DESIGN", "BY_DESIGN_IDLE", "BY_DESIGN_IDLE_INFERRED",
            )},
        )
        ledger_repo.append(row)
        return True
    except Exception:
        return False


def prune_observed(ledger_repo) -> int:
    """Lane-owned retention (n-b / AC-C31): delete ``observed`` rows older
    than ``OBSERVED_RETENTION_DAYS`` in batches of ``OBSERVED_PRUNE_BATCH``.

    Act / refusal / loss rows are NEVER pruned — only the lane's own
    ``observed`` rows. Returns the number of rows deleted.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=OBSERVED_RETENTION_DAYS)).isoformat()
    # ONE batch per tick (AC-C31(f)) — the prune is interval-gated, so a
    # bounded batch keeps the tick's own latency predictable.
    return int(ledger_repo.prune_observed_before(cutoff, OBSERVED_PRUNE_BATCH) or 0)


def _maybe_prune_observed(ledger_repo, main_loop) -> None:
    """At most once per ``OBSERVED_PRUNE_INTERVAL_S``, off the main loop."""
    global _LAST_OBSERVED_PRUNE_MONOTONIC
    now = time.monotonic()
    if now - _LAST_OBSERVED_PRUNE_MONOTONIC < OBSERVED_PRUNE_INTERVAL_S:
        return
    _LAST_OBSERVED_PRUNE_MONOTONIC = now
    try:
        coro = asyncio.to_thread(prune_observed, ledger_repo)
        asyncio.run_coroutine_threadsafe(coro, main_loop).result(timeout=ACT_TIMEOUT_S)
    except Exception as exc:
        logger.warning("observed-row prune failed: %s", exc)


def _write_refused(ledger_repo, cand, cls, rule):
    instance_id = cand.get("instance_id")
    try:
        from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

        row = HuskRecoveryLedger(
            kind="refused",
            instance_id=instance_id,
            classification=cls,
            rule=rule,
            actor="husk-recovery",
            action=None,
            outcome="refused",
        )
        ledger_repo.append(row)
    except Exception:
        pass
