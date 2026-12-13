"""The PREFIX-FIRST REFUSAL ROUTER (ENSEMBLE-53, phase A).

THE FENCE SHAPE (the ratified one — plan.md A2 + D-1/C-a): in a
FENCED MAIN the public handlers STAY MOUNTED (the live-views router is
NOT split into halves and is NOT edited — it is fix-lane-owned), and
the GUARANTEE IS MOUNT ORDER: this router is mounted FIRST, before the
interactive include, before the live-views include and before the SPA
catch-all ⇒ first-match-wins ⇒ the whole public namespace is
unreachable.

⇒ THIS MODULE SHIPS THE ROUTER. PHASE B MOUNTS IT (the mount-site edit
in ``daemon/api.py`` is phase B's file and is DEFERRED behind the fix
lane's merge). Nothing here is mounted by the standalone: the
standalone IS the public surface, so it has nothing to refuse.

TWO DECLARED PATH SHAPES. The refusal DECLARES the namespace itself
rather than relying on a loose prefix:

1. the bare ``/views/public`` — the subtree pattern does NOT match it;
2. ``/views/public/{path:path}`` — the subtree, which also covers
   ``/views/public/`` (the private catch-all
   ``/views/{root_name}/{rel_path:path}`` would match
   ``root_name="public"``, ``rel_path=""`` ⇒ the trailing-slash shape
   must be refused too).

THE REFUSAL IS ALL-METHODS — AND THAT IS A MEASURED CONSTRAINT, NOT A
STYLE CHOICE. Starlette's ``Route.matches`` skips the method check only
when ``self.methods`` is falsy (``starlette/routing.py``: ``if
self.methods and scope["method"] not in self.methods``) ⇒ a
method-scoped route returns ``Match.PARTIAL`` and the Router KEEPS
SCANNING ⇒ a GET-only refusal would let
``POST /views/public/{root_name}/{rel_path}`` (the passcode-verify /
write lane) fall through to the public POST handler.

⇒ MEASURED (starlette 0.52.1, this worktree): ``Route(path, fn,
methods=None)`` does NOT keep ``methods=None`` — for a FUNCTION
endpoint Starlette rewrites ``methods=None`` to a method-SCOPED set
(measured: ``{'GET', 'HEAD'}`` — the ``if inspect.isfunction(...)``
branch, plus the automatic HEAD sibling), so the refusal would answer
405 for every non-GET method — exactly the
failure the plan forbids. The ``methods=None`` ⇒ ``self.methods =
None`` path is reachable only for a CLASS (ASGI) endpoint. ⇒ the
endpoint below is a CLASS, and the routes are built with
``methods=None``.

⇒ AND THE ROUTES ARE PLAIN STARLETTE ROUTES, NOT FastAPI APIRoutes —
AND PHASE B MUST MOUNT THEM WITH :func:`install_fence`, NEVER WITH
``FastAPI.include_router``. THE REAL REASON IS MOUNT ORDER, NOT
LOSSINESS. MEASURED in THIS worktree (fastapi 0.133.1 + starlette
0.52.1, an in-memory ``FastAPI()`` — no DB, no network):
``include_router`` DOES copy plain ``starlette`` ``Route`` instances
(``fastapi/routing.py:1526`` — ``elif isinstance(route,
routing.Route):``), so an APIRouter carrying plain Routes is NOT
"silently dropped" (an earlier draft of this docstring claimed exactly
that; the claim was WRONG and is corrected here). The copies even keep
their all-methods semantics (``methods=None`` ⇒ ``list(methods or
[])`` ⇒ ``Route(methods=[])`` ⇒ ``Route.methods=set()``, falsy ⇒
``Match.FULL`` for every method) — but ``include_router`` APPENDS them:
in the measurement the two fence routes landed at table indexes
[9, 10], BEHIND an interactive route already registered at [8]. On the
real main the fence would land behind the live-views include AND the
SPA catch-all ⇒ first-match-wins resolves to the public handlers ⇒ the
entire fence guarantee is VOIDED — not degraded, VOIDED.
:func:`install_fence` instead FRONT-INSERTS (measured: the fence at
indexes [0, 1], every pre-existing route shifted behind). ``FastAPI``'s
own ``APIRoute`` cannot express "no method filter" either — its id
generator asserts ``route.methods`` is truthy (``fastapi/utils.py:98``).
⇒ THE PHASE-B CONTRACT: the mount site calls :func:`install_fence(app)`
— a ``phase-b-main-fence.md`` B1/B2 re-stamp is REQUIRED, because B2
says "the refusal router is included FIRST" and "include" is exactly
the operation that cannot run first.

THE 410 IS NOT THE PAGE'S. It carries its OWN headers, and NO
page-shaped CSP (no ``sandbox allow-scripts``): a page-shaped CSP on a
JSON refusal envelope would be a lie about what the body is.
"""

