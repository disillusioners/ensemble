"""THE STANDALONE MODE — the FENCE: the resolver's directions, the refusal
router's own envelope, and the tripwire's unit-level legs (ENSEMBLE-53,
phase A, step A16).

THE SPEC IS THE PLAN, NOT THIS FILE:
  ``.agents/shared/planning/live-views-standalone-public-surface/phase-a-standalone-role.md``
    §3.1    the role marker (the three directions)
    §8.4    the mint-base tripwire (the unit-level legs)
    §12 A3  THE REFUSAL ROUTER — the ratified fence shape
    §13.1   this file's place in the test plan
  ``.../plan.md``              A2 (the fence shape: 410 + the three keys +
                               ``no-store`` + a WARN log, EVERY method)
  ``.../phase-b-main-fence.md`` B2 (the mount ORDER is the mechanism),
                               B7 (the mount-level assertions — PHASE B
                               ADDS THEM TO THIS FILE; they are NOT here)

WHAT THIS FILE DOES NOT DO: it does not assert the MAIN's route table.
Phase B owns the mount site (``daemon/api.py``) and adds the mount-level
assertions to THIS file later. Nothing here imports ``daemon.api`` — the
main's route table is the fenced main's business, and the refusal router
is exercised in a BARE ``FastAPI()`` harness (the plan's A3 wording:
"in a bare ``FastAPI()`` harness").

THE ORDER RULE (§13.4) IS HONOURED: the route assertions are RELATIVE
(``max(interactive) < min(catch-all)``-shaped), never ABSOLUTE indexes —
the fence's two declared path shapes may be installed in either order and
the runtime ``/vscode`` insert moves rows around.
"""

from __future__ import annotations

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Route

from daemon.routers.live_views_fenced import (
    FENCE_HEADERS,
    FENCE_REASON_BODY,
    FENCE_ROUTER_PATHS,
    LiveViewsFenceEndpoint,
    build_fence_routes,
    install_fence,
)
from daemon.services.standalone_mode import (
    FENCE_REASON_TOKEN,
    ROLE_MAIN_FENCED,
    ROLE_PUBLIC_SURFACE,
    evaluate_mint_base,
    resolve_standalone_mode,
)

#: THE REFUSAL ENVELOPE — EXACTLY these three keys, in this order
#: (plan.md A2, phase-a §12 A3).
EXPECTED_REFUSAL_BODY = {
    "error": "live_views_public_surface_fenced",
    "reason_token": "LIVE_VIEWS_PUBLIC_SURFACE_FENCED",
    "serving": False,
}

#: EVERY method the refusal must answer (A3: the refusal is
#: METHOD-AGNOSTIC — a method-scoped route returns Starlette's
#: ``Match.PARTIAL`` and the Router KEEPS SCANNING, so a GET-only refusal
#: would let ``POST /views/public/{root}/{rel}`` fall through to the
#: public POST lane).
ALL_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")

#: THE TWO DECLARED PATH SHAPES — the bare one and the subtree (the
#: subtree pattern does NOT match the bare path).
BARE_PATH = "/views/public"
SUBTREE_PATH = "/views/public/board/index.html"
SUBTREE_TRAILING_SLASH = "/views/public/"


@pytest.fixture
def fence_client():
    """A BARE app with the fence installed — no main, no route table."""
    app = FastAPI()
    install_fence(app)
    return TestClient(app, base_url="https://testserver")


# ─────────────────────────────────────────────────────────────────────
# the resolver's three directions
# ─────────────────────────────────────────────────────────────────────


def test_fence_resolver_is_neutral_when_the_role_is_absent():
    """DIRECTION 1 — NEUTRAL (§3.1, AC9).

    Role absent ⇒ today's behaviour everywhere: no fence, no mount
    change, and the mode says so.
    """
    mode = resolve_standalone_mode(env={}, yaml_role=None)

    assert mode.role is None
    assert mode.fenced is False
    assert mode.public_surface is False
    assert mode.is_neutral is True
    assert mode.source == "absent"


def test_fence_resolver_reports_the_main_fenced_direction():
    """DIRECTION 2 — MAIN-FENCED (§3.1, plan.md A2).

    The main refuses the public surface and KEEPS its private lane.
    """
    mode = resolve_standalone_mode(
        env={"ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": ROLE_MAIN_FENCED}
    )

    assert mode.role == ROLE_MAIN_FENCED
    assert mode.fenced is True
    assert mode.public_surface is False
    assert mode.is_neutral is False
    assert mode.source == "env"
    assert mode.raw_role == ROLE_MAIN_FENCED


def test_fence_resolver_reports_the_public_surface_direction():
    """DIRECTION 3 — PUBLIC-SURFACE (§3.1).

    The standalone IS the public surface — it has nothing to refuse.
    """
    mode = resolve_standalone_mode(
        env={"ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": ROLE_PUBLIC_SURFACE}
    )

    assert mode.role == ROLE_PUBLIC_SURFACE
    assert mode.fenced is True, (
        "the public-surface role is ALSO fenced by construction — the "
        "fail-closed degradation (the main refuses its own public surface)"
    )
    assert mode.public_surface is True
    assert mode.is_neutral is False
    assert mode.source == "env"


