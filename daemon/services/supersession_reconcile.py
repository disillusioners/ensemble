"""The supersession reconcile (chat-bound instance lifecycle Phase 6).

The reconcile heals a **crash between the tombstone and the releases**
(plan §9.1): the Tier-2 ``pending`` row is written (the durable record
that the predecessor IS superseded), then the daemon dies BEFORE the
release handles are released and before the row is settled. On restart
the predecessor is fenced (the record is there) but its wake handles are
still armed — the cost defect survives the crash.

THE JOB — FOUR STEPS, keyed on the RECORD (plan §9.1/§9.2)
---------------------------------------------------------
1. **FIND** — every ``instance_supersessions`` row with
   ``status='pending'`` (:meth:`InstanceSupersessionRepository.list_pending`
   — the authoritative work list; the ``instance_ops_audit`` act row is
   only its act-side mirror).
2. **Complete the P-scoped teardown** (§2.6/§2.9) when the predecessor is
   still un-terminated — a raising cancel left it RUNNING-but-fenced
   (§9.3/S14). Idempotent: an already-TERMINATED row is a no-op.
   The S5b-pre forward of the pre-T queued CHAT rows to the successor runs
   BEFORE the teardown (B6 ordering) exactly as on the ``/new`` path.
2b. **The idempotent CAS re-point FROM THE RECORD** — read the successor
   and the binding key off the row and re-point ``instance_mappings``
   with ``repoint_instance_mapping`` (a compare-and-set on the EXPECTED
   PREDECESSOR, §2.2). A lost CAS re-reads: "already re-pointed to the
   successor" is success; a foreign target is NEVER overwritten (the
   loser re-reads, never overwrites). When the successor's row is
   hard-deleted — the only reachable no-successor case under Shape A —
   the step records the typed ``SupersededBindingRefusal`` (§3.7) and
   performs **NO mapping delete**.
3. **Re-run the release set** — idempotently (D11), through the SAME
   Phase-5 resolver the act uses (``R5 → R13 → R2/R14`` order, plan
   §4.2). ``already_absent`` is success; a raising releaser leaves the
   row ``pending`` for the next pass.
4. **SETTLE** — ``committed`` only when the receipt is complete;
   ``error`` when the job cannot complete (the successor row
   hard-deleted, the predecessor row gone, or a handle that still fails
   once the record is older than :data:`PENDING_ERROR_AFTER_SECONDS`).
   A ``pending`` row is never left pending forever (§9.10) — and an
   ``error`` row STILL FENCES (the fence is row existence, §8.5).

WHY THE RECORD AND NOT THE STATUS (plan §9.2)
---------------------------------------------
No boot pass touches a TERMINATED instance: the boot-recovery surface is
``status='running'``-scoped, ``idle``-scoped or ``PAUSED``-scoped, and
nothing re-binds ``instance_mappings`` at boot. A superseded predecessor
is therefore INVISIBLE to every status-scoped boot pass — the record is
the only durable thing that names it. The fence's correctness never
depends on any terminal set (§3.1.1): this module reads NO terminal set;
the single status value it compares against is the P-scoped teardown's
own target (``TERMINATED``).

TWO HALVES (plan §9.7/§9.8)
---------------------------
* the **boot half** — :func:`sweep_pending_supersessions`, awaited
  DIRECTLY on the lifespan loop by ``daemon/api.py`` (never bridged onto
  the loop it runs on — the stale-pause precedent). It runs before the
  engine starts, so the crash-recovery latency is zero, not the cadence.
* the **periodic half** — the engine-native lane
  ``supersession-reconcile``: ``JobSpec`` from
  :func:`build_supersession_reconcile_spec` → ``EngineRegistry.aregister``
  → ``EngineService.set_executor`` / ``set_dependencies``. The executor
  (:func:`build_supersession_reconcile_executor`) is a SYNC callable for
  the ``DB_OFFLOAD`` class that bridges the sweep coroutine onto the main
  loop (the RDRS / husk-lane pattern) — it REFUSES to bridge onto the
  loop it is itself running on (the sync/async self-block class).

Neither half is a hand-wired ``asyncio.create_task`` sweep service or a
``MaintenanceService.register`` job (the two off-limits shapes, §9.9).

Import discipline: this module pulls no manager/lifecycle module at
import (the mapper's typed refusal, the teardown and the repositories
resolve lazily, at call time).
"""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import TimeoutError as _FutureTimeoutError
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from sqlalchemy import Engine

from daemon.repositories.instance_ops.repository import (
    ACTION_SUPERSEDE,
    OUTCOME_COMMITTED,
    OUTCOME_ERROR,
    OUTCOME_PENDING,
    InstanceOpsAuditRepository,
)
from daemon.repositories.supersession.repository import (
    STATUS_COMMITTED,
    STATUS_ERROR,
    STATUS_PENDING,
    InstanceSupersessionRepository,
)
from daemon.services.supersession import (
    SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN,
    SUPERSEDED_TOKEN,
    ReleaseResolver,
    _make_default_release_resolver,
    _normalize_receipt,
    emit_handles_released,
    emit_not_released,
    emit_supersession_outcome,
    source_class_for,
)
from daemon.services.supersession_release import (
    RECEIPT_ALREADY_ABSENT,
    RECEIPT_FAILED,
    RECEIPT_RELEASED,
    RECEIPT_REBOUND,
)

logger = logging.getLogger(__name__)

__all__ = [
    "BOOT_TIME_BUDGET_SECONDS",
    "CATEGORY",
    "DEFAULT_RECONCILE_INTERVAL_SECONDS",
    "JOB_ID",
    "KILL_SWITCH_KEY",
    "OUTCOME_COMMITTED_ROW",
    "OUTCOME_ERROR_ROW",
    "OUTCOME_RETRY_ROW",
    "OUTCOME_SKIPPED_ROW",
    "PENDING_ERROR_AFTER_SECONDS",
    "ROW_LIMIT_PER_PASS",
    "SERVICE_TAG",
    "TICK_MAX_RUNTIME_S",
    "TICK_MIN_RECORD_AGE_SECONDS",
    "build_supersession_reconcile_executor",
    "build_supersession_reconcile_spec",
    "reconcile_interval_seconds",
    "reconcile_pending_supersession",
    "sweep_pending_supersessions",
]


# ─────────────────────────────────────────────────────────────────────
# The lane's identity + knobs (plan §9.7/§9.8)
# ─────────────────────────────────────────────────────────────────────

#: The engine job id — a stable ops SLUG (never a uuid), the husk-lane
#: precedent (``"husk-recovery"``).
JOB_ID = "supersession-reconcile"
SERVICE_TAG = JOB_ID
CATEGORY = "recovery_sweep"