from __future__ import annotations

import logging
from typing import Any

from starlette.routing import Route

from daemon.auth.route_meta import AUTH_PUBLIC_ATTR, tag_routes_by_path
from daemon.services.standalone_mode import FENCE_REASON_TOKEN

logger = logging.getLogger(__name__)

#: The two DECLARED path shapes (the bare one + the subtree).
FENCE_ROUTER_PATHS: tuple[str, str] = (
    "/views/public",
    "/views/public/{path:path}",
)

#: The refusal envelope — EXACTLY these three keys, in this order.
#: The token is NOT a health-body key; here it IS the envelope's
#: ``reason_token`` (a different shape from the health body).
FENCE_REASON_BODY: bytes = (
    b'{"error":"live_views_public_surface_fenced",'
    b'"reason_token":"' + FENCE_REASON_TOKEN.encode("ascii") + b'",'
    b'"serving":false}'
)

#: The refusal's OWN headers. ``Cache-Control: no-store`` (the refusal
#: is not cacheable — a cached 410 would outlive the fence), and
#: ``X-Content-Type-Options: nosniff``.
#:
#: THERE IS DELIBERATELY NO ``Content-Security-Policy`` HERE. The
#: page-shaped CSP (``sandbox allow-scripts`` etc.) belongs to the HTML
#: pages; a JSON refusal envelope carries none, and the assertion
#: "no page-shaped CSP rides on the 410" is then trivially true.
FENCE_HEADERS: dict[str, str] = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "content-type": "application/json",
}


#: The MAXIMUM number of characters of a refused request's path that
#: reach the log line. A refusal is UNAUTHENTICATED (the fence answers
#: anonymous callers), so the line must be BOUNDED — an unbounded path
#: is an unbounded log line per request.
FENCE_LOG_MAX_CHARS = 200


def _sanitize_for_log(value: Any, limit: int = FENCE_LOG_MAX_CHARS) -> str:
    """Make an attacker-controlled string SAFE for a log line.

    THE DECODED PATH IS ATTACKER-CONTROLLED: Starlette decodes the
    percent-escapes before the ASGI scope carries them, so a request for
    ``/views/public/%0a%0dX-Injected:%20yes`` reaches the refusal with
    REAL control characters in ``scope["path"]``. A log line that carries
    them can forge journal entries (log injection), and a path of any
    length makes the line unbounded.

    ⇒ CONTROL CHARACTERS ARE ESCAPED (``\\x0a``) and the string is
    CAPPED. The same treatment covers the request METHOD, which is
    attacker-controlled too.

    Pure: no logging, no I/O, never raises.
    """
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value
    else:
        try:
            text = str(value)
        except Exception:  # pragma: no cover - a hostile __str__ must not raise
            text = "<unprintable>"
    escaped = "".join(
        character if character.isprintable() else f"\\x{ord(character):02x}"
        for character in text
    )
    if len(escaped) > limit:
        escaped = escaped[:limit] + "...(truncated)"
    return escaped or "?"


