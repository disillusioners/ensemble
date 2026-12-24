"""HTTP liveness probe for the satellite (D4, plan §2).

"Living" answers *is a live OUR-satellite process on the declared bind*, not
*is it serving* (acting on states is deferred). The predicate matches the six
documented health shapes of ``daemon/standalone_public_app.py`` (``:165-217``)
+ ``resolve_health`` (``:691-730``):

====================  ====  ===========================================
state                 HTTP  body (base keys + any documented extra)
====================  ====  ===========================================
serving /             200   status=ok, enabled=T, stale=F, serving=T
main-unreachable      200   ... + main_reachable:false
disabled              503   status=disabled, enabled=F, stale=F, serving=F,
                            + reason
degraded              503   status=degraded, enabled=T, stale=F, serving=F
stale-version         503   status=stale-version, enabled=T, stale=T,
                            serving=F
db-unreachable        503   status=db-unreachable, enabled=T, stale=F,
                            serving=F
====================  ====  ===========================================

Every shape carries the FIVE base keys ``{status, role, enabled, stale,
serving}`` and ``role == "public-surface"``. Matching is SUBSET + STATUS-TUPLE
based: the base keys must be present with the right types and the
``(status, enabled, stale, serving)`` tuple must be one of the documented
shapes. EXTRA keys are TOLERATED (an additive health field must never turn a
healthy satellite into "not living" ⇒ killed at the next start); the
documented extras keep their type checks WHEN PRESENT (``reason`` is a str for
``disabled``; ``main_reachable`` is ``False`` for the ``ok`` shape). Anything
else — a wrong application, a wrong tuple, TLS garbage, a timeout, a refused
connection — is NOT living. A wildcard bind (``0.0.0.0`` / ``::``) is probed
via loopback. This module never raises.

The MAIN-listener probes (``main_listener_live`` / ``main_listener_live_async``)
and the importable lane gate (``satellites_main_up``) live here too: the
satellites re-ensure lane asks "is the MAIN SERVING?" — a bounded connect on
the main's own bind, both loopbacks for a wildcard — NOT "is every dependency
green?" (the readiness composite flaps degraded under load).
"""

from __future__ import annotations

import asyncio
import logging
import socket
from dataclasses import dataclass
from typing import Any, Dict, Optional

__all__ = [
    "ProbeResult",
    "is_living_body",
    "probe_liveness",
    "main_listener_live",
    "main_listener_live_async",
    "satellites_main_up",
    "HEALTH_PATH",
    "LISTENER_PROBE_TIMEOUT_S",
]

HEALTH_PATH = "/views/livez"

#: The bounded connect timeout for the MAIN-listener probes (sync + async).
#: ONE constant for every signature so the bound can never drift between them.
#: 0.25 s: the lane's own read budget is 5 s, and the async twin runs on the
#: lifespan loop that serves readyz (it must never stall it).
LISTENER_PROBE_TIMEOUT_S = 0.25

_BASE_KEYS = frozenset({"status", "role", "enabled", "stale", "serving"})

#: The (status, enabled, stale, serving) tuples of the six documented shapes.
_OK_TUPLE = ("ok", True, False, True)  # serving OR main-unreachable
_DISABLED_TUPLE = ("disabled", False, False, False)
_DEGRADED_TUPLE = ("degraded", True, False, False)
_STALE_TUPLE = ("stale-version", True, True, False)
_DB_UNREACHABLE_TUPLE = ("db-unreachable", True, False, False)

_SHAPE_TUPLES = frozenset(
    {_OK_TUPLE, _DISABLED_TUPLE, _DEGRADED_TUPLE, _STALE_TUPLE, _DB_UNREACHABLE_TUPLE}
)


@dataclass(frozen=True)
class ProbeResult:
    """Outcome of one liveness probe run."""

    living: bool
    status_code: Optional[int]
    body: Optional[Dict[str, Any]]
    attempts: int
    detail: str


def is_living_body(status_code: int, body: object) -> bool:
    """True iff ``(status_code, body)`` matches ONE of the six health shapes.

    Subset + status-tuple matching: the five base keys must be PRESENT with
    the right types, ``role`` must be ``public-surface``, and the
    ``(status, enabled, stale, serving)`` tuple must be one of the documented
    shapes. EXTRA keys are tolerated (additive health fields must not turn a
    healthy satellite into "not living"); the documented extras are type
    checked when present.
    """
    if status_code not in (200, 503):
        return False
    if not isinstance(body, dict):
        return False
    if not _BASE_KEYS.issubset(body.keys()):
        return False
    if body.get("role") != "public-surface":
        return False
    if not isinstance(body.get("status"), str):
        return False
    if not isinstance(body.get("enabled"), bool):
        return False
    if not isinstance(body.get("stale"), bool):
        return False
    if not isinstance(body.get("serving"), bool):
        return False

    base = (body["status"], body["enabled"], body["stale"], body["serving"])
    if base not in _SHAPE_TUPLES:
        return False

    if base == _OK_TUPLE:
        # ``main_reachable`` is optional (the serving shape omits it) but,
        # when present, must be exactly ``False``.
        if "main_reachable" in body and body["main_reachable"] is not False:
            return False
    elif base == _DISABLED_TUPLE:
        # ``reason`` is required for the disabled shape and must be a str.
        if not isinstance(body.get("reason"), str):
            return False
    return True


