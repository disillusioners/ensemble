"""Source registry for managing message source adapters.

Module size rationale (M7, tidier pass 2026-09-19): this file
owns the cross-source routing surface — adapter registration,
``_handle_message`` ingest routing (live-injection + durable
fallthrough), per-provider mapping-metadata construction, and
boot lifecycle (auto-start page-through + stale-running
reconciliation, wi-b97ec302).
Routing logic is interleaved with mapping-metadata construction
so a naive split would scatter state — the seam is the
three-clause invariant helper, not a file boundary.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
import uuid
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from daemon.constants import (
    INJECTION_ELIGIBLE_STATUSES,
    ROUTING_ENVELOPE_KEYS,
    SOURCE_CONFIG_PAGE_SIZE,
    SOURCE_CONFIG_SCAN_MAX_ROWS,
)
from daemon.repositories.source.models import SourceConfig as SourceConfigRow
from daemon.services.dispatch_intent import build_inbound_intent
from daemon.services.dispatch_loss import record_intake_loss
from daemon.services.mission_record_service import (
    attach_founding_message_fail_open,
    resolve_or_mint_fail_open,
)
from daemon.services.supersession import (  # noqa: E402 — lazy-safe module
    SOURCE_CLASS_CHAT,
    SUPERSEDED_SESSION_PRODUCT_STRING,
    SupersededTargetRefused,
    source_class_for,
    supersession_enabled,
)
from daemon.sources.mapper import SupersededBindingRefusal

from .base import (
    IncomingMessage,
    MessageSourceAdapter,
    SourceConfig,
    SourceStatus,
)
from .mapper import InstanceMapper

if TYPE_CHECKING:
    from daemon.services.job_queue_service import JobQueueService

logger = logging.getLogger(__name__)

# Module-level executor for async-safe callbacks (P2 Issue #7)
_executor = ThreadPoolExecutor(max_workers=4)


# Per-provider routing-envelope allowlist is defined canonically in
# ``daemon/constants.py:ROUTING_ENVELOPE_KEYS`` (single-home per the
# ``daemon/constants.py`` leaf-module invariant). The chat-source
# live-injection gate (see ``_is_text_only_payload_for_chat_injection``
# below) imports it from there. Each entry cites the adapter's
# metadata construction site (slack/adapter.py:813-825,
# discord/adapter.py:1092-1099 + :1204-1209, telegram.py:558-573);
# per-provider reply-path verdicts (verified that outbound routing
# does NOT depend on per-message metadata that only the durable path
# carries) are documented at the constant's definition site.


# ── Seam A4 — loud id-bearing loss envelope (module-local by design) ───
# Never in daemon/constants.py (sealed leaf module). Every await AFTER
# mapping resolution goes through ``_bounded_intake`` on BOTH delivery
# paths; pre-resolution writes (spool INSERT, mapping delete, the mint
# itself) are deliberately unwrapped (F3 / W-2).
INTAKE_DEADLINE_S = 120
INTAKE_STAGES = frozenset(
    {"mint", "mapping", "mission", "inject", "enqueue", "post"}
)

#: The bounded re-route bound for a G1-refused CHAT enqueue (A4): the first
#: attempt plus ONE re-route to the binding's current instance. A second
#: refusal raises into the handler's typed arm (translate loudly).
_MAX_ENQUEUE_ATTEMPTS = 2


def _new_intake_envelope(
    source_id: str, external_msg_id: str | None, intent_kind: str
) -> dict:
    """The one stage-tracked envelope carried through ``_handle_message``."""
    return {
        "source_id": source_id,
        "external_message_id": external_msg_id,
        "instance_id": None,
        "stage": "mapping",
        "intent": None,
        "intent_kind": intent_kind,
        "loss_recorded": False,
    }


async def _bounded_intake(awaitable):
    """Bound ONE post-resolution await; deadline is read at call time."""
    return await asyncio.wait_for(awaitable, timeout=INTAKE_DEADLINE_S)


def resolve_external_message_id(
    metadata: Mapping[str, Any] | None,
) -> tuple[str | None, str | None]:
    """Flatten adapter metadata into ``(external_message_id, edit_token)``.

    A5 / R2: Telegram and Discord nest their ids under a provider key;
    the slash-interaction path deliberately carries NO id. Resolution
    order: top-level ``message_id`` → ``telegram.message_id`` →
    ``discord.message_id``. The edit discriminator is the provider's
    native edit stamp — Telegram ``edit_date``; Discord ``edited_at``
    (discord.py ``Message.edited_at``, surfaced as an ISO-8601 string by
    the adapter's ADDITIVE inbound key). A falsy stamp (absent / 0)
    means "not edited" ⇒ no token. Pure: no DB, no I/O, no side effects.
    """
    meta = metadata or {}
    raw_id = meta.get("message_id")
    if not raw_id:
        raw_id = (meta.get("telegram") or {}).get("message_id")
    if not raw_id:
        raw_id = (meta.get("discord") or {}).get("message_id")
    external_id = str(raw_id) if raw_id else None

    token = None
    for provider, discriminator in (
        ("telegram", "edit_date"),
        ("discord", "edited_at"),
    ):
        nested = meta.get(provider) or {}
        value = nested.get(discriminator) if isinstance(nested, Mapping) else None
        if value:
            token = str(value)
            break
    return external_id, token


async def _record_intake_failure(envelope: dict, exc: BaseException, source_repo) -> None:
    """ONE id-bearing ERROR + loss row + spool 'lost' per handler failure.

    Exception text never reaches a log line: only its class name and a
    short sha256 fingerprint prefix (AC-A2.4 scope — message payloads
    can be embedded in exception strings).
    """
    if envelope["loss_recorded"]:
        return
    envelope["loss_recorded"] = True
    error_class = type(exc).__name__
    error_fp = hashlib.sha256(
        str(exc).encode("utf-8", errors="replace")
    ).hexdigest()[:12]
    logger.error(
        "[husk-recovery] intake loss: instance_id=%s source_id=%s "
        "external_message_id=%s stage=%s intent_kind=%s "
        "error_class=%s error_fp=%s",
        envelope["instance_id"],
        envelope["source_id"],
        envelope["external_message_id"],
        envelope["stage"],
        envelope["intent_kind"],
        error_class,
        error_fp,
    )
    await asyncio.to_thread(
        record_intake_loss,
        instance_id=envelope["instance_id"],
        source_id=envelope["source_id"],
        external_msg_id=envelope["external_message_id"],
        stage=envelope["stage"],
        intent_kind=envelope["intent_kind"],
        error_class=error_class,
        detail={"error_fp": error_fp},
    )
    eid = envelope["external_message_id"]
    if not eid:
        return
    try:
        await _bounded_intake(
            asyncio.to_thread(
                source_repo.mark_lost,
                envelope["source_id"],
                eid,
                instance_id=envelope["instance_id"],
                error_class=error_class,
            )
        )
    except Exception as mark_err:  # noqa: BLE001 — loudness must not mask the loss
        logger.warning(
            "[husk-recovery] mark_lost failed after intake loss: "
            "instance_id=%s source_id=%s external_message_id=%s error_class=%s",
            envelope["instance_id"],
            envelope["source_id"],
            eid,
            type(mark_err).__name__,
        )


def _is_text_only_payload_for_chat_injection(
    msg: IncomingMessage,
    source_type: str | None,
) -> bool:
    """Text-only predicate for the chat-source live-injection gate.

    Three-clause invariant (round-3, 2026-09-19 — independent
    reviewer ruling on iteration 2; required for the gate to be
    safe-by-construction):

      (i) ``source_type`` MUST be in ``ROUTING_ENVELOPE_KEYS`` —
          None / unknown providers ALWAYS fall through to the
          durable enqueue path, regardless of metadata shape. The
          source-type gate runs BEFORE the metadata shape check so
          a non-allowlisted provider cannot accidentally take the
          injection lane on an empty-metadata message.
      (ii) Empty metadata + KNOWN provider → inject. (A KNOWN
           provider with no metadata is the canonical text-only
           case the lane was built for.)
      (iii) Non-empty metadata → every key MUST be in that
            provider's ``ROUTING_ENVELOPE_KEYS`` allowlist; any
            foreign / unknown key routes to durable fallthrough
            (the safe direction — the durable path always works).

    Plus the unconditional gates that run first:
      * No images (set_injection is text-only on the agent channel
        — the HumanMessage additional_kwargs carry the display
        metadata only, never content blocks). Phase 2 / clipboard-
        image-chat (round-2 amend #31, h4-S1): refs carried as
        ``additional_kwargs["image_refs"]`` on the injected
        HumanMessage — display-metadata only, the agent channel
        stays text-only; ``IncomingMessage`` cannot mint refs (see
        ``base.py:25`` guard comment + A8 static field-absence
        test). Legacy text-only comment refreshed below.
      * Non-empty / non-whitespace content (defensive; the
        chat-source path does NOT validate ``message.content`` like
        HTTP does, but a blank injection is a wasted agent turn).

    Args:
        msg: The incoming chat-source message.
        source_type: The chat-source's provider type (``slack`` /
            ``discord`` / ``telegram``). ``None`` or any value not
            in ``ROUTING_ENVELOPE_KEYS`` causes the predicate to
            return ``False`` (durable fallthrough).

    Returns:
        ``True`` iff all the above gates pass.
    """
    if msg.images:
        return False
    if not msg.content or not msg.content.strip():
        return False
    # Clause (i): source_type gate runs FIRST — None / unknown
    # providers fall through to durable regardless of metadata.
    if source_type is None:
        return False
    allowed = ROUTING_ENVELOPE_KEYS.get(source_type)
    if allowed is None:
        # Unknown source type — fall through to durable (safe default).
        return False
    # Clauses (ii) and (iii): known provider — empty metadata OK,
    # non-empty metadata must be a subset of the allowlist.
    if not msg.metadata:
        return True
    return set(msg.metadata.keys()) <= allowed


class _HealthCheckFailed(Exception):
    """Raised by the supervisor inner loop when ``health_check()`` returns False.

    Propagated to the outer ``except Exception`` block so that backoff is
    applied. Without this sentinel, a health-check failure would ``break``
    out of the inner loop and re-enter ``start()`` at the top of the outer
    loop. If ``start()`` returns instantly (``_status == RUNNING`` from a
    prior run that was never reset by ``stop()`` — as happens with the
    Discord adapter when the client task dies after ``on_ready``), no
    exception is raised and the outer ``except`` (with backoff) is never
    reached, producing a tight infinite restart loop.
    """

    def __init__(self, source_id: str) -> None:
        self.source_id = source_id
        super().__init__(f"Health check failed for: {source_id}")


class SourceRegistry:
    """Registry for managing message source adapters.
    
    Provides lifecycle management for all registered adapters including:
    - Registration/unregistration
    - Start/stop operations
    - Supervised execution with exponential backoff
    - Database persistence integration
    """
    
    ADAPTER_START_TIMEOUT = 60.0  # seconds to wait for adapter.start()
    AUTOSTART_DELAY_SECONDS = 60.0  # delay before auto-starting sources on service boot
    
    def __init__(self, source_repo, manager, job_queue_service: "JobQueueService" | None = None, instance_repo=None):
        """Initialize the source registry.
        
        Args:
            source_repo: SQLModelSourceRepository for database operations.
            manager: InstanceManager reference for handling messages.
            job_queue_service: Optional JobQueueService for scheduler queue routing.
            instance_repo: Optional InstanceRepository for scheduler instance mode.
        """
        self._source_repo = source_repo
        self._manager = manager
        self._job_queue_service = job_queue_service
        self._instance_repo = instance_repo
        self._adapters: dict[str, MessageSourceAdapter] = {}
        self._supervisor_tasks: dict[str, asyncio.Task] = {}
        self._running: dict[str, bool] = {}  # Track running state for each adapter
        self._autostart_tasks: dict[str, asyncio.Task] = {}  # Pending delayed autostart tasks
        self._stopping: bool = False
    
    def register(self, adapter: MessageSourceAdapter) -> None:
        """Register an adapter with the registry.
        
        Args:
            adapter: The MessageSourceAdapter to register.
            
        Raises:
            ValueError: If an adapter with the same source_id is already registered.
        """
        source_id = adapter.source_id
        if source_id in self._adapters:
            raise ValueError(f"Adapter already registered: {source_id}")
        
        self._adapters[source_id] = adapter
        self._running[source_id] = False
        logger.info(f"Registered adapter: source_id={source_id}, type={adapter.source_type}")
    
    def unregister(self, source_id: str) -> bool:
        """Unregister an adapter from the registry.
        
        Args:
            source_id: The source_id of the adapter to unregister.
            
        Returns:
            True if adapter was unregistered, False if not found.
        """
        if source_id not in self._adapters:
            logger.warning(f"Adapter not found for unregistration: {source_id}")
            return False
        
        adapter = self._adapters[source_id]
        
        # Stop the adapter if running (P1 Issue #5)
        if self._running.get(source_id, False):
            try:
                # Create task to stop adapter without blocking
                asyncio.create_task(self._stop_adapter_async(adapter, source_id))
            except Exception as e:
                logger.warning(f"Error initiating adapter stop during unregister: {e}")
        
        # Cancel supervisor task if running
        if source_id in self._supervisor_tasks:
            task = self._supervisor_tasks.pop(source_id)
            if not task.done():
                task.cancel()
                logger.debug(f"Cancelled supervisor task for: {source_id}")
        
        # Cancel any pending delayed autostart task
        autostart_task = self._autostart_tasks.pop(source_id, None)
        if autostart_task and not autostart_task.done():
            autostart_task.cancel()
            logger.debug(f"Cancelled pending autostart task for: {source_id}")
        
        self._adapters.pop(source_id, None)
        self._running.pop(source_id, None)
        logger.info(f"Unregistered adapter: source_id={source_id}")
        return True
    
    async def _stop_adapter_async(self, adapter: MessageSourceAdapter, source_id: str) -> None:
        """Helper to stop adapter asynchronously."""
        try:
            await adapter.stop()
            logger.debug(f"Stopped adapter during unregister: {source_id}")
        except Exception as e:
            logger.warning(f"Error stopping adapter {source_id} during unregister: {e}")
    
    def get(self, source_id: str) -> MessageSourceAdapter | None:
        """Get an adapter by source_id.

        Args:
            source_id: The source_id to look up.

        Returns:
            The MessageSourceAdapter if found, None otherwise.
        """
        return self._adapters.get(source_id)

    @property
    def manager(self) -> "InstanceManager":
        """Public read-only access to the injected manager reference.

        Used by ``ResponseDispatcher`` to reach the shared
        ``tmp_image_store`` for Phase B chart-image extraction. Read-only;
        do not mutate. (chart-image-delivery phaseB-plan §2.)
        """
        return self._manager
    
    def list_adapters(self) -> list[dict]:
        """List all registered adapters with their status information.
        
        Returns:
            List of adapter info dictionaries containing source_id, type, status, etc.
        """
        result = []
        for source_id, adapter in self._adapters.items():
            result.append({
                "source_id": source_id,
                "source_type": adapter.source_type,
                "name": adapter.config.name,
                "enabled": adapter.config.enabled,
                "status": adapter.status.value,
                "error": adapter.error,
            })
        return result
    
    async def start_all(self) -> None:
        """Load all enabled adapters from database and start them.
        
        Loads source configurations from the database, creates adapters
        if not registered, and schedules auto-start for all enabled,
        autostart sources. Auto-started sources are delayed by
        AUTOSTART_DELAY_SECONDS to let the service settle on boot.

        Every row is observed: configs are paged with a fixed page size
        (SOURCE_CONFIG_PAGE_SIZE) instead of a single default-limited
        repository call — the repository's page cap is a page size, not a
        completeness contract, and >100 newer inert rows evicted the
        oldest chat rows from page 1 (wi-b97ec302; data-growth-triggered
        latent defect, not a release regression). After the per-row
        decisions, a reconciliation pass flips stale ``running`` rows this
        boot did NOT schedule/start back to ``stopped``
        (:meth:`_reconcile_stale_running`) — the ordering is load-bearing
        (a pre-loop sweep would flip running→stopped and the per-row
        guard would then skip auto-start for rows this boot must start).
        """
        logger.info("Loading and scheduling auto-start for enabled adapters...")
        self._stopping = False
        
        # Load ALL configs from database (fixed-size pages until a short page).
        configs = await self._load_all_configs()
        
        scheduled_count = 0
        scheduled_ids: set[str] = set()
        for config in configs:
            if not config.enabled:
                logger.debug(f"Skipping disabled source: {config.source_id}")
                continue
            
            # Only auto-start sources with the autostart flag enabled
            if not getattr(config, "autostart", True):
                logger.debug(f"Skipping non-autostart source: {config.source_id}")
                continue
            
            # Skip sources that were explicitly stopped (manual stop persists
            # across reboots regardless of the autostart flag) or that were
            # cancelled (ADR-007 / Phase 1: cancelled rows are TERMINAL —
            # they must never auto-start on boot). The single equality at
            # line :292 was previously extensible only to one value; the
            # rewrite below preserves the three sequential `continue`s
            # above and treats CANCELLED as a peer of STOPPED for the
            # auto-start skip clause.
            if config.status in {SourceStatus.STOPPED.value, SourceStatus.CANCELLED.value}:
                logger.debug(f"Skipping stopped/cancelled source: {config.source_id}")
                continue
            
            source_id = config.source_id
            
            # Check if adapter is already registered
            adapter = self.get(source_id)
            if adapter is None:
                # Create adapter from config
                logger.info(f"Creating adapter for: {source_id}")
                try:
                    adapter = await self._create_adapter_from_config(config)
                    if adapter:
                        self.register(adapter)
                        logger.info(f"Registered adapter: {source_id}")
                    else:
                        logger.warning(f"Could not create adapter for: {source_id}")
                        continue
                except Exception as e:
                    logger.error(f"Failed to create adapter {source_id}: {e}")
                    continue
            
            # Schedule a delayed auto-start (1 minute after service boot)
            self._schedule_autostart(source_id)
            scheduled_ids.add(source_id)
            scheduled_count += 1
        
        logger.info(
            f"Scheduled auto-start for {scheduled_count} adapters "
            f"(delayed {self.AUTOSTART_DELAY_SECONDS}s)"
        )

        # Reconcile stale running rows AFTER the per-row decisions above —
        # ordering is load-bearing (see start_all docstring).
        await self._reconcile_stale_running(scheduled_ids)

    async def _load_all_configs(self, status: str | None = None) -> list[SourceConfigRow]:
        """Load every matching source config, paging past the repository page cap.

        The repository's ``list_source_configs`` default returns ONE page
        (ORDER BY created_at DESC LIMIT 100); callers that must observe
        every row page with a fixed size until a short page. A hard row
        ceiling bounds the loop so a misbehaving repository double can
        never wedge boot.
        """
        page_size = SOURCE_CONFIG_PAGE_SIZE
        max_rows = SOURCE_CONFIG_SCAN_MAX_ROWS  # anti-wedge ceiling — far above any real deployment
        configs: list[SourceConfigRow] = []
        offset = 0
        while offset < max_rows:
            page = await asyncio.to_thread(
                self._source_repo.list_source_configs, None, status, page_size, offset
            )
            configs.extend(page)
            if len(page) < page_size:
                return configs
            offset += page_size
        logger.warning(
            "Source config paging hit the %s-row ceiling; the remainder was not loaded",
            max_rows,
        )
        return configs

    async def _reconcile_stale_running(self, scheduled_ids: set[str]) -> None:
        """Flip DB rows still ``running`` that this boot did not schedule/start.

        ``stop_all`` persists nothing (``persist_status=False``), so after
        an unclean shutdown the ``source_configs`` table can keep rows
        stuck at ``status='running'`` with no live adapter behind them.
        Rows this boot scheduled (about to be started) or that are already
        registered are spared. Runs best-effort: any failure logs a
        warning and NEVER blocks boot.
        """
        try:
            protected = scheduled_ids | set(self._adapters.keys())
            running_rows = await self._load_all_configs(status=SourceStatus.RUNNING.value)
            reconciled = 0
            for row in running_rows:
                if row.source_id in protected:
                    continue
                try:
                    await asyncio.to_thread(
                        self._source_repo.update_source_status,
                        row.source_id,
                        SourceStatus.STOPPED.value,
                    )
                    reconciled += 1
                except Exception as row_error:
                    logger.warning(
                        "Failed to reconcile stale running source %s: %s",
                        row.source_id,
                        row_error,
                    )
            if reconciled:
                logger.info(
                    "Reconciled %d stale running source rows to stopped", reconciled
                )
        except Exception as sweep_error:
            logger.warning("Source status reconciliation skipped: %s", sweep_error)

    def _schedule_autostart(self, source_id: str) -> None:
        """Schedule a delayed auto-start for a source.
        
        Args:
            source_id: The source_id to auto-start after the delay.
        """
        # Cancel any previously pending autostart for this source
        existing = self._autostart_tasks.pop(source_id, None)
        if existing and not existing.done():
            existing.cancel()
        
        task = asyncio.create_task(self._delayed_start(source_id))
        self._autostart_tasks[source_id] = task
        logger.info(
            f"Scheduled auto-start for {source_id} in {self.AUTOSTART_DELAY_SECONDS}s"
        )

    async def _delayed_start(self, source_id: str) -> None:
        """Auto-start a source after the configured delay.
        
        Guarded against shutdown: if the registry is stopping or the
        source was already started/removed, this is a no-op.
        """
        try:
            await asyncio.sleep(self.AUTOSTART_DELAY_SECONDS)
        except asyncio.CancelledError:
            self._autostart_tasks.pop(source_id, None)
            raise
        
        self._autostart_tasks.pop(source_id, None)
        
        if self._stopping:
            logger.info(f"Skipping auto-start during shutdown: {source_id}")
            return
        
        adapter = self.get(source_id)
        if adapter is None:
            logger.warning(f"Skipping auto-start, adapter no longer registered: {source_id}")
            return
        
        if self._running.get(source_id, False):
            logger.debug(f"Skipping auto-start, already running: {source_id}")
            return
        
        try:
            await self.start_adapter(source_id)
        except Exception as e:
            logger.error(f"Failed to auto-start adapter {source_id}: {e}")
    
    async def _create_adapter_from_config(self, config):
        """Create an adapter instance from a config.
        
        Args:
            config: Source configuration (SourceConfig model or dict) from database.
            
        Returns:
            MessageSourceAdapter instance or None if unsupported type.
        """
        from .base import SourceConfig
        from .credentials import CredentialManager
        
        # Convert SQLModel object to dict if needed
        if hasattr(config, 'source_type'):  # It's a SQLModel object
            config_dict = {
                "source_id": config.source_id,
                "source_type": config.source_type,
                "name": config.name,
                "config": config.config,
                "credentials": config.credentials,
                "enabled": config.enabled,
            }
        else:
            config_dict = config
        
        source_type = config_dict["source_type"]
        source_id = config_dict["source_id"]
        
        # Decrypt credentials if needed
        credentials = config_dict.get("credentials", {})
        if credentials and isinstance(credentials, str):
            cred_manager = CredentialManager()
            credentials = cred_manager.decrypt(credentials)
        
        # Validate credentials is a dict (not a string from malformed JSON)
        if credentials is not None and not isinstance(credentials, dict):
            logger.error(
                f"Invalid credentials format for {source_id}: expected dict, got {type(credentials).__name__}. "
                f"Credentials should be stored as JSON object, e.g., {{\"bot_token\": \"...\"}}"
            )
            raise ValueError(
                f"Invalid credentials format: expected dict, got {type(credentials).__name__}. "
                f"Store credentials as JSON object."
            )
        
        # Validate config is a dict (not a string from malformed JSON)
        config_data = config_dict.get("config", {})
        if config_data is not None and not isinstance(config_data, dict):
            logger.error(
                f"Invalid config format for {source_id}: expected dict, got {type(config_data).__name__}"
            )
            raise ValueError(
                f"Invalid config format: expected dict, got {type(config_data).__name__}"
            )
        
        config = SourceConfig(
            source_id=source_id,
            source_type=source_type,
            name=config_dict["name"],
            config=config_data,
            credentials=credentials,
            enabled=config_dict.get("enabled", True),
        )

        logger.info(f"Creating adapter for {source_id}: config={config.config}")
        
        # Create callback wrapper that includes source_id
        async def on_message(msg):
            try:
                priority = int(msg.metadata.get("priority", 1))
            except (ValueError, TypeError):
                priority = 1
            await self._handle_message(source_id, msg, priority=priority)
        
        # Create the appropriate adapter
        if source_type == "telegram":
            from .adapters.telegram import TelegramAdapter
            adapter = TelegramAdapter(config, on_message)
            logger.info(f"TelegramAdapter created: default_agent={adapter._default_agent}")
            return adapter
        elif source_type == "scheduler":
            from .adapters.scheduler import SchedulerAdapter
            
            # Thread-safe wrapper for execution callback (P2 Issue #7)
            def _safe_sync_callback(
                repo,
                execution_id: str,
                schedule_id: str,
                status: str,
                instance_id: str | None = None,
                error_message: str | None = None,
            ):
                """Thread-safe wrapper for execution callback."""
                try:
                    if status == "triggered":
                        # SCHEDULE METRIC CONDITIONS: ``error_message`` on a
                        # ``triggered`` callback carries the fire's condition
                        # detail (the ``{"condition": …}`` payload the gate
                        # recorded for a fire that PASSED the gate) — store
                        # it at INSERT so "why did this fire?" rides the
                        # fire's own row from birth.
                        repo.record_execution_start(
                            schedule_id=schedule_id,
                            instance_id=instance_id,
                            execution_id=execution_id,
                            detail=error_message,
                        )
                    # Addendum A closed vocabulary: all receipt statuses are
                    # terminal writes over the existing TEXT column. The
                    # adapter writes ``dispatched`` directly (with handles);
                    # these callback statuses close the row.
                    # ``suppressed`` is RESERVED (fix/post-outage-recovery
                    # D3): accepted here, but no writer mints it today —
                    # see the ExecutionStatus enum comment in
                    # daemon/repositories/source/models.py.
                    elif status in (
                        "completed", "failed", "skipped", "queued",
                        "executed", "dispatched", "never-started",
                        "failed-to-dispatch", "suppressed",
                    ):
                        repo.record_execution_complete(
                            execution_id=execution_id,
                            status=status,
                            error_message=error_message,
                        )
                except Exception as e:
                    logger.error(f"Failed to record execution status: {e}")
            
            def execution_callback(
                execution_id: str,
                schedule_id: str,
                status: str,
                instance_id: str | None = None,
                error_message: str | None = None,
            ):
                """Sync callback - run in thread pool to avoid blocking."""
                loop = asyncio.get_running_loop()
                loop.run_in_executor(
                    _executor,
                    _safe_sync_callback,
                    self._source_repo,
                    execution_id, schedule_id, status, instance_id, error_message
                )
            
            def on_complete_callback(source_id: str, completed: bool):
                """Disable scheduler after one-time execution completes.
                
                This callback is invoked by SchedulerAdapter when a one-time
                schedule finishes execution. We disable the source so it
                won't run again.
                """
                try:
                    self._source_repo.update_source_status(source_id, "stopped")
                    self._source_repo.update_source_config(source_id, enabled=False)
                    logger.info(f"Disabled one-time scheduler after completion: {source_id}")
                except Exception as e:
                    logger.error(f"Failed to disable scheduler {source_id}: {e}")
            
            # Pass JobQueueService, SourceRepository, InstanceRepository, and InstanceManager (Phase 5)
            # for queue routing, instance mode, and the inline message-Job dispatch path.
            adapter = SchedulerAdapter(
                config,
                on_message,
                execution_callback,
                on_complete_callback=on_complete_callback,
                job_queue_service=self._job_queue_service,
                source_repo=self._source_repo,
                instance_repo=self._instance_repo,
                manager=self._manager,
            )
            logger.info(f"SchedulerAdapter created: type={adapter._schedule_type}, agent={adapter._agent}")
            return adapter
        elif source_type == "slack":
            from .adapters.slack import SlackAdapter
            adapter = SlackAdapter(config, on_message, manager=self._manager)
            # Inject source_repo for DB lookup during send()
            adapter._source_repo = self._source_repo
            logger.info(f"SlackAdapter created: default_agent={adapter._default_agent}")
            return adapter
        elif source_type == "discord":
            from .adapters.discord import DiscordAdapter
            adapter = DiscordAdapter(config, on_message, manager=self._manager)
            # Inject source_repo for DB lookup during send()
            adapter._source_repo = self._source_repo
            logger.info(f"DiscordAdapter created: default_agent={adapter._default_agent}")
            return adapter
        else:
            logger.warning(f"Unsupported source type: {source_type}")
            return None
    
    async def stop_all(self) -> None:
        """Stop all running adapters gracefully.
        
        Cancels all pending autostart tasks, supervisor tasks, and stops
        all adapters.
        """
        logger.info("Stopping all adapters...")
        self._stopping = True
        
        # Cancel any pending delayed autostart tasks
        autostart_ids = list(self._autostart_tasks.keys())
        for source_id in autostart_ids:
            task = self._autostart_tasks.pop(source_id, None)
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        if autostart_ids:
            logger.info(f"Cancelled {len(autostart_ids)} pending autostart tasks")
        
        # Copy keys since we may modify during iteration
        source_ids = list(self._supervisor_tasks.keys())
        
        for source_id in source_ids:
            await self.stop_adapter(source_id, persist_status=False)
        
        logger.info("All adapters stopped")
    
    async def start_adapter(self, source_id: str) -> bool:
        """Start a specific adapter in supervisor mode.
        
        Args:
            source_id: The source_id of the adapter to start.
            
        Returns:
            True if started successfully, False if adapter not found.
        """
        adapter = self.get(source_id)
        if adapter is None:
            logger.error(f"Adapter not found: {source_id}")
            return False
        
        # Check if already running
        if self._running.get(source_id, False):
            logger.warning(f"Adapter already running: {source_id}")
            return True
        
        # Update status
        adapter._status = SourceStatus.STARTING
        await asyncio.to_thread(self._source_repo.update_source_status, source_id, SourceStatus.STARTING.value)
        
        # Start supervisor task
        self._running[source_id] = True
        task = asyncio.create_task(self._run_adapter_safe(adapter))
        self._supervisor_tasks[source_id] = task
        
        logger.info(f"Started adapter: {source_id}")
        return True
    
    async def stop_adapter(self, source_id: str, persist_status: bool = True) -> bool:
        """Stop a specific adapter gracefully.

        Args:
            source_id: The source_id of the adapter to stop.
            persist_status: When False, do not write status='stopped' to the DB.
                Used by stop_all during shutdown so that the next boot can still
                auto-start sources that were running before shutdown.

        Returns:
            True if stopped successfully, False if adapter not found.
        """
        adapter = self.get(source_id)
        if adapter is None:
            logger.error(f"Adapter not found: {source_id}")
            return False
        
        # Mark as not running to signal supervisor to stop
        self._running[source_id] = False
        
        # Cancel any pending delayed autostart so a manual stop within the
        # boot autostart window does not resurrect the source later
        autostart_task = self._autostart_tasks.pop(source_id, None)
        if autostart_task and not autostart_task.done():
            autostart_task.cancel()
            try:
                await autostart_task
            except asyncio.CancelledError:
                pass
        
        # Cancel supervisor task if exists
        task = self._supervisor_tasks.pop(source_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        
        # Stop the adapter
        try:
            await adapter.stop()
        except Exception as e:
            logger.error(f"Error stopping adapter {source_id}: {e}")

        # Update status (skipped during bulk shutdown so running sources stay
        # runnable across restarts; only explicit user stops persist 'stopped')
        adapter._status = SourceStatus.STOPPED
        if persist_status:
            # Clobber guard (Phase 1 / ADR-007, architecture §3.3): if the
            # config row is already in CANCELLED state, skip the unconditional
            # ``update_source_status(STOPPED)`` write at :662 below. Without
            # this, a later stop touching a cancelled row would resurrect it
            # to STOPPED — making it resumable via /start (the bug class
            # the boot-filter extension at :292 + cancel atomic method
            # collectively close). The row is already terminal — eviction
            # below still runs so a fresh start_adapter finds no adapter.
            try:
                config = await asyncio.to_thread(self._source_repo.get_source_config, source_id)
            except Exception as cfg_lookup_exc:
                logger.warning(
                    f"stop_adapter: config lookup failed for {source_id} "
                    f"({type(cfg_lookup_exc).__name__}: {cfg_lookup_exc}); "
                    f"proceeding with normal stop persist"
                )
                config = None
            if config is not None and config.status == SourceStatus.CANCELLED.value:
                logger.info(
                    f"stop_adapter: skipping STOPPED persist for cancelled row "
                    f"{source_id} (clobber guard, architecture §3.3)"
                )
                # Still evict so the registry doesn't hold a stale adapter.
                self._adapters.pop(source_id, None)
                logger.info(f"Stopped adapter (cancelled): {source_id}")
                # NOTE: this is a fail-OPEN guard — when config.status
                # resolves to CANCELLED the stop path returns True WITHOUT
                # calling ``update_source_status``. The earlier
                # ``except Exception as cfg_lookup_exc`` branch above
                # ALSO fails open: a config-lookup failure logs a warning
                # and proceeds with the normal STOPPED persist. Both are
                # intentional (the registry has the authoritative
                # cancel gate at :697; the config lookup is informational).
                # A future change that wanted to fail-CLOSED on a missing
                # config lookup would need to gate on both branches.
                return True
            # Evict from _adapters BEFORE awaiting the status persist. A
            # concurrent /sources/{id}/start in the (now-zero) window
            # between the persist await and the pop would otherwise see
            # the stale adapter and start it (the exact bug class seam-2
            # is meant to close). The local ``adapter`` reference keeps
            # the supervisor / adapter.stop() flows safe — no code below
            # the pop re-looks-up ``self._adapters[source_id]``.
            self._adapters.pop(source_id, None)
            await asyncio.to_thread(self._source_repo.update_source_status, source_id, SourceStatus.STOPPED.value)
        else:
            self._adapters.pop(source_id, None)

        # Invariant: any start of a source must build from the LATEST persisted
        # config (fixes the source-config-edit-reload bug). Adapters capture
        # construction-time fields (SlackAdapter._default_agent,
        # DiscordAdapter._default_agent = cfg["agent"], TelegramAdapter.
        # _default_agent, SchedulerAdapter._agent, plus other keys) at
        # __init__, so retaining the adapter object across stop→start would
        # silently revert to the pre-edit values. Evict here so the next
        # start_adapter (router path: daemon/routers/sources.py:379-422)
        # takes the existing adapter-is-None branch and rebuilds from the
        # fresh DB read. Production read paths that consult
        # ``get(source_id)`` for a stopped source already handle None:
        # webhooks.py:88 → HTTPException 503;
        # schedules.py:53/147 (silent skip / no-op); schedules.py:218 →
        # HTTPException 503; schedules.py:295/322 (start_schedule rebuild
        # branch + post-start fallback to SourceStatus.running). Every
        # ``get()`` caller already branches on None, so the eviction is
        # safe. GET /sources list/status reads from DB, not from the
        # registry, so this is safe. (Round-2 fix: pause→resume via
        # /schedules/{id}/start was given its own rebuild branch — the
        # route now constructs the adapter from the fresh DB row when
        # ``registry.get(id) is None``; see daemon/routers/schedules.py.)

        logger.info(f"Stopped adapter: {source_id}")
        return True

    async def _run_adapter_safe(self, adapter: MessageSourceAdapter) -> None:
        """Supervisor loop for an adapter with exponential backoff.
        
        Handles adapter lifecycle with automatic restart on crash,
        exponential backoff for repeated failures, and graceful shutdown.
        
        Args:
            adapter: The adapter to supervise.
        """
        source_id = adapter.source_id
        
        # Backoff parameters
        backoff: float = 2.0  # initial backoff in seconds
        max_backoff: float = 300.0  # max backoff in seconds
        multiplier: float = 2.5
        last_success_time: float = 0.0
        # The PRIOR crashed run's OWN lifetime (its start -> crash/health-fail
        # interval), captured by the crash handler below. Gate the successful-
        # start reset on THIS quantity — NOT on ``now - last_success_time``,
        # which would also include the inter-run backoff sleep and would
        # falsely earn the reset once the accumulated sleep reached
        # ``success_threshold`` (sawtooth 2->5->12.5->...->~78->reset->...).
        # Initialised to 0 so the first start (no prior run) never resets.
        last_run_duration: float = 0.0
        success_threshold: float = 60.0  # reset backoff after 60s of successful run
        
        while self._running.get(source_id, False):
            try:
                # Start the adapter
                logger.info(f"Starting adapter: {source_id}")
                adapter._status = SourceStatus.STARTING
                await asyncio.to_thread(self._source_repo.update_source_status, source_id, SourceStatus.STARTING.value)
                
                # Add timeout to start() to detect hung adapters
                try:
                    await asyncio.wait_for(adapter.start(), timeout=self.ADAPTER_START_TIMEOUT)
                except asyncio.TimeoutError:
                    raise TimeoutError(f"Adapter start() timed out after {self.ADAPTER_START_TIMEOUT}s")
                
                # Adapter started successfully
                adapter._status = SourceStatus.RUNNING
                adapter._error = None
                await asyncio.to_thread(self._source_repo.update_source_status, source_id, SourceStatus.RUNNING.value)
                logger.info(f"Adapter running: {source_id}")
                
                # Record this run's start and conditionally forgive backoff.
                #
                # Defect fixed 2026-10-18 (critical note c6ae6582, commission
                # item O4 Part A): this reset used to be UNCONDITIONAL, which
                # pinned the retry cadence at ~2-5s during a sustained outage.
                # ``start()`` succeeds almost instantly even when the upstream
                # is down (the adapter merely reports RUNNING); the child then
                # fails a health check seconds later and crashes. Because every
                # successful START zeroed ``backoff``, the crash handler's own
                # conditional reset below (>= success_threshold) could never
                # accumulate a growing delay: backoff oscillated
                # 2.0 -> 5.0 -> 2.0 -> 5.0 forever — the live
                # plane/computer-use restart storm.
                #
                # Round-2 fix 2026-10-18 (review remediation): the gate was then
                # computed as ``now - last_success_time`` here. That interval is the prior
                # run's lifetime PLUS the inter-run backoff sleep — so once
                # the accumulated sleep reached ``success_threshold`` a
                # short-death run falsely earned the reset and the cadence
                # sawtoothed (2 -> 5 -> 12.5 -> 31.25 -> 78.125 -> ~2 ->
                # repeat) instead of climbing to ``max_backoff``. The gate
                # now reads ``last_run_duration`` — the PRIOR crashed run's
                # OWN lifetime (start -> crash/health-fail), captured by the
                # crash handler below — which is the correct quantity.
                #
                # Correct semantics: only a run that actually LIVED earns
                # the reset. A start-then-immediate-death keeps the
                # accumulated backoff, so repeated short crashes produce a
                # growing retry cadence up to ``max_backoff``. NOTE: backoff
                # is start-coupled (this site), NOT message-coupled —
                # ``last_success_time`` never appears in ``_handle_message``.
                #
                # ``last_success_time`` is still stamped on every successful
                # start because the crash handler below reuses it to measure
                # the crashed run's duration and assign ``last_run_duration``
                # (that conditional reset is correct as-is and unchanged — we
                # only ADD a one-line capture alongside it).
                now = time.monotonic()
                if last_run_duration >= success_threshold:
                    logger.info(
                        f"Resetting backoff for {source_id} after "
                        f"{last_run_duration:.1f}s successful prior run"
                    )
                    backoff = 2.0
                last_success_time = now
                
                # Keep the adapter running - wait until stopped or error
                while self._running.get(source_id, False):
                    try:
                        # Periodic health check
                        if not await adapter.health_check():
                            logger.warning(f"Health check failed for: {source_id}")
                            raise _HealthCheckFailed(source_id)
                        
                        await asyncio.sleep(5)  # Check every 5 seconds
                    except asyncio.CancelledError:
                        raise
                    except _HealthCheckFailed:
                        # Re-raise to outer except so backoff is applied.
                        # Without this, breaking out of the inner loop
                        # would re-enter start() at the top of the outer
                        # loop; start() returns instantly because
                        # _status == RUNNING, no exception is raised, and
                        # the outer except (with backoff) is never
                        # reached — causing a tight crash loop.
                        raise
                    except Exception as e:
                        logger.error(f"Error in adapter run loop {source_id}: {e}")
                        break
                
            except asyncio.CancelledError:
                # Graceful shutdown requested
                logger.info(f"Supervisor cancelled for adapter: {source_id}")
                break
                
            except Exception as e:
                logger.error(f"Adapter crashed {source_id}: {e}")
                adapter._status = SourceStatus.ERROR
                adapter._error = str(e)
                await asyncio.to_thread(self._source_repo.update_source_status, source_id, SourceStatus.ERROR.value, str(e))
                
                # Stop the adapter if still running
                try:
                    await adapter.stop()
                except Exception as stop_err:
                    logger.error(f"Error stopping crashed adapter {source_id}: {stop_err}")
                
                # Check if we should restart
                if not self._running.get(source_id, False):
                    break
                
                # Calculate backoff with jitter
                jitter = random.uniform(0.5, 1.5)
                sleep_time = min(backoff * jitter, max_backoff)
                
                logger.warning(
                    f"Restarting adapter {source_id} in {sleep_time:.1f}s "
                    f"(backoff={backoff:.1f}s)"
                )
                
                # Check if we should reset backoff based on successful runtime
                if last_success_time > 0:
                    elapsed = time.monotonic() - last_success_time
                    # Round-2 capture: record the PRIOR run's OWN lifetime
                    # so the next successful start can gate its reset on
                    # THIS quantity (not ``now - last_success_time``, which
                    # would also include the inter-run sleep — see O4
                    # review remediation at the top of this loop).
                    last_run_duration = elapsed
                    if elapsed >= success_threshold:
                        logger.info(
                            f"Resetting backoff for {source_id} after {elapsed:.1f}s "
                            f"successful run"
                        )
                        backoff = 2.0
                
                await asyncio.sleep(sleep_time)
                
                # Exponential backoff
                backoff = min(backoff * multiplier, max_backoff)
        
        # Clean up on exit (P2 Issue #8)
        self._running.pop(source_id, None)  # Clean up running state
        self._supervisor_tasks.pop(source_id, None)
        logger.info(f"Supervisor exiting for adapter: {source_id}")
    
    async def _handle_message(self, source_id: str, msg: IncomingMessage, priority: int = 1) -> None:
        """Handle incoming message from an adapter.
        
        This is the callback that adapters call when they receive messages.
        Forwards the message to the InstanceManager for processing.
        
        Args:
            source_id: The source_id the message came from.
            msg: The incoming message.
        """
        logger.debug(
            f"_handle_message called: source_id={source_id}, "
            f"user={msg.external_user_id}, content={msg.content[:50] if msg.content else None}..."
        )
        # Seam A4 — one stage-tracked envelope for the whole handler.
        # Pre-resolution writes stay UNBOUNDED (F3); the post-resolution
        # stages are wrapped individually below (W-2).
        envelope = _new_intake_envelope(source_id, None, "unknown")
        try:
            # A5: one resolver for the id AND the edit discriminator; the
            # slash interaction resolves None (no spool row, no dedupe).
            external_msg_id, _edit_token = resolve_external_message_id(
                msg.metadata
            )
            envelope["external_message_id"] = external_msg_id
            
            logger.debug(f"Checking for duplicate: external_msg_id={external_msg_id}")
            
            if external_msg_id:
                # Seam A2/A3 — spool FIRST (W1 before W2: the mint below
                # must never precede the durable payload write — T6 guard).
                # CG-2: the bool contract stays byte-identical for the
                # mapper wrapper; THIS call site alone moves to tri-state.
                # A brand-new / re-driven row CONTINUES to the handler;
                # only an 'enqueued' (delivery committed) row is a dedup.
                _spool_decision = await asyncio.to_thread(
                    self._source_repo.spool_inbound,
                    source_id,
                    external_msg_id,
                    payload={
                        "content": msg.content,
                        "metadata": dict(msg.metadata or {}),
                        "external_user_id": msg.external_user_id,
                    },
                    edit_token=_edit_token,
                )
                if _spool_decision == "dedup":
                    logger.info(
                        f"Skipping duplicate message: source_id={source_id}, "
                        f"external_id={external_msg_id}"
                    )
                    logger.debug(
                        "Spool dedup (delivery already committed): "
                        "source_id=%s, external_message_id=%s",
                        source_id,
                        external_msg_id,
                    )
                    return
                if _spool_decision not in ("new", "redrive"):
                    raise RuntimeError(
                        "unexpected spool decision "
                        f"{_spool_decision!r}: source_id={source_id}, "
                        f"external_message_id={external_msg_id}"
                    )
            
            # Get or create instance via InstanceMapper
            mapper = InstanceMapper(self._source_repo, self._manager)
            
            # Determine agent_dir from metadata or use default
            agent_dir = msg.metadata.get("agent_dir") if msg.metadata else None
            if not agent_dir:
                # Check if agent name is specified in metadata (e.g., from Telegram default_agent)
                agent_name = msg.metadata.get("agent") if msg.metadata else None
                if agent_name:
                    # Construct agent_dir from base directory + agent name
                    base_dir = self._manager.config.agents.directory
                    agent_dir = f"{base_dir}/{agent_name}"
                    logger.info(f"📍 Using agent from metadata: agent={agent_name}, agent_dir={agent_dir}")
                else:
                    # Fall back to a sane default agent name ("ari") rather than the
                    # bare base directory, which would fail to resolve to a registered
                    # agent and produce confusing "Agent not found: ./agents" errors.
                    base_dir = self._manager.config.agents.directory
                    default_agent_name = "ari"
                    agent_dir = f"{base_dir}/{default_agent_name}"
                    logger.warning(
                        f"⚠️ No agent specified in metadata, using default agent: {agent_dir}"
                    )
            else:
                logger.debug(f"Using explicit agent_dir: {agent_dir}")
            
            # Check for force_new_instance flag (e.g., /new command)
            force_new = msg.metadata.get("force_new_instance", False) if msg.metadata else False
            command = msg.metadata.get("command") if msg.metadata else None

            # Mint intent (Seam A1): the mapper's spawn is the mint
            # point; the shared helper owns the three inbound shapes.
            # HOISTED above the force_new block (Phase 4a): the Shape-A
            # choreography mints the successor BEFORE the tombstone, so
            # S needs the same intent the mapper mint would have used
            # (``none-by-design`` for a typed /new — never a husk).
            _mint_intent = build_inbound_intent(
                source_id=source_id,
                external_msg_id=external_msg_id,
                force_new=force_new,
                command=command,
                scheduler_meta=(msg.metadata or {}).get("scheduler"),
            )

            superseded_via_choreography = False
            if force_new:
                # PHASE 4a — S0: read the act kill-switch BEFORE any mint
                # (B9 ruling; §7). OFF ⇒ the LEGACY path runs WHOLESALE —
                # the pre-Shape-A shape (delete binding → terminate →
                # mint → upsert; NO tombstone, NO fence, NO supersession
                # release). MERGE 2026-12-15 (keep-both): the disk-watchdog
                # schedule release is composed into BOTH branches — the
                # lane's wrapper in the LEGACY branch below, the act's
                # R5/R13 handles (with the system-owned skip) in THIS
                # branch — each in the order its path requires (see the
                # SCHEDULE RELEASE note below).
                #
                # §7.2 — the read is INSIDE the /new path and NOWHERE else
                # (code-review A1): a non-/new message performs ZERO
                # supersession reads — its hot path keeps no new branch,
                # no DB read, no counter. The AST pin in
                # ``tests/unit/test_supersession_kill_switch.py`` asserts
                # this exact scoping.
                #
                # SCHEDULE RELEASE (composed 2026-12-15 — the
                # disk-watchdog merge): BOTH branches below release the
                # predecessor's bound schedules, each in the order its
                # path requires —
                # * THIS (Shape-A, default) branch: the act's S6 runs the
                #   R5/R13 release handles over the DEFAULT resolver
                #   (``supersession_release.release_handle``); those
                #   handles carry the system-owned skip (Emperor's
                #   ruling — a system-owned schedule is never
                #   supersede-releasable: it is skipped LOUDLY as the
                #   decided non-release receipt
                #   ``not_released_skipped_protected`` and left armed).
                #   The release deliberately runs AFTER the teardown
                #   (normative §2.3 order): the tombstone commit at S5a
                #   IS the fence, so from S5a onward no new fire resolves
                #   to P (the delivery surfaces consult the RECORD) —
                #   there is no fire window to close by disarming first.
                # * The LEGACY (S0-OFF) ``else`` branch below: NO fence —
                #   hence the lane's release wrapper runs BEFORE the
                #   mapping delete + terminate (the pre-fence ordering
                #   that closes the fire window by disarming first).
                _supersede_enabled = supersession_enabled(
                    settings_service=getattr(self._manager, "_settings_service", None)
                )
                if _supersede_enabled:
                    existing_mapping = await asyncio.to_thread(self._source_repo.get_instance_mapping, source_id, msg.external_user_id)
                    if existing_mapping:
                        # ── The Shape-A choreography (plan §2.3) replaces the
                        # legacy delete→terminate wholesale. NO mapping
                        # delete: the binding moves to S by the in-place CAS
                        # re-point only.
                        _successor_id = await self._supersede_chat_binding(
                            source_id=source_id,
                            external_user_id=msg.external_user_id,
                            predecessor_id=existing_mapping.agent_instance_id,
                            agent_dir=agent_dir,
                            dispatch_intent=_mint_intent,
                        )
                        if _successor_id:
                            instance_id = _successor_id
                            envelope["instance_id"] = instance_id
                            envelope["stage"] = "post"  # every await below is now bounded
                            superseded_via_choreography = True
                else:
                    # S0 OFF — the LEGACY path (§2.3 S0 row). MERGE NOTE
                    # (2026-12-15, keep-both — CORRECTED): the
                    # disk-watchdog schedule release below is THIS
                    # branch's composition, and this is the ONLY branch
                    # that runs it — but the Shape-A branch above DOES
                    # release schedules too, through the act's R5/R13
                    # handles with the same system-owned skip composed
                    # (see the SCHEDULE RELEASE note above). The earlier
                    # "Shape-A does NOT release schedules" claim was
                    # wrong. What is DELIBERATELY different here is the
                    # ORDER: this path has NO fence, so the release
                    # precedes the mapping delete + terminate to close
                    # the fire window by disarming first; the Shape-A
                    # path releases at S6, after the fence-bearing
                    # tombstone commit makes that safe.
                    # Delete existing mapping if exists
                    existing_mapping = await asyncio.to_thread(self._source_repo.get_instance_mapping, source_id, msg.external_user_id)
                    if existing_mapping:
                        mapping_id = existing_mapping.mapping_id
                        old_instance_id = existing_mapping.agent_instance_id
                        # SYSTEM-OWNED SCHEDULE RELEASE + SUPERSEDE COMPOSITION
                        # (disk-watchdog commission, 2026-12-13): disarm the
                        # schedules BOUND to the superseded instance via
                        # their C1 binding rows (self-alarm shape) BEFORE the
                        # mapping delete + terminate — and SKIP system-owned
                        # rows (Emperor's ruling: a system-owned schedule is
                        # never supersede-releasable; the disk-watchdog
                        # hourly backstop is the motivating protected row).
                        # The mapping READ above mutates nothing, so the
                        # disarm precedes every mutating step (no fire window
                        # opens between the read and the release). The
                        # release is best-effort and never blocks the /new
                        # flow — any failure is logged and the supersede
                        # proceeds (the ENSEMBLE-55 reconcile is the safety
                        # net).
                        try:
                            from daemon.services.scheduling_service import (
                                release_schedules_for_supersede,
                            )

                            release_receipt = await release_schedules_for_supersede(
                                old_instance_id
                            )
                            if release_receipt.get("released") or release_receipt.get(
                                "skipped_protected"
                            ):
                                logger.info(
                                    "Supersede schedule release for old_instance=%s: "
                                    "released=%s, skipped_protected=%s, "
                                    "rebound=%s, already_cancelled=%s, errors=%s",
                                    old_instance_id,
                                    release_receipt.get("released"),
                                    release_receipt.get("skipped_protected"),
                                    release_receipt.get("not_released_rebound_to_other"),
                                    release_receipt.get("already_cancelled"),
                                    release_receipt.get("errors"),
                                )
                        except Exception as release_err:
                            logger.warning(
                                "Supersede schedule release failed (best-effort, "
                                "supersede proceeds): old_instance=%s, error=%s",
                                old_instance_id,
                                type(release_err).__name__,
                            )
                        await asyncio.to_thread(self._source_repo.delete_instance_mapping, mapping_id)
                        logger.info(
                            f"🗑️ Deleted existing mapping for /new: "
                            f"user={msg.external_user_id}, old_instance={old_instance_id}"
                        )
                        # Also terminate the old instance
                        try:
                            await self._manager.terminate_instance(old_instance_id)
                            logger.debug(f"Terminated old instance: {old_instance_id}")
                        except Exception as e:
                            logger.warning(f"Could not terminate old instance {old_instance_id}: {e}")
            
            logger.debug(f"Getting or creating instance: agent_dir={agent_dir}")
            
            # Get source_type from adapter
            adapter = self.get(source_id)
            source_type = adapter.source_type if adapter else None
            
            # Build extra_mapping_metadata for Slack (channel_id, thread_ts from metadata)
            extra_mapping_metadata = None
            if source_type == "slack" and msg.metadata:
                slack_meta = msg.metadata.get("slack", {})
                if slack_meta:
                    extra_mapping_metadata = {
                        "slack_channel_id": slack_meta.get("channel_id"),
                        "slack_thread_ts": slack_meta.get("thread_ts"),
                        "slack_workspace_id": slack_meta.get("workspace_id"),
                        "slack_channel_type": slack_meta.get("channel_type"),
                    }
                else:
                    logger.warning(
                        f"Slack message missing metadata for source={source_id}, "
                        f"user={msg.external_user_id}. Routing may fail."
                    )
            elif source_type == "discord" and msg.metadata:
                discord_meta = msg.metadata.get("discord", {})
                if discord_meta:
                    extra_mapping_metadata = {
                        "discord": discord_meta,
                    }
                else:
                    logger.warning(
                        f"Discord message missing metadata for source={source_id}, "
                        f"user={msg.external_user_id}. Routing may fail."
                    )

            # Mint intent (Seam A1): the mapper's spawn is the mint
            # point; the shared helper owns the three inbound shapes.
            # A5: consume the SAME resolved id (one definition, no
            # second nested-id read).
            _mint_intent = build_inbound_intent(
                source_id=source_id,
                external_msg_id=external_msg_id,
                force_new=force_new,
                command=command,
                scheduler_meta=(msg.metadata or {}).get("scheduler"),
            )
            envelope["intent"] = _mint_intent
            envelope["intent_kind"] = _mint_intent.get("kind", "unknown")
            # F3: the mint commit itself is PRE-resolution — never wrapped.
            envelope["stage"] = "mint"

            if superseded_via_choreography:
                # The Shape-A choreography already minted + bound the
                # successor (S4 + the CAS re-point). The mapper mint is
                # SKIPPED — calling ``get_or_create_instance`` here with
                # force_new=True would DELETE the fresh binding and
                # spawn a second successor (the §2.4 second-/new hazard).
                logger.debug(
                    "Supersession choreography bound successor: "
                    "source_id=%s, user=%s, instance_id=%s",
                    source_id,
                    msg.external_user_id,
                    instance_id,
                )
            else:
                # Get or create the instance
                instance_id = await mapper.get_or_create_instance(
                    source_id=source_id,
                    external_user_id=msg.external_user_id,
                    agent_id=agent_dir,
                    force_new=force_new,
                    extra_mapping_metadata=extra_mapping_metadata,
                    source_type=source_type,
                    dispatch_intent=_mint_intent,
                )

            envelope["instance_id"] = instance_id
            envelope["stage"] = "post"  # every await below is now bounded

            logger.debug(f"Got instance_id={instance_id}")
            
            # Handle special commands that don't need agent processing
            if command == "/new":
                # Send confirmation message directly
                adapter = self.get(source_id)
                if adapter:
                    from .base import OutgoingMessage
                    confirmation = OutgoingMessage(
                        external_user_id=msg.external_user_id,
                        content="✨ Started new conversation! Your chat history has been reset.",
                        source_id=source_id,
                    )
                    await _bounded_intake(adapter.send(confirmation))
                    logger.info(f"✅ Sent /new confirmation to user {msg.external_user_id}")
                # AC-A5.3: a TYPED /new carries a real message id and
                # this branch returns WITHOUT a durable enqueue —
                # mark the spool row here, at the branch's own commit
                # point, so a redelivery is a dedup and not a second
                # /new. The slash interaction resolves None ⇒ no row
                # was created and nothing is marked (AC-A5.4).
                if external_msg_id:
                    try:
                        await _bounded_intake(
                            asyncio.to_thread(
                                lambda: self._source_repo.mark_enqueued(
                                    source_id,
                                    external_msg_id,
                                    instance_id=instance_id,
                                )
                            )
                        )
                    except Exception as _mark_err:
                        # Best-effort, same contract as the durable
                        # path: a marking failure never undoes a
                        # delivered confirmation.
                        logger.warning(
                            "Spool mark_enqueued failed after /new "
                            "confirmation: source_id=%s, "
                            "external_message_id=%s, error=%s",
                            source_id,
                            external_msg_id,
                            type(_mark_err).__name__,
                        )
                return  # Don't queue to agent
            
            # Format source as "{source_id}:{external_user_id}"
            source = f"{source_id}:{msg.external_user_id}"

            # ── Chat-source live-turn message injection (Phase 6) ────────
            # See ``_is_text_only_payload_for_chat_injection`` above for
            # the three-clause invariant (round-3, 2026-09-19) that
            # gates this branch. This header is the routing-overview
            # comment — keep it aligned with that helper, do NOT
            # restate a stale version of the gate.
            #
            # DEFECT-A stranding guard (``daemon/constants.py:279-289``):
            # ``status == "running"`` is necessary but NOT sufficient for
            # the RAM-FIFO lane. A graphless RUNNING target (e.g., a
            # spawn-created child that was cascade-paused + cascade-
            # resumed without ever being dispatched) reads ``running``
            # while having NO graph to drain ``_pending_injections`` —
            # injecting into it would silently strand the message in
            # memory forever. ``manager.has_live_graph_task`` is the
            # verifier; a ``False`` result routes through the durable
            # ``enqueue_message_job`` pipeline below.
            #
            # Rich payloads (images only — the metadata-shape clause
            # already lives in the helper) ALWAYS take the durable
            # enqueue fallthrough. ``set_injection`` is text-only (its
            # signature accepts ``content``, ``source``, ``echo_id``
            # and nothing else; wiring image-bearing injections would
            # require extending the FIFO schema + drain site, which is
            # out of scope here).
            is_text_only_payload = _is_text_only_payload_for_chat_injection(
                msg, source_type
            )
            should_inject_live = False
            if is_text_only_payload:
                try:
                    # ``get_instance_info`` is a sync facade method
                    # (``daemon/manager.py:10819`` → lifecycle service
                    # :4351); matches the web reference's call shape
                    # exactly (``routers/messages.py:198``).
                    instance_info = self._manager.get_instance_info(
                        instance_id
                    )
                    current_status = (
                        instance_info.get("status")
                        if instance_info
                        else None
                    )
                except Exception as probe_err:
                    # Probe failure (transient race / DB miss / any
                    # unexpected error from the facade). Falls through
                    # to durable enqueue — never silently drops a
                    # chat-source message and never crashes the source
                    # adapter. Broadened from
                    # ``(KeyError, AttributeError)`` in iteration 2
                    # because the chat-source lane MUST stay up even
                    # for unexpected exception classes; if the probe
                    # can't tell us the status, we err on the side of
                    # a durable wake (which the existing pipeline
                    # already handles correctly).
                    logger.debug(
                        f"[chat-source live-injection] probe failed for "
                        f"{instance_id[:8]}...: "
                        f"{type(probe_err).__name__}: {probe_err} — "
                        f"falling through to enqueue"
                    )
                    current_status = None
                if (
                    current_status in INJECTION_ELIGIBLE_STATUSES
                    and self._manager.has_live_graph_task(instance_id)
                ):
                    should_inject_live = True

            if should_inject_live:
                # CG-3c: the live-injection (follow-up) path is stage
                # 'inject'; a cancellation / timeout here is LOUD and
                # ledgered, never reported as a delivered message.
                envelope["stage"] = "inject"
                # message-display-latency fix (mirrors
                # ``routers/messages.py:454``): mint a stable
                # server-side ``echo_id`` here and thread it through
                # the FIFO entry. The drain site (``daemon/graph.py``)
                # stamps the same id onto ``HumanMessage.id`` and onto
                # the POST/drain-time SSE echo (emit-twice-same-id).
                #
                # Chat provenance ``source=f"{source_id}:{external_user_id}"``
                # mirrors the durable-enqueue source format and the
                # agent-tool ``source=f"internal_agent:<caller>"`` pattern
                # (``tools/instance.py:3127``); the drain site carries
                # it onto ``HumanMessage.additional_kwargs["source"]``.
                # Both kwargs are accepted by ``set_injection``
                # (``daemon/manager.py:2734-2740``) — Quick-win #1
                # (S scope) added ``source``, message-display-latency
                # Phase 1 added ``echo_id``; we use both.
                echo_id = str(uuid.uuid4())
                # ── Proposal B PR1 — chat epoch mint (lane 2, inject
                # sub-lane) ── RESOLVE-OR-MINT before the injection; the
                # echo id IS the founding message id (the drain stamps
                # it as the HumanMessage id) and is FORWARDED to the
                # mint (``founding_message_id``) so the record is
                # COMPLETE at mint time — no mint-then-attach needed on
                # this sub-lane (H1, 2026-10-25: the wrapper signature
                # must keep accepting this kwarg — a binding TypeError
                # here escapes the fail-open try and DROPS the message).
                # FAIL-OPEN, record-side only.
                await _bounded_intake(
                    asyncio.to_thread(
                        resolve_or_mint_fail_open,
                        getattr(self._manager, "mission_record_service", None),
                        instance_id,
                        "chat",
                        founding_source="chat",
                        founding_message_id=echo_id,
                    )
                )
                try:
                    await _bounded_intake(
                        asyncio.to_thread(
                            lambda: self._manager.set_injection(
                                instance_id,
                                msg.content,
                                source=source,
                                echo_id=echo_id,
                            )
                        )
                    )
                except asyncio.CancelledError:
                    raise  # the outer handler records stage='inject' + re-raises
                except TimeoutError:
                    raise  # a timed-out inject is a LOSS, never a fallback
                except Exception as inject_err:
                    # CG-3b: set_injection raised while the message is
                    # still in hand — fall back to the durable enqueue
                    # in this SAME handler. No loss row: not lost.
                    logger.warning(
                        "[husk-recovery] live injection failed — durable "
                        "enqueue fallback: instance_id=%s source_id=%s "
                        "external_message_id=%s error_class=%s",
                        instance_id,
                        source_id,
                        external_msg_id,
                        type(inject_err).__name__,
                    )
                    should_inject_live = False
                else:
                    # CG-3a / AC-A2.7: the injection IS a delivery commit
                    # — clear the spool payload before returning so a
                    # redelivery is a 'dedup' and no content is retained.
                    if external_msg_id:
                        try:
                            await _bounded_intake(
                                asyncio.to_thread(
                                    lambda: self._source_repo.mark_enqueued(
                                        source_id,
                                        external_msg_id,
                                        instance_id=instance_id,
                                    )
                                )
                            )
                        except Exception as _mark_err:  # noqa: BLE001 — best-effort (R1)
                            logger.warning(
                                "Spool mark_enqueued failed after delivery: "
                                "source_id=%s, external_message_id=%s, "
                                "error=%s",
                                source_id,
                                external_msg_id,
                                type(_mark_err).__name__,
                            )
                    logger.info(
                        f"⚡ Injected live-turn chat message: "
                        f"source_id={source_id}, "
                        f"user={msg.external_user_id}, "
                        f"instance={instance_id[:8]}..., "
                        f"echo_id={echo_id}"
                    )

                    # Typing indicator on the injection branch (iteration 2,
                    # 2026-09-19 — leader decision: FIRE IT). Chat users have
                    # no 202/SSE echo like web; ``start_typing`` on inject
                    # is their only "message received" signal. Mirror the
                    # same call shape the durable path uses below: same
                    # adapter lookup, same ``hasattr`` guard, same
                    # ``reply_chat_id`` resolution with ``external_user_id``
                    # fallback. Only the timing differs (the durable path
                    # fires AFTER ``enqueue_message_job`` completes).
                    typing_adapter = self.get(source_id)
                    if typing_adapter and hasattr(typing_adapter, 'start_typing'):
                        typing_chat_id = (
                            msg.metadata.get("reply_chat_id", msg.external_user_id)
                            if msg.metadata
                            else msg.external_user_id
                        )
                        await _bounded_intake(
                            typing_adapter.start_typing(typing_chat_id)  # type: ignore
                        )
                        logger.debug(
                            f"Started typing indicator for chat {typing_chat_id}"
                        )

                    # Skip durable enqueue — the agent is already in an
                    # active turn and will drain the FIFO on its next
                    # ``agent_node`` pass. Typing indicator already fired
                    # above; no further state to advance on the injection
                    # branch.
                    return

            # Phase 5 (cutover): external sources always dispatch through
            # ``enqueue_message_job`` so the JobItem mirror is created
            # alongside the Task row. The legacy Task-only path is gone
            # — every public/external entry point now creates a JobItem.
            # ── Proposal B PR1 — chat epoch mint (lane 2, enqueue
            # sub-lane) ── RESOLVE-OR-MINT before the dispatch; the
            # founding message id is attached after (mint-then-attach).
            # FAIL-OPEN, record-side only.
            _mission_record_service = getattr(
                self._manager, "mission_record_service", None
            )
            envelope["stage"] = "mission"
            _mission_id = await _bounded_intake(
                asyncio.to_thread(
                    resolve_or_mint_fail_open,
                    _mission_record_service,
                    instance_id,
                    "chat",
                    founding_source="chat",
                )
            )
            envelope["stage"] = "enqueue"
            # ── A4 (code-review fix pass) — G1's typed refusal at the CHAT
            # arm: PREFER the zero-drop path. When the durable enqueue is
            # refused for a superseded target, re-resolve the binding's
            # CURRENT instance (the mapper's §3.7 auto-heal: record read +
            # binding-key guard + CAS re-point) and deliver THERE. ONE
            # re-route only: a second refusal (or no different live
            # target) raises into the handler's typed arm below, which
            # TRANSLATES loudly — never a 500, never silence.
            _enqueue_target = instance_id
            for _enqueue_attempt in range(_MAX_ENQUEUE_ATTEMPTS):
                try:
                    _enqueue_result = await _bounded_intake(
                        self._manager.enqueue_message_job(
                            instance_id=_enqueue_target,
                            message=msg.content,
                            source=source,
                            priority=priority,
                            images=msg.images,
                            metadata=msg.metadata,
                            mission_id=_mission_id,
                            # A3: the inbound idempotency key. A crash between the
                            # enqueue commit and mark_enqueued re-drives into a
                            # JobItem dedup hit (idx_job_idempotency) whose phantom
                            # prelude is compensated — at-least-once DELIVERY,
                            # at-most-once EXECUTION while the original is non-terminal.
                            idempotency_key=(
                                f"inbound:{source_id}:{external_msg_id}"
                                if external_msg_id
                                else None
                            ),
                        )
                    )
                except SupersededTargetRefused:
                    if _enqueue_attempt or not self._refusal_is_chat(
                        source_id, msg.external_user_id
                    ):
                        raise
                    _rerouted_target = await self._reroute_superseded_chat_target(
                        mapper=mapper,
                        source_id=source_id,
                        external_user_id=msg.external_user_id,
                        refused_instance_id=_enqueue_target,
                    )
                    if not _rerouted_target or _rerouted_target == _enqueue_target:
                        raise
                    logger.warning(
                        "supersession: G1 refused chat target %s... — "
                        "re-resolved the binding to %s... and re-delivering",
                        str(_enqueue_target)[:8],
                        str(_rerouted_target)[:8],
                    )
                    _enqueue_target = _rerouted_target
                    envelope["instance_id"] = _enqueue_target
                else:
                    break
            instance_id = _enqueue_target
            envelope["stage"] = "post"
            # A3 / W6: mark AFTER the successful durable enqueue commit —
            # never before it (M-A3-a). Best-effort (R1): a marking failure
            # is loud but must not undo a delivered message; A4 owns the
            # loss-row / stage envelope on the handler's exit paths.
            if external_msg_id:
                try:
                    await _bounded_intake(
                        asyncio.to_thread(
                            self._source_repo.mark_enqueued,
                            source_id,
                            external_msg_id,
                            instance_id=instance_id,
                        )
                    )
                except Exception as _mark_err:
                    logger.warning(
                        "Spool mark_enqueued failed after delivery: "
                        "source_id=%s, external_message_id=%s, error=%s",
                        source_id,
                        external_msg_id,
                        type(_mark_err).__name__,
                    )
            if _mission_id:
                await _bounded_intake(
                    asyncio.to_thread(
                        attach_founding_message_fail_open,
                        _mission_record_service,
                        _mission_id,
                        _enqueue_result.message_id,
                    )
                )
            logger.info(
                f"✅ Queued message: source_id={source_id}, "
                f"user={msg.external_user_id}, instance={instance_id}, "
                f"content={msg.content[:50] if msg.content else None}..."
            )
            
            # Start typing indicator for Telegram sources
            # Use reply_chat_id for typing (in groups, show typing in the group)
            adapter = self.get(source_id)
            if adapter and hasattr(adapter, 'start_typing'):
                reply_chat_id = msg.metadata.get("reply_chat_id", msg.external_user_id) if msg.metadata else msg.external_user_id
                await _bounded_intake(adapter.start_typing(reply_chat_id))  # type: ignore
                logger.debug(f"Started typing indicator for chat {reply_chat_id}")
            
        except asyncio.CancelledError as exc:
            # A4.2 / A4.7: record loudly, then RE-RAISE so adapter stop
            # keeps working. No payload / raw exception text in the log.
            await _record_intake_failure(envelope, exc, self._source_repo)
            raise
        except SupersededBindingRefusal as exc:
            # ── §2.10(b) / D-47 — the chat path TRANSLATES the typed
            # refusal; it NEVER swallows it. This arm sits EXPLICITLY
            # and BY TYPE before the generic ``except Exception`` arm
            # below, which would otherwise swallow the refusal and
            # silently drop a user message (the pin P-17: silently
            # dropped user messages == 0). The translation is an
            # explicit ``adapter.send(...)`` carrying the VERBATIM
            # product string, then the spool row is marked ``enqueued``
            # so a redelivery is a dedup, not a repeated error. NEVER
            # silence; NEVER a mapping delete.
            await self._record_and_maybe_translate_typed_refusal(
                envelope,
                exc,
                source_id=source_id,
                external_user_id=msg.external_user_id,
                external_msg_id=external_msg_id,
                always_translate=True,
            )
            return
        except SupersededTargetRefused as exc:
            # ── A4 (code-review fix pass) — the G1-refusal CHAT arm. A
            # ``SupersededTargetRefused`` raised by the enqueue fence (G1)
            # for a chat-bound message must NEVER fall to the generic
            # ``except Exception`` arm (which records an intake failure and
            # then, for a non-inject-stage failure, swallows it — a
            # user-invisible drop; it RE-RAISES on inject-stage/timeout).
            # The in-loop re-route above is the preferred zero-drop path;
            # reaching this arm means it could not resolve a different live
            # target (or the second enqueue was also refused), so the chat
            # path TRANSLATES: an explicit ``adapter.send(...)`` carrying the
            # VERBATIM product string (never a 500, never silence). A
            # machine-classed ingress keeps the generic handling unchanged.
            if await self._record_and_maybe_translate_typed_refusal(
                envelope,
                exc,
                source_id=source_id,
                external_user_id=msg.external_user_id,
                external_msg_id=external_msg_id,
                always_translate=False,
            ):
                return
            if envelope["stage"] == "inject" or isinstance(exc, TimeoutError):
                raise
        except Exception as exc:
            await _record_intake_failure(envelope, exc, self._source_repo)
            if envelope["stage"] == "inject" or isinstance(exc, TimeoutError):
                # A4.3 / A4.7: a bounded wait that EXPIRED is a loud
                # failure — never report it as a handled message.
                raise

    # ─────────────────────────────────────────────────────────────────
    # PHASE 4a — the Shape-A `/new` choreography (plan §2.3), invoked
    # from the ``force_new`` block when the S0 switch reads ON. The
    # steps, in order: S3 classify → S4 mint S unbound → (skip branch |
    # S5a tombstone+ledger+stamp → S5b-pre forward → S5b P-scoped
    # teardown → S5c CAS re-point → S6 releases → S7 settle, via
    # ``run_supersession_act``). The typed-refusal translation (§2.10(b)
    # / D-47) lives in the ``except SupersededBindingRefusal`` arm of
    # ``_handle_message`` — BY TYPE, BEFORE the generic ``except``.
    # ─────────────────────────────────────────────────────────────────
    async def _supersede_chat_binding(
        self,
        *,
        source_id: str,
        external_user_id: str,
        predecessor_id: str,
        agent_dir: str,
        dispatch_intent: dict | None,
    ) -> str | None:
        """Run the supersession choreography for a chat `/new`.

        Returns the successor instance id, or ``None`` when there is
        nothing to supersede (the caller falls through to the normal
        mint). Raises the typed ``SupersededBindingRefusal`` ONLY on the
        loud no-successor path; other failures propagate (the caller's
        intake-failure machinery records them loudly — never silence).
        """
        from daemon.services.supersession import (
            SUPERSEDED_TOKEN,
            SUPERSESSION_OPENING_CONTEXT_KEY,
            classify_standing_duty,
            run_standing_duty_skip,
            run_supersession_act,
        )
        from daemon.services.supersession_teardown import (
            forward_pre_t_chat_rows,
            p_scoped_teardown,
        )
        from daemon.repositories.supersession.repository import (
            InstanceSupersessionRepository,
        )

        manager = self._manager
        engine = getattr(manager, "engine", None)
        mapper = InstanceMapper(self._source_repo, manager)

        # ── S4 pre-check: a pending/committed tombstone for P means a
        # previous act is in flight (§2.4) — the CAS loser JOINS it
        # (re-point to the record's successor), never mints a second S.
        if engine is not None:
            existing_record = await asyncio.to_thread(
                InstanceSupersessionRepository(
                    engine
                ).get_for_predecessor,
                predecessor_instance_id=predecessor_id,
            )
            if existing_record is not None:
                record_successor = getattr(
                    existing_record, "successor_instance_id", None
                )
                record_status = getattr(existing_record, "status", None)
                logger.warning(
                    "supersession: /new raced an in-flight act — record "
                    "status=%s for predecessor %s... (join, never mint)",
                    record_status,
                    str(predecessor_id)[:8],
                )
                if record_successor:
                    instance_repo = getattr(
                        manager, "_instance_repository", None
                    )
                    successor_row = None
                    if instance_repo is not None:
                        successor_row = await asyncio.to_thread(
                            instance_repo.get, record_successor
                        )
                    if successor_row is not None:
                        repointed = await asyncio.to_thread(
                            self._source_repo.repoint_instance_mapping,
                            source_id,
                            external_user_id,
                            record_successor,
                            predecessor_id,
                        )
                        current = await asyncio.to_thread(
                            self._source_repo.get_instance_mapping,
                            source_id,
                            external_user_id,
                        )
                        if repointed or (
                            current is not None
                            and current.agent_instance_id == record_successor
                        ):
                            return record_successor
                raise SupersededBindingRefusal(
                    "an in-flight supersession act names this binding and "
                    "its successor could not be joined",
                    token=SUPERSEDED_TOKEN,
                    source_id=source_id,
                    external_user_id=external_user_id,
                    predecessor_instance_id=predecessor_id,
                    successor_instance_id=record_successor,
                )

        # ── S3: classify P (§5; advisory-only) ────────────────────────
        classification = classify_standing_duty(
            predecessor_id, engine=engine, source_repo=self._source_repo
        )

        # ── S4: mint S UNBOUND (BEFORE the tombstone — Shape A) ───────
        adapter = self.get(source_id)
        source_type = adapter.source_type if adapter else None
        successor_id = await mapper.spawn_unbound_instance(
            source_id=source_id,
            external_user_id=external_user_id,
            agent_id=agent_dir,
            source_type=source_type,
            dispatch_intent=dispatch_intent,
        )

        binding_key = f"{source_id}:{external_user_id}"
        former_status = "unknown"

        if classification.standing_duty or classification.classification_unknown:
            # ── The SKIP branch (§2.7): NO tombstone, NO release, NO
            # terminate. The binding still moves to S; P stays ALIVE
            # and ARMED as a detached standing duty. classification
            # UNKNOWN takes the SAME conservative branch (never
            # terminate on an unevaluated predicate — §5.3).
            logger.warning(
                "supersession: standing-duty SKIP for predecessor %s... "
                "(unknown=%s, arms=%d) — binding moves to %s...",
                str(predecessor_id)[:8],
                classification.classification_unknown,
                len(classification.arms),
                str(successor_id)[:8],
            )
            run_standing_duty_skip(
                predecessor_instance_id=predecessor_id,
                arms=classification.arms,
                binding_source_id=source_id,
                binding_external_user_id=external_user_id,
                engine=engine,
            )
            await asyncio.to_thread(
                self._stamp_opening_context,
                successor_id,
                {
                    SUPERSESSION_OPENING_CONTEXT_KEY: {
                        "predecessor_instance_id": predecessor_id,
                        "predecessor_former_status": "live-armed",
                        "arms_detached": list(classification.arms),
                        "arms_released": [],
                        "binding_key": binding_key,
                        "skip": True,
                    }
                },
            )
            await self._repoint_with_loser_reread(
                source_id, external_user_id, successor_id, predecessor_id
            )
            return successor_id

        # ── The RELEASE branch (S5a → S5b-pre → S5b → S5c → S6 → S7) ──
        former_status = "running"
        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is not None:
            try:
                row = await asyncio.to_thread(instance_repo.get, predecessor_id)
                if row is not None:
                    former_status = getattr(row, "status", "unknown") or "unknown"
            except Exception as exc:  # noqa: BLE001 — snapshot is advisory
                # Fail-open: the act proceeds with the defaulted snapshot;
                # log the swallow so it stays observable. Class + message
                # only — never instance payloads.
                logger.debug(
                    "supersession: predecessor status snapshot failed for "
                    "%s... (%s): %s",
                    str(predecessor_id)[:8],
                    type(exc).__name__,
                    exc,
                )

        def _forward_sync() -> int:
            if engine is None:
                return 0
            return forward_pre_t_chat_rows(
                engine,
                predecessor_instance_id=predecessor_id,
                successor_instance_id=successor_id,
            )

        async def _forward() -> int:
            return await asyncio.to_thread(_forward_sync)

        async def _teardown(_: str) -> None:
            await asyncio.to_thread(
                p_scoped_teardown, manager, predecessor_id, engine=engine
            )

        async def _repoint() -> bool:
            return await self._repoint_with_loser_reread(
                source_id, external_user_id, successor_id, predecessor_id
            )

        await run_supersession_act(
            predecessor_instance_id=predecessor_id,
            successor_instance_id=successor_id,
            binding_source_id=source_id,
            binding_external_user_id=external_user_id,
            engine=engine,
            terminate_fn=_teardown,
            forward_fn=_forward,
            repoint_fn=_repoint,
            metadata_stamp={
                SUPERSESSION_OPENING_CONTEXT_KEY: {
                    "predecessor_instance_id": predecessor_id,
                    "predecessor_former_status": former_status,
                    "arms_detached": [],
                    "arms_released": [
                        arm.get("source_id") for arm in classification.arms
                    ],
                    "binding_key": binding_key,
                    "skip": False,
                }
            },
            reason="chat /new supersession",
            before_snapshot={
                "status": former_status,
                "binding": {
                    "source_id": source_id,
                    "external_user_id": external_user_id,
                },
                "arms": list(classification.arms),
                "successor_instance_id": successor_id,
            },
        )
        return successor_id

    async def _repoint_with_loser_reread(
        self,
        source_id: str,
        external_user_id: str,
        successor_id: str,
        predecessor_id: str,
    ) -> bool:
        """S5c — the in-place CAS re-point; the loser re-reads (§2.11).

        True on success OR when the binding ALREADY names the successor
        (another actor re-pointed first — joining the in-flight act is
        success). False only on a genuine foreign-target conflict (the
        act refuses to overwrite — the loser re-reads, never overwrites).
        """
        repointed = await asyncio.to_thread(
            self._source_repo.repoint_instance_mapping,
            source_id,
            external_user_id,
            successor_id,
            predecessor_id,
        )
        if repointed:
            return True
        current = await asyncio.to_thread(
            self._source_repo.get_instance_mapping, source_id, external_user_id
        )
        if current is not None and current.agent_instance_id == successor_id:
            logger.info(
                "supersession: CAS re-point already done for (%s, %s) — "
                "binding names the successor",
                source_id,
                external_user_id,
            )
            return True
        logger.error(
            "supersession: CAS re-point lost for (%s, %s) — binding "
            "names a foreign target; refusing to overwrite",
            source_id,
            external_user_id,
        )
        return False

    def _stamp_opening_context(self, instance_id: str, updates: dict) -> None:
        """Stamp the §2.8 opening-context payload onto S's metadata."""
        repo = getattr(self._manager, "_instance_repository", None)
        if repo is None:
            raise RuntimeError(
                "supersession: no instance repository — cannot stamp the "
                "opening-context payload"
            )
        repo.set_metadata_many(instance_id, updates)

    async def _record_and_maybe_translate_typed_refusal(
        self,
        envelope: dict,
        exc: "SupersededBindingRefusal | SupersededTargetRefused",
        *,
        source_id: str,
        external_user_id: str,
        external_msg_id: str | None,
        always_translate: bool,
    ) -> bool:
        """The shared tail of the two TYPED refusal arms (A4 / §2.10(b)).

        Both arms record the intake failure and then TRANSLATE the refusal
        with an explicit ``adapter.send(...)`` carrying the VERBATIM
        product string. Factored into ONE helper so the arms cannot drift;
        the translation only ever runs AFTER the loss bookkeeping.

        ``always_translate`` is True for the binding refusal
        (unconditional); the G1 target refusal translates only for a
        CHAT-classed ingress. Returns True when the refusal was translated
        (the caller returns); False when the caller falls through to the
        generic inject/timeout handling.
        """
        await _record_intake_failure(envelope, exc, self._source_repo)
        if not (
            always_translate or self._refusal_is_chat(source_id, external_user_id)
        ):
            return False
        await self._translate_superseded_refusal(
            source_id, external_user_id, external_msg_id, exc
        )
        return True

    async def _translate_superseded_refusal(
        self,
        source_id: str,
        external_user_id: str,
        external_msg_id: str | None,
        exc: "SupersededBindingRefusal | SupersededTargetRefused",
    ) -> None:
        """§2.10(b)/D-47 — the chat path TRANSLATES the typed refusal.

        An explicit ``adapter.send(...)`` carrying the VERBATIM product
        string (the /new-confirmation shape), then the spool row is
        marked ``enqueued`` so a redelivery is a dedup, not a repeated
        error. NEVER silence; NEVER a mapping delete.

        Carries BOTH typed refusals: the mapper's
        :class:`~daemon.sources.mapper.SupersededBindingRefusal` (the
        auto-heal's loud no-successor path) and the fence's
        :class:`~daemon.services.supersession.SupersededTargetRefused`
        (G1; ``superseded_by`` names the successor when known — code
        review A4).
        """
        logger.warning(
            "supersession: translating typed refusal for (%s, %s): "
            "token=%s predecessor=%s...",
            source_id,
            external_user_id,
            getattr(exc, "token", "unknown"),
            str(getattr(exc, "predecessor_instance_id", ""))[:8],
        )
        # The successor id rides whichever attribute the typed exception
        # carries (the mapper's ``successor_instance_id``; G1's
        # ``superseded_by``).
        successor_instance_id = getattr(
            exc, "successor_instance_id", None
        ) or getattr(exc, "superseded_by", None)
        adapter = self.get(source_id)
        if adapter is not None:
            from .base import OutgoingMessage

            await _bounded_intake(
                adapter.send(
                    OutgoingMessage(
                        external_user_id=external_user_id,
                        content=SUPERSEDED_SESSION_PRODUCT_STRING,
                        source_id=source_id,
                    )
                )
            )
        if external_msg_id:
            try:
                await _bounded_intake(
                    asyncio.to_thread(
                        self._source_repo.mark_enqueued,
                        source_id,
                        external_msg_id,
                        instance_id=successor_instance_id or "",
                    )
                )
            except Exception as _mark_err:  # noqa: BLE001 — best-effort
                logger.warning(
                    "Spool mark_enqueued failed after supersession refusal: "
                    "source_id=%s, external_message_id=%s, error=%s",
                    source_id,
                    external_msg_id,
                    type(_mark_err).__name__,
                )

    def _refusal_is_chat(self, source_id: str, external_user_id: str) -> bool:
        """TRUE iff this ingress is a real chat adapter (§3.4's rule).

        Derived BY SOURCE — the same positive chat rule the fence uses
        (``telegram:``/``slack:``/``discord:``/``whatsapp:``), never the
        presentation ``role`` — so a machine-classed ingress keeps its
        existing disposition (code review A4).
        """
        return (
            source_class_for(f"{source_id}:{external_user_id}")
            == SOURCE_CLASS_CHAT
        )

    async def _reroute_superseded_chat_target(
        self,
        *,
        mapper: "InstanceMapper",
        source_id: str,
        external_user_id: str,
        refused_instance_id: str,
    ) -> str | None:
        """A4 — re-resolve the binding's CURRENT instance after a G1 refusal.

        Zero-drop: the mapper's §3.7 auto-heal resolves the successor
        (record read + binding-key guard + in-place CAS re-point + a
        successor existence check) and returns it. ``None`` when no
        DIFFERENT live target can be resolved (no mapping, a non-matching
        binding key, a hard-deleted successor, or a read error) — the
        caller then surfaces the LOUD typed refusal. NEVER raises: a
        re-resolve failure must not mask the refusal.
        """
        try:
            mapping = await asyncio.to_thread(
                self._source_repo.get_instance_mapping,
                source_id,
                external_user_id,
            )
            if mapping is None or not getattr(mapping, "agent_instance_id", None):
                return None
            current = await mapper._resolve_superseded_binding(
                {"agent_instance_id": mapping.agent_instance_id},
                source_id,
                external_user_id,
            )
        except SupersededBindingRefusal as exc:
            logger.warning(
                "supersession re-route: no live successor for (%s, %s): "
                "token=%s",
                source_id,
                external_user_id,
                getattr(exc, "token", "unknown"),
            )
            return None
        except Exception as exc:  # noqa: BLE001 — never mask the refusal
            logger.warning(
                "supersession re-route: re-resolve failed for (%s, %s): %s",
                source_id,
                external_user_id,
                type(exc).__name__,
            )
            return None
        if current and current != refused_instance_id:
            return str(current)
        return None