class LiveViewsFenceEndpoint:
    """The refusal endpoint — a CLASS, so Starlette keeps ``methods=None``.

    A class endpoint is an ASGI app: Starlette's ``Route`` treats a
    class as ASGI and leaves ``methods`` alone, which is what makes the
    refusal consume the namespace for EVERY method (see the module
    docstring for the measurement).
    """

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        method = _sanitize_for_log(scope.get("method") or "?", limit=32)
        path = _sanitize_for_log(scope.get("path") or "?")
        # The WARN line carries the token — the refusal is LOUD in the
        # log even though the body is a quiet, stable envelope. It is
        # ONE line per refused request, and both attacker-controlled
        # fields on it are escaped and capped.
        logger.warning(
            "[LiveViews] %s: refused %s %s (reason_token=%s)",
            "live_views_public_surface_fenced",
            method,
            path,
            FENCE_REASON_TOKEN,
        )
        body = FENCE_REASON_BODY
        headers = [
            (b"content-type", FENCE_HEADERS["content-type"].encode("ascii")),
            (b"cache-control", FENCE_HEADERS["cache-control"].encode("ascii")),
            (
                b"x-content-type-options",
                FENCE_HEADERS["x-content-type-options"].encode("ascii"),
            ),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        await send(
            {"type": "http.response.start", "status": 410, "headers": headers}
        )
        await send({"type": "http.response.body", "body": body})


def build_fence_routes() -> list[Route]:
    """Build the fence's routes (the two declared path shapes).

    ``methods=None`` — NO method filter, so the refusal consumes the
    namespace for GET, HEAD, POST, PUT, PATCH, DELETE and OPTIONS
    alike. The endpoint is a CLASS (see the module docstring): for a
    function endpoint Starlette would rewrite ``methods=None`` to
    ``["GET"]`` and the refusal would answer 405 for the other methods.
    """
    endpoint = LiveViewsFenceEndpoint()
    return [
        Route(path, endpoint, methods=None, name="live_views_public_fenced")
        for path in FENCE_ROUTER_PATHS
    ]


def install_fence(app: Any) -> list[Route]:
    """Install the fence routes at the FRONT of the app's route table.

    THE MOUNT SITE phase B calls. The ORDER is the mechanism: the
    refusal must precede the interactive include, the live-views include
    and the SPA catch-all ⇒ first-match-wins ⇒ the public namespace is
    unreachable while the handlers stay mounted behind it.

    Idempotent: installing twice would double the refusal rows, so an
    already-installed fence is detected and left alone.

    After insertion the fence routes are PUBLIC-TAGGED (plan A3:
    "Deliberately public-tagged so an anonymous client gets the 410,
    never an auth redirect") via the house mechanism
    :func:`daemon.auth.route_meta.tag_routes_by_path` — the EXACT-PATH
    form, NOT the prefix form: a prefix call would widen the app's
    public tag set to EVERY route whose template sits under
    ``/views/public`` (on the real main, the 11 already-public handler
    routes behind the fence); the exact form touches ONLY the two fence
    routes (measured against the main's route census: no route declares
    either exact fence path). Two post-insert assertions back the
    contract and raise loudly rather than install a fence that cannot
    fence: (1) the fence routes occupy the FIRST indexes of the route
    table — the order IS the mechanism; (2) the tagging landed on
    exactly the two fence routes — the public tag set must not be
    widened by a fence install.
    """
    existing = getattr(app.router, "routes", [])
    for route in existing:
        if getattr(route, "name", None) == "live_views_public_fenced":
            return [route for route in existing if getattr(route, "name", None) == "live_views_public_fenced"]
    routes = build_fence_routes()
    # Insert at the front, preserving the DECLARED order of the two
    # shapes (the bare path first, then the subtree — the plan's A3
    # lists them in that order): enumerate() walks the declared order
    # and each insert lands at that offset, so the table head reads
    # [bare, subtree, ...pre-existing]. (Iterating reversed(routes) here
    # put the subtree first — the measured head was [subtree, bare] —
    # while a stale comment claimed the declared order; the code now
    # matches the declaration.)
    for offset, route in enumerate(routes):
        existing.insert(offset, route)
    # ASSERTION 1 — the fence occupies the FIRST route indexes. A fence
    # that lands behind the handlers it fences is no fence (this is the
    # exact failure mode of a future include_router refactor; see the
    # module docstring's measurement).
    table = getattr(app.router, "routes", [])
    head = table[: len(routes)]
    placed_first = [
        route is head_route for route, head_route in zip(routes, head)
    ]
    if placed_first != [True] * len(routes) or len(head) < len(routes):
        raise RuntimeError(
            "install_fence: the fence routes do NOT occupy the first "
            f"route indexes (table head: "
            f"{[getattr(r, 'path', '?') for r in head]}) — the mount "
            "ORDER is the fence's whole mechanism; refusing to install "
            "a fence that would lose first-match-wins"
        )
    # ASSERTION 2 + the public tag — exact-path tagging, then verify the
    # tag landed on EXACTLY the two fence routes and on nothing else.
    tagged_before = {
        id(route)
        for route in table
        if getattr(route, AUTH_PUBLIC_ATTR, False)
    }
    for shape in FENCE_ROUTER_PATHS:
        tag_routes_by_path(app, exact_path=shape)
    newly_tagged = [
        route
        for route in table
        if getattr(route, AUTH_PUBLIC_ATTR, False)
        and id(route) not in tagged_before
    ]
    if sorted(id(route) for route in newly_tagged) != sorted(
        id(route) for route in routes
    ):
        raise RuntimeError(
            "install_fence: the public tag did NOT land on exactly the "
            f"fence routes (tagged: "
            f"{[getattr(r, 'path', '?') for r in newly_tagged]}) — the "
            "public tag set must not be widened by a fence install"
        )
    return routes


__all__ = [
    "FENCE_HEADERS",
    "FENCE_LOG_MAX_CHARS",
    "FENCE_REASON_BODY",
    "FENCE_ROUTER_PATHS",
    "LiveViewsFenceEndpoint",
    "_sanitize_for_log",
    "build_fence_routes",
    "install_fence",
]