# ─────────────────────────────────────────────────────────────────────
# the refusal router
# ─────────────────────────────────────────────────────────────────────


def test_fence_refusal_envelope_is_exactly_the_three_keys(fence_client):
    """THE 410 ENVELOPE (plan.md A2, AC8).

    EXACTLY three keys — the error, the reason token and ``serving:
    false`` — and nothing else. The body is byte-stable.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410, (
        f"the refusal answered {response.status_code}, the contract is 410"
    )
    body = json.loads(response.content)
    assert body == EXPECTED_REFUSAL_BODY
    assert set(body) == set(EXPECTED_REFUSAL_BODY), (
        f"the refusal envelope carries extra keys: {sorted(body)}"
    )
    assert body["reason_token"] == FENCE_REASON_TOKEN
    assert response.content == FENCE_REASON_BODY


def test_fence_refusal_carries_its_own_headers_and_no_store(fence_client):
    """THE REFUSAL'S OWN HEADERS (plan.md C-b, AC8).

    ``Cache-Control: no-store`` — a cached 410 would outlive the fence —
    plus its own content type and the nosniff header.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("content-type") == "application/json"
    assert FENCE_HEADERS["cache-control"] == "no-store"


def test_fence_refusal_carries_no_page_shaped_csp(fence_client):
    """NO PAGE-SHAPED CSP ON THE 410 (plan.md C-b).

    The page-shaped CSP (``sandbox allow-scripts`` etc.) belongs to the
    HTML pages; a JSON refusal envelope carries none.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410
    assert "content-security-policy" not in response.headers, (
        "the refusal carries a Content-Security-Policy — the 410 is not "
        "the page"
    )
    csp = response.headers.get("content-security-policy", "")
    assert "sandbox" not in csp
    assert "allow-scripts" not in csp


def test_fence_refusal_logs_one_warn_line_with_the_token(fence_client, caplog):
    """ONE WARN LINE PER REFUSED REQUEST, CARRYING THE TOKEN (AC8).

    The refusal is LOUD in the log even though the body is a quiet,
    stable envelope.
    """
    with caplog.at_level(logging.WARNING):
        fence_client.get(BARE_PATH)

    warnings = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "LIVE_VIEWS_PUBLIC_SURFACE_FENCED" in record.getMessage()
    ]
    assert len(warnings) == 1, (
        f"expected exactly ONE WARN line carrying the token, got "
        f"{[record.getMessage() for record in caplog.records]}"
    )
    message = warnings[0].getMessage()
    assert "live_views_public_surface_fenced" in message
    assert BARE_PATH in message
    assert "GET" in message

    # A second refusal logs a second line — one per refused request.
    with caplog.at_level(logging.WARNING):
        fence_client.post(SUBTREE_PATH)
    again = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "LIVE_VIEWS_PUBLIC_SURFACE_FENCED" in record.getMessage()
    ]
    assert len(again) == 2, "the refusal did not log one line per request"


def test_fence_refusal_covers_every_method_on_the_bare_path(fence_client):
    """EVERY METHOD ON THE BARE PATH (A3).

    The bare ``/views/public`` needs its OWN declared shape — the subtree
    pattern does not match it. Every method must answer 410, never 405.
    """
    for method in ALL_METHODS:
        response = fence_client.request(method, BARE_PATH)
        assert response.status_code == 410, (
            f"{method} {BARE_PATH} answered {response.status_code}, the "
            "refusal must be method-agnostic (410, never 405)"
        )


def test_fence_refusal_covers_every_method_on_the_subtree_path(fence_client):
    """EVERY METHOD ON THE SUBTREE PATH (A3).

    ``POST /views/public/{root}/{rel}`` is the request a GET-only refusal
    LOSES (the passcode-verify / write lane) — it must answer 410 too.
    """
    for method in ALL_METHODS:
        response = fence_client.request(method, SUBTREE_PATH)
        assert response.status_code == 410, (
            f"{method} {SUBTREE_PATH} answered {response.status_code}, the "
            "refusal must be method-agnostic (410, never 405)"
        )

    # The trailing-slash shape is inside the subtree.
    response = fence_client.get(SUBTREE_TRAILING_SLASH)
    assert response.status_code == 410, (
        f"the trailing-slash shape answered {response.status_code}"
    )


def test_fence_routes_are_class_endpoints_so_methods_stay_unfiltered():
    """THE ENDPOINT IS A CLASS — MEASURED, NOT ASSUMED (A3).

    Starlette's ``Route.__init__`` rewrites ``methods=None`` to
    ``["GET"]`` for a FUNCTION endpoint ⇒ a function endpoint would answer
    405 on POST. The ``methods=None`` ⇒ ``self.methods = None`` path is
    reachable only for a CLASS (ASGI) endpoint.
    """
    routes = build_fence_routes()

    assert len(routes) == 2
    for route in routes:
        assert isinstance(route, Route)
        assert route.methods is None, (
            f"{route.path} declares methods={route.methods!r} — a "
            "method-scoped route returns Match.PARTIAL and the Router "
            "keeps scanning, so the refusal would lose the other methods"
        )
        assert isinstance(route.endpoint, LiveViewsFenceEndpoint), (
            f"{route.path} does not use the CLASS endpoint — Starlette "
            "rewrites methods=None to ['GET'] for a function endpoint"
        )


def test_fence_declares_both_path_shapes():
    """THE TWO DECLARED PATH SHAPES (A3).

    The refusal DECLARES the namespace itself rather than relying on a
    loose prefix: the bare path AND the subtree (which also covers the
    trailing slash).
    """
    paths = [route.path for route in build_fence_routes()]

    assert set(paths) == set(FENCE_ROUTER_PATHS)
    assert set(paths) == {"/views/public", "/views/public/{path:path}"}
    assert "/views/public/{root_name}/{rel_path:path}" not in paths, (
        "the fence declares the private catch-all's shape — it must "
        "declare its OWN two shapes"
    )


def test_fence_install_places_the_routes_at_the_front_of_the_table():
    """THE MOUNT IS THE MECHANISM — THE REFUSAL GOES FIRST (A2, B2).

    The ORDER is relative (the two refusal rows sit BEFORE any other
    route), never an absolute index: the two shapes may be installed in
    either order and the main's runtime ``/vscode`` insert moves rows.
    """
    app = FastAPI()

    @app.get("/views/public/board/index.html")
    async def _later_route():  # pragma: no cover - never reached
        return {"ok": True}

    installed = install_fence(app)
    paths = [str(getattr(route, "path", "")) for route in app.router.routes]
    fence_paths = [
        str(getattr(route, "path", ""))
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]

    assert len(fence_paths) == 2
    assert len(installed) == 2
    assert max(paths.index(path) for path in fence_paths) < paths.index(
        "/views/public/board/index.html"
    ), "the refusal is not mounted BEFORE the public handlers"

    # Installing twice is idempotent — the rows are not doubled.
    install_fence(app)
    again = [
        route
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]
    assert len(again) == 2, "the fence installed twice — the rows doubled"


# ─────────────────────────────────────────────────────────────────────
# the tripwire's unit-level legs (the fence-adjacent posture)
# ─────────────────────────────────────────────────────────────────────


def test_fence_routes_are_public_tagged_so_an_anonymous_client_gets_the_410():
    """THE REFUSAL IS DELIBERATELY PUBLIC-TAGGED (A3).

    *"Deliberately public-tagged so an anonymous client gets the 410,
    never an auth redirect"* — the tag is what keeps the refusal out of
    the auth chain's default-deny path.

    AND THE TAG LANDED ON EXACTLY THE TWO FENCE ROUTES: a fence install
    must not widen the app's public tag set (a prefix call would tag
    every route whose template sits under ``/views/public``).
    """
    from daemon.auth.route_meta import AUTH_PUBLIC_ATTR

    app = FastAPI()
    install_fence(app)

    fence_routes = [
        route
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]
    assert len(fence_routes) == 2
    for route in fence_routes:
        assert getattr(route, AUTH_PUBLIC_ATTR, False) is True, (
            f"{route.path} is not public-tagged — an anonymous client would "
            "be redirected to auth instead of receiving the 410"
        )

    tagged = [
        route
        for route in app.router.routes
        if getattr(route, AUTH_PUBLIC_ATTR, False)
    ]
    assert len(tagged) == 2, (
        "the fence install widened the public tag set: "
        f"{[getattr(r, 'path', '?') for r in tagged]}"
    )


def test_tripwire_is_never_blocking_for_the_fenced_main():
    """THE TRIPWIRE WARNS AND NEVER BLOCKS (§8.4).

    The fenced main's boot must not be refused by the tripwire: it WARNS
    (a loud token in the log) and returns.
    """
    observation = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base=None,
        auth_enabled=True,
    )

    assert observation.level == "warning"
    assert observation.token == "LIVE_VIEWS_MINT_BASE_MISMATCH"
    # It is a REPORT, not a verdict: there is no blocking flag on it.
    assert not hasattr(observation, "block")
    assert not hasattr(observation, "blocking")


def test_tripwire_never_raises_on_the_fence_path():
    """THE TRIPWIRE NEVER RAISES — ON ANY INPUT (§8.4).

    The fenced main's boot must survive a garbage tripwire input.
    """
    for arguments in (
        (None, None, None, None, None),
        ("", "", "", "", ""),
        (123, 456, 789, 111, 222),
        ([], [], [], [], []),
    ):
        observation = evaluate_mint_base(
            configured_base=arguments[0],
            effective_base=arguments[1],
            effective_tier=arguments[2],
            runtime_fallback_base=arguments[3],
            auth_enabled=arguments[4],
        )
        assert observation is not None
        assert isinstance(observation.message, str)
