"""``daemon.services.system_schedules.seeder`` — the BOOT SEEDER.

WHAT IT DOES
============
For every member of the code-owned registry
(:mod:`daemon.services.system_schedules.registry`), the seeder makes the
database HOLD that member's row — on ANY install (fresh or existing),
with ZERO operator configuration:

* **IDENTITY** — the row is matched by its ``system_key`` (never by the
  human label). A rename, or a foreign row squatting the label, can
  never shadow, duplicate, or hijack a system row.
* **CONVERGENCE** — an existing row is repaired IN PLACE (update-in-place
  onto the registry's shape; the drifted keys are NAMED in the log) —
  never a second row. A row that already matches is left alone.
* **PROTECTION** — the row is written ``system_owned=True`` (agent cancel
  refuses it; the supersede release skips it) and it is bound to NO
  instance (the seeder NEVER writes the C1 binding carrier).
* **BOOT FILTER** — the row is written ``enabled=True`` +
  ``autostart=True`` and its status is reset to ``starting`` (never
  ``stopped``) so the CENTRAL core's boot filter starts it. The seeder
  NEVER hand-wires an ``asyncio.create_task`` sweep and NEVER uses
  ``MaintenanceService.register`` — the system schedule rides the same
  central polling/event core as every other schedule.

THE REFUSAL POSTURE (M12 — UNREADABLE ≠ ABSENT)
================================================
If the identity scan cannot be READ, the seeder REFUSES to mint: a
second hourly row could fire. It says so (an ERROR log + the outcome's
``action``) and leaves the existing row untouched. "Unreadable" is never
downgraded to "absent".

THE OUTCOME (never a raise)
============================
Every path returns a :class:`SeedOutcome` — the seeder NEVER raises at
the caller: a boot pass must not wedge the daemon. The owner module
(the disk watchdog, for member #1) reads the outcome and ALERTS on the
failure shapes it owns (rule 5: report, never silence).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from .registry import SYSTEM_SCHEDULES, SystemScheduleDef

logger = logging.getLogger(__name__)

#: The sentinel for "the identity scan could not be READ" (M12). It is
#: deliberately NOT ``None`` (which means "no such row"): minting on an
#: unreadable scan could produce a SECOND firing row.
SCAN_UNREADABLE: object = object()

#: The outcome actions (the closed vocabulary the boot log renders).
ACTION_MINTED = "minted"
ACTION_ADOPTED = "adopted"
ACTION_CONVERGED = "converged"
ACTION_REFUSED_UNREADABLE = "refused_unreadable"
ACTION_FAILED = "failed"

#: The page size of the identity scans (the repository's page cap is a
#: page size, not a completeness contract — the scan pages until a
#: short page).
SCAN_PAGE_SIZE = 200

#: The status a seeded row must carry so the boot filter starts it (the
#: repository MINTS with ``stopped``; the boot filter skips stopped
#: rows — "ensured" must mean "will actually fire").
SEEDED_STATUS = "starting"

#: The alert CONTEXTS — which path produced the row (the owner module's
#: alert carries it: ``"mint"`` = the seeder created the row,
#: ``"adopt"`` = an existing row was converged).
CONTEXT_MINT = "mint"
CONTEXT_ADOPT = "adopt"

#: The label suffix used when a FOREIGN live row already holds the
#: member's label (the squatter is reported, never adopted; the system
#: row mints under a distinct, deterministic name).
SQUATTER_LABEL_SUFFIX = "-system"

#: The members whose ``enabled_resolver`` has ALREADY been reported as
#: raising (the ONCE-per-boot warn latch, keyed by the member's system
#: key). A broken resolver must not flood the boot log — it is reported
#: once per member per daemon process (a restart is a new process, so
#: "per boot" and "per process" are the same window here).
_RESOLVER_WARNED: set[str] = set()


@dataclass(frozen=True)
class SeedOutcome:
    """What the seeder did for ONE member (never an exception)."""

    key: str
    label: str
    action: str
    source_id: str | None = None
    drift: tuple[str, ...] = ()
    started: bool = False
    detail: str = ""
    #: WHERE the row came from — ``"mint"`` (the seeder created it) or
    #: ``"adopt"`` (an existing row was converged). The owner module's
    #: alert carries it (the alert says WHICH path failed).
    context: str = ""

    @property
    def ok(self) -> bool:
        """True when the member's row is in place and canonical."""
        return self.action in (
            ACTION_MINTED,
            ACTION_ADOPTED,
            ACTION_CONVERGED,
        )

    def as_log(self) -> str:
        """A bounded one-line rendering (the boot log)."""
        parts = [f"{self.key}={self.action}"]
        if self.source_id:
            parts.append(f"source_id={self.source_id}")
        if self.drift:
            parts.append(f"drift={','.join(self.drift)}")
        if not self.started:
            parts.append("started=no")
        if self.detail:
            parts.append(f"detail={self.detail}")
        return " ".join(parts)