#: The core's ONLY per-job switch vocabulary, derived from the service tag
#: exactly as ``daemon/services/engine/boot.py`` derives it (upper +
#: ``-``→``_``). For an engine-native job it is an ENABLE key:
#: ABSENT/``1`` ⇒ run, explicit ``0`` ⇒ ``SKIPPED_KILL_SWITCHED``.
KILL_SWITCH_KEY = "SERVICES_" + SERVICE_TAG.upper().replace("-", "_") + "_USE_ENGINE"

#: The cadence knob — a DEFENSIVE ``config.services`` read (plan §9.8).
#: The attribute is deliberately NOT a ``ServicesConfig`` field in this
#: lane (``daemon/config.py`` is NO EDIT); an absent/unreadable attribute
#: resolves to the recorded default below, so a later phase can expose a
#: real config field without changing this read.
INTERVAL_ATTR = "supersession_reconcile_interval_seconds"

#: THE CADENCE — 300 s (plan §9.8): the husk lane's recorded default
#: (``husk_recovery_interval_seconds``, ``daemon/config.py``). Every
#: crash is followed by a boot, and the boot half runs before the engine
#: starts, so the cadence governs only a MID-LIFE reconcile failure.
DEFAULT_RECONCILE_INTERVAL_SECONDS = 300

#: First tick: delayed (the boot half already ran) + jitter (the "300s
#: club" desynchronisation) — the husk-lane shape.
FIRST_TICK_OFFSET_SECONDS = 120.0
FIRST_TICK_JITTER_SECONDS = 30.0

#: The periodic tick's runtime envelope. The sweep is CO-OPERATIVELY
#: bounded by ``TICK_TIME_BUDGET_SECONDS`` (it stops taking new rows and
#: reports the remainder as deferred); the bridge backstop is the tick's
#: max runtime minus a margin, so the worker thread always unblocks
#: before the engine's own ``wait_for`` cancels its await.
TICK_MAX_RUNTIME_S = 45.0
TICK_TIME_BUDGET_SECONDS = 30.0
BRIDGE_TIMEOUT_MARGIN_S = 5.0

#: The boot half's co-operative budget. The Boot SLO is 120 s
#: (``boot_epoch → readyz-green``); an awaited boot pass must not be
#: able to eat it under a pathological backlog. Rows beyond the budget
#: are left ``pending`` for the periodic tick / the next boot and the
#: remainder is logged at WARNING (never silent).
BOOT_TIME_BUDGET_SECONDS = 25.0

#: Rows per pass (the ``list_pending`` page). Settled rows leave the
#: ``pending`` set, so a backlog drains across passes.
ROW_LIMIT_PER_PASS = 100

#: The PERIODIC tick skips records younger than this: a young ``pending``
#: row is far more likely a LIVE act still running than a crash, and the
#: reconcile must not race it (every step is idempotent, so the race is
#: merely wasteful — the grace removes it). The BOOT half uses 0: a
#: fresh process holds no live act, and the crash-recovery latency is
#: the point of the boot half.
TICK_MIN_RECORD_AGE_SECONDS = 60.0

#: "Never pending forever" (plan §9.10): a row that still CANNOT complete
#: once it is this old is settled ``error`` (the failing handle named in
#: the ledger's ``error_message``). A transient failure on a younger row
#: leaves it ``pending`` for the next pass (D11: retried, never silent).
PENDING_ERROR_AFTER_SECONDS = 3600.0


# ─────────────────────────────────────────────────────────────────────
# The per-row outcome vocabulary (the pass digest's ``outcome`` values)
# ─────────────────────────────────────────────────────────────────────

OUTCOME_COMMITTED_ROW = "committed"
OUTCOME_ERROR_ROW = "error"
OUTCOME_RETRY_ROW = "retry"
OUTCOME_SKIPPED_ROW = "skipped"


# ─────────────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────────────


def _status_value(status: Any) -> str:
    """Normalize an ``InstanceStatus`` member / plain string to its value."""
    return str(getattr(status, "value", status) or "")


