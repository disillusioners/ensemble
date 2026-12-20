"""The SLIM APP FACTORY for the standalone public surface (ENSEMBLE-53).

A SEPARATE factory — it NEVER calls ``create_app()``. The main's
``create_app()`` registers the SPA catch-all, ``/api/info``, the
app-wide ``CORSMiddleware``, the ``/docs`` + ``/redoc`` public tags and
the whole ``api_router``; a flag cannot un-register a mounted router,
so only a separate factory can produce an app whose ROUTE TABLE is the
public half.

⇒ THE MIDDLEWARE STACK IS EXPLICIT AND MINIMAL: the host-capture
middleware (the URL resolver's tier-2 feeder) and the trusted-front
scheme middleware. **NO** ``CORSMiddleware``, **NO** auth middleware,
**NO** SPA catch-all, **NO** response compression, **NO**
``api_router``, **NO** ``/docs`` / ``/redoc`` / ``/openapi.json``,
**NO** ``/api/info``, **NO** ``/livez`` / ``/readyz``, **NO**
``/vscode``. The foreign-origin deny posture is STRUCTURAL: there is no
CORS stack, so no CORS header can ever be emitted (the stray
``access-control-allow-credentials: true`` stamp of the main's stack
simply does not exist here).

THE ROUTE SET IS AN ALLOW-LIST OF RESOLVED PATH PREFIXES — never a
denylist: a route added to the live-views router later is EXCLUDED BY
DEFAULT until it is explicitly enumerated. The routers are built with
their existing ``build_router()`` functions and their route lists are
FILTERED BEFORE ``include_router`` — ``daemon/routers/live_views.py``
is fix-lane-owned and is NOT edited.

THE HEALTH ROUTE IS THE STANDALONE'S OWN, at the MAIN'S PATH
(``/views/livez``), with the ``roots`` FIELD DROPPED (the
enumeration-oracle correction) and the body reduced to the five base
keys. Its states are the plan's table, verbatim, key for key.

STATIC IMPORT BAN (AC13): this module must never import ``daemon.api``
or ``daemon.manager`` — ``daemon/api.py`` ends with a module-level
``app = create_app()`` (twice), so importing it would build the FULL
main app inside the public process.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from daemon.middleware.host_capture import HostCaptureMiddleware
from daemon.routers.live_view_interactive import (
    build_router as build_interactive_router,
)
from daemon.routers.live_views import build_router as build_live_views_router
from daemon.services.standalone_mode import (
    MintBaseObservation,
    evaluate_mint_base,
    resolve_standalone_mode,
    resolve_trusted_scheme,
)

logger = logging.getLogger(__name__)

# ── the served set (an ALLOW-LIST of resolved path prefixes) ───────────

#: The PUBLIC half of the live-views router (RESOLVED paths — the
#: router's prefix is baked in at DECORATION time, so ``route.path`` is
#: already the full path). The private half — ``/views/assets/...`` and
#: ``/views/{root_name}/{rel_path:path}`` — is NOT in the list and is
#: therefore dropped by the filter.
PUBLIC_LIVE_VIEWS_PATHS: tuple[str, ...] = (
    "/views/public/assets/mermaid/mermaid.min.js",
    "/views/public/board/index.html",
    "/views/public/{root_name}/{rel_path:path}",
)

#: The interactive router is ENTIRELY public-prefixed, so the same
#: allow-list covers it (a no-op today, structurally future-proof).
#:
#: The two READ-ONLY published-content routes (the detail document and
#: the materialized embed) are enumerated here too: the allow-list
#: must mirror the MAIN's public route set byte-for-byte (the drift
#: detector in ``tests/unit/test_standalone_public_role.py``), and a
#: route that is missing here 404s in the standalone deployment.
PUBLIC_INTERACTIVE_PATHS: tuple[str, ...] = (
    "/views/public/interactive/{view_id}/state",
    "/views/public/interactive/{view_id}/answer",
    "/views/public/interactive/{view_id}/commit",
    "/views/public/interactive/{view_id}/notify",
    "/views/public/interactive/{view_id}/detail/{ordinal}",
    "/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}",
)

#: Every path the standalone may serve, as ONE allow-list.
PUBLIC_ALLOWED_PATHS: frozenset[str] = frozenset(
    PUBLIC_LIVE_VIEWS_PATHS + PUBLIC_INTERACTIVE_PATHS
)

# ── the started-set allowlist (the manifest's contract) ───────────────

#: THE SERVICES THE PUBLIC ROLE STARTS. The ``[STARTUP-MANIFEST]`` line
#: names exactly these (sorted); a service added to the MAIN's lifespan
#: tomorrow cannot leak in here, because this lifespan is a separate
#: function in a separate file.
PUBLIC_ALLOWLIST: frozenset[str] = frozenset(
    {
        "board_service",
        "host_recorder",
        "job_queue_service",
        "live_view_interactive_service",
        "live_views_service",
        "tmp_image_store",
        "verify_rate_limiter",
        "view_passcode_cipher",
        "view_passcode_service",
    }
)

#: The claim surfaces the public role must NEVER start. The allowlist
#: contains none of them (the enqueue-only queue service has no claimer
#: in the process at all — the claim path lives in the MAIN).
CLAIM_SURFACE: frozenset[str] = frozenset(
    {
        "worker_pool",
        "job_queue_mgmt_service",
        "job_processor",
        "instance_manager",
        "upgrade_journal_sweep",
        "metrics_listener",
        "code_server",
        "source_adapters",
        "message_recovery",
        "boot_epoch_capture",
        "llm_client",
        "dispatch_event_bus",
    }
)

#: The health route's path — THE MAIN'S PATH. The route is not new;
#: the BODY is. It sits OUTSIDE the ``/views/public`` prefix, so the
#: edge's ``PathPrefix /views/public`` never forwards it (the health
#: probe is a DIRECT LAN probe).
HEALTH_PATH = "/views/livez"

#: The role this app speaks for.
#:
#: **THERE IS NO CONSTANT ROLE HERE — AND THAT IS THE POINT.** The role
#: marker is PER-PROCESS: the ENV tier is the only tier that is honoured
#: (the install ``config.yaml`` is SHARED by the main and the standalone,
#: so a yaml role can never tell the two apart — and the yaml block is
#: applied as pydantic INIT KWARGS, which beat env, so honouring the
#: yaml tier here would let ONE yaml line make the MAIN's app claim the
#: public role).
#:
#: ⇒ THE BOOT LINE REPORTS THE RESOLVER'S VERDICT for this process
#: (:func:`daemon.services.standalone_mode.resolve_standalone_mode`), and
#: a process that resolves NEUTRAL says so — it never prints
#: "public-surface". A constant could only ever name the public role,
#: which is the defect this replaced.
ROLE_NEUTRAL_LABEL = "neutral"


# ── the health bodies (the plan's table, VERBATIM) ────────────────────

#: EVERY state carries the five base keys — ``status``, ``role``,
#: ``enabled``, ``stale``, ``serving`` — and EXACTLY TWO states carry
#: ONE extra key each: ``reason`` (disabled) and ``main_reachable``
#: (main-unreachable). NOTHING else: no version, no base, no tier, no
#: root names, and NO ``roots`` (the enumeration oracle).
_HEALTH_SERVING: dict[str, Any] = {
    "status": "ok",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": True,
}
_HEALTH_DISABLED: dict[str, Any] = {
    "status": "disabled",
    "reason": "live_views.enabled=false",
    "role": "public-surface",
    "enabled": False,
    "stale": False,
    "serving": False,
}
_HEALTH_DEGRADED: dict[str, Any] = {
    "status": "degraded",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": False,
}
_HEALTH_STALE: dict[str, Any] = {
    "status": "stale-version",
    "role": "public-surface",
    "enabled": True,
    "stale": True,
    "serving": False,
}
_HEALTH_MAIN_UNREACHABLE: dict[str, Any] = {
    "status": "ok",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": True,
    "main_reachable": False,
}
_HEALTH_DB_UNREACHABLE: dict[str, Any] = {
    "status": "db-unreachable",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": False,
}


def format_startup_manifest(
    *, role: str, services: Iterable[str], version: str
) -> str:
    """The ``[STARTUP-MANIFEST]`` line — ONE line, sorted services.

    The line is the OBSERVABLE half of the "starts none of them" proof
    (the structural half is the separate lifespan function; the tested
    half is the started-set assertion). It carries NO secret — no key,
    no credential, no DSN.
    """
    names = ",".join(sorted(str(name) for name in services))
    return f"[STARTUP-MANIFEST] role={role} services=[{names}] version={version}"


# ── the trusted-front scheme middleware ───────────────────────────────


class TrustedFrontSchemeMiddleware:
    """Normalise the forwarded-scheme inputs when a front is DECLARED.

    THE HOUSE PATTERN (the "C-2c" chain of
    ``daemon/middleware/auth.py::_effective_request_scheme``): trust
    ``X-Forwarded-Proto`` ONLY when an operator-declared front exists;
    otherwise a client-supplied XFP is UNTRUSTED.

    THE ABSENT ANCHOR IS NEUTRAL, NOT STRICTER. With
    ``anchor_declared`` false (the default — ``live_views.trusted_front``
    absent) the middleware is a PASS-THROUGH: the request is not
    touched at all, so the forwarded-scheme chain behaves EXACTLY as it
    does today (the blind read) and the standalone's cookie semantics
    stay byte-identical to the main's on the day of the cut.

    WHEN THE ANCHOR IS DECLARED, the middleware removes the
    client-supplied ``x-forwarded-proto`` from the ASGI scope headers
    and sets ``scope["scheme"]`` to the trusted scheme, so the shared
    router's ``_is_https_request`` (which lives in a fix-lane-owned
    file and is NOT edited) finds no XFP header and falls back to
    ``request.url.scheme`` — the C-2c posture, achieved without
    touching that file. The trusted scheme is ALSO written into the
    host recorder (last-write-wins), so the URL resolver's tier-2 base
    carries the trusted scheme rather than the client's claim.

    ORDERING (load-bearing): this middleware must run AFTER the
    host-capture middleware, because the recorder is last-write-wins —
    the trusted scheme has to be the last value written.
    """

    def __init__(
        self,
        app: Any,
        *,
        anchor_declared: bool,
        declared_front: str | None,
    ) -> None:
        self.app = app
        self._anchor_declared = bool(anchor_declared)
        self._declared_front = declared_front

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not self._anchor_declared:
            # NEUTRAL: the request is not touched at all.
            await self.app(scope, receive, send)
            return
        headers = list(scope.get("headers") or [])
        host: str | None = None
        forwarded_proto: str | None = None
        for raw_key, raw_value in headers:
            try:
                key = raw_key.decode("latin-1").lower()
            except (UnicodeDecodeError, AttributeError):
                continue
            if key == "host":
                try:
                    host = raw_value.decode("latin-1")
                except (UnicodeDecodeError, AttributeError):
                    host = None
            elif key == "x-forwarded-proto":
                try:
                    forwarded_proto = raw_value.decode("latin-1")
                except (UnicodeDecodeError, AttributeError):
                    forwarded_proto = None
        decision = resolve_trusted_scheme(
            anchor_declared=self._anchor_declared,
            declared_front=self._declared_front,
            scope_scheme=scope.get("scheme"),
            forwarded_proto=forwarded_proto,
        )
        if decision.enabled:
            scope["headers"] = [
                (key, value)
                for (key, value) in headers
                if key.lower() != b"x-forwarded-proto"
            ]
            scope["scheme"] = decision.trusted_scheme
            recorder = self._recorder(scope)
            if recorder is not None and host:
                try:
                    recorder.record(host, decision.trusted_scheme)
                except Exception:  # pragma: no cover - a recorder must never
                    # break the request path (the recorder's own contract).
                    pass
        await self.app(scope, receive, send)

    @staticmethod
    def _recorder(scope: Any) -> Any:
        app_ref = scope.get("app")
        if app_ref is None:
            return None
        return getattr(app_ref.state, "host_recorder", None)


# ── the version-parity gate ───────────────────────────────────────────


@dataclass
class PublicHealthState:
    """The cached probe state the health route reads.

    Attributes:
        db_reachable: Whether the standalone's own DB handle answered.
        main_reachable: Whether the MAIN's ``/livez`` answered.
        stale: Whether the standalone's version disagrees with the
            main's (or the release pointer drifted).
        main_version: The version the main reported (operator-facing
            detail — it is NOT in the anonymous health body).
        checked_at: The epoch of the last refresh.
    """

    db_reachable: bool | None = None
    main_reachable: bool | None = None
    stale: bool = False
    main_version: str | None = None
    checked_at: float | None = None


class VersionParityGate:
    """The version-parity gate (the standalone vs the main).

    Compares the own ``__version__`` with the MAIN's ``/livez`` version
    and runs the release-pointer (inode-vs-pointer) check. A MISMATCH
    ⇒ the health route answers 503 ``stale-version`` AT THE REQUEST
    LEVEL — the process STAYS ALIVE (never exits), and the log is
    LOUD. The main being unreachable ⇒ keep serving (the health body
    carries ``main_reachable: false``); a DB failure ⇒ 503
    ``db-unreachable``.

    THE SKEW IS STICKY: a mismatch observed on a REACHABLE tick keeps
    the gate stale across later UNREACHABLE ticks — an unreachable main
    cannot mask a persistent skew (without the stickiness, 503
    ``stale-version`` silently flips to 200 ``ok`` the moment the main
    goes down). The comparison is recomputed on EVERY reachable tick,
    so a later parity CLEARS the stickiness; booting with the main
    unreachable and no skew ever observed is NOT stale (today's 200
    ``main-unreachable`` shape).

    The probe runs OFF the event loop (the caller uses
    ``asyncio.to_thread``), and the health route reads the CACHED
    state ⇒ the probe is O(1) per request.
    """

    def __init__(
        self,
        *,
        own_version: str,
        main_base_url: str | None = None,
        install_dir: Path | str | None = None,
        timeout_s: float = 2.0,
    ) -> None:
        self.own_version = own_version
        self.main_base_url = main_base_url
        self.install_dir = install_dir
        self.timeout_s = timeout_s
        self.state = PublicHealthState()
        # The sticky-skew memory: the last version the main REPORTED and
        # whether it disagreed with ours. Set only on a REACHABLE tick,
        # so an unreachable tick can neither set nor clear the skew.
        self.last_main_version: str | None = None
        self.skew_observed: bool = False

    # ── the probes ──

    def probe_main(self) -> tuple[bool, str | None]:
        """Probe the main's ``/livez``. Returns (reachable, version)."""
        if not self.main_base_url:
            return False, None
        url = f"{self.main_base_url.rstrip('/')}/livez"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout_s) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            version = payload.get("version")
            return True, (str(version) if version else None)
        except (urllib.error.URLError, OSError, ValueError, TimeoutError):
            return False, None
        except Exception:  # pragma: no cover - a probe must never raise
            return False, None

    def probe_db(self, engine: Any) -> bool:
        """Probe the standalone's own DB handle. Never raises."""
        if engine is None:
            return True
        try:
            from sqlalchemy import text

            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def probe_pointer(self) -> bool:
        """The inode-vs-pointer check. Returns True when it is STALE.

        A fresh install / a dev boot resolves no install dir ⇒ the check
        reports "nothing-to-check" ⇒ NOT stale (the version comparison
        against the main is the primary signal there).
        """
        try:
            from daemon.services.release_pointer_check import (
                check_release_pointer,
            )

            result = check_release_pointer(self.install_dir)
        except Exception:  # pragma: no cover - the check is advisory
            return False
        journal_current = result.get("journal_current")
        if not journal_current:
            return False
        if result.get("alias_matches_journal") or result.get("top_matches_journal"):
            return False
        return True

    # ── the refresh ──

    def refresh(self, engine: Any = None) -> PublicHealthState:
        """Refresh the cached state. NEVER raises."""
        try:
            main_reachable, main_version = self.probe_main()
            db_reachable = self.probe_db(engine)
            pointer_stale = self.probe_pointer()
            # The skew is STICKY (see the class docstring): only a
            # REACHABLE tick reporting a version can set or CLEAR it —
            # an unreachable tick keeps whatever was last observed, so a
            # persistent skew is never masked by the main going down.
            if main_reachable and main_version:
                self.last_main_version = main_version
                self.skew_observed = main_version != self.own_version
            version_stale = bool(self.skew_observed)
            state = PublicHealthState(
                db_reachable=db_reachable,
                main_reachable=main_reachable,
                stale=bool(version_stale or pointer_stale),
                main_version=main_version or self.last_main_version,
                checked_at=time.time(),
            )
        except Exception as exc:  # pragma: no cover - the gate never raises
            logger.warning(
                "[LiveViews] version-parity refresh failed (keeping the "
                "last state): %s: %s",
                type(exc).__name__,
                exc,
            )
            return self.state
        self.state = state
        if state.stale:
            logger.warning(
                "[LiveViews] VERSION PARITY: this process is v%s but the "
                "main last reported v%s (pointer_stale included) — the "
                "public surface answers 503 stale-version at the REQUEST "
                "level; the process stays alive.",
                self.own_version,
                state.main_version or "unknown",
            )
        return state


