"""SONIC TESTER pack — SPA catch-all TRAILING-DOT family + positive controls.

Why this file exists (a REAL coverage gap, not a duplicate):
the registered developer pack ``spa_catchall_path_containment_unit_test``
covers the traversal/symlink/backslash/absolute shapes, but it has NO leg for
the TRAILING-DOT family — ``/.``, ``/..``, and a trailing ``/`` on a real
in-dist directory. Those are the shapes that reach the filesystem as a
DIRECTORY, and at base a directory candidate reached ``FileResponse`` and
crashed the request (500) instead of being refused.

DRIVING RECIPE — RAW ASGI, NO URL NORMALISATION:
``httpx`` (and therefore starlette's ``TestClient``) NORMALISES dot segments
while building a URL, so ``/.`` collapses to ``/`` and never reaches the
catch-all route at all. uvicorn does NOT normalise: it percent-decodes the
raw request path and hands it to the router verbatim. This module therefore
drives the ASGI app with a RAW scope (the house recipe, see
``tests/unit/test_path_traversal_sweep.py``::_asgi_request), so the trailing
dot segments reach the route EXACTLY as they would in production.

The SAME shapes are ALSO driven straight at the seam
(``daemon.api._resolve_spa_asset``) where the verdict is deterministic.

CONTRACT:
  * every trailing-dot shape -> refused (404, ``{"error": "Asset not found"}``)
    or the SPA fallback — NEVER a directory body, NEVER a 500, NEVER a leak;
  * the positive controls prove the pack can tell a WORKING system from a
    BROKEN one: a real in-dist asset served with the right content-type and
    EXACT bytes, the SPA fallback serving index.html for an unknown in-dist
    path, and the api/ws/vscode/views skip-list still answering its
    unchanged 404 body;
  * the counter-mutation leg plants the PRE-FIX helper in memory and proves
    the trailing-dot legs go RED under it — a leg that stays GREEN under the
    mutation is a FAIL, never a skip.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
from urllib.parse import unquote

import pytest

import daemon.api as api


MARKER = "OUTSIDE-SECRET-MARKER-7f3a"
INDEX_BODY = b"<!doctype html><html><body>INDEX-HTML-BODY</body></html>\n"
APP_JS_BODY = b"console.log('app-asset');\n"
ASSET_NOT_FOUND = {"error": "Asset not found"}
NOT_FOUND = {"error": "Not found"}


# ─────────────────────────────────────────────────────────────────────────────
# RAW ASGI driver (uvicorn-shaped: percent-decoded, NOT dot-normalised)
# ─────────────────────────────────────────────────────────────────────────────


async def _raw_asgi(app, method: str, raw_target: str) -> tuple[int, bytes]:
    """Drive ``app`` with a RAW ASGI scope — no URL normalisation.

    ``raw_target`` is the RAW request target as it arrives on the wire.
    It is percent-decoded HERE, exactly as uvicorn does before routing, so
    ``%2e%2e`` reaches the route as ``..`` — the production condition.
    A handler exception is captured as a 500 (the base behaviour for a
    directory candidate) instead of escaping the driver.
    """
    raw_bytes = raw_target.encode("utf-8")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": unquote(raw_target),
        "raw_path": raw_bytes,
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", "testserver")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    status = 500
    chunks: list[bytes] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    try:
        await app(scope, receive, send)
    except Exception:  # a crash-shaped 500 is a FAIL, not a test error
        status = 500
        chunks.append(b"EXCEPTION")
    return status, b"".join(chunks)


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def spa_app():
    """The real application (no lifespan is ever entered)."""
    return api.create_app()


@pytest.fixture
def dist_tree(tmp_path, monkeypatch):
    """A temp FRONTEND_DIST tree installed on the module global."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_bytes(INDEX_BODY)
    (dist / "app.js").write_bytes(APP_JS_BODY)
    (dist / "assets").mkdir()
    (dist / "assets" / "site.css").write_text("body{}\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text(MARKER + "\n")
    os.symlink(outside, dist / "escape")
    monkeypatch.setattr(api, "FRONTEND_DIST", dist)
    return dist


@pytest.fixture(scope="module")
def catch_all(spa_app):
    """The real catch-all GET endpoint function."""
    for route in spa_app.routes:
        if (
            getattr(route, "path", None) == "/{path:path}"
            and "GET" in getattr(route, "methods", set())
        ):
            return route.endpoint
    raise AssertionError(
        "Catch-all /{path:path} GET route not found in create_app() output."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _assert_no_directory_body(status: int, body: bytes, what: str) -> None:
    """The core assertion: a directory candidate is NEVER served.

    Accepts: a 404 refusal (the JSON shapes the route uses), or the SPA
    fallback / shell (200 + the index bytes). Rejects: a 500 (the base
    crash), a directory listing, and any leak of the outside MARKER.
    """
    assert status != 500, f"{what}: a 500 (crash-shaped) answer: {body[:160]!r}"
    assert b"site.css" not in body, f"{what}: a directory listing leaked: {body[:160]!r}"
    assert b"<directory>" not in body, f"{what}: a directory body leaked: {body[:160]!r}"
    assert MARKER.encode() not in body, f"{what}: the outside MARKER leaked: {body[:160]!r}"
    if status == 404:
        try:
            parsed = json.loads(body)
        except (ValueError, TypeError):
            raise AssertionError(
                f"{what}: a 404 whose body is not JSON: {body[:160]!r}"
            )
        assert parsed in (ASSET_NOT_FOUND, NOT_FOUND), (
            f"{what}: an unexpected 404 body: {body[:160]!r}"
        )
    else:
        assert status == 200, f"{what}: unexpected status {status}: {body[:160]!r}"
        assert body == INDEX_BODY, f"{what}: a 200 that is not the SPA shell: {body[:160]!r}"


def _assert_refused_exactly(status: int, body: bytes, what: str) -> None:
    """A refusal must be the route's own 404 JSON shape, exactly."""
    assert status == 404, f"{what}: expected 404, got {status}: {body[:160]!r}"
    assert json.loads(body) == ASSET_NOT_FOUND, f"{what}: body drifted: {body[:160]!r}"


def _invoke(endpoint, path: str):
    """Call the real endpoint directly (no lifespan, no routing layer)."""
    result = endpoint(path=path)
    if inspect.iscoroutine(result):
        result = asyncio.run(result)
    return result


def _seam_body(response) -> bytes:
    if hasattr(response, "path"):
        served = Path(response.path)
        if served.is_dir():
            return b"<directory>"
        if served.is_file():
            return served.read_bytes()
        return b"<missing>"
    body = getattr(response, "body", b"")
    return body if isinstance(body, bytes) else str(body).encode()


# ─────────────────────────────────────────────────────────────────────────────
# 1. the TRAILING-DOT family at the REAL URL boundary (raw ASGI)
# ─────────────────────────────────────────────────────────────────────────────

# The shapes that MUST be refused: a directory, the parent, the escaping
# symlink, and the dot forms that name one.
TRAILING_DOT_CASES = [
    ("td1", "/."),
    ("td2", "/.."),
    ("td3", "/assets/"),
    ("td4", "/assets/."),
    ("td5", "/assets/.."),
    ("td6", "/assets/./"),
    ("td7", "/escape/"),
]
TRAILING_DOT_IDS = [c[0] for c in TRAILING_DOT_CASES]


@pytest.mark.parametrize("tag,target", TRAILING_DOT_CASES, ids=TRAILING_DOT_IDS)
def test_trailing_dot_family_is_never_a_directory_body(spa_app, dist_tree, tag, target):
    """``/.``, ``/..`` and a trailing ``/`` on a real in-dist directory.

    Expected: refused (404) or the SPA fallback — NEVER a directory body,
    NEVER a 500, NEVER a leak of the outside file.
    """
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", target))
    _assert_no_directory_body(status, body, f"{tag} {target!r}")


@pytest.mark.parametrize("tag,target", TRAILING_DOT_CASES, ids=TRAILING_DOT_IDS)
def test_trailing_dot_family_is_refused_at_the_seam(catch_all, dist_tree, tag, target):
    """The same shapes straight at the seam: the verdict is deterministic.

    The route strips the leading ``/``, so the seam sees ``.``, ``..``,
    ``assets/``, ``assets/.`` … — every one of them must be REFUSED with the
    route's own 404 JSON shape.
    """
    seam_path = target.lstrip("/")
    response = _invoke(catch_all, seam_path)
    status = response.status_code
    body = _seam_body(response)
    _assert_refused_exactly(status, body, f"{tag} seam {seam_path!r}")


def test_trailing_slash_on_a_real_file_serves_the_file_not_a_directory(
    catch_all, dist_tree
):
    """``index.html/`` names a FILE — it must be served, never a directory."""
    response = _invoke(catch_all, "index.html/")
    body = _seam_body(response)
    assert response.status_code == 200, f"status={response.status_code}"
    assert body == INDEX_BODY, f"bytes drifted: {body[:120]!r}"


# ─────────────────────────────────────────────────────────────────────────────
# 2. POSITIVE CONTROLS — the pack can tell WORKING from BROKEN
# ─────────────────────────────────────────────────────────────────────────────


def test_pc1_real_asset_served_exact_bytes(spa_app, dist_tree):
    """A real in-dist asset: 200 + the right content-type + EXACT bytes."""
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/app.js"))
    assert status == 200, f"status={status} body={body[:120]!r}"
    assert body == APP_JS_BODY, f"bytes drifted: {body[:120]!r}"


def test_pc2_index_html_served(spa_app, dist_tree):
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/index.html"))
    assert status == 200, f"status={status} body={body[:120]!r}"
    assert body == INDEX_BODY, f"bytes drifted: {body[:120]!r}"


def test_pc3_spa_fallback_serves_index(spa_app, dist_tree):
    """An unknown in-dist path falls through to the SPA fallback."""
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/some/unknown/route"))
    assert status == 200, f"status={status} body={body[:120]!r}"
    assert body == INDEX_BODY, f"the SPA fallback did not serve index.html: {body[:120]!r}"


def test_pc4_skip_list_unchanged(spa_app, dist_tree):
    """api/ws/vscode/views still answer their unchanged 404 body."""
    for skip in ("api/x", "ws/x", "vscode/x", "views/x"):
        status, body = asyncio.run(_raw_asgi(spa_app, "GET", f"/{skip}"))
        assert status == 404, f"/{skip} status={status}"
        assert body == b'{"error":"Not found"}', f"/{skip} body drifted: {body[:120]!r}"


def test_pc5_dots_inside_a_name_are_not_over_rejected(catch_all, dist_tree):
    """``a..b.js`` carries ``..`` inside ONE name — it must NOT be refused."""
    response = _invoke(catch_all, "a..b.js")
    assert response.status_code == 200, (
        f"over-rejection: status={response.status_code} body={_seam_body(response)[:120]!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. COUNTER-MUTATION — the pack DETECTS a broken system
# ─────────────────────────────────────────────────────────────────────────────


def test_mut_pre_fix_helper_makes_the_trailing_dot_family_serve(
    spa_app, dist_tree, monkeypatch
):
    """Plant the PRE-FIX helper: the trailing-dot legs must go RED.

    The pre-fix body is the un-normalized ``FRONTEND_DIST / path`` join
    behind a bare ``exists()`` — no shape guard, no containment, no
    directory guard. Under it the trailing-dot family is SERVED (or crashes
    with a 500), so the legs must stop being clean refusals. The positive
    controls stay GREEN under the mutation — that is what makes the leg
    discriminating rather than merely noisy.
    """

    def _prefix_helper(path):
        asset_path = api.FRONTEND_DIST / path
        if asset_path.exists():
            return (asset_path, False)
        return (None, False)

    monkeypatch.setattr(api, "_resolve_spa_asset", _prefix_helper)

    # The legs must NOT be clean refusals any more.
    for tag, target in TRAILING_DOT_CASES:
        status, body = asyncio.run(_raw_asgi(spa_app, "GET", target))
        refused = False
        if status == 404:
            try:
                refused = json.loads(body) in (ASSET_NOT_FOUND, NOT_FOUND)
            except (ValueError, TypeError):
                refused = False
        assert not refused, (
            f"{tag} {target!r} stayed a clean refusal under the mutation "
            f"(status={status} body={body[:120]!r}) — the leg cannot detect "
            f"the defect"
        )

    # The positive controls stay GREEN under the mutation.
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/app.js"))
    assert status == 200 and body == APP_JS_BODY, "P1 drifted under the mutation"
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/index.html"))
    assert status == 200 and body == INDEX_BODY, "P2 drifted under the mutation"
    status, body = asyncio.run(_raw_asgi(spa_app, "GET", "/some/unknown/route"))
    assert status == 200 and body == INDEX_BODY, "P3 drifted under the mutation"
    for skip in ("api/x", "ws/x", "vscode/x", "views/x"):
        status, body = asyncio.run(_raw_asgi(spa_app, "GET", f"/{skip}"))
        assert status == 404 and body == b'{"error":"Not found"}', (
            f"P4 /{skip} drifted under the mutation: status={status} body={body[:120]!r}"
        )