def _parse_iso_utc(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _age_seconds(created_at: Any, now: datetime) -> float | None:
    created = _parse_iso_utc(created_at)
    if created is None:
        return None
    return (now - created).total_seconds()


def _expired(record: Any, now: datetime) -> bool:
    age = _age_seconds(getattr(record, "created_at", None), now)
    return age is not None and age >= PENDING_ERROR_AFTER_SECONDS


def _render_boot_epoch(boot_epoch: Any) -> str | None:
    iso = getattr(boot_epoch, "isoformat", None)
    if callable(iso):
        try:
            return str(iso())
        except Exception:  # noqa: BLE001 — advisory label only
            return None
    return str(boot_epoch) if boot_epoch is not None else None


def reconcile_interval_seconds(config: Any) -> int:
    """The lane's cadence in seconds — the defensive ``config.services`` read.

    ``config.services.<INTERVAL_ATTR>`` when the attribute exists and is a
    positive integer; otherwise :data:`DEFAULT_RECONCILE_INTERVAL_SECONDS`
    (the recorded default). A mapping-shaped config is accepted the same
    way the husk lane's builder accepts one. Never raises.
    """
    raw: Any = None
    services = getattr(config, "services", None)
    if services is not None:
        raw = getattr(services, INTERVAL_ATTR, None)
    if raw is None:
        try:
            raw = config["services"][INTERVAL_ATTR]
        except Exception:  # noqa: BLE001 — absent ⇒ the recorded default
            raw = None
    try:
        seconds = int(raw or DEFAULT_RECONCILE_INTERVAL_SECONDS)
    except (TypeError, ValueError):
        seconds = DEFAULT_RECONCILE_INTERVAL_SECONDS
    return max(1, seconds)


def build_supersession_reconcile_spec(config: Any) -> list[Any]:
    """The engine-native ``JobSpec`` for the periodic half (plan §9.7).

    Mirrors the husk lane's spec exactly in shape: one interval spec,
    delayed first tick with jitter, ``DB_OFFLOAD`` (the executor is a
    SYNC callable that bridges its coroutine onto the main loop),
    ``cancel`` on timeout, no retry (a failed tick is simply the next
    cadence — the rows stay ``pending``), and the derived per-job switch.
    """
    from daemon.services.engine.spec import IntervalTrigger, JobSpec, ServiceMeta

    seconds = float(reconcile_interval_seconds(config))
    meta = ServiceMeta(
        service_tag=SERVICE_TAG,
        category=CATEGORY,
        service_name=JOB_ID,
        module_info=__name__,
        description=(
            "Engine-native supersession reconcile lane (heal a crashed "
            "supersession: P-scoped teardown re-run, CAS re-point from "
            "the record, release set, settle)."
        ),
        metadata={
            "observer": False,
            "engine_native": True,
            "legacy_owner": None,
            "acts": [
                "teardown_rerun",
                "repoint",
                "release",
                "clear_park_tombstone",
                "settle",
            ],
            "boot_half": "daemon/api.py lifespan (awaited, engine-independent)",
        },
    )
    spec = JobSpec(
        id=JOB_ID,
        meta=meta,
        trigger=IntervalTrigger(
            seconds=seconds,
            jitter_seconds=FIRST_TICK_JITTER_SECONDS,
            first_tick_kind="delayed",
            first_tick_offset_seconds=FIRST_TICK_OFFSET_SECONDS,
        ),
        max_runtime_s=float(TICK_MAX_RUNTIME_S),
        timeout_policy="cancel",
        concurrency_class="DB_OFFLOAD",
        priority=6,
        retry_max=0,
        kill_switch_key=KILL_SWITCH_KEY,
    )
    return [spec]


# ─────────────────────────────────────────────────────────────────────
# Step 2b — the idempotent CAS re-point FROM THE RECORD (plan §9.1)
# ─────────────────────────────────────────────────────────────────────

_BINDING_LIST_FN = "daemon/repositories/source/repository.py::get_instance_mapping"
_BINDING_RELEASE_FN = (
    "daemon/repositories/source/repository.py::repoint_instance_mapping "
    "(reconcile step 2b)"
)


def _binding_receipt(status: str, *, count: int = 0, note: str = "") -> dict[str, Any]:
    return _normalize_receipt(
        "instance_mappings",
        count=count,
        status=status,
        note=note,
        list_fn=_BINDING_LIST_FN,
        release_fn=_BINDING_RELEASE_FN,
        storage="instance_mappings",
    )


def _repoint_binding_step(
    *,
    source_repo: Any,
    supersession_repo: InstanceSupersessionRepository,
    predecessor_id: str,
    successor_id: str,
    source_id: str,
    external_user_id: str,
    successor_alive: bool,
) -> tuple[dict[str, Any], Exception | None]:
    """SYNC step 2b — run off the loop. Returns ``(receipt entry, refusal)``.

    * successor row hard-deleted ⇒ the typed ``SupersededBindingRefusal``
      (§3.7) is RETURNED for the caller to log/record — and NO mapping
      write of any kind happens (no re-point, no delete).
    * no mapping row / already names the successor ⇒ ``already_absent``.
    * names the predecessor ⇒ the CAS; a lost CAS re-reads and treats
      "now the successor" as success.
    * names a DIFFERENT instance ⇒ a decided non-release — the loser
      re-reads, never overwrites. The note states whether that foreign
      target is itself fenced (its OWN record governs it).

    A read/write failure RAISES (transient — the row stays ``pending``).
    """
    if not successor_alive:
        from daemon.sources.mapper import SupersededBindingRefusal

        refusal = SupersededBindingRefusal(
            "superseded binding's successor row is gone — the reconcile "
            "cannot re-point the binding (mapping left intact, no delete)",
            token=SUPERSEDED_TOKEN,
            source_class=source_class_for(source_id),
            source_id=source_id,
            external_user_id=external_user_id,
            predecessor_instance_id=predecessor_id,
            successor_instance_id=successor_id,
        )
        return (
            _binding_receipt(
                RECEIPT_FAILED,
                note=f"{type(refusal).__name__} [{refusal.token}]: {refusal}",
            ),
            refusal,
        )

    current = source_repo.get_instance_mapping(source_id, external_user_id)
    if current is None:
        return (
            _binding_receipt(
                RECEIPT_ALREADY_ABSENT,
                note=(
                    "no mapping row for this binding — nothing names the "
                    "fenced predecessor"
                ),
            ),
            None,
        )

    target = str(getattr(current, "agent_instance_id", "") or "")
    if target == successor_id:
        return (
            _binding_receipt(
                RECEIPT_ALREADY_ABSENT,
                note=(
                    "binding already names the successor (S5c or the "
                    "routing-time auto-heal won) — no write"
                ),
            ),
            None,
        )

    if target == predecessor_id:
        won = bool(
            source_repo.repoint_instance_mapping(
                source_id, external_user_id, successor_id, predecessor_id
            )
        )
        if won:
            return (
                _binding_receipt(
                    RECEIPT_RELEASED,
                    count=1,
                    note="CAS re-point FROM THE RECORD: predecessor → successor",
                ),
                None,
            )
        # The CAS matched 0 rows — the loser re-reads, never overwrites.
        reread = source_repo.get_instance_mapping(source_id, external_user_id)
        target = (
            str(getattr(reread, "agent_instance_id", "") or "")
            if reread is not None
            else ""
        )
        if target == successor_id:
            return (
                _binding_receipt(
                    RECEIPT_ALREADY_ABSENT,
                    note=(
                        "CAS lost the race; the re-read shows the successor "
                        "— joined, never overwritten"
                    ),
                ),
                None,
            )
        if not target:
            return (
                _binding_receipt(
                    RECEIPT_ALREADY_ABSENT,
                    note=(
                        "the mapping row vanished during the CAS re-read — "
                        "nothing names the fenced predecessor"
                    ),
                ),
                None,
            )

    # A FOREIGN target: never overwrite it. Report (never act on) whether
    # that target is itself fenced — its own record governs it.
    foreign_record = supersession_repo.get_for_predecessor(
        predecessor_instance_id=target
    )
    fenced = foreign_record is not None
    foreign_status = getattr(foreign_record, "status", None) if fenced else None
    return (
        _binding_receipt(
            RECEIPT_REBOUND,
            note=(
                f"binding names a DIFFERENT instance ({target}); "
                f"fenced={fenced}; foreign_record_status={foreign_status} "
                "— the loser re-reads, never overwrites"
            ),
        ),
        None,
    )


# ─────────────────────────────────────────────────────────────────────
# Collaborator resolution + the default steps
# ─────────────────────────────────────────────────────────────────────


def _resolve_repositories(
    manager: Any,
    engine: Engine,
    *,
    instance_repo: Any = None,
    source_repo: Any = None,
    supersession_repo: Any = None,
    ops_repo: Any = None,
) -> tuple[Any, Any, InstanceSupersessionRepository, InstanceOpsAuditRepository]:
    """Resolve the four collaborators — explicit args first, then the
    manager's repositories, then an engine-built fallback (the Phase-5
    R8 precedent)."""
    if instance_repo is None:
        instance_repo = getattr(manager, "_instance_repository", None)
    if instance_repo is None:
        from daemon.repositories.instance.repository import (
            SQLModelInstanceRepository,
        )

        instance_repo = SQLModelInstanceRepository(engine)
    if source_repo is None:
        source_repo = getattr(manager, "_source_repository", None)
    if source_repo is None:
        from daemon.repositories.source.repository import SQLModelSourceRepository

        source_repo = SQLModelSourceRepository(engine)
    if supersession_repo is None:
        supersession_repo = InstanceSupersessionRepository(engine)
    if ops_repo is None:
        ops_repo = InstanceOpsAuditRepository(engine)
    return instance_repo, source_repo, supersession_repo, ops_repo


def _build_default_teardown(
    manager: Any, engine: Engine
) -> Callable[[str], Awaitable[Any]]:
    """The teardown re-run: the SAME P-scoped primitive the ``/new``
    choreography runs, off the loop (the house convention for blocking
    repository calls)."""

    async def _teardown(instance_id: str) -> None:
        from daemon.services.supersession_teardown import p_scoped_teardown

        await asyncio.to_thread(p_scoped_teardown, manager, instance_id, engine=engine)

    return _teardown


def _build_default_release_resolver_factory(
    engine: Engine,
) -> Callable[[str | None], ReleaseResolver]:
    """The release set: the SAME Phase-5 resolver the act uses. A dead
    successor passes ``None`` so R2 leaves the chat rows IN PLACE on the
    fenced predecessor (never forwarded to a dead instance, never
    dropped)."""

    def _factory(successor_instance_id: str | None) -> ReleaseResolver:
        return _make_default_release_resolver(
            engine, successor_instance_id=successor_instance_id
        )

    return _factory


def _error_message(
    *,
    binding_refusal: Exception | None,
    predecessor_absent: bool,
    teardown_error: Exception | None,
    failed: list[dict[str, Any]],
) -> str | None:
    parts: list[str] = []
    if binding_refusal is not None:
        parts.append(
            "instance_mappings: "
            f"{type(binding_refusal).__name__} "
            f"[{getattr(binding_refusal, 'token', '')}]: {binding_refusal}"
        )
    if predecessor_absent:
        parts.append(
            "predecessor instance row absent — the P-scoped teardown had "
            "no target (plan §9.10: target gone)"
        )
    if teardown_error is not None:
        parts.append(
            f"P-scoped teardown: {type(teardown_error).__name__}: {teardown_error}"
        )
    for entry in failed:
        parts.append(f"{entry.get('handle')}: {entry.get('note', '')}")
    if not parts:
        return None
    return ("supersession reconcile: " + "; ".join(parts))[:512]


async def _settle_mirror(
    ops_repo: InstanceOpsAuditRepository,
    *,
    predecessor_id: str,
    outcome: str,
    error_message: str | None,
    after: dict[str, Any] | None,
) -> str | None:
    """Settle the act-side MIRROR (the ledger's pending act row) — best-effort.

    The dedicated record is the authority; the ledger row is its
    act-side mirror (plan §8.2/§8.6). Only a still-``pending`` mirror for
    THIS predecessor is touched. Returns the settled mirror row id.
    """
    try:
        mirror = await asyncio.to_thread(
            ops_repo.latest_for_target,
            target=predecessor_id,
            action=ACTION_SUPERSEDE,
        )
    except Exception as exc:  # noqa: BLE001 — the mirror is best-effort
        logger.warning(
            "supersession reconcile: ledger mirror read failed for "
            "predecessor %s (%s: %s)",
            predecessor_id,
            type(exc).__name__,
            exc,
        )
        return None
    mirror_id = getattr(mirror, "id", None)
    if not mirror_id or getattr(mirror, "outcome", None) != OUTCOME_PENDING:
        return None
    await asyncio.to_thread(
        ops_repo.settle_audit,
        mirror_id,
        outcome,
        error_message,
        after,
    )
    return str(mirror_id)


async def _verify_settle(
    supersession_repo: InstanceSupersessionRepository,
    *,
    record_id: str,
    predecessor_id: str,
    expected: str,
) -> bool | None:
    """Re-read the record: did the settle land? ``None`` = unverifiable.

    ``settle`` is deliberately defensive (a failure is logged, never
    raised), so the only honest report is a re-read.
    """
    try:
        row = await asyncio.to_thread(
            supersession_repo.get_for_predecessor,
            predecessor_instance_id=predecessor_id,
        )
    except Exception as exc:  # noqa: BLE001 — report, never raise
        logger.warning(
            "supersession reconcile: settle verification read failed for "
            "record %s (%s: %s)",
            record_id,
            type(exc).__name__,
            exc,
        )
        return None
    return (
        row is not None
        and str(getattr(row, "id", "") or "") == record_id
        and getattr(row, "status", None) == expected
    )


async def _settle_error_from_exception(
    supersession_repo: InstanceSupersessionRepository,
    ops_repo: InstanceOpsAuditRepository,
    *,
    record_id: str,
    predecessor_id: str,
    message: str,
    now_dt: datetime,
    pass_kind: str,
    boot_epoch_label: str | None,
) -> None:
    """§9.10 — settle an old, still-failing row to ``error`` (it still fences).

    The record's own receipt is left untouched (``released_handles=None``
    keeps whatever a previous pass persisted); the REASON lands in the
    ledger mirror's ``error_message`` and the after-snapshot — the record
    table has no error-message column (plan §8.5's DDL)."""
    settled_at = now_dt.isoformat()
    await asyncio.to_thread(
        supersession_repo.settle,
        id=record_id,
        status=STATUS_ERROR,
        settled_at=settled_at,
    )
    await _settle_mirror(
        ops_repo,
        predecessor_id=predecessor_id,
        outcome=OUTCOME_ERROR,
        error_message=f"supersession reconcile: {message}"[:512],
        after={
            "reconciled": True,
            "reconcile_pass_kind": pass_kind,
            "reconcile_outcome": OUTCOME_ERROR_ROW,
            "reconcile_error": message[:512],
            "reconcile_boot_epoch": boot_epoch_label,
            "settled_at": settled_at,
        },
    )


# ─────────────────────────────────────────────────────────────────────
# The four-step job for ONE record
# ─────────────────────────────────────────────────────────────────────


async def reconcile_pending_supersession(
    record: Any,
    *,
    manager: Any,
    engine: Engine,
    boot_epoch: Any = None,
    pass_kind: str = "boot",
    instance_repo: Any = None,
    source_repo: Any = None,
    supersession_repo: Any = None,
    ops_repo: Any = None,
    teardown_fn: Callable[[str], Awaitable[Any]] | None = None,
    release_resolver_factory: Callable[[str | None], ReleaseResolver] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Heal ONE ``pending`` supersession record — the four-step job (§9.1).

    Args:
        record: the ``InstanceSupersession`` row (still ``pending``).
        manager: the daemon manager (the teardown's cancel primitives and
            the fallback repositories). Never a captured wiring-time
            value on the periodic path — the executor resolves it at call
            time.
        engine: the daemon engine.
        boot_epoch: the process boot epoch (labels the receipt + logs).
        pass_kind: ``"boot"`` or ``"tick"`` — a label only.
        teardown_fn: test seam — ``async (instance_id)``; defaults to the
            real P-scoped teardown.
        release_resolver_factory: test seam — ``(successor_id | None)``
            returning the release resolver; defaults to the SAME
            Phase-5 resolver the act uses.

    Returns:
        The per-row outcome dict (``outcome`` is ``committed`` / ``error``
        / ``retry`` / ``skipped``). NEVER raises for an expected failure:
        a transient failure returns ``retry`` (the row stays ``pending``);
        a structural failure settles ``error``. A row older than
        :data:`PENDING_ERROR_AFTER_SECONDS` that still cannot complete is
        settled ``error`` so no row is pending forever (§9.10).
    """
    instance_repo, source_repo, supersession_repo, ops_repo = _resolve_repositories(
        manager,
        engine,
        instance_repo=instance_repo,
        source_repo=source_repo,
        supersession_repo=supersession_repo,
        ops_repo=ops_repo,
    )
    if teardown_fn is None:
        teardown_fn = _build_default_teardown(manager, engine)
    if release_resolver_factory is None:
        release_resolver_factory = _build_default_release_resolver_factory(engine)

    now_dt = now or datetime.now(timezone.utc)
    boot_epoch_label = _render_boot_epoch(boot_epoch)

    predecessor_id = str(getattr(record, "predecessor_instance_id", "") or "")
    successor_id = str(getattr(record, "successor_instance_id", "") or "")
    source_id = str(getattr(record, "binding_source_id", "") or "")
    external_user_id = str(getattr(record, "binding_external_user_id", "") or "")
    record_id = str(getattr(record, "id", "") or "")
    base_forwarded = int(getattr(record, "forwarded_chat_rows", 0) or 0)

    outcome: dict[str, Any] = {
        "record_id": record_id,
        "predecessor_instance_id": predecessor_id,
        "successor_instance_id": successor_id,
        "binding_source_id": source_id,
        "binding_external_user_id": external_user_id,
        "pass_kind": pass_kind,
        "boot_epoch": boot_epoch_label,
        "teardown_rerun": False,
        "predecessor_row_absent": False,
        "successor_row_absent": False,
        "forwarded_chat_rows": base_forwarded,
        "binding_status": None,
        "binding_refusal": None,
        "settle_verified": None,
        "settled_at": None,
        "error": None,
    }

    try:
        if not (record_id and predecessor_id and successor_id):
            # Unreachable with the NOT NULL columns — a data error; the
            # sweep's handler bounds the row's life.
            raise ValueError(
                "malformed supersession record "
                f"(id={record_id!r}, predecessor={predecessor_id!r}, "
                f"successor={successor_id!r})"
            )

        # ── Re-read guard: the list result may be stale (another actor —
        #    the live act, the routing-time auto-heal, another pass — may
        #    have settled it since). Only THIS record, still pending, is
        #    healed; the loser never re-runs a settled act.
        fresh = await asyncio.to_thread(
            supersession_repo.get_for_predecessor,
            predecessor_instance_id=predecessor_id,
        )
        if (
            fresh is None
            or str(getattr(fresh, "id", "") or "") != record_id
            or getattr(fresh, "status", None) != STATUS_PENDING
        ):
            outcome["outcome"] = OUTCOME_SKIPPED_ROW
            logger.info(
                "supersession reconcile (%s): record %s (predecessor %s) "
                "is no longer the pending record for its predecessor — "
                "skipped",
                pass_kind,
                record_id,
                predecessor_id,
            )
            return outcome

        return await _heal_record(
            record,
            record_id=record_id,
            predecessor_id=predecessor_id,
            successor_id=successor_id,
            source_id=source_id,
            external_user_id=external_user_id,
            base_forwarded=base_forwarded,
            outcome=outcome,
            engine=engine,
            instance_repo=instance_repo,
            source_repo=source_repo,
            supersession_repo=supersession_repo,
            ops_repo=ops_repo,
            teardown_fn=teardown_fn,
            release_resolver_factory=release_resolver_factory,
            now_dt=now_dt,
        )
    except Exception as exc:  # noqa: BLE001 — transient: retry, or (old) error
        message = f"{type(exc).__name__}: {exc}"
        outcome["error"] = message
        if not _expired(record, now_dt):
            # D11: retried by the next pass, never silent.
            outcome["outcome"] = OUTCOME_RETRY_ROW
            logger.error(
                "supersession reconcile (%s): record %s (predecessor %s) "
                "could not complete — left PENDING for the next pass: %s",
                pass_kind,
                record_id,
                predecessor_id,
                message,
            )
            return outcome
        # §9.10 — never pending forever: a row this old that still fails
        # is settled ``error`` (it STILL FENCES — row existence).
        await _settle_error_from_exception(
            supersession_repo,
            ops_repo,
            record_id=record_id,
            predecessor_id=predecessor_id,
            message=message,
            now_dt=now_dt,
            pass_kind=pass_kind,
            boot_epoch_label=boot_epoch_label,
        )
        outcome["outcome"] = OUTCOME_ERROR_ROW
        outcome["settle_verified"] = await _verify_settle(
            supersession_repo,
            record_id=record_id,
            predecessor_id=predecessor_id,
            expected=STATUS_ERROR,
        )
        logger.error(
            "supersession reconcile (%s): record %s (predecessor %s) is "
            "older than %ss and still cannot complete — settled error "
            "(the row STILL FENCES): %s",
            pass_kind,
            record_id,
            predecessor_id,
            int(PENDING_ERROR_AFTER_SECONDS),
            message,
        )
        return outcome


async def _heal_record(
    record: Any,
    *,
    record_id: str,
    predecessor_id: str,
    successor_id: str,
    source_id: str,
    external_user_id: str,
    base_forwarded: int,
    outcome: dict[str, Any],
    engine: Engine,
    instance_repo: Any,
    source_repo: Any,
    supersession_repo: InstanceSupersessionRepository,
    ops_repo: InstanceOpsAuditRepository,
    teardown_fn: Callable[[str], Awaitable[Any]],
    release_resolver_factory: Callable[[str | None], ReleaseResolver],
    now_dt: datetime,
) -> dict[str, Any]:
    from daemon.repositories.instance.models import InstanceStatus

    pass_kind = str(outcome.get("pass_kind") or "boot")

    # ── The successor's row (the ONLY no-successor case under Shape A is
    #    a hard-deleted successor row — §9.1 step 2b).
    successor_row = await asyncio.to_thread(instance_repo.get, successor_id)
    successor_alive = successor_row is not None
    outcome["successor_row_absent"] = not successor_alive

    # ── S5b-pre — forward the pre-T queued CHAT rows to the successor
    #    BEFORE any queue DELETE (B6). A dead successor gets nothing: the
    #    chat rows STAY on the fenced predecessor (never dropped,
    #    never delivered to a dead instance — P-17's "never destroyed").
    forwarded_now = 0
    if successor_alive:
        from daemon.services.supersession_teardown import forward_pre_t_chat_rows

        forwarded_now = int(
            await asyncio.to_thread(
                forward_pre_t_chat_rows,
                engine,
                predecessor_instance_id=predecessor_id,
                successor_instance_id=successor_id,
            )
            or 0
        )
    total_forwarded = base_forwarded + forwarded_now
    outcome["forwarded_chat_rows"] = total_forwarded

    # ── Step 2 — complete the P-scoped teardown if P is still
    #    un-terminated (§9.3/S14). An already-TERMINATED row is a no-op.
    #    (The single value compared here is the P-scoped teardown's OWN
    #    target status — no terminal set is read.)
    predecessor_row = await asyncio.to_thread(instance_repo.get, predecessor_id)
    predecessor_absent = predecessor_row is None
    outcome["predecessor_row_absent"] = predecessor_absent
    teardown_error: Exception | None = None
    if not predecessor_absent:
        already_terminated = (
            _status_value(getattr(predecessor_row, "status", None))
            == InstanceStatus.TERMINATED.value
        )
        if not already_terminated:
            try:
                await teardown_fn(predecessor_id)
                outcome["teardown_rerun"] = True
            except Exception as exc:  # noqa: BLE001 — S14: transient
                teardown_error = exc

    # ── Step 2b — the idempotent CAS re-point FROM THE RECORD.
    binding_entry: dict[str, Any]
    binding_refusal: Exception | None = None
    binding_error: Exception | None = None
    try:
        binding_entry, binding_refusal = await asyncio.to_thread(
            _repoint_binding_step,
            source_repo=source_repo,
            supersession_repo=supersession_repo,
            predecessor_id=predecessor_id,
            successor_id=successor_id,
            source_id=source_id,
            external_user_id=external_user_id,
            successor_alive=successor_alive,
        )
    except Exception as exc:  # noqa: BLE001 — transient (a failed read/write)
        binding_error = exc
        binding_entry = _binding_receipt(
            RECEIPT_FAILED,
            note=f"{type(exc).__name__}: {exc}",
        )
    binding_status = str(binding_entry.get("status") or "")
    binding_note = str(binding_entry.get("note") or "")
    outcome["binding_status"] = binding_status
    if binding_refusal is not None:
        outcome["binding_refusal"] = {
            "type": type(binding_refusal).__name__,
            "token": getattr(binding_refusal, "token", None),
            "reason": str(binding_refusal),
        }
        logger.error(
            "supersession reconcile (%s): TYPED REFUSAL for binding (%s, "
            "%s): %s [%s] — predecessor %s, successor %s (row "
            "hard-deleted); the mapping is left intact, NO delete",
            pass_kind,
            source_id,
            external_user_id,
            type(binding_refusal).__name__,
            getattr(binding_refusal, "token", ""),
            predecessor_id,
            successor_id,
        )
    elif binding_status == RECEIPT_REBOUND:
        # A decided non-release: the binding was re-bound elsewhere.
        emit_not_released("instance_mappings", SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)
        logger.log(
            logging.ERROR if "fenced=True" in binding_note else logging.WARNING,
            "supersession reconcile (%s): binding (%s, %s) was NOT "
            "re-pointed from the record — %s (predecessor %s, successor %s)",
            pass_kind,
            source_id,
            external_user_id,
            binding_note,
            predecessor_id,
            successor_id,
        )
    elif binding_status == RECEIPT_RELEASED:
        logger.info(
            "supersession reconcile (%s): binding (%s, %s) re-pointed FROM "
            "THE RECORD %s → %s",
            pass_kind,
            source_id,
            external_user_id,
            predecessor_id,
            successor_id,
        )

    # ── Step 3 — re-run the release set, idempotently, through the SAME
    #    resolver the act uses. Its placeholder ``instance_mappings``
    #    entry is replaced by the REAL step-2b entry above (one receipt
    #    entry per handle, §4.5 — never two claims on one handle).
    resolver = release_resolver_factory(successor_id if successor_alive else None)
    receipts: list[dict[str, Any]] = [
        entry
        for entry in await resolver(predecessor_id)
        if entry.get("handle") != "instance_mappings"
    ]
    receipts.append(binding_entry)
    failed = [entry for entry in receipts if entry.get("status") == RECEIPT_FAILED]

    # ── Step 4 — settle.
    structural_error = binding_refusal is not None or predecessor_absent
    transient_error = (
        teardown_error is not None or binding_error is not None or bool(failed)
    )
    error_message = _error_message(
        binding_refusal=binding_refusal,
        predecessor_absent=predecessor_absent,
        teardown_error=teardown_error,
        failed=failed,
    )

    if structural_error:
        final = STATUS_ERROR
    elif transient_error:
        if not _expired(record, now_dt):
            # D11 / §4.5: leave the row PENDING — the next pass re-runs the
            # (idempotent) set. Never silent: the failing handles are named.
            outcome["outcome"] = OUTCOME_RETRY_ROW
            outcome["error"] = error_message
            outcome["failed_handles"] = [str(e.get("handle")) for e in failed]
            logger.error(
                "supersession reconcile (%s): record %s (predecessor %s) — "
                "a step failed; left PENDING for the next pass: %s",
                pass_kind,
                record_id,
                predecessor_id,
                error_message,
            )
            return outcome
        final = STATUS_ERROR
    else:
        final = STATUS_COMMITTED

    settled_at = now_dt.isoformat()
    await asyncio.to_thread(
        supersession_repo.settle,
        id=record_id,
        status=final,
        released_handles=receipts,
        forwarded_chat_rows=total_forwarded,
        settled_at=settled_at,
    )
    mirror_after = {
        "successor_instance_id": successor_id,
        "released_handles": receipts,
        "forwarded_chat_rows": total_forwarded,
        "binding_source_id": source_id,
        "binding_external_user_id": external_user_id,
        "settled_at": settled_at,
        "reconciled": True,
        "reconcile_pass_kind": pass_kind,
        "reconcile_boot_epoch": outcome.get("boot_epoch"),
        "teardown_rerun": bool(outcome.get("teardown_rerun")),
        "predecessor_row_absent": predecessor_absent,
    }
    await _settle_mirror(
        ops_repo,
        predecessor_id=predecessor_id,
        outcome=OUTCOME_COMMITTED if final == STATUS_COMMITTED else OUTCOME_ERROR,
        error_message=error_message,
        after=mirror_after,
    )

    verified = await _verify_settle(
        supersession_repo,
        record_id=record_id,
        predecessor_id=predecessor_id,
        expected=final,
    )
    released = [entry for entry in receipts if entry.get("status") == RECEIPT_RELEASED]
    outcome["settle_verified"] = verified
    outcome["settled_at"] = settled_at
    outcome["error"] = error_message
    outcome["failed_handles"] = [str(e.get("handle")) for e in failed]
    outcome["released_handles"] = len(released)
    outcome["already_absent_handles"] = sum(
        1 for entry in receipts if entry.get("status") == RECEIPT_ALREADY_ABSENT
    )
    outcome["outcome"] = (
        OUTCOME_COMMITTED_ROW if final == STATUS_COMMITTED else OUTCOME_ERROR_ROW
    )

    # Counter hooks (M1 by outcome, M2 per released handle kind) — the
    # same write-time hooks the act fires at S7.
    emit_supersession_outcome(
        OUTCOME_COMMITTED if final == STATUS_COMMITTED else OUTCOME_ERROR
    )
    for entry in released:
        emit_handles_released(str(entry.get("handle")), int(entry.get("count") or 0))

    # The typed event (plan §6.4, P7) — a healed row that settled
    # COMMITTED IS a committed supersession. Lazy import + fail-safe
    # (record() never raises); an error settle emits no superseded event.
    if final == STATUS_COMMITTED:
        try:
            from daemon.services.event_registry import (
                record as _event_registry_record,
            )

            _event_registry_record(
                "instance_superseded",
                predecessor_instance_id=predecessor_id,
                successor_instance_id=successor_id,
                record_id=record_id,
                reconciled=True,
                reconcile_pass_kind=pass_kind,
            )
        except Exception:  # noqa: BLE001 — telemetry never breaks the heal
            logger.debug(
                "supersession reconcile: instance_superseded event skipped",
                exc_info=True,
            )

    if final == STATUS_COMMITTED:
        logger.info(
            "supersession reconcile (%s): record %s healed — predecessor "
            "%s TERMINATED+fenced, binding %s, %d handle(s) released, %d "
            "already absent, forwarded_chat_rows=%d → committed",
            pass_kind,
            record_id,
            predecessor_id,
            binding_status,
            len(released),
            outcome["already_absent_handles"],
            total_forwarded,
        )
    else:
        logger.error(
            "supersession reconcile (%s): record %s settled ERROR (the row "
            "STILL FENCES) — predecessor %s, binding %s: %s",
            pass_kind,
            record_id,
            predecessor_id,
            binding_status,
            error_message,
        )
    return outcome


# ─────────────────────────────────────────────────────────────────────
# ONE pass — the boot half's entry point (and the tick's)
# ─────────────────────────────────────────────────────────────────────


async def sweep_pending_supersessions(
    manager: Any,
    *,
    boot_epoch: Any = None,
    pass_kind: str = "boot",
    limit: int = ROW_LIMIT_PER_PASS,
    min_age_seconds: float = 0.0,
    time_budget_seconds: float = BOOT_TIME_BUDGET_SECONDS,
    engine: Engine | None = None,
    instance_repo: Any = None,
    source_repo: Any = None,
    supersession_repo: Any = None,
    ops_repo: Any = None,
    teardown_fn: Callable[[str], Awaitable[Any]] | None = None,
    release_resolver_factory: Callable[[str | None], ReleaseResolver] | None = None,
    now: datetime | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """ONE reconcile pass over every ``pending`` supersession record (§9.1).

    The BOOT half calls this directly (``boot_epoch=get_boot_epoch()``);
    the periodic executor calls it with a record-age grace. NEVER raises
    for an expected failure: a pass that cannot even list the work list
    returns a ``degraded`` digest (the rows stay ``pending``; the next
    pass retries). Each row is healed independently — one row's failure
    never stops the others. A pass is CO-OPERATIVELY bounded: once the
    time budget is spent (after at least one row) the remainder is left
    ``pending`` and reported as ``deferred`` (never silent).
    """
    digest: dict[str, Any] = {
        "pass_kind": pass_kind,
        "boot_epoch": _render_boot_epoch(boot_epoch),
        "pending_found": 0,
        "processed": 0,
        "committed": 0,
        "error": 0,
        "retry": 0,
        "skipped": 0,
        "skipped_young": 0,
        "deferred": 0,
        "limit": int(limit),
        "time_budget_seconds": float(time_budget_seconds),
        "degraded": False,
        "degraded_reason": None,
        "outcomes": [],
    }

    resolved_engine = engine if engine is not None else getattr(manager, "engine", None)
    if not isinstance(resolved_engine, Engine):
        # No usable engine (an un-wired boot, a test double) — nothing to heal.
        digest["degraded"] = True
        digest["degraded_reason"] = "no usable database engine on the manager"
        logger.debug(
            "supersession reconcile: skipped — %s", digest["degraded_reason"]
        )
        return digest

    (
        instance_repo,
        source_repo,
        supersession_repo,
        ops_repo,
    ) = _resolve_repositories(
        manager,
        resolved_engine,
        instance_repo=instance_repo,
        source_repo=source_repo,
        supersession_repo=supersession_repo,
        ops_repo=ops_repo,
    )

    rows = list(
        await asyncio.to_thread(supersession_repo.list_pending, limit=int(limit))
        or []
    )
    digest["pending_found"] = len(rows)
    if not rows:
        logger.debug(
            "supersession reconcile (%s): no pending supersession records", pass_kind
        )
        return digest

    if teardown_fn is None:
        teardown_fn = _build_default_teardown(manager, resolved_engine)

    now_dt = now or datetime.now(timezone.utc)
    deadline = monotonic() + max(0.0, float(time_budget_seconds))
    logger.info(
        "supersession reconcile (%s): %d pending record(s) found",
        pass_kind,
        len(rows),
    )

    for record in rows:
        record_id = str(getattr(record, "id", "") or "")
        predecessor_id = str(getattr(record, "predecessor_instance_id", "") or "")
        age = _age_seconds(getattr(record, "created_at", None), now_dt)
        if min_age_seconds > 0 and age is not None and age < min_age_seconds:
            # Likely a LIVE act, not a crash — do not race it.
            digest["skipped_young"] += 1
            logger.debug(
                "supersession reconcile (%s): record %s (predecessor %s) "
                "is %.1fs old — younger than the %.0fs grace; skipped",
                pass_kind,
                record_id,
                predecessor_id,
                age,
                min_age_seconds,
            )
            continue
        if digest["processed"] >= 1 and monotonic() >= deadline:
            digest["deferred"] += 1
            continue
        digest["processed"] += 1
        try:
            row_outcome = await reconcile_pending_supersession(
                record,
                manager=manager,
                engine=resolved_engine,
                boot_epoch=boot_epoch,
                pass_kind=pass_kind,
                instance_repo=instance_repo,
                source_repo=source_repo,
                supersession_repo=supersession_repo,
                ops_repo=ops_repo,
                teardown_fn=teardown_fn,
                release_resolver_factory=release_resolver_factory,
                now=now_dt,
            )
        except Exception as exc:  # noqa: BLE001 — one row never stops the pass
            # The row function contains expected failures; landing here
            # means a bug in the heal itself. The row is left PENDING.
            message = f"{type(exc).__name__}: {exc}"
            row_outcome = {
                "record_id": record_id,
                "predecessor_instance_id": predecessor_id,
                "pass_kind": pass_kind,
                "boot_epoch": digest["boot_epoch"],
                "outcome": OUTCOME_RETRY_ROW,
                "error": message,
            }
            logger.error(
                "supersession reconcile (%s): record %s (predecessor %s) "
                "raised in the heal — left PENDING for the next pass: %s",
                pass_kind,
                record_id,
                predecessor_id,
                message,
            )
            if _expired(record, now_dt) and record_id and predecessor_id:
                try:
                    await _settle_error_from_exception(
                        supersession_repo,
                        ops_repo,
                        record_id=record_id,
                        predecessor_id=predecessor_id,
                        message=message,
                        now_dt=now_dt,
                        pass_kind=pass_kind,
                        boot_epoch_label=digest["boot_epoch"],
                    )
                except Exception as settle_exc:  # noqa: BLE001 — stays pending
                    logger.error(
                        "supersession reconcile (%s): could not settle "
                        "record %s to error (%s: %s) — it stays PENDING",
                        pass_kind,
                        record_id,
                        type(settle_exc).__name__,
                        settle_exc,
                    )
                else:
                    row_outcome["outcome"] = OUTCOME_ERROR_ROW
                    logger.error(
                        "supersession reconcile (%s): record %s "
                        "(predecessor %s) is older than %ss and still "
                        "raises — settled error (the row STILL FENCES)",
                        pass_kind,
                        record_id,
                        predecessor_id,
                        int(PENDING_ERROR_AFTER_SECONDS),
                    )
        result = str(row_outcome.get("outcome") or OUTCOME_RETRY_ROW)
        if result == OUTCOME_COMMITTED_ROW:
            digest["committed"] += 1
        elif result == OUTCOME_ERROR_ROW:
            digest["error"] += 1
        elif result == OUTCOME_SKIPPED_ROW:
            digest["skipped"] += 1
        else:
            digest["retry"] += 1
        digest["outcomes"].append(row_outcome)

    if digest["deferred"]:
        logger.warning(
            "supersession reconcile (%s): time budget %.1fs spent — %d "
            "pending record(s) DEFERRED to the periodic tick / the next boot",
            pass_kind,
            float(time_budget_seconds),
            digest["deferred"],
        )
    if digest["retry"]:
        digest["degraded"] = True
    logger.info(
        "supersession reconcile (%s): processed=%d committed=%d error=%d "
        "retry=%d skipped=%d skipped_young=%d deferred=%d",
        pass_kind,
        digest["processed"],
        digest["committed"],
        digest["error"],
        digest["retry"],
        digest["skipped"],
        digest["skipped_young"],
        digest["deferred"],
    )
    return digest


# ─────────────────────────────────────────────────────────────────────
# The periodic half — the engine executor (plan §9.7/§9.9)
# ─────────────────────────────────────────────────────────────────────


def build_supersession_reconcile_executor(
    *,
    main_loop: Any,
    manager: Any = None,
    manager_getter: Callable[[], Any] | None = None,
    engine: Engine | None = None,
    bridge_timeout_s: float | None = None,
    time_budget_seconds: float = TICK_TIME_BUDGET_SECONDS,
    limit: int = ROW_LIMIT_PER_PASS,
) -> Callable[[], dict[str, Any]]:
    """The SYNC executor the engine runs on a worker thread (``DB_OFFLOAD``).

    It resolves the manager at CALL time (the late-bound getter — never a
    wiring-time capture), bridges the sweep coroutine onto ``main_loop``
    (the RDRS / husk-lane pattern) and returns the pass digest. The
    bridge is bounded: on expiry the loop-side task is cancelled and a
    ``TimeoutError`` is raised so the engine records the tick as failed
    (a timed-out tick is NOT a success).

    REFUSES to bridge onto the loop it is itself running on — blocking on
    a future that only that loop could resolve is the sync/async
    self-block class (the stale-pause lesson): a ``RuntimeError`` names
    the wiring error instead of deadlocking the tick.
    """
    timeout = (
        float(bridge_timeout_s)
        if bridge_timeout_s is not None
        else TICK_MAX_RUNTIME_S - BRIDGE_TIMEOUT_MARGIN_S
    )

    def _resolve_manager() -> Any:
        nonlocal manager
        if manager is not None:
            return manager
        getter = manager_getter
        if getter is not None:
            return getter()
        return None

    def _execute() -> dict[str, Any]:
        mgr = _resolve_manager()
        if main_loop is None:
            raise RuntimeError(
                "supersession-reconcile executor: no main loop was wired"
            )
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None and running is main_loop:
            raise RuntimeError(
                "supersession-reconcile executor refuses to bridge onto "
                "the loop it is running on — dispatch it as DB_OFFLOAD"
            )
        coro = sweep_pending_supersessions(
            mgr,
            pass_kind="tick",
            limit=limit,
            min_age_seconds=TICK_MIN_RECORD_AGE_SECONDS,
            time_budget_seconds=time_budget_seconds,
            engine=engine,
        )
        future = asyncio.run_coroutine_threadsafe(coro, main_loop)
        try:
            return dict(future.result(timeout=timeout))
        except _FutureTimeoutError:
            if future.done():
                # The coroutine's OWN TimeoutError — not a bridge timeout.
                raise
            # The loop-side task is cancelled; a row mid-heal simply stays
            # ``pending`` (idempotent — the next tick re-runs it).
            cancelled = future.cancel()
            logger.error(
                "supersession reconcile (tick): exceeded its %.1fs bridge "
                "timeout — loop-side task cancel requested=%s; the rows "
                "stay pending for the next tick",
                timeout,
                cancelled,
            )
            raise TimeoutError(
                "supersession-reconcile sweep exceeded its bridge timeout "
                f"({timeout:.1f}s)"
            ) from None

    return _execute