def _live_row(row: Any) -> bool:
    """A row that still HOLDS its slot (cancelled rows never do)."""
    return getattr(row, "status", None) not in (None, "cancelled")


def find_system_row(repo: Any, system_key: str) -> Any | None | object:
    """The LIVE row carrying this SYSTEM KEY (the identity scan).

    IDENTITY (never the label): the row's ``config['system_key']`` must
    equal ``system_key`` AND the row must carry the PROTECTION FLAG
    (``system_owned is True``) — a planted keyed row without the flag is
    NEVER adopted as the system row.

    Returns the row, ``None`` (no such live row), or :data:`SCAN_UNREADABLE`
    (the scan could not be READ — M12: unreadable is NOT absent).
    """
    try:
        offset = 0
        while True:
            page = list(
                repo.list_source_configs(None, None, SCAN_PAGE_SIZE, offset) or []
            )
            for row in page:
                config = getattr(row, "config", None) or {}
                if not isinstance(config, dict):
                    continue
                if config.get("system_key") != system_key:
                    continue
                if not _live_row(row):
                    continue
                if getattr(row, "system_owned", None) is not True:
                    continue
                return row
            if len(page) != SCAN_PAGE_SIZE:
                return None
            offset += SCAN_PAGE_SIZE
    except Exception as exc:  # noqa: BLE001 — M12: UNREADABLE ≠ absent
        logger.warning(
            "[system-schedules] system-key scan FAILED for %s (%s) — "
            "UNREADABLE (mint must refuse; never treated as absent)",
            system_key,
            exc,
        )
        return SCAN_UNREADABLE


def find_label_holder(repo: Any, label: str) -> Any | None:
    """The live row holding this LABEL (the squatter scan).

    Used ONLY to detect a label squatter before minting. The member's
    identity is its system key — the label is a name, never a key.
    """
    try:
        offset = 0
        while True:
            page = list(
                repo.list_source_configs(None, None, SCAN_PAGE_SIZE, offset) or []
            )
            for row in page:
                if getattr(row, "name", None) == label and _live_row(row):
                    return row
            if len(page) != SCAN_PAGE_SIZE:
                return None
            offset += SCAN_PAGE_SIZE
    except Exception as exc:  # noqa: BLE001 — an unreadable namespace
        logger.warning(
            "[system-schedules] label scan FAILED for %r (%s) — treating "
            "as absent (the system row still mints under its system key)",
            label,
            exc,
        )
        return None


async def reset_seeded_status(repo: Any, source_id: str | None) -> bool:
    """Persist a non-stopped status so the BOOT FILTER starts the row.

    The repository mints ``status='stopped'`` and the boot filter skips
    stopped rows — a failed immediate start would otherwise make
    "ensured" durable-false.
    """
    updater = getattr(repo, "update_source_status", None)
    if not callable(updater) or not source_id:
        return False
    try:
        await asyncio.to_thread(updater, source_id, SEEDED_STATUS)
        return True
    except Exception:  # noqa: BLE001 — repair is best-effort, LOUD
        logger.exception(
            "[system-schedules] status RESET failed for %s — the boot "
            "filter may skip the row (operator attention required)",
            source_id,
        )
        return False