def _probe_targets(host: Any) -> tuple[str, ...]:
    """The addresses to probe for a bind host.

    A wildcard bind (0.0.0.0 / :: / [::] / *) is not a connectable address:
    BOTH loopbacks are tried (a v6-only main answers on ::1, a v4-only one on
    127.0.0.1).

    ACCEPTED DIVERGENCE (N-j, 2026-12-22): the live-views main probe
    (``_probe_host``) maps a ``::`` wildcard to ``::1`` ONLY, so under
    ``bindv6only=1`` a v4-bound main false-negatives there. That is the
    live-views lane's territory and is documented here as accepted, not
    fixed: this helper (the satellites lane) tries both loopbacks, and the
    two are deliberately not unified in this lane.
    """
    text = str(host)
    if text in ("0.0.0.0", "::", "[::]", "*"):
        return ("127.0.0.1", "::1")
    return (text,)


def main_listener_live(
    bind_host: Optional[str] = None,
    bind_port: Optional[int | str] = None,
    timeout_s: float = LISTENER_PROBE_TIMEOUT_S,
) -> bool:
    """True iff a listener accepts a TCP connection on ``host:port``.

    The satellites re-ensure lane asks "is the MAIN SERVING?", NOT "is every
    dependency green?" — the readiness composite flaps degraded (the
    checkpoint-saver pool probe, ``pool_busy`` and the DB ``SELECT 1`` probe
    all time out under load) and a degraded composite stood the lane down for
    hours while the main was live: the monitor logged "the main is not up"
    and never once acted, so a stale satellite was never replaced.

    A bounded TCP connect is the cheap, honest signal — the main's own socket
    accepting a connection. A wildcard bind is not a connectable address — the
    loopbacks are probed instead (both, so a v4-only or v6-only main is
    found).

    Never raises: a probe failure is "not live", never an exception out of the
    monitor tick. The ASYNC twin (:func:`main_listener_live_async`) is what
    the daemon's own lane uses (a blocking connect would stall the lifespan
    loop that serves readyz).

    TEST-ONLY (2026-12-23): this SYNCHRONOUS probe has NO production caller —
    production uses the async twin exclusively (the re-ensure tick runs on the
    lifespan loop that serves readyz, where a blocking connect would stall
    it). It is kept for the unit pins and the mutation legs.
    """
    import socket

    if not bind_host or not bind_port:
        return False
    try:
        port_int = int(bind_port)
    except (TypeError, ValueError):
        return False
    if port_int <= 0 or port_int > 65535:
        return False
    for target in _probe_targets(bind_host):
        try:
            with socket.create_connection((target, port_int), timeout=timeout_s):
                return True
        except OSError:
            continue
    return False


async def satellites_main_up(
    *,
    composite: Any = None,
    main_host: Any = None,
    main_port: Any = None,
) -> bool:
    """The satellites lane's "the main is up" gate — importable and ASYNC.

    The boot epoch must be set AND the main must be SERVING. The readiness
    composite is ONE of the two proofs — it flaps degraded under load (the
    live incident: 15 stand-downs while the main was live and serving) — and
    the other is the main's own listener accepting a connection. The probe is
    the async twin: the tick runs on the lifespan loop that serves readyz, so
    a blocking connect would stall it on every tick.

    Never raises: any failure (an import, a read, a connect) is "not up".
    This function lives HERE (not in the api lifespan closure) so the gate is
    importable and pinnable — the closure-only gate of the previous round was
    dead in production (C1, 2026-12-22).
    """
    try:
        from daemon.services.boot_epoch import get_boot_epoch

        if get_boot_epoch() is None:
            return False
    except Exception:  # noqa: BLE001 — never act on a guess
        return False
    if bool(getattr(composite, "ready", False)):
        return True
    return await main_listener_live_async(main_host, main_port)


async def main_listener_live_async(
    bind_host: Optional[str] = None,
    bind_port: Optional[int | str] = None,
    timeout_s: float = LISTENER_PROBE_TIMEOUT_S,
) -> bool:
    """The ASYNC twin of :func:`main_listener_live` — a NON-BLOCKING connect.

    The re-ensure lane's tick runs on the daemon's lifespan loop (the same
    loop that serves readyz): a BLOCKING connect inside it stalls that loop
    for up to the timeout on every tick while the readiness composite is not
    green (the flapping case the live incident showed). Never raises: a
    probe failure is "not live".
    """
    import asyncio

    if not bind_host or not bind_port:
        return False
    try:
        port_int = int(bind_port)
    except (TypeError, ValueError):
        return False
    if port_int <= 0 or port_int > 65535:
        return False
    for target in _probe_targets(bind_host):
        writer = None
        try:
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(target, port_int), timeout=timeout_s
            )
        except (OSError, asyncio.TimeoutError):
            continue
        finally:
            if writer is not None:
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:  # noqa: BLE001 — best effort
                    logging.getLogger(__name__).debug(
                        "probe: the listener close raised", exc_info=True
                    )
        return True
    return False


