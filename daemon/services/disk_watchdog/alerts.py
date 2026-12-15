"""``disk_watchdog.alerts`` — the alert path (anomaly ledger + room + watchers).

Every emission fans out to THREE surfaces and persists ONE
``disk_watchdog_alert`` row:

1. the anomaly ledger — REUSED house path
   ``emit_lane_anomaly`` (daemon/services/skill_capture_observability.py)
   with the anomaly service's ``accept_report`` as the explicit
   reporter (the metric-alerts bridge precedent, bridge.py:162→208);
2. a ROOM post — the global system room (the ONE ``ari_room`` keyed
   by ``SYSTEM_ROOM_KIND_ARI`` — the house system-room convention;
   resolved via the room repository's sentinel-kind lookup, never
   created here);
3. EVERY subscribed watcher — each ``active`` ``disk_watchdog_watcher``
   row receives the alert via the internal instance-delivery API
   ``manager.enqueue_message_job`` (the same delivery path scheduler
   fires use).

The alert path FAILS OPEN: an alert is the thing that must survive
degradation — every surface failure is contained and logged, and the
``disk_watchdog_alert`` row is persisted regardless (best-effort; a
persist failure is logged, never raised into the caller).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable

from . import storage

if TYPE_CHECKING:  # type-only — never a runtime import cycle
    from .config import WatchdogConfig

logger = logging.getLogger(__name__)

#: The synthetic reporter identity for daemon-side rows (the bridge
#: precedent — daemon rows carry a synthetic instance id).
ALERT_AGENT_ID = "disk-watchdog"
ALERT_INSTANCE_ID = "00000000-0000-0000-0000-d1skwa7chd0g"

#: The anomaly-ledger category (folded into the closed vocabulary).
ANOMALY_CATEGORY = "resource-exhaustion"

#: Severity vocabulary (the alert row's service-owned enum).
SEVERITY_CAUTION = "caution"
SEVERITY_CRITICAL = "critical"
STATE_FIRING = "firing"
STATE_RESOLVED = "resolved"

#: The room-post author name (house convention: system posts name the lane).
ROOM_AUTHOR_NAME = "disk-watchdog"


@dataclass(frozen=True)
class AlertOutcome:
    """The per-emission fan-out receipt (bounded, JSON-safe)."""

    severity: str
    state: str
    text: str
    anomaly_ok: bool = False
    room_ok: bool = False
    room_id: str = ""
    watchers_notified: int = 0
    alert_row_id: int | None = None
    errors: tuple = field(default_factory=tuple)


class Alerter:
    """The alert fan-out (anomaly ledger + room + watchers + row)."""

    def __init__(
        self,
        engine: Any,
        *,
        manager: Any = None,
        room_message_provider: Callable[[], Any] | None = None,
        anomaly_reporter_provider: Callable[[], Any] | None = None,
        enqueue_message_provider: Callable[..., Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._engine = engine
        self._manager = manager
        self._room_message_provider = room_message_provider
        self._anomaly_reporter_provider = anomaly_reporter_provider
        self._enqueue_message_provider = enqueue_message_provider
        self._clock = clock

    # ── the entry ───────────────────────────────────────────────────────

    async def emit(
        self,
        *,
        severity: str,
        state: str,
        text: str,
        used_ratio: float,
        avail_bytes: int,
        payload: dict | None = None,
        cfg: WatchdogConfig | None = None,
    ) -> AlertOutcome:
        """Emit ONE alert to all three surfaces + persist the row.

        FAILS OPEN: surface failures are contained into ``errors`` —
        the row is still written, the other surfaces still fire.
        """
        errors: list[str] = []
        body = self._render_body(text, used_ratio, avail_bytes, cfg, payload)

        # ── 1. the anomaly ledger (the REUSED house path) ──────────────────
        anomaly_ok = False
        try:
            anomaly_ok = await self._emit_anomaly(severity, body, payload or {})
        except Exception as exc:  # noqa: BLE001 — contained, fail-open
            errors.append(f"anomaly: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] anomaly-ledger emission failed: %s",
                exc,
                exc_info=True,
            )

        # ── 2. the room post ───────────────────────────────────────────────
        room_ok = False
        room_id = ""
        try:
            room_ok, room_id = await self._post_room(body)
        except Exception as exc:  # noqa: BLE001 — contained, fail-open
            errors.append(f"room: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] room post failed: %s", exc, exc_info=True
            )

        # ── 3. every subscribed watcher ────────────────────────────────────
        watchers_notified = 0
        try:
            watchers_notified, watcher_errors = await self._notify_watchers(body)
            errors.extend(watcher_errors)
        except Exception as exc:  # noqa: BLE001 — contained, fail-open
            errors.append(f"watchers: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] watcher fan-out failed: %s",
                exc,
                exc_info=True,
            )

        # ── 4. persist the row (best-effort, best-late-than-never) ─────────
        row_id = None
        try:
            row_id = self._persist_row(
                severity, state, used_ratio, avail_bytes, body, cfg, payload
            )
        except Exception as exc:  # noqa: BLE001 — contained
            errors.append(f"alert_row: {type(exc).__name__}: {exc}")
            logger.warning(
                "[disk-watchdog] alert row persist failed: %s",
                exc,
                exc_info=True,
            )

        return AlertOutcome(
            severity=severity,
            state=state,
            text=body,
            anomaly_ok=anomaly_ok,
            room_ok=room_ok,
            room_id=room_id,
            watchers_notified=watchers_notified,
            alert_row_id=row_id,
            errors=tuple(errors),
        )

    # ── surface 1: the anomaly ledger ───────────────────────────────────

    async def _emit_anomaly(
        self, severity: str, body: str, payload: dict
    ) -> bool:
        """REUSED emit_lane_anomaly → AnomalyService.accept_report.

        The bridge precedent: emit_lane_anomaly takes a CALLABLE
        reporter (``accept_report``), never the service object.
        """
        from daemon.services.skill_capture_observability import (
            emit_lane_anomaly,
        )

        reporter = None
        if self._anomaly_reporter_provider is not None:
            reporter = self._anomaly_reporter_provider()
        else:
            service = self._resolve_anomaly_service()
            if service is not None and callable(
                getattr(service, "accept_report", None)
            ):
                reporter = service.accept_report

        suspected = str(payload.get("reason", ""))[:200] or None
        # The anomaly tiers are minor|major|critical: the watchdog's
        # caution band maps to major (a breach is never minor), the
        # relay band to critical.
        anomaly_severity = "critical" if severity == SEVERITY_CRITICAL else "major"
        result = await emit_lane_anomaly(
            category=ANOMALY_CATEGORY,
            description=body[:900],
            severity=anomaly_severity,
            suspected_cause=suspected,
            agent_id=ALERT_AGENT_ID,
            instance_id=ALERT_INSTANCE_ID,
            reporter=reporter,
        )
        return bool(result)

    def _resolve_anomaly_service(self) -> Any | None:
        """The late-bound anomaly service (the job-service walk)."""
        if self._manager is not None:
            job_service = getattr(self._manager, "_job_service", None)
            if job_service is not None:
                return job_service
        try:
            from daemon.services.anomaly_service import AnomalyService

            return AnomalyService(self._engine)
        except Exception:  # noqa: BLE001 — resolver degrades to None
            return None

    # ── surface 2: the room post ────────────────────────────────────────

    def _resolve_room_message_service(self) -> Any | None:
        """The room append service (manager-owned; test seam honored)."""
        if self._room_message_provider is not None:
            return self._room_message_provider()
        if self._manager is not None:
            service = getattr(self._manager, "_room_chat_service", None)
            if service is not None:
                return service
        return None

    def _resolve_alert_room_id(self, room_service: Any) -> str | None:
        """The TARGET ROOM — the global system room (house convention).

        The ONE ``ari_room`` keyed by ``SYSTEM_ROOM_KIND_ARI`` (the
        sentinel-scoped global system room). No room is CREATED here:
        an absent room degrades the room leg — the failure PROPAGATES
        to the emit handler so the receipt SAID it (fail-open, said).
        """
        from daemon.repositories.room.models import SYSTEM_ROOM_KIND_ARI

        repo = getattr(room_service, "_repo", None)
        if repo is None:
            return None
        room = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
        if not room:
            return None
        return str(room.get("room_id") or room.get("id") or "")

    async def _post_room(self, body: str) -> tuple[bool, str]:
        room_service = self._resolve_room_message_service()
        if room_service is None:
            return False, ""
        room_id = self._resolve_alert_room_id(room_service)
        if not room_id:
            return False, ""
        await room_service.append_message(
            room_id=room_id,
            author_instance_id=ALERT_INSTANCE_ID,
            author_name=ROOM_AUTHOR_NAME,
            text_body=body,
        )
        return True, room_id

    # ── surface 3: the watcher fan-out ──────────────────────────────────

    async def _notify_watchers(self, body: str) -> tuple[int, list[str]]:
        """Deliver to EVERY active watcher via ``enqueue_message_job``.

        The internal instance-delivery API (the same delivery path the
        scheduler adapter and husk-recovery use — daemon/manager.py
        ``enqueue_message_job`` → InstanceMessagingService). Returns
        ``(delivered_count, per_watcher_errors)`` — a failed watcher is
        SAID (fail-open), never silent.
        """
        rows = storage.active_watchers(self._engine)
        if not rows:
            return 0, []
        delivered = 0
        failures: list[str] = []
        for row in rows:
            instance_id = getattr(row, "instance_id", None)
            if not instance_id:
                continue
            try:
                await self._enqueue_message(instance_id, body)
                delivered += 1
            except Exception as exc:  # noqa: BLE001 — per-watcher contained
                failures.append(f"watcher {instance_id}: {type(exc).__name__}: {exc}")
                logger.warning(
                    "[disk-watchdog] watcher delivery to %s failed: %s",
                    instance_id,
                    exc,
                )
        return delivered, failures

    async def _enqueue_message(self, instance_id: str, body: str) -> Any:
        if self._enqueue_message_provider is not None:
            return await self._enqueue_message_provider(instance_id, body)
        manager = self._manager
        if manager is None or not callable(
            getattr(manager, "enqueue_message_job", None)
        ):
            raise RuntimeError("manager.enqueue_message_job unavailable")
        return await manager.enqueue_message_job(
            instance_id=instance_id,
            message=body,
            source="disk_watchdog",
            priority=1,
        )

    # ── surface 4: the alert row ────────────────────────────────────────

    def _persist_row(
        self,
        severity: str,
        state: str,
        used_ratio: float,
        avail_bytes: int,
        body: str,
        cfg: WatchdogConfig | None,
        payload: dict | None,
    ) -> int | None:
        from daemon.models.disk_watchdog import DiskWatchdogAlert

        row = DiskWatchdogAlert(
            ts=storage.now_iso(),
            severity=severity,
            state=state,
            ratio=used_ratio,
            avail=avail_bytes,
            payload={
                "message": body[:2000],
                "cfg": (cfg.as_dict() if cfg is not None else {}),
                **(payload or {}),
            },
        )
        return storage.insert_alert(self._engine, row)

    # ── rendering ───────────────────────────────────────────────────────

    def _render_body(
        self,
        text: str,
        used_ratio: float,
        avail_bytes: int,
        cfg: WatchdogConfig | None,
        payload: dict | None,
    ) -> str:
        cfg_line = ""
        if cfg is not None and cfg.valid:
            cfg_line = (
                f"Thresholds: cap_ratio={cfg.cap_ratio} "
                f"relay_ratio={cfg.relay_ratio} "
                f"caution={cfg.caution_bytes}B "
                f"sustain={cfg.sustain_s}s; mount={cfg.mount}."
            )
        elif cfg is not None:
            cfg_line = (
                "CONFIG DEGRADED (fail-closed on dispatch, fail-open on "
                f"alert): {cfg.invalid_reason}"
            )
        lines = [
            f"[disk-watchdog] {text}",
            f"Observed: used_ratio={used_ratio:.4f}, avail={avail_bytes}B.",
        ]
        if cfg_line:
            lines.append(cfg_line)
        return "\n".join(lines)