async def _start_row(source_id: str | None, row: Any) -> tuple[bool, str | None]:
    """Start the row through the CENTRAL core's rebuild seam.

    Returns ``(started, error)``. A failure is NOT fatal — the row stays
    durable (``status='starting'``) and the next boot starts it — but it
    is REPORTED (the outcome carries it; the owner module alerts).
    """
    if not source_id:
        return False, "no source_id"
    try:
        from daemon.services import scheduling_service

        started = await scheduling_service._rebuild_register_start(
            source_id, row
        )
        return bool(started), None
    except Exception as exc:  # noqa: BLE001 — durable via the status reset
        return False, f"{type(exc).__name__}: {exc}"


def _expected_enabled(defn: SystemScheduleDef) -> bool:
    """The row's EXPECTED ``enabled`` value (the resolver seam).

    A member WITHOUT an ``enabled_resolver`` keeps the UNCHANGED path:
    the static ``enabled_default`` decides (byte-identical behaviour for
    every member that ships without a resolver). A member WITH a
    resolver is one whose enablement is owned by a RUNTIME FLAG — the
    resolver's verdict wins, so a row the flag keeps OFF is NOT
    re-enabled by the drift repair (the Y5 drift fight).

    FAIL-CLOSED: a raising resolver is reported ONCE per boot (per
    member) and the row counts as DISABLED.
    """
    resolver = getattr(defn, "enabled_resolver", None)
    if resolver is None:
        return bool(defn.enabled_default)
    try:
        return bool(resolver())
    except Exception as exc:  # noqa: BLE001 — fail-closed: DISABLED
        if defn.key not in _RESOLVER_WARNED:
            _RESOLVER_WARNED.add(defn.key)
            logger.warning(
                "[system-schedules] member %s enabled_resolver RAISED (%s) — "
                "the row is treated as DISABLED (fail-closed)",
                defn.key,
                type(exc).__name__,
            )
        return False


def _expected_drift(defn: SystemScheduleDef, row: Any) -> list[str]:
    """The drifted keys of an existing row (the drift contract).

    The contract is the registry's ``expected_config()`` plus the boot
    filter's two predicates (``enabled`` / ``autostart``). The LABEL is
    NOT part of the contract (the identity is the system key).

    ``enabled`` is compared against :func:`_expected_enabled` — the
    member's resolver when it has one, its static ``enabled_default``
    otherwise.
    """
    config = dict(getattr(row, "config", None) or {})
    drift = [
        key
        for key, want in defn.expected_config().items()
        if config.get(key) != want
    ]
    if getattr(row, "enabled", None) is not _expected_enabled(defn):
        drift.append("enabled")
    if getattr(row, "autostart", None) is not True:
        drift.append("autostart")
    return drift


async def ensure_system_schedule(
    manager: Any,
    defn: SystemScheduleDef,
    *,
    start: bool = True,
) -> SeedOutcome:
    """Ensure ONE member's row exists and matches the registry shape.

    ``start=True`` starts the row NOW through the central rebuild seam
    (the "ensured ⇒ fires" contract). ``start=False`` only ensures the
    ROW (the boot seeder's shape): the row is written with a non-stopped
    status and the CENTRAL boot filter starts it — the seeder never
    hand-wires a sweep of its own.
    """
    repo = getattr(manager, "_source_repository", None)
    if repo is None:
        logger.warning(
            "[system-schedules] no source repository — member %s not ensured",
            defn.key,
        )
        return SeedOutcome(
            key=defn.key,
            label=defn.label,
            action=ACTION_FAILED,
            detail="no source repository",
        )

    # H1 (the lazy-mount guard): the scheduling module is configured on
    # FIRST access of ``manager.scheduling_service``. Touch the seam
    # HERE (idempotent, manager-owned wiring) so a FIRST boot can start
    # the row instead of leaving it ``status='starting'`` until the next
    # boot.
    try:
        getattr(manager, "scheduling_service", None)
    except Exception:  # noqa: BLE001 — never blocks the ensure
        logger.warning(
            "[system-schedules] scheduling-service seam touch failed for %s "
            "(the row retries next boot)",
            defn.key,
            exc_info=True,
        )

    existing = await asyncio.to_thread(find_system_row, repo, defn.key)
    if existing is SCAN_UNREADABLE:
        # M12: UNREADABLE is NOT "no row" — minting now could produce a
        # SECOND firing row. REFUSE and SAY it.
        logger.error(
            "[system-schedules] identity scan UNREADABLE for %s — REFUSING "
            "to mint (a second row could fire); the existing row (if any) "
            "is untouched",
            defn.key,
        )
        return SeedOutcome(
            key=defn.key,
            label=defn.label,
            action=ACTION_REFUSED_UNREADABLE,
            detail="identity scan unreadable — mint refused",
        )

    if existing is not None:
        return await _converge_existing(repo, defn, existing, start=start)

    return await _mint(repo, defn, start=start)