def _probe_host(bind_host: str) -> tuple[str, str]:
    """Return ``(connect_host, url_host)``; wildcard binds probe loopback."""
    h = (bind_host or "").strip()
    if h in ("", "0.0.0.0"):
        return "127.0.0.1", "127.0.0.1"
    if h in ("::", "0:0:0:0:0:0:0:0"):
        return "::1", "[::1]"
    if ":" in h:  # an explicit IPv6 literal — bracket it for the URL
        return h, f"[{h}]"
    return h, h


def _build_url(bind_host: str, bind_port: int, path: str) -> str:
    """Build the probe URL. Raises ``TypeError``/``ValueError`` on a port
    that is not an integer or outside ``1..65535`` — the caller guards the
    call (this module never raises across its public surface)."""
    _connect_host, url_host = _probe_host(bind_host)
    if not path.startswith("/"):
        path = "/" + path
    port_int = int(bind_port)
    if not (1 <= port_int <= 65535):
        raise ValueError(f"bind_port {bind_port!r} outside 1..65535")
    return f"http://{url_host}:{port_int}{path}"


async def probe_liveness(
    bind_host: str,
    bind_port: int,
    *,
    path: str = HEALTH_PATH,
    timeout_s: float = 2.0,
    attempts: int = 3,
    gap_s: float = 1.0,
    transport: Any = None,
) -> ProbeResult:
    """Probe ``bind_host:bind_port`` ``path`` up to ``attempts`` times.

    Tests may inject ``transport`` (an ``httpx`` transport, e.g.
    ``httpx.MockTransport``) to stay hermetic without binding a socket. Never
    raises: any exception becomes a non-living :class:`ProbeResult`.
    """
    # M7: the port coercion/validation runs INSIDE a guard — a bad bind_port
    # must not escape as a raw exception; it is a plain not-living result.
    try:
        url = _build_url(bind_host, bind_port, path)
    except (TypeError, ValueError) as exc:
        return ProbeResult(
            living=False,
            status_code=None,
            body=None,
            attempts=0,
            detail=f"bad bind_port {bind_port!r}: {type(exc).__name__}: {exc}",
        )
    last = ProbeResult(
        living=False,
        status_code=None,
        body=None,
        attempts=0,
        detail=f"no attempt completed (url={url})",
    )
    attempts = max(1, int(attempts))
    try:
        import httpx  # local import: keep module import cheap / never fatal
    except Exception as exc:  # pragma: no cover - httpx is a hard dependency
        return ProbeResult(
            living=False,
            status_code=None,
            body=None,
            attempts=0,
            detail=f"httpx unavailable: {exc}",
        )

    client_kwargs: Dict[str, Any] = {"timeout": httpx.Timeout(timeout_s)}
    # S1: NEVER honour ambient proxy variables (``HTTP_PROXY``/``ALL_PROXY``…).
    # An ambient proxy could route the probe through a proxy and turn a
    # HEALTHY satellite into "not living" — the kill path. The probe talks
    # directly to the declared bind, always.
    client_kwargs["trust_env"] = False
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            for attempt in range(1, attempts + 1):
                try:
                    response = await client.get(url)
                except Exception as exc:  # refused / timeout / TLS garbage
                    last = ProbeResult(
                        living=False,
                        status_code=None,
                        body=None,
                        attempts=attempt,
                        detail=f"attempt {attempt}: {type(exc).__name__}: {exc}",
                    )
                    if attempt < attempts and gap_s > 0:
                        await asyncio.sleep(gap_s)
                    continue

                body: Any
                try:
                    body = response.json()
                except Exception:
                    body = None
                living = is_living_body(response.status_code, body)
                last = ProbeResult(
                    living=living,
                    status_code=response.status_code,
                    body=body if isinstance(body, dict) else None,
                    attempts=attempt,
                    detail=(
                        f"attempt {attempt}: status={response.status_code} "
                        f"{'living' if living else 'not-living'}"
                    ),
                )
                if living:
                    return last
                if attempt < attempts and gap_s > 0:
                    await asyncio.sleep(gap_s)
    except Exception as exc:  # pragma: no cover - defensive: never raise
        return ProbeResult(
            living=False,
            status_code=None,
            body=None,
            attempts=last.attempts,
            detail=f"probe error: {type(exc).__name__}: {exc}",
        )
    return last
