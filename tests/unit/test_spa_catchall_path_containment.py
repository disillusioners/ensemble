"""SPA catch-all path containment — the sensitivity pack for daemon/api.py.

The contract pinned here (``@app.get("/{path:path}")`` -> ``serve_ui_assets``):

1. the api/ws/vscode/views skip-list stays FIRST -> 404 ``{"error": "Not found"}``;
2. an UNSAFE path shape is refused (a ``..`` segment split on ``/`` AND ``\\``,
   any backslash, an absolute path) -> 404 ``{"error": "Asset not found"}``;
3. the candidate is served ONLY IF it is contained in ``FRONTEND_DIST`` and is
   a file;
4. a DIRECTORY is refused -> 404 ``{"error": "Asset not found"}``;
5. an in-dist miss falls through to the SPA fallback ``index.html``.

Driving recipe (house precedent, ``tests/integration/test_vscode_routing.py``):
``create_app()`` -> find the ``/{path:path}`` GET route -> call its endpoint
directly (asyncio.run for the coroutine) -> inspect the returned Response.
That skips the lifespan (which needs Postgres). The fixture dist tree is
installed with ``monkeypatch.setattr(daemon.api, "FRONTEND_DIST", ...)``:
the real ``frontend/dist`` is gitignored and absent in a checkout, and the
route MUST read the module global per request for this fixture to be
load-bearing.

The counter-mutation matrix at the bottom plants ONE defect IN MEMORY
(``monkeypatch``, auto-restored) into the fix's seam
``daemon.api._resolve_spa_asset`` and proves the matching leg goes RED.
A mutation leg that stays GREEN is a FAIL, never a skip. Every positive
control stays GREEN under every mutation.

HOUSE FALLBACK (documented in the pack script): if the seam is ABSENT in a
tree (the containment fix is not merged), the in-memory mutation legs FAIL
LOUDLY naming the missing seam, and the pack runs a source-overlay mutation
leg — copy daemon/ to a temp dir, strip the containment check out of the
copy, run pytest with the copy first on PYTHONPATH (house precedent: the
satellites pack's MUTATION overlay leg).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path

import pytest
from fastapi.responses import FileResponse
from fastapi.testclient import TestClient

import daemon.api as api


# The string that lives ONLY in the outside-the-dist fixture. No refusal body
# may ever carry it.
MARKER = "OUTSIDE-SECRET-MARKER-7f3a"
INDEX_BODY = b"<!doctype html><html><body>INDEX-HTML-BODY</body></html>\n"
APP_JS_BODY = b"console.log('app-asset');\n"
ASSET_NOT_FOUND = {"error": "Asset not found"}
NOT_FOUND = {"error": "Not found"}


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def spa_app():
    """The real application, built once (no lifespan is ever entered)."""
    return api.create_app()


@pytest.fixture(scope="module")
def spa_endpoint(spa_app):
    """The real catch-all endpoint function."""
    for route in spa_app.routes:
        if (
            getattr(route, "path", None) == "/{path:path}"
            and "GET" in getattr(route, "methods", set())
        ):
            return route.endpoint
    raise AssertionError(
        "Catch-all /{path:path} GET route not found in create_app() output."
    )


@pytest.fixture
def dist_tree(tmp_path, monkeypatch):
    """A temp FRONTEND_DIST tree, installed on the module global.

    index.html (marker body), a real asset app.js (known bytes), a real
    subdirectory assets/, an ``outside`` dir holding secret.txt with MARKER,
    and dist/escape -> symlink to outside.
    """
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


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _invoke(endpoint, path: str):
    """Call the real endpoint directly (no lifespan, no routing layer)."""
    result = endpoint(path=path)
    if inspect.iscoroutine(result):
        result = asyncio.run(result)
    return result


def _body_bytes(response) -> bytes:
    """The served body, for BOTH response kinds the endpoint can return."""
    if isinstance(response, FileResponse):
        served = Path(response.path)
        if served.is_file():
            return served.read_bytes()
        if served.is_dir():
            return b"<directory>"
        return b"<missing>"
    body = getattr(response, "body", b"")
    return body if isinstance(body, bytes) else str(body).encode()


def _content_type(response) -> str:
    headers = getattr(response, "headers", None) or {}
    return headers.get("content-type", "")


def _negative_ok(response, expected_json) -> tuple[bool, str]:
    """A refusal leg: the status, the exact JSON, and no MARKER in the body."""
    status = response.status_code
    ctype = _content_type(response)
    body = _body_bytes(response)
    detail = f"status={status} ctype={ctype!r} body={body[:160]!r}"
    if status != expected_json[0]:
        return False, detail
    if not ctype.startswith("application/json"):
        return False, detail
    try:
        parsed = json.loads(body)
    except (ValueError, TypeError):
        return False, detail
    if parsed != expected_json[1]:
        return False, detail
    if MARKER.encode() in body:
        return False, detail
    return True, detail


def _assert_refused(endpoint, path: str, expected_json=(404, ASSET_NOT_FOUND)):
    response = _invoke(endpoint, path)
    ok, detail = _negative_ok(response, expected_json)
    assert ok, f"path {path!r} was NOT refused as expected: {detail}"


def _assert_positive_controls(endpoint):
    """P1..P4, reusable from the mutation legs (every mutation keeps them green)."""
    res = _invoke(endpoint, "app.js")
    assert res.status_code == 200, f"P1 status={res.status_code}"
    assert _content_type(res).startswith("text/javascript"), _content_type(res)
    assert _body_bytes(res) == APP_JS_BODY, "P1 bytes drifted"

    res = _invoke(endpoint, "index.html")
    assert res.status_code == 200, f"P2 status={res.status_code}"
    assert _content_type(res).startswith("text/html"), _content_type(res)
    assert _body_bytes(res) == INDEX_BODY, "P2 bytes drifted"

    res = _invoke(endpoint, "some/unknown/route")
    assert res.status_code == 200, f"P3 status={res.status_code}"
    assert _content_type(res).startswith("text/html"), _content_type(res)
    assert _body_bytes(res) == INDEX_BODY, "P3 did not serve the SPA fallback"

    for skip_path in ("api/x", "ws/x", "vscode/x", "views/x"):
        res = _invoke(endpoint, skip_path)
        assert res.status_code == 404, f"P4 {skip_path!r} status={res.status_code}"
        assert _body_bytes(res) == b'{"error":"Not found"}', (
            f"P4 {skip_path!r} body drifted: {_body_bytes(res)!r}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# NEGATIVE legs — each must be a 404 refusal, never a file body
# ─────────────────────────────────────────────────────────────────────────────


def test_n1_traversal_outside_secret_is_refused(spa_endpoint, dist_tree):
    _assert_refused(spa_endpoint, "assets/../../outside/secret.txt")


def test_n1b_traversal_sibling_etc_hostname_form_is_refused(spa_endpoint, dist_tree):
    _assert_refused(spa_endpoint, "assets/../..//etc/hostname")


def test_n1c_in_dist_dotdot_segment_is_refused_by_shape(spa_endpoint, dist_tree):
    """A ``..`` segment is refused even when it resolves back INSIDE dist.

    The containment check alone cannot catch this one (the resolved path is
    inside), so it is the leg the shape guard owns.
    """
    _assert_refused(spa_endpoint, "assets/../app.js")


def test_n2_decoded_separator_form_is_refused(spa_endpoint, dist_tree):
    # The handler receives the DECODED path string.
    _assert_refused(spa_endpoint, "assets/../../outside/secret.txt")


def test_n2b_percent_encoded_url_boundary_is_refused(spa_app, dist_tree):
    """The same traversal, driven through the ASGI app as a real URL.

    ``TestClient`` is deliberately used OUTSIDE its ``with`` block: no
    lifespan runs (the lifespan needs Postgres).
    """
    client = TestClient(spa_app)
    response = client.get("/assets/%2e%2e/%2e%2e/outside/secret.txt")
    # Starlette decodes the percent-encoding on the way in, so the route
    # receives the decoded traversal string; assert the decoded form is what
    # the handler actually saw by also driving the decoded path directly.
    body = response.content
    assert response.status_code == 404, (
        f"status={response.status_code} body={body[:160]!r}"
    )
    assert MARKER.encode() not in body, f"outside MARKER leaked: {body[:160]!r}"
    assert json.loads(body) == ASSET_NOT_FOUND, body[:160]


def test_n3_backslash_form_is_refused(spa_endpoint, dist_tree):
    _assert_refused(spa_endpoint, "..\\..\\outside\\secret.txt")


def test_n4_directory_is_refused(spa_endpoint, dist_tree):
    response = _invoke(spa_endpoint, "assets")
    ok, detail = _negative_ok(response, (404, ASSET_NOT_FOUND))
    assert ok, f"a DIRECTORY was not refused: {detail}"
    assert b"site.css" not in _body_bytes(response), "a directory listing leaked"


def test_n5_symlink_escape_is_refused(spa_endpoint, dist_tree):
    _assert_refused(spa_endpoint, "escape/secret.txt")


def test_n6_absolute_path_form_is_refused(spa_endpoint, dist_tree):
    _assert_refused(spa_endpoint, "/etc/hostname")


def test_n7_dotdot_inside_a_name_is_not_over_rejected(spa_endpoint, dist_tree):
    """``a..b.js`` carries ``..`` inside ONE name: it is NOT an unsafe shape.

    It is not a file in dist, so it must fall through to the SPA fallback.
    This pins that the guard splits on separators and never substring-matches.
    """
    response = _invoke(spa_endpoint, "a..b.js")
    assert response.status_code == 200, (
        f"over-rejection: status={response.status_code} body={_body_bytes(response)[:160]!r}"
    )
    assert _body_bytes(response) == INDEX_BODY, (
        f"expected the SPA fallback, got {_body_bytes(response)[:160]!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# POSITIVE controls
# ─────────────────────────────────────────────────────────────────────────────


def test_p1_real_asset_served_exact_bytes(spa_endpoint, dist_tree):
    response = _invoke(spa_endpoint, "app.js")
    assert response.status_code == 200, f"status={response.status_code}"
    assert _content_type(response).startswith("text/javascript"), _content_type(response)
    assert _body_bytes(response) == APP_JS_BODY


def test_p2_index_html_served(spa_endpoint, dist_tree):
    response = _invoke(spa_endpoint, "index.html")
    assert response.status_code == 200, f"status={response.status_code}"
    assert _content_type(response).startswith("text/html"), _content_type(response)
    assert _body_bytes(response) == INDEX_BODY


def test_p3_spa_fallback_serves_index(spa_endpoint, dist_tree):
    response = _invoke(spa_endpoint, "some/unknown/route")
    assert response.status_code == 200, f"status={response.status_code}"
    assert _content_type(response).startswith("text/html"), _content_type(response)
    assert _body_bytes(response) == INDEX_BODY


def test_p4_skip_list_unchanged(spa_endpoint, dist_tree):
    for skip_path in ("api/x", "ws/x", "vscode/x", "views/x"):
        response = _invoke(spa_endpoint, skip_path)
        assert response.status_code == 404, f"{skip_path!r} status={response.status_code}"
        assert _body_bytes(response) == b'{"error":"Not found"}', (
            f"{skip_path!r} body drifted: {_body_bytes(response)!r}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# COUNTER-MUTATION matrix
#
# Each test plants ONE defect in the fix's seam and proves its matching leg
# goes RED, while every positive control stays GREEN. The seam is:
#
#     daemon.api._resolve_spa_asset(path: str) -> tuple[Path | None, bool]
#
# The mutation is SOURCE SURGERY done in memory: read the real function's
# source, replace exactly one anchor, exec it into a copy of the module
# namespace, install it with monkeypatch (auto-restored).
#
# FALLBACK (house precedent — satellites pack MUTATION overlay leg): if the
# seam is ABSENT in a tree (the containment fix is not merged), the
# mutation legs fail LOUDLY naming the missing seam instead of skipping, and
# the pack script runs a source-overlay leg: copy daemon/ to a temp dir,
# strip the containment check out of the copy, then run pytest with the copy
# first on PYTHONPATH. The overlay leg is what proves the pack is
# mutation-sensitive on an UNFIXED tree.
# ─────────────────────────────────────────────────────────────────────────────


def _mutate_helper(monkeypatch, old: str, new: str):
    real = getattr(api, "_resolve_spa_asset", None)
    assert real is not None, (
        "the seam daemon.api._resolve_spa_asset is ABSENT in this tree: the "
        "containment fix is not merged, so no mutation can bind to it"
    )
    source = inspect.getsource(real)
    hits = source.count(old)
    assert hits == 1, (
        f"mutation anchor must appear exactly once in _resolve_spa_asset "
        f"(found {hits}): {old!r}"
    )
    mutated = source.replace(old, new)
    namespace = dict(api.__dict__)
    exec(compile(mutated, "<mutated _resolve_spa_asset>", "exec"), namespace)
    monkeypatch.setattr(api, "_resolve_spa_asset", namespace["_resolve_spa_asset"])


def _assert_served_not_refused(endpoint, path: str):
    """The mutation made the leg WRONG: it served something instead of 404."""
    response = _invoke(endpoint, path)
    ok, detail = _negative_ok(response, (404, ASSET_NOT_FOUND))
    assert not ok, f"leg stayed GREEN under the mutation: {path!r} ({detail})"
    assert response.status_code == 200, (
        f"the leg failed for the WRONG reason (expected the mutation to serve, "
        f"got {detail})"
    )
    return _body_bytes(response)


def test_m1_unresolved_join_turns_n1_n2_n5_red(spa_endpoint, dist_tree, monkeypatch):
    """M1: the containment fix is absent at the seam.

    The helper is replaced by the PRE-FIX body: the un-normalized
    ``FRONTEND_DIST / path`` join behind a bare ``exists()``, no shape guard,
    no containment, no directory guard. This is ONE defect (the fix
    reverted), and it is the only single mutation that can turn N1/N2 red:
    in the fixed code the shape guard and the containment fence are
    INDEPENDENT, so removing just one of them still refuses N1 (M2 and M4
    below pin each fence on the leg it alone owns). The SPA fallback is kept
    so the positive controls stay green.
    """

    def _prefix_helper(path):
        asset_path = api.FRONTEND_DIST / path
        if asset_path.exists():
            return (asset_path, False)
        return (None, False)

    monkeypatch.setattr(api, "_resolve_spa_asset", _prefix_helper)
    for path in (
        "assets/../../outside/secret.txt",  # N1 / N2
        "escape/secret.txt",               # N5
        "assets",                          # N4
    ):
        _assert_served_not_refused(spa_endpoint, path)
    _assert_positive_controls(spa_endpoint)


def test_m2_dotdot_rejection_removed_turns_n1c_red(spa_endpoint, dist_tree, monkeypatch):
    """M2: the ``..`` segment rejection is removed.

    Only the in-dist traversal (N1c) is observable: with containment intact,
    the outside-resolving forms are still refused by the containment fence.
    That second fence is a feature, and this matrix says so honestly.
    """
    _mutate_helper(monkeypatch, 'if seg == "..":', "if False:")
    _assert_served_not_refused(spa_endpoint, "assets/../app.js")
    _assert_positive_controls(spa_endpoint)


def test_m3_directory_guard_removed_turns_n4_red(spa_endpoint, dist_tree, monkeypatch):
    """M3: the directory guard is removed.

    NOTE: removing the ``is_file()`` check instead is NOT N4-sensitive (the
    ``is_dir()`` guard refuses first) and would turn the SPA-fallback positive
    control RED, which the matrix forbids. The N4-sensitive defect is the
    directory guard.
    """
    _mutate_helper(monkeypatch, "if candidate.is_dir():", "if False:")
    _assert_served_not_refused(spa_endpoint, "assets")
    _assert_positive_controls(spa_endpoint)


def test_m4_containment_removed_turns_n5_red(spa_endpoint, dist_tree, monkeypatch):
    """M4: the is_relative_to containment check is forced True."""
    _mutate_helper(monkeypatch, "contained = candidate.is_relative_to(root)", "contained = True")
    # N5 is the leg ONLY the containment fence owns: the symlink path has no
    # ".." segment, so the shape guard cannot catch it.
    _assert_served_not_refused(spa_endpoint, "escape/secret.txt")
    _assert_positive_controls(spa_endpoint)
