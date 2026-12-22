"""The ROLE-SCOPED LIFESPAN for the standalone public surface (ENSEMBLE-53).

A SEPARATE FUNCTION, in a SEPARATE FILE, from the main's lifespan — and
that is the whole point. If the public role ran the main's lifespan with
an ``if role != "public"`` guard, a service added to the main's
lifespan tomorrow would leak into the public process tomorrow. Here the
main lifespan's body is STRUCTURALLY UNREACHABLE from the public role.

⇒ THE PROPERTY IS GREPPABLE: this file contains NO reference to the
main's claim-side constructors — the worker's pool setup, the queue
processor or the instance-plane manager — so a grep for those names
over this file returns NOTHING. That is a PROPERTY, not a naming slip.

WHAT THIS LIFESPAN STARTS (and nothing else): the ensemble config, the
standalone's OWN engine, the tmp-image store, the host recorder, the
live-views service, the passcode substrate (cipher + service + rate
limiter), the interactive write-path service, the board service (behind
a shim) and an ENQUEUE-ONLY job queue service.

WHAT IT MUST NOT START (each with its trigger site in the main): the
worker's pool setup (``daemon/api.py``), the queue-management service,
the queue processor, the instance-plane manager, the upgrade-journal
sweep, the metrics listener, code-server, the source adapters, message
recovery, the boot-epoch capture, the LLM client and the boot
stale-subprocess sweep (that one lives in ``daemon/__main__.py`` and is
skipped by the role dispatch).

⇒ THE PUBLIC PROCESS THEREFORE HAS NO CLAIMER AT ALL: the claim path
lives in the queue processor and the worker's pool, and neither is
constructed here. The queue is DB-backed, so the row the standalone
writes is picked up by the MAIN's worker pool.

STATIC IMPORT BAN (AC13): this module must never import ``daemon.api``
or ``daemon.manager``. Every service is constructed from its OWN module.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator

from daemon.services.standalone_mode import ROLE_PUBLIC_SURFACE
from daemon.standalone_public_app import (
    PUBLIC_ALLOWLIST,
    PublicHealthState,
    VersionParityGate,
    format_startup_manifest,
    log_mint_base_tripwire,
    main_base_url,
)

logger = logging.getLogger(__name__)

#: THE STANDALONE'S PINNED POOL SIZE.
#:
#: The canonical PG engine's pool is ``pool_size = manager_pool_size``
#: (the ladder's default tier 15, floor 15, ceiling 30 — see
#: ``daemon/config.py``'s ``LimitsConfig.manager_pool_size`` and
#: ``daemon/constants.py``'s ``MANAGER_POOL_SIZE_DEFAULT``) with
#: ``max_overflow = 10`` (``daemon/repositories/factory.py``) ⇒ up to
#: ~25 connections per pool ⇒ TWO PROCESSES ≈ 50 CONNECTIONS against the
#: same database at peak.
#:
#: The public process is LOW-TRAFFIC and must not hold a manager-sized
#: pool. 5 + 10 overflow ⇒ the standalone's ceiling is ~15 against the
#: main's ~25 ⇒ the pair's peak is ~40 rather than ~50.
#:
#: A NAMED CONSTANT, NOT A CONFIG KNOB: this is a process-shape
#: decision, not an operator knob — an operator knob here would be a
#: second thing to keep in agreement.
STANDALONE_POOL_SIZE = 5

#: How often the version-parity gate refreshes its cached state.
PARITY_REFRESH_INTERVAL_S = 15.0


class PublicSurfaceDeliveryUnavailable(RuntimeError):
    """The public-surface sidecar CANNOT deliver a creator notification.

    THE FAIL-CLOSED DEFAULT (2026-12-17, the Emperor's ruling): the
    sidecar's notify lane is closed unless a TYPED door is injected.
    The door (``daemon/services/sidecar_message_lane.py``) calls the
    SHARED message lane in this process and writes the SAME rows MAIN's
    notify writes — so MAIN claims AND finalizes them normally.

    This refusal is raised when NO door is injected (the shim has no
    ``message_lane``). It is the successor of the round-5 interim (A)
    refusal: the interim unwired the lane entirely because the D1
    delegation wrote a Task-less message JobItem that never terminalized
    (defect B1 — five notifies exhausted
    ``system_parallel_queue``'s concurrency_limit=5 slots) while
    ``/notify`` answered 200 ``notified:true`` over a signal that
    provably never delivered (defect B2). The Task-less delegation
    path is GONE; the door is the only path that produces rows.

    The shim raises THIS error instead of delegating; the interactive
    router maps it to the honest 503
    ``public_surface_delivery_unavailable`` — never the misleading
    ``creator_instance_not_found`` (O2). The door itself is the only
    wiring change that turns the lane on.
    """


class BoardServiceShim:
    """The ``app.state.manager`` shim — the board lane AND the message lane.

    TWO consumers read ``app.state.manager`` on the public surface:

    * the BOARD page — ``daemon/routers/live_views.py``'s
      ``getattr(app.state.manager, None)`` → ``getattr(manager,
      "board_service", None)``; a missing manager degrades to
      "unavailable" (never a 500);
    * the INTERACTIVE write lane — ``daemon/routers/live_view_interactive.py``'s
      ``manager.enqueue_message_job(...)`` on the ``/notify`` path
      (``_enqueue_creator_job``).  THE DOOR (2026-12-17): when a
      ``message_lane`` is injected the shim delegates to it — the
      SHARED message lane, in this process, for the view's RECORDED
      creator — and the door writes the SAME rows MAIN's notify writes
      (MessageQueue + Task + JobItem, ``JobItem.job_id == Task.work_id``).
      WITHOUT a door the typed :class:`PublicSurfaceDeliveryUnavailable`
      refusal stands (fail-closed): a queue service alone never produces
      a Task-less message row (the B1 defect is GONE).

    PUBLIC ATTRIBUTE SET — THE CONTRACT
    (:data:`BOARD_SERVICE_SHIM_ATTRIBUTE_SET`):
    ``{"board_service", "job_queue_service"}`` plus the
    :meth:`enqueue_message_job` method. Nothing else is exposed: there
    is no ``instance_manager`` and no claim surface (the instance
    read-repository the message lane consults is PRIVATE —
    ``_instance_repository``). The CONTRACT (attribute set) is
    unchanged by the interim; the PRODUCTION WIRING passes
    ``job_queue_service=None`` (the interim unwiring), so the attribute
    is present but carries no service.

    :meth:`enqueue_message_job` mirrors
    ``Manager.enqueue_message_job``'s SIGNATURE (the interactive
    router's call shape — positionals ``instance_id`` / ``message`` /
    ``source`` / ``priority`` plus the message-lane keyword-only
    extras). ON THE INTERIM SURFACE it raises
    :class:`PublicSurfaceDeliveryUnavailable` before anything else:
    no creator instance lookup, no JobItem row, no queue slot.

    THE KEPT DELEGATION PATH (future delivery, NOT the interim): when
    a queue service IS injected, the method delegates to the
    ENQUEUE-ONLY ``JobQueueService.enqueue(job_type="message", ...)``
    — it resolves the creator instance row (agent_id / project_id /
    agent_tag — the same resolution ``InstanceMessagingService.enqueue_message_job``
    performs) and writes the MESSAGE JobItem. That path is pinned by
    the unit trio over doubles; a future delivery path (escalated
    options B/C, Emperor-owned) is a WIRING change that re-injects a
    queue service, not a rewrite of this code.

    WHAT THE SIDECAR DOES NOT DO (deliberately): no ``MessageQueue`` /
    ``Task`` row is written here — that is the full messaging
    service's ``_prepare_enqueued_message`` prelude, and the messaging
    service is a claim-side collaborator the public role must not
    start. The ``ValueError`` on a missing creator instance mirrors the
    messaging service's own read-back guard (D4(ii/iii),
    ``instance_messaging.py:3141``) so the router's
    ``creator_instance_not_found`` mapping keeps the trigger the main
    has; any other exception surfaces as ``enqueue_failed``.

    THE DOOR (2026-12-17, the Emperor's ruling): the Task-less
    delegation above was the DEFECT (defect B1 — a Task-less message
    row never terminalizes, so its ``job_locks`` slot is never released
    and five notifies exhausted ``system_parallel_queue``). The
    delegation path is therefore REMOVED and the door takes its place:
    ``message_lane`` (the ``PublicSurfaceMessageLane``) calls the SHARED
    ``InstanceMessagingService.enqueue_message_job`` — the same code path
    MAIN's notify uses — so the sidecar writes the SAME MessageQueue +
    Task + JobItem trio (``JobItem.job_id == Task.work_id``) and MAIN
    claims AND finalizes the row normally. WITH NO DOOR INJECTED the
    typed interim refusal stands (fail-closed): a queue service alone
    NEVER produces a Task-less message row again.
    """

    def __init__(
        self,
        board_service: Any,
        job_queue_service: Any = None,
        instance_repository: Any = None,
        message_lane: Any = None,
    ) -> None:
        self.board_service = board_service
        self.job_queue_service = job_queue_service
        self._instance_repository = instance_repository
        # THE DOOR (2026-12-17) — PRIVATE attribute (the PUBLIC attribute
        # set — ``BOARD_SERVICE_SHIM_ATTRIBUTE_SET`` — is unchanged: the
        # door is a collaborator, not a public attribute). ``None`` means
        # NO DOOR ⇒ the typed interim refusal stands (fail-closed).
        self._message_lane = message_lane

    async def enqueue_message_job(
        self,
        instance_id: str,
        message: str,
        source: str = "api",
        priority: int = 1,
        images: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        is_deferred: bool = False,
        is_background: bool = False,
        queue_id: str | None = None,
        image_refs: list[str] | None = None,
        idempotency_key: str | None = None,
        dispatch_chain: dict[str, Any] | None = None,
        mission_id: str | None = None,
        audit_sink: Any = None,
        work_id: str | None = None,
    ) -> "SidecarEnqueueResult":
        """Enqueue a MESSAGE-lane creator signal for the view's creator.

        Signature-faithful to ``Manager.enqueue_message_job``
        (``daemon/manager.py:12922``). The metadata fold
        (``images`` / ``is_deferred`` / ``is_background``) is the exact
        fold ``InstanceMessagingService.enqueue_message_job`` applies on
        its ``enqueue`` call (``instance_messaging.py:4227-4234``).
        ``mission_id`` / ``image_refs`` / ``audit_sink`` are accepted
        for SIGNATURE parity only — the door (the shared lane) owns the
        rows.

        THE DOOR (2026-12-17): the creator signal goes through
        ``message_lane`` — the SHARED message lane, in this process, for
        the view's RECORDED creator. The door writes the SAME rows
        MAIN's notify writes, so MAIN claims AND finalizes them.
        WITHOUT a door the typed refusal stands (fail-closed) — the
        Task-less delegation path (the B1 defect) is GONE.
        """
        if self._message_lane is not None:
            # THE DOOR (2026-12-17) — the shared message lane, in the
            # sidecar process, for the view's RECORDED creator. The door
            # writes the SAME rows MAIN's notify writes (MessageQueue +
            # Task + JobItem, ``JobItem.job_id == Task.work_id``) so MAIN
            # claims AND finalizes them normally.
            door_result = await self._message_lane.enqueue_creator_signal(
                instance_id=instance_id,
                message=message,
                source=source,
                idempotency_key=idempotency_key,
                priority=priority,
            )
            return SidecarEnqueueResult(
                instance_id=instance_id,
                job_id=getattr(door_result, "job_id", None),
                message_id=getattr(door_result, "message_id", None),
                creator_signal=getattr(door_result, "creator_signal", None)
                or "queued",
            )
        # NO DOOR ⇒ the typed interim refusal stands (FAIL-CLOSED). The
        # Task-less delegation path (the B1 defect — a message row with
        # no Task never terminalizes, so its ``job_locks`` slot is never
        # released) is GONE: a queue service alone never produces one.
        raise PublicSurfaceDeliveryUnavailable(
            "creator delivery is unavailable on the public-surface "
            "sidecar: the message-lane door is not wired — no creator "
            "job was enqueued (no job row is written and no queue slot "
            "is consumed)"
        )


@dataclass(frozen=True)
class SidecarEnqueueResult:
    """The sidecar's answer to :meth:`BoardServiceShim.enqueue_message_job`.

    Shape-compatible with what the interactive router reads via
    ``getattr`` (``job_id`` / ``message_id``), and HONEST about this
    surface's truth: the creator signal IS a JobItem (``job_id``) AND
    (since the 2026-12-17 door) it is a FULL message-lane signal — the
    door writes the SAME MessageQueue + Task + JobItem trio MAIN's
    notify writes, so ``message_id`` is the real MessageQueue row's id.
    (The canonical ``AsyncMessageResult`` requires a non-optional
    ``message_id`` and carries messaging-lane ``queued`` polarity — hence
    a local, explicit type.)
    """

    instance_id: str
    job_id: str | None = None
    message_id: str | None = None
    status: str = "queued"
    creator_signal: str = "queued"


def _derive_data_dir() -> Path:
    """The runtime data dir — the house precedence.

    ``ENSEMBLE_DATA_DIR > DATA_DIR > ./data`` (mirrors the main's
    lifespan). The fallback to ``DATA_DIR`` keeps ``dev.sh`` (which
    historically set only ``DATA_DIR``) working.
    """
    return Path(
        os.environ.get("ENSEMBLE_DATA_DIR")
        or os.environ.get("DATA_DIR")
        or "./data"
    )


def _assert_data_dir_parity(data_dir: Any) -> None:
    """OP2 — refuse to boot when the data-dir sources DISAGREE.

    The sidecar and the MAIN process agree about every published page
    only as long as both derive the SAME ``reports`` root. Today they
    agree because the live ``.env`` sets neither ``ENSEMBLE_DATA_DIR``
    nor ``DATA_DIR`` and the unit's Environment whitelist omits both —
    so each process falls back to ``./data``. An operator who ADDS
    ``ENSEMBLE_DATA_DIR`` moves ONE side's reports root: pages are then
    minted into (and served from) different directories, and every
    published view 404s anonymously with NO error anywhere.

    This check makes an IN-PROCESS disagreement a BOOT FAILURE instead
    of a silent divergence: whenever a data-dir env var is present, the
    ``reports`` path it names MUST resolve to the path this process
    actually uses. RESIDUAL (deploy-gate owned, stated explicitly): the
    sidecar cannot see the MAIN's environment, so the check cannot
    detect "main has the var, the unit does not forward it" — the
    wrapper/unit must keep its data-dir handling in lockstep (runbook
    item; never set ``ENSEMBLE_DATA_DIR`` without forwarding it to the
    ``ensemble-views`` unit).

    OP2 RULING (round-2 review of 2eff01759, binding): **THIS IS NOT A
    PRODUCTION DETECTOR.** The production entry point
    (``daemon/__main__.py::_serve_public_surface``) calls
    ``create_public_surface_app(config)`` with NO ``data_dir``, so both
    sides of the comparison derive from the SAME environment and the
    assert can never fire in production — it is a TAUTOLOGY there. It
    stays because it DOES catch an explicit-argument disagreement (a
    caller passing a ``data_dir`` that contradicts the env). The
    cross-process residual is carried as an OPERATOR DEPLOY GATE, not
    code: never set ``ENSEMBLE_DATA_DIR`` (or ``DATA_DIR``) without
    forwarding it to the ``ensemble-views`` unit.
    """
    from pathlib import Path

    env_value = os.environ.get("ENSEMBLE_DATA_DIR") or os.environ.get(
        "DATA_DIR"
    )
    if not env_value:
        return
    env_reports = (Path(env_value) / "reports").resolve()
    actual_reports = (Path(data_dir) / "reports").resolve()
    if env_reports != actual_reports:
        raise RuntimeError(
            "[LiveViews] data_dir parity check FAILED — the public "
            f"surface would serve 'reports' from {actual_reports} but "
            f"the data-dir env names {env_reports}: the main app and the "
            "sidecar would disagree about every published page. Forward "
            "the SAME data-dir env to the ensemble-views unit (or set "
            "neither) and restart. Refusing to boot."
        )


def _build_engine(ensemble_config: Any, config: Any) -> Any:
    """Build the standalone's OWN engine (its own pool, its own budget).

    The main reuses ONE engine per process; the standalone is a SEPARATE
    PROCESS, so its own engine ADDS its own pool on top of the main's —
    which is exactly why the pool size is pinned low
    (:data:`STANDALONE_POOL_SIZE`).
    """
    from daemon.repositories.factory import (
        DatabaseConfig,
        create_engine_from_config,
        create_postgres_engine,
    )

    if ensemble_config is not None and getattr(
        ensemble_config, "is_postgres", False
    ):
        return create_postgres_engine(
            ensemble_config,
            manager_pool_size=STANDALONE_POOL_SIZE,
        )
    db_path = getattr(
        getattr(config, "persistence", None), "db_path", "./data/instances.db"
    )
    return create_engine_from_config(DatabaseConfig.sqlite(db_path=str(db_path)))


def _build_shortname_resolver(engine: Any) -> Any:
    """The MANAGER-FREE shortname → workdir resolver.

    The main's resolver closes over the MANAGER
    (``daemon/api.py``: ``manager._project_repository``). The standalone
    has no manager — but the project-scoped roots (``planning`` and
    ``designer-artifact``) resolve their working directory THROUGH that
    repository ⇒ a standalone without it answers a uniform 404 on the
    public lane.

    The semantics are MIRRORED EXACTLY: an empty/unknown shortname ⇒
    ``None`` ⇒ uniform 404; a repository failure ⇒ ``None`` + a DEBUG
    breadcrumb (never a 500, never a stack trace); a project with no
    ``main_directory`` ⇒ ``None``.
    """
    from daemon.repositories.factory import create_project_repository

    project_repository = create_project_repository(engine=engine, create_tables=False)

    def _resolve_project_workdir_by_shortname(shortname: str | None) -> str | None:
        if not shortname:
            return None
        try:
            project = project_repository.get_by_shortname(shortname)
        except Exception as exc:
            logger.debug(
                "[LiveViews] shortname resolver failed for %r: %s: %s",
                shortname,
                type(exc).__name__,
                exc,
            )
            return None
        if project is None or not project.main_directory:
            return None
        return project.main_directory

    return _resolve_project_workdir_by_shortname


def _build_enqueue_only_queue_service(engine: Any, config: Any) -> Any:
    """The ENQUEUE-ONLY ``JobQueueService``.

    The constructor takes ``instance_manager`` (optional — it is used
    only to terminate PROCESSING jobs, a claim-side concern the
    standalone never has) and the enqueue path touches NO unset
    collaborator: it resolves the default queue through the queue
    repository and inserts through the job repository; the only optional
    collaborator is the dispatch bus, which is guarded.

    ⇒ NO dispatch bus, NO watcher repo, NO stored-watch repo, NO work
    resolver, NO retry engine — every one of those is a
    claim/dispatch-side collaborator.

    THE DOOR (2026-12-17): the built service is handed to the DOOR
    (``_build_sidecar_message_lane``), which calls the SHARED message
    lane in this process and uses this service for the JobItem. The
    service STAYS on ``app.state`` (it is in ``PUBLIC_ALLOWLIST``) so
    the door can reach it.
    """
    from daemon.repositories import create_job_repository
    from daemon.repositories.job_queue.lock_repository import LockRepository
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from daemon.services.job_lock_manager import JobLockManager
    from daemon.services.job_queue_service import JobQueueService

    # O3: create_tables=False — the internet-facing process must NOT run
    # create_all on the SHARED database (the MAIN owns the schema). The
    # scratch-DB tests provision their own schema explicitly.
    job_repository = create_job_repository(engine=engine, create_tables=False)
    lock_manager = JobLockManager(lock_repo=LockRepository(engine=engine))
    queue_repo = JobQueueRepository(engine=engine)
    service = JobQueueService(
        repository=job_repository,
        lock_manager=lock_manager,
        queue_repo=queue_repo,
        instance_manager=None,
    )
    service.set_event_loop(asyncio.get_running_loop())
    service.set_config(getattr(config, "job_system", None))

    # ── the SYSTEM-DEFAULT-PROJECT constant (the MAIN's startup step,
    #    replayed in this process) ──
    # ``JobQueueService.enqueue`` normalizes ``project_id=None`` through
    # ``daemon.services.project_normalizer.normalize_project_id``, which
    # raises while ``daemon.constants.SYSTEM_DEFAULT_PROJECT_ID`` is
    # None. The MAIN establishes that constant at ITS startup
    # (``daemon/api.py:3602`` → ``ensure_system_default_project``) — an
    # IN-PROCESS write this SEPARATE PROCESS never sees. Round-6: the
    # sidecar NOW enqueues through the message-lane door, so this replay
    # is load-bearing for the delivery path — it is get-or-create and
    # idempotent against the SHARED database (the deterministic uuid5 row
    # the main already owns in production). O3: create_tables=False (the
    # MAIN owns the schema; this process must not create_all it).
    try:
        from daemon import constants as daemon_constants
        from daemon.repositories import create_project_repository

        project_repository = create_project_repository(
            engine=engine, create_tables=False
        )
        daemon_constants.SYSTEM_DEFAULT_PROJECT_ID = (
            project_repository.ensure_system_default_project()
        )
    except Exception as exc:  # the future delivery path degrades; boot continues
        logger.warning(
            "[LiveViews] the system-default-project constant could NOT be "
            "initialised — the FUTURE delivery path (currently unwired, "
            "round-5 interim A) would need it: %s: %s",
            type(exc).__name__,
            exc,
        )

    return service


def _build_sidecar_message_lane(
    *,
    engine: Any,
    instance_repository: Any,
    job_queue_service: Any,
    config: Any,
) -> Any:
    """THE DOOR (2026-12-17) — the public surface's creator-signal door.

    Built from the sidecar's OWN engine and repositories (the same
    shared database the MAIN writes — the rows the door writes are the
    MAIN's message-lane rows). The door's collaborators:

    * the instance read-repository — the creator lookup (the door
      re-reads the creator and refuses a missing or superseded one via
      the shared prelude's supersession fence; a ``completed`` /
      ``error`` / ``failed`` creator is REVIVED through the shared
      lane, while a DELIBERATELY ``terminated`` one is REFUSED at the
      door with its own slug ``creator_instance_terminated`` — the
      supersession answer is decided FIRST, so a superseded predecessor
      is never shadowed by the terminated refusal).
    * the enqueue-only ``JobQueueService`` — the JobItem (the shared
      lane's ``enqueue``);
    * the TaskRepository — **MANDATORY**: without it the shared lane's
      dedup compensation is skipped and the PHANTOM Task (the prelude's
      second, unclaimed Task written on a dedup hit) stays PENDING — a
      second delivery waiting to be claimed;
    * the MessageQueueRepository — the dedup compensation's lookup.

    The door is a COLLABORATOR, not a service: it is NOT added to the
    ``[STARTUP-MANIFEST]`` line and NOT added to ``PUBLIC_ALLOWLIST``
    (the allow-list is a started-service contract; the door starts
    nothing).

    A construction failure degrades to NO DOOR (the shim then refuses
    typed — the fail-closed interim posture): the notify lane stays
    honest, never half-open.
    """
    # Mirror MAIN's custom-agent discovery (daemon/api.py ~:1912) so
    # DB-defined custom agents resolve on the sidecar too — otherwise the
    # door's agent pre-validation would refuse every signal whose creator
    # is a custom agent (MAJOR-1(a)). Non-fatal: a DB read failure must
    # not block boot (the R-B4 posture).
    try:
        from daemon.repositories.factory import (
            create_custom_agent_config_repository,
        )
        from daemon.registry import get_registry as _get_registry_cc

        _cc_repo = create_custom_agent_config_repository(
            engine=engine, create_tables=False
        )
        _cc_registered = _get_registry_cc().discover_custom_agents(
            config_rows=_cc_repo.list_active(),
        )
        logger.info(
            "[LiveViews] custom-agent discovery: registered %d",
            _cc_registered,
        )
    except Exception as _cc_err:  # noqa: BLE001 — non-fatal
        logger.warning(
            "[LiveViews] custom-agent discovery skipped (non-fatal): "
            "%s: %s",
            type(_cc_err).__name__,
            _cc_err,
        )

    from daemon.repositories.factory import create_message_queue_repository
    from daemon.repositories.task.repository import TaskRepository
    from daemon.services.sidecar_message_lane import PublicSurfaceMessageLane

    try:
        task_repository = TaskRepository(engine=engine)
        queue_repository = create_message_queue_repository(
            engine=engine, create_tables=False
        )
        return PublicSurfaceMessageLane(
            engine=engine,
            instance_repository=instance_repository,
            job_queue_service=job_queue_service,
            task_repository=task_repository,
            queue_repository=queue_repository,
            config=config,
        )
    except Exception as exc:  # noqa: BLE001 — the door degrades, boot continues
        logger.warning(
            "[LiveViews] the message-lane DOOR could NOT be built: %s: %s — "
            "the notify lane stays in its fail-closed state (no door ⇒ "
            "the typed refusal)",
            type(exc).__name__,
            exc,
        )
        return None


def _effective_base_tier(
    config: Any, service: Any, recorder: Any
) -> str:
    """Name the tier the effective mint base came from.

    The vocabulary is the tripwire's own: ``yaml`` / ``env`` (the
    operator override) / ``host-capture`` / ``bind-evidence``.
    """
    declared = getattr(
        getattr(config, "live_views", None), "external_base_url", None
    )
    if declared:
        env_value = os.environ.get("ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL")
        if env_value:
            # F-8: compare the NORMALIZED values. The config field holds
            # the D1b-injected NORMALIZED base (trailing slash stripped,
            # scheme lowercased), so comparing it against the RAW env
            # string mislabelled the tier as ``yaml`` for a trailing
            # "/" or an uppercase scheme — even though the ENV tier
            # drove the value. The oracle is the SAME one the config
            # tier uses (``_validate_external_base_url_shape`` ⇒ the
            # service's own normalization), so the two tiers can never
            # disagree about spelling.
            from daemon.config import _validate_external_base_url_shape

            env_normalized = _validate_external_base_url_shape(env_value)
            declared_normalized = _validate_external_base_url_shape(
                str(declared)
            )
            if (
                env_normalized is not None
                and env_normalized == declared_normalized
            ):
                return "env"
        return "yaml"
    try:
        if recorder is not None and recorder.latest() is not None:
            return "host-capture"
    except Exception:  # pragma: no cover - a recorder read must not raise
        pass
    return "bind-evidence"


def publish_parity_refresh(
    app_state: Any,
    gate: VersionParityGate,
    engine: Any = None,
) -> PublicHealthState:
    """Refresh the version-parity gate and PUBLISH the new state.

    THE BUG THIS CLOSES (2026-12-20): the boot path assigned
    ``app.state.public_health`` ONCE, and the refresher loop called
    ``gate.refresh`` and DISCARDED the returned object — so the served
    state stayed the boot-time snapshot forever (``resolve_health`` in
    ``daemon/standalone_public_app.py`` reads exactly that attribute).
    One helper serves BOTH call sites so the boot read and the periodic
    tick can never drift apart again.

    The assignment is a single reference swap on an attribute the health
    route reads per request ⇒ atomic under the GIL: a reader sees either
    the old or the new state, never a torn one. ``gate.refresh`` never
    raises (it keeps the last state on failure), so neither does this.

    Returns the state that was published.
    """
    state = gate.refresh(engine)
    app_state.public_health = state
    return state


@asynccontextmanager
async def public_surface_lifespan(app: Any) -> AsyncIterator[None]:
    """The standalone's role-scoped lifespan.

    Constructs ONLY the allowed set, on the standalone's OWN engine;
    starts NOTHING from the main's must-not-start list; wires
    ``app.state`` per the plan's contract; and emits ONE
    ``[STARTUP-MANIFEST]`` line naming every service it started.
    """
    from daemon import __version__

    config = getattr(app.state, "config", None)
    if config is None:  # pragma: no cover - the factory always sets it
        raise RuntimeError(
            "the public-surface lifespan requires app.state.config"
        )

    started: list[str] = []
    # Live-view REGISTRY entries this lifespan injected (reports,
    # qa-app) — observed for the boot log only; never part of the
    # service manifest.
    _injected_roots: list[str] = []
    engine: Any = None
    parity_task: asyncio.Task | None = None

    try:
        data_dir = getattr(app.state, "data_dir", None) or _derive_data_dir()
        app.state.data_dir = data_dir
        # OP2 — fail loud on a data-dir disagreement (see the helper).
        _assert_data_dir_parity(data_dir)

        # ── the ensemble config + the standalone's OWN engine ──
        from daemon.ensemble_config import EnsembleConfig

        ensemble_config = EnsembleConfig.load_or_create(data_dir)
        app.state.ensemble_config = ensemble_config

        # ── db-backed-settings P1 (parity with MAIN's lifespan) ──
        # Apply DB-backed overrides onto the live Config BEFORE any
        # service is constructed, so the public surface reads the SAME
        # resolved Config MAIN does. Reuses the ONE shared
        # ``apply_db_settings_overrides`` (identical precedence ladder:
        # DB override > env var > yaml literal > registry default) — no
        # second ladder, no second resolution surface. Fail-open: a dead
        # DB / missing table leaves the lower tiers active.
        from daemon.config import raw_yaml_limits
        from daemon.services.settings_service import (
            apply_db_settings_overrides,
        )

        config, settings_snapshot = apply_db_settings_overrides(
            config,
            ensemble_config,
            raw_yaml_limits=raw_yaml_limits(),
        )
        app.state.settings_resolution_snapshot = settings_snapshot
        app.state.config = config

        engine = _build_engine(ensemble_config, config)
        app.state.engine = engine

        # ── the tmp-image store (filesystem-only; the ``tmp-images``
        #    root cannot serve without it) ──
        from daemon.services.tmp_image_store import build_tmp_image_store

        try:
            tmp_image_store = build_tmp_image_store(
                data_dir=data_dir,
                max_bytes=config.services.tmp_image_store_max_bytes,
            )
        except Exception as exc:
            tmp_image_store = None
            logger.error(
                "[TmpImages] store init FAILED — the tmp-images root "
                "cannot serve: %s: %s",
                type(exc).__name__,
                exc,
            )
        app.state.tmp_image_store = tmp_image_store
        if tmp_image_store is not None:
            started.append("tmp_image_store")

        # ── the host recorder — BEFORE the service that captures it ──
        # The recorder MUST exist before the service: the service's
        # resolver constructor captures the SAME instance the
        # middleware writes to.
        from daemon.services.live_views import HostRecorder, LiveViewsService

        host_recorder = HostRecorder()
        app.state.host_recorder = host_recorder
        started.append("host_recorder")

        # ── the manager-free shortname resolver ──
        shortname_resolver = _build_shortname_resolver(engine)

        # ── the daemon-injected live-view roots — BEFORE the service ──
        # R-SIDECAR-REPORTS (qna-angular-spa Phase 1): the MAIN lifespan
        # injects the ``reports`` root (``daemon/api.py``) because its
        # path derives from the RUNTIME data_dir and an operator
        # ``live_views.roots:`` block REPLACES the seed dict. The
        # sidecar's lifespan never ran that injection, so a published
        # Q&A page answered RootNotFoundError (uniform 404) on the
        # public origin. Same semantics, same helper shape (idempotent,
        # never overrides an operator-declared entry, fail-soft on a
        # None data_dir, ``.resolve()`` on the path).
        #
        # R-ASSET-GATE / E9 part (1): the ``qa-app`` asset root is
        # registered HERE (sidecar only — the main app never sees it)
        # and must be registered BEFORE the LiveViewsService is built:
        # the service snapshots the config tree at construction, and an
        # operator-declared ``qa-app`` entry is honoured verbatim.
        from daemon.services.live_views import (
            inject_qa_app_asset_root,
            inject_reports_live_view_root,
        )

        if inject_reports_live_view_root(config, data_dir):
            _injected_roots.append("reports")
        if inject_qa_app_asset_root(config):
            _injected_roots.append("qa-app")
        if _injected_roots:
            # Roots are REGISTRY entries, not services — deliberately NOT
            # added to ``started`` (the [STARTUP-MANIFEST] service set is
            # an allowlist contract). One line keeps the boot evidence.
            logger.info(
                "[LiveViews] public-surface live-view roots injected: %s",
                ", ".join(_injected_roots),
            )

        # ── the live-views service ──
        bind_host = (
            getattr(config.live_views, "standalone_bind_host", None)
            or config.daemon.host
        )
        bind_port = (
            getattr(config.live_views, "standalone_bind_port", None)
            or config.daemon.port
        )
        live_views_service = LiveViewsService(
            config=config.live_views,
            tmp_image_store=tmp_image_store,
            project_workdir_by_shortname_resolver=shortname_resolver,
            bind_host=bind_host,
            bind_port=bind_port,
            host_recorder=host_recorder,
        )
        app.state.live_views_service = live_views_service
        started.append("live_views_service")

        # ── the passcode substrate (gated on the subsystem, like the
        #    main) — the cipher fails FAST without its key, and a
        #    failure collapses the lane to "not wired" (never a 500) ──
        if bool(getattr(config.live_views, "enabled", True)):
            try:
                from daemon.services.view_passcode_service import (
                    ViewPasscodeCipher,
                    ViewPasscodeService,
                    VerifyRateLimiter,
                )

                cipher = ViewPasscodeCipher()
                passcode_service = ViewPasscodeService(
                    engine=engine,
                    cipher=cipher,
                    strike_ceiling=config.live_views.passcode_lockout_threshold,
                )
                limiter = VerifyRateLimiter(
                    capacity=config.live_views.verify_rate_limit_capacity,
                    refill_per_minute=(
                        config.live_views.verify_rate_limit_refill_per_minute
                    ),
                )
                app.state.view_passcode_cipher = cipher
                app.state.view_passcode_service = passcode_service
                app.state.verify_rate_limiter = limiter
                app.state.view_passcode_grant_ttl_seconds = (
                    config.live_views.passcode_grant_ttl_seconds
                )
                started.extend(
                    [
                        "view_passcode_cipher",
                        "view_passcode_service",
                        "verify_rate_limiter",
                    ]
                )
            except Exception as exc:
                # The cipher raises ViewPasscodeCipherUnavailable on a
                # missing SYSTEM_ENCRYPTION_KEY; a DB failure propagates.
                # Both collapse to "subsystem not wired" — the lane is
                # never half-open, and the health route reports
                # ``degraded``.
                logger.warning(
                    "[LiveViews] passcode substrate NOT wired (the public "
                    "lane degrades to the uniform 404): %s: %s",
                    type(exc).__name__,
                    exc,
                )

            # ── the interactive write-path service ──
            try:
                from daemon.services.live_view_interactive_service import (
                    LiveViewInteractiveService,
                )

                interactive_service = LiveViewInteractiveService(
                    engine=engine,
                    # The per-view notify cap's knob section (2026-12-17).
                    notify_cap=getattr(config, "live_view_notify_cap", None),
                )
                app.state.live_view_interactive_service = interactive_service
                started.append("live_view_interactive_service")
            except Exception as exc:
                logger.warning(
                    "[LiveViews] interactive write-path service NOT wired "
                    "(the interactive lane answers the uniform 404): %s: %s",
                    type(exc).__name__,
                    exc,
                )

        # ── the enqueue-only job queue service ──
        # THE DOOR (2026-12-17): the enqueue-only service is built here
        # and handed to the DOOR (``_build_sidecar_message_lane``), which
        # calls the SHARED message lane in this process. The Task-less
        # delegation path (the B1 defect) is GONE — the door writes the
        # SAME rows MAIN's notify writes, so MAIN claims AND finalizes
        # them. The service STAYS on ``app.state`` (it is in
        # ``PUBLIC_ALLOWLIST``) so the door can reach it.
        job_queue_service = _build_enqueue_only_queue_service(engine, config)
        app.state.job_queue_service = job_queue_service
        started.append("job_queue_service")

        # ── the board service + the manager shim ──
        # The board page is one of the public routes; a permanently
        # "unavailable" board on a public surface is a broken product.
        # THE DOOR (2026-12-17): the message lane IS handed to the shim
        # now — through the narrow typed door, which calls the SHARED
        # message lane in this process. The instance read-repository
        # backs the door's creator lookup.
        from daemon.repositories import create_instance_repository
        from daemon.services.board_service import BoardService

        board_service = BoardService(engine=engine)
        # O3: the internet-facing process must NOT run create_all on the
        # SHARED database — the MAIN owns the schema; this process only
        # reads it.
        instance_repository = create_instance_repository(
            engine=engine, create_tables=False
        )
        message_lane = _build_sidecar_message_lane(
            engine=engine,
            instance_repository=instance_repository,
            job_queue_service=job_queue_service,
            config=config,
        )
        app.state.manager = BoardServiceShim(
            board_service,
            instance_repository=instance_repository,
            message_lane=message_lane,
        )
        started.append("board_service")

        # ── the auth-chain tier-2 fallback copy ──
        # The tripwire compares the CONFIGURED mint base with the
        # RUNTIME fallback; the fallback is populated ONCE at lifespan
        # from the config value, and ONLY when auth is ON (the main
        # does the same copy inside ``if config.auth.enabled:``). The
        # standalone has no auth CHAIN, but the copy keeps the
        # tripwire's state (a) distinguishable from the benign state.
        auth_cfg = getattr(config, "auth", None)
        if auth_cfg is not None and bool(getattr(auth_cfg, "enabled", False)):
            try:
                auth_cfg.live_view_external_base_url_fallback = (
                    config.live_views.external_base_url
                )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(
                    "[LiveViews] the mint-base fallback copy failed: %s: %s",
                    type(exc).__name__,
                    exc,
                )

        # ── the version-parity gate (the request-level skew refusal) ──
        gate = VersionParityGate(
            own_version=__version__,
            main_base_url=main_base_url(config),
            install_dir=_resolve_install_dir(),
        )
        publish_parity_refresh(app_state=app.state, gate=gate, engine=engine)

        async def _refresh_parity() -> None:
            while True:
                try:
                    await asyncio.sleep(PARITY_REFRESH_INTERVAL_S)
                    # The refresh's RETURN must be PUBLISHED onto
                    # app.state.public_health — discarding it froze the
                    # served body at the boot snapshot (2026-12-20 fix).
                    await asyncio.to_thread(
                        publish_parity_refresh, app.state, gate, engine
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # pragma: no cover - defensive
                    logger.warning(
                        "[LiveViews] the version-parity refresher failed: "
                        "%s: %s",
                        type(exc).__name__,
                        exc,
                    )

        parity_task = asyncio.create_task(_refresh_parity())

        # ── the tripwire + the boot log (the role's own evidence) ──
        try:
            effective_base = live_views_service.public_base()
        except Exception:  # pragma: no cover - defensive
            effective_base = None
        log_mint_base_tripwire(
            config=config,
            effective_base=effective_base,
            effective_tier=_effective_base_tier(
                config, live_views_service, host_recorder
            ),
        )

        # ── the [STARTUP-MANIFEST] line — ONE line, at the end of the
        #    public role's startup ──
        logger.info(
            "%s",
            format_startup_manifest(
                role=ROLE_PUBLIC_SURFACE,
                services=started,
                version=__version__,
            ),
        )
        unexpected = sorted(set(started) - PUBLIC_ALLOWLIST)
        if unexpected:
            # The allowlist is a CONTRACT: a service outside it is a
            # finding, not a detail.
            logger.error(
                "[LiveViews] the public role started services outside the "
                "allowlist: %s",
                ", ".join(unexpected),
            )

        yield
    finally:
        if parity_task is not None:
            parity_task.cancel()
            try:
                await parity_task
            except (asyncio.CancelledError, Exception):  # pragma: no cover
                pass
        if engine is not None:
            try:
                engine.dispose()
            except Exception:  # pragma: no cover - teardown is best effort
                pass


def _resolve_install_dir() -> Path | None:
    """Resolve the install dir for the release-pointer check (advisory)."""
    try:
        from daemon.services.release_pointer_check import _resolve_install_dir as _resolve

        resolved = _resolve()
        return Path(resolved) if resolved is not None else None
    except Exception:  # pragma: no cover - the resolution is advisory
        return None


__all__ = [
    "BOARD_SERVICE_SHIM_ATTRIBUTE_SET",
    "BoardServiceShim",
    "PARITY_REFRESH_INTERVAL_S",
    "PublicSurfaceDeliveryUnavailable",
    "STANDALONE_POOL_SIZE",
    "SidecarEnqueueResult",
    "public_surface_lifespan",
    "publish_parity_refresh",
]

#: The shim's PUBLIC instance-attribute set — the CONTRACT
#: (:meth:`BoardServiceShim.__init__` is its single writer; the shim's
#: ``enqueue_message_job`` METHOD is part of the surface too, pinned by
#: the unit tests alongside this constant).
BOARD_SERVICE_SHIM_ATTRIBUTE_SET = frozenset(
    {"board_service", "job_queue_service"}
)