async def _converge_existing(
    repo: Any,
    defn: SystemScheduleDef,
    row: Any,
    *,
    start: bool,
) -> SeedOutcome:
    """CONVERGE an existing row onto the registry shape (in place)."""
    source_id = getattr(row, "source_id", None)
    drift = _expected_drift(defn, row)
    stopped = getattr(row, "status", None) in (None, "stopped")
    if drift:
        logger.warning(
            "[system-schedules] member %s row %s DRIFT (%s) — REPAIRING "
            "via the daemon-internal write path",
            defn.key,
            source_id,
            ", ".join(drift),
        )
        updater = getattr(repo, "update_source_config", None)
        if callable(updater):
            config = dict(getattr(row, "config", None) or {})
            try:
                repaired = await asyncio.to_thread(
                    updater,
                    source_id=source_id,
                    source_type=getattr(row, "source_type", "scheduler"),
                    # The NAME is NOT part of the contract — the row keeps
                    # the name it was minted with (a rename can never
                    # shadow or fork the system row).
                    name=getattr(row, "name", defn.label),
                    config={**config, **defn.expected_config()},
                    enabled=_expected_enabled(defn),
                    autostart=defn.autostart_default,
                )
                if repaired is not None:
                    row = repaired
            except Exception:  # noqa: BLE001 — repair failure is LOUD
                logger.exception(
                    "[system-schedules] member %s DRIFT REPAIR FAILED for %s "
                    "(drift=%s) — the row remains non-canonical; operator "
                    "attention required",
                    defn.key,
                    source_id,
                    ", ".join(drift),
                )
        else:
            logger.warning(
                "[system-schedules] member %s DRIFT (%s) on %s cannot be "
                "repaired (the repository has no update path) — OPERATOR "
                "ATTENTION REQUIRED",
                defn.key,
                ", ".join(drift),
                source_id,
            )
    started = True
    detail = ""
    if stopped or drift:
        await reset_seeded_status(repo, source_id)
        if start:
            started, error = await _start_row(source_id, row)
            if not started:
                detail = error or "not started"
                logger.warning(
                    "[system-schedules] member %s not started NOW (source_id=%s"
                    "%s) — durable: the row is reset to status='starting' so "
                    "the next boot starts it",
                    defn.key,
                    source_id,
                    f", error={error}" if error else "",
                )
    return SeedOutcome(
        key=defn.key,
        label=defn.label,
        action=ACTION_CONVERGED if drift else ACTION_ADOPTED,
        source_id=source_id,
        drift=tuple(drift),
        started=started,
        detail=detail,
        context=CONTEXT_ADOPT,
    )