# ── the tripwire call site ────────────────────────────────────────────


def log_mint_base_tripwire(
    *,
    config: Any,
    effective_base: Any = None,
    effective_tier: Any = None,
) -> MintBaseObservation:
    """THE TRIPWIRE CALL SITE — LOUD, NON-BLOCKING, NEVER RAISES.

    Reads the RUNTIME values (the running config object and the
    auth-chain tier-2 fallback), never the install-root file: a
    tripwire that read the file would read the NEW value and call the
    flip applied while the running daemon still holds the OLD one.
    """
    live_views = getattr(config, "live_views", None)
    auth = getattr(config, "auth", None)
    observation = evaluate_mint_base(
        configured_base=getattr(live_views, "external_base_url", None),
        effective_base=effective_base,
        effective_tier=effective_tier,
        runtime_fallback_base=getattr(
            auth, "live_view_external_base_url_fallback", None
        ),
        auth_enabled=bool(getattr(auth, "enabled", False)),
    )
    if observation.level == "warning":
        logger.warning("[LiveViews] %s", observation.message)
    else:
        logger.info("[LiveViews] %s", observation.message)
    return observation


# ── the slim factory ──────────────────────────────────────────────────


def _filter_router(router: Any, allowed: frozenset[str]) -> Any:
    """Keep ONLY the routes whose RESOLVED path is in the allow-list.

    An ALLOW-list, never a denylist: a route added to the router later
    is EXCLUDED BY DEFAULT. The filter runs BEFORE
    ``include_router``, so the pre-filtered list is exactly what gets
    included.
    """
    router.routes = [
        route for route in router.routes if getattr(route, "path", None) in allowed
    ]
    return router


