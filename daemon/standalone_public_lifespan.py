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
from pathlib import Path
from typing import Any, AsyncIterator

from daemon.services.standalone_mode import ROLE_PUBLIC_SURFACE
from daemon.standalone_public_app import (
    PUBLIC_ALLOWLIST,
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


class BoardServiceShim:
    """The ``app.state.manager`` shim — it carries ONLY ``.board_service``.

    The board page's ONLY manager use is
    ``daemon/routers/live_views.py``'s ``getattr(app.state.manager,
    None)`` → ``getattr(manager, "board_service", None)``, and a missing
    manager degrades to "unavailable" (never a 500). The shim satisfies
    that defensive contract WITHOUT exposing the agent plane: it has no
    ``instance_manager`` and its attribute set is exactly
    ``{"board_service"}``.
    """

    def __init__(self, board_service: Any) -> None:
        self.board_service = board_service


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
    """
    from daemon.repositories import create_job_repository
    from daemon.repositories.job_queue.lock_repository import LockRepository
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from daemon.services.job_lock_manager import JobLockManager
    from daemon.services.job_queue_service import JobQueueService

    job_repository = create_job_repository(engine=engine, create_tables=True)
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
    return service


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

                interactive_service = LiveViewInteractiveService(engine=engine)
                app.state.live_view_interactive_service = interactive_service
                started.append("live_view_interactive_service")
            except Exception as exc:
                logger.warning(
                    "[LiveViews] interactive write-path service NOT wired "
                    "(the interactive lane answers the uniform 404): %s: %s",
                    type(exc).__name__,
                    exc,
                )

        # ── the board service + the manager shim ──
        # The board page is one of the public routes; a permanently
        # "unavailable" board on a public surface is a broken product.
        from daemon.services.board_service import BoardService

        board_service = BoardService(engine=engine)
        app.state.manager = BoardServiceShim(board_service)
        started.append("board_service")

        # ── the enqueue-only job queue service ──
        job_queue_service = _build_enqueue_only_queue_service(engine, config)
        app.state.job_queue_service = job_queue_service
        started.append("job_queue_service")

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
        app.state.public_health = gate.refresh(engine)

        async def _refresh_parity() -> None:
            while True:
                try:
                    await asyncio.sleep(PARITY_REFRESH_INTERVAL_S)
                    await asyncio.to_thread(gate.refresh, engine)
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
    "STANDALONE_POOL_SIZE",
    "public_surface_lifespan",
]

#: The shim's attribute set — the CONTRACT (the plan's assertion).
BOARD_SERVICE_SHIM_ATTRIBUTE_SET = frozenset({"board_service"})