async def _mint(
    repo: Any,
    defn: SystemScheduleDef,
    *,
    start: bool,
) -> SeedOutcome:
    """MINT the member's row (no row holds its system key)."""
    from daemon.services.scheduling_service import SCHEDULER_SOURCE_TYPE

    label = defn.label
    squatter = await asyncio.to_thread(find_label_holder, repo, label)
    if squatter is not None:
        # A live row owns our label but is NOT the system row (no
        # system_key): mint under a distinct, deterministic label so the
        # two rows never share a name an operator cannot tell apart. The
        # squatter is reported, never adopted.
        logger.warning(
            "[system-schedules] label %r is held by a NON-system row "
            "(source_id=%s) — minting the system row as %r (the system "
            "identity is the config key, not the name)",
            label,
            getattr(squatter, "source_id", "?"),
            f"{label}{SQUATTER_LABEL_SUFFIX}",
        )
        label = f"{label}{SQUATTER_LABEL_SUFFIX}"

    try:
        row = await asyncio.to_thread(
            repo.create_source_config,
            SCHEDULER_SOURCE_TYPE,
            label,
            defn.config_json(),
            None,   # credentials
            defn.enabled_default,
            defn.autostart_default,
            None,   # source_id (minted by the repository)
            True,   # system_owned — THE PROTECTION FLAG
        )
    except Exception as exc:  # noqa: BLE001 — a mint failure is REPORTED
        logger.exception(
            "[system-schedules] member %s MINT failed (%s) — the row is "
            "absent (operator attention required)",
            defn.key,
            exc,
        )
        return SeedOutcome(
            key=defn.key,
            label=label,
            action=ACTION_FAILED,
            detail=f"mint failed: {type(exc).__name__}: {exc}",
        )

    source_id = getattr(row, "source_id", None)
    await reset_seeded_status(repo, source_id)
    started = True
    detail = ""
    if start:
        started, error = await _start_row(source_id, row)
        if not started:
            detail = error or "not started"
            logger.warning(
                "[system-schedules] member %s not started NOW (source_id=%s"
                "%s) — durable: the row is reset to status='starting' so the "
                "next boot starts it",
                defn.key,
                source_id,
                f", error={error}" if error else "",
            )
    logger.info(
        "[system-schedules] member %s ensured: action=%s label=%r "
        "source_id=%s (system_owned=True)",
        defn.key,
        ACTION_MINTED,
        label,
        source_id,
    )
    return SeedOutcome(
        key=defn.key,
        label=label,
        action=ACTION_MINTED,
        source_id=source_id,
        started=started,
        detail=detail,
        context=CONTEXT_MINT,
    )


async def ensure_all_system_schedules(
    manager: Any,
    *,
    start: bool = False,
) -> dict[str, SeedOutcome]:
    """The BOOT SEEDER — ensure EVERY registered member.

    ``start=False`` (the boot shape): the seeder ensures the ROWS and
    leaves the START to the central core's boot filter (``enabled`` +
    ``autostart`` + a non-stopped status). The seeder never hand-wires
    an ``asyncio.create_task`` sweep and never uses
    ``MaintenanceService.register``.

    One member's failure NEVER stops the others, and NOTHING raises out
    of this call: a boot pass must not wedge the daemon. The outcomes
    are returned so the caller can log them (and so an owner module can
    react to its own member's failure shape).
    """
    outcomes: dict[str, SeedOutcome] = {}
    for defn in SYSTEM_SCHEDULES:
        try:
            outcomes[defn.key] = await ensure_system_schedule(
                manager, defn, start=start
            )
        except Exception as exc:  # noqa: BLE001 — one member never blocks another
            logger.exception(
                "[system-schedules] member %s ensure FAILED (%s) — the other "
                "members are unaffected",
                defn.key,
                exc,
            )
            outcomes[defn.key] = SeedOutcome(
                key=defn.key,
                label=defn.label,
                action=ACTION_FAILED,
                detail=f"{type(exc).__name__}: {exc}",
            )
    for key, outcome in outcomes.items():
        logger.info("[system-schedules] boot seed: %s", outcome.as_log())
    return outcomes


__all__ = [
    "ACTION_ADOPTED",
    "ACTION_CONVERGED",
    "ACTION_FAILED",
    "ACTION_MINTED",
    "ACTION_REFUSED_UNREADABLE",
    "CONTEXT_ADOPT",
    "CONTEXT_MINT",
    "SCAN_UNREADABLE",
    "SeedOutcome",
    "ensure_all_system_schedules",
    "ensure_system_schedule",
    "reset_seeded_status",
    "find_label_holder",
    "find_system_row",
]