def main_base_url(config: Any) -> str | None:
    """The MAIN's base URL for the version probe (or None)."""
    daemon_cfg = getattr(config, "daemon", None)
    host = getattr(daemon_cfg, "host", None)
    port = getattr(daemon_cfg, "port", None)
    if not host or not port:
        return None
    # A wildcard bind is not a connectable address — probe the loopback.
    if host in ("0.0.0.0", "::", "[::]", "*"):
        host = "127.0.0.1"
    return f"http://{host}:{port}"


def _standalone_bind(config: Any) -> tuple[str | None, int | None]:
    """The standalone's OWN bind (its own keys, else the daemon's)."""
    live_views = getattr(config, "live_views", None)
    daemon_cfg = getattr(config, "daemon", None)
    host = getattr(live_views, "standalone_bind_host", None) or getattr(
        daemon_cfg, "host", None
    )
    port = getattr(live_views, "standalone_bind_port", None) or getattr(
        daemon_cfg, "port", None
    )
    return host, port


def create_public_surface_app(
    config: Any,
    *,
    data_dir: Path | str | None = None,
) -> FastAPI:
    """Build the standalone's public-surface app. NEVER calls ``create_app()``.

    Args:
        config: The daemon ``Config`` (already loaded and merged).
        data_dir: Optional override for the runtime data dir; the
            lifespan derives the house default when it is absent.
    """
    from daemon import __version__

    # The lifespan is imported INSIDE the factory: the lifespan module
    # imports THIS module (for the allowlist + the manifest formatter),
    # so a module-level import here would be a cycle.
    from daemon.standalone_public_lifespan import public_surface_lifespan

    app = FastAPI(
        title="Ensemble Public Live-Views Surface",
        version=__version__,
        lifespan=public_surface_lifespan,
        # NO /docs, NO /redoc, NO /openapi.json — the standalone is
        # about to be internet-reachable and a schema dump is a
        # disclosure surface.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.config = config
    app.state.data_dir = Path(data_dir) if data_dir is not None else None
    app.state.public_health = PublicHealthState()
    # P2 role gate (qna-angular-spa Phase 3): the qa-app anonymous
    # asset exemption is evaluated only for an app that IDENTIFIES as
    # the public surface. ``config.yaml`` is shared with the main app,
    # so without this flag one operator-declared conforming ``qa-app``
    # entry would hand the MAIN app the same anonymous lane. Set HERE,
    # in the sidecar factory ONLY — the main app never sets it, so the
    # exemption is structurally impossible there.
    app.state.public_surface_role = True

    # ── the middleware stack (EXPLICIT AND MINIMAL) ──
    # Registration order is REVERSED execution order: the LAST added
    # middleware is the OUTERMONE. The host-capture middleware must see
    # the request FIRST (it records the inbound Host), and the
    # trusted-front middleware must run AFTER it (the host recorder is
    # last-write-wins, and the trusted scheme has to be the last value
    # written).
    live_views_cfg = getattr(config, "live_views", None)
    app.add_middleware(
        TrustedFrontSchemeMiddleware,
        anchor_declared=bool(getattr(live_views_cfg, "trusted_front", False)),
        declared_front=getattr(live_views_cfg, "external_base_url", None),
    )
    app.add_middleware(HostCaptureMiddleware)

    # ── the served set ──
    # ``live_views.enabled=false`` mounts NOTHING of the ``/views``
    # family (the health route below still answers 503 ``disabled``).
    if bool(getattr(live_views_cfg, "enabled", True)):
        # The interactive router FIRST — the main's order is load-bearing
        # (the live-views router's public catch-all would otherwise
        # steal ``/views/public/interactive/<view_id>/state``).
        interactive = _filter_router(
            build_interactive_router(), frozenset(PUBLIC_INTERACTIVE_PATHS)
        )
        app.include_router(interactive)
        public_views = _filter_router(
            build_live_views_router(), frozenset(PUBLIC_LIVE_VIEWS_PATHS)
        )
        app.include_router(public_views)

    # ── the health route (the standalone's OWN, at the main's path) ──
    @app.get(HEALTH_PATH, include_in_schema=False)
    async def live_views_livez(request: Request) -> Response:
        """Subsystem liveness — the standalone's own, reduced body.

        Reachable WITHOUT the passcode (it is how an operator learns
        that 9850 is bound and whether it is serving) and OUTSIDE the
        ``/views/public`` prefix (the edge never forwards it; the probe
        is a direct LAN probe).
        """
        status_code, body = resolve_health(request.app.state, config)
        return JSONResponse(status_code=status_code, content=body)

    # Public-tag the health route for the same reason the main's is
    # tagged: the probe must reach it without a credential. (The
    # standalone registers no auth middleware, so the tag is inert here
    # — it keeps the route's classification identical to the main's.)
    try:
        from daemon.auth.route_meta import tag_routes_by_path

        tag_routes_by_path(app, exact_path=HEALTH_PATH)
    except Exception:  # pragma: no cover - the tag is cosmetic here
        logger.debug(
            "[LiveViews] the health route's public tag could not be "
            "applied (inert on this app)",
            exc_info=True,
        )

    # ── the role's boot log — THE EVIDENCE OF RECORD (never the file) ──
    # The standalone's counterpart of the main's role-aware boot line.
    #
    # THE RESOLVED ROLE AND ITS SOURCE TIER — NEVER A CONSTANT. The role
    # marker is resolved HERE, from this process's own environment (the
    # ENV tier is the only tier that is honoured) plus the merged
    # config's yaml tier (which is IGNORED for the role and reported
    # under its own token). A process that resolves NEUTRAL prints
    # ``role=neutral`` — it never claims the public role.
    #
    # TWO TIERS, TWO TOKENS: ``role_source=`` is the ROLE's tier (env |
    # none — the ROLE's provenance label has EXACTLY TWO values and NEVER
    # reads "yaml": the yaml cannot select the role, and the refusal of a
    # yaml value is reported by the LOUD line, not by this label).
    # ``source=role-overlay`` is the BASE URL's tier (yaml | env |
    # default) — a DIFFERENT key's tier, kept under its own token so the
    # two can never be confused (the plan owner's phase-b B6 row).
    _mode = resolve_standalone_mode(
        yaml_role=getattr(live_views_cfg, "standalone_role_yaml", None)
            if live_views_cfg is not None else None
    )
    bind_host, bind_port = _standalone_bind(config)
    logger.info(
        "[LiveViews] role=%s role_source=%s external_base_url=%s "
        "source=role-overlay bind=%s:%s",
        _mode.role or ROLE_NEUTRAL_LABEL,
        _mode.source,
        getattr(live_views_cfg, "external_base_url", None) or "unset",
        bind_host,
        bind_port,
    )

    return app


def resolve_health(app_state: Any, config: Any) -> tuple[int, dict[str, Any]]:
    """Resolve the health state and its body. NEVER raises.

    THE STATE PRECEDENCE (documented here because the plan's table
    lists the states but not their order):

    1. ``disabled`` — the subsystem is off (503).
    2. ``db-unreachable`` — the standalone's own DB handle failed (503).
    3. ``degraded`` — the substrate is absent (the passcode cipher /
       service, or the live-views service itself) (503).
    4. ``stale-version`` — the version disagrees with the main's (503).
    5. ``main-unreachable`` — the main did not answer, but the
       standalone holds its own DB handle (200 + ``main_reachable:
       false``).
    6. ``serving`` (200).
    """
    live_views_cfg = getattr(config, "live_views", None)
    try:
        if not bool(getattr(live_views_cfg, "enabled", True)):
            return 503, dict(_HEALTH_DISABLED)
        health = getattr(app_state, "public_health", None)
        if health is not None and health.db_reachable is False:
            return 503, dict(_HEALTH_DB_UNREACHABLE)
        if (
            getattr(app_state, "live_views_service", None) is None
            or getattr(app_state, "view_passcode_service", None) is None
        ):
            return 503, dict(_HEALTH_DEGRADED)
        if health is not None and health.stale:
            return 503, dict(_HEALTH_STALE)
        if health is not None and health.main_reachable is False:
            return 200, dict(_HEALTH_MAIN_UNREACHABLE)
        return 200, dict(_HEALTH_SERVING)
    except Exception:  # pragma: no cover - a health route must never 500
        logger.warning(
            "[LiveViews] the health state could not be resolved; "
            "reporting degraded",
            exc_info=True,
        )
        return 503, dict(_HEALTH_DEGRADED)


__all__ = [
    "CLAIM_SURFACE",
    "HEALTH_PATH",
    "PUBLIC_ALLOWED_PATHS",
    "PUBLIC_ALLOWLIST",
    "PUBLIC_INTERACTIVE_PATHS",
    "PUBLIC_LIVE_VIEWS_PATHS",
    "PublicHealthState",
    "ROLE_NEUTRAL_LABEL",
    "TrustedFrontSchemeMiddleware",
    "VersionParityGate",
    "create_public_surface_app",
    "format_startup_manifest",
    "log_mint_base_tripwire",
    "resolve_health",
]
