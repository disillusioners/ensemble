"""Unit tests for ``daemon.satellites.probe`` — the six-shape liveness predicate.

The predicate is exercised for all six documented shapes plus wrong shapes
(wrong status, wrong role, missing base key, wrong tuple, wrong type) and for
ADDITIVE extra fields (an extra key must never turn a healthy satellite into
"not living"). The async probe is exercised hermetically via
``httpx.MockTransport`` (no socket bound on 9850/9851/9852) and via a refused
connection.
"""

from __future__ import annotations

import httpx
import pytest

from daemon.satellites import probe as P

_BASE = {"status": "ok", "role": "public-surface", "enabled": True, "stale": False, "serving": True}

SERVING = dict(_BASE)
MAIN_UNREACHABLE = {**_BASE, "main_reachable": False}
DISABLED = {
    "status": "disabled",
    "reason": "live_views.enabled=false",
    "role": "public-surface",
    "enabled": False,
    "stale": False,
    "serving": False,
}
DEGRADED = {
    "status": "degraded",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": False,
}
STALE = {
    "status": "stale-version",
    "role": "public-surface",
    "enabled": True,
    "stale": True,
    "serving": False,
}
DB_UNREACHABLE = {
    "status": "db-unreachable",
    "role": "public-surface",
    "enabled": True,
    "stale": False,
    "serving": False,
}


# ── is_living_body: the six shapes ──────────────────────────────────────
@pytest.mark.parametrize(
    "code,body",
    [
        (200, SERVING),
        (200, MAIN_UNREACHABLE),
        (503, DISABLED),
        (503, DEGRADED),
        (503, STALE),
        (503, DB_UNREACHABLE),
    ],
)
def test_six_shapes_living(code, body):
    assert P.is_living_body(code, body) is True


# ── is_living_body: wrong shapes ────────────────────────────────────────
@pytest.mark.parametrize("code", [404, 500, 201, 302])
def test_wrong_status_code_not_living(code):
    assert P.is_living_body(code, SERVING) is False


def test_wrong_role_not_living():
    assert P.is_living_body(200, {**SERVING, "role": "main"}) is False


def test_missing_base_key_not_living():
    body = dict(SERVING)
    del body["enabled"]
    assert P.is_living_body(200, body) is False


# ── additive extra fields are TOLERATED (subset + status-tuple matching) ──
@pytest.mark.parametrize(
    "code,body",
    [
        (200, SERVING),
        (200, MAIN_UNREACHABLE),
        (503, DISABLED),
        (503, DEGRADED),
        (503, STALE),
        (503, DB_UNREACHABLE),
    ],
)
@pytest.mark.parametrize(
    "extra",
    [
        {"version": "v1"},
        {"build": "abc123"},
        {"main_version": "v0.32.93"},
        {"uptime_s": 42},
        {"future_additive_field": None},
    ],
)
def test_extra_additive_field_still_living(code, body, extra):
    # N1: a future ADDITIVE health field must not turn a healthy satellite
    # into NOT LIVING (⇒ killed at the next start).
    assert P.is_living_body(code, {**body, **extra}) is True


def test_extra_field_with_base_key_override_still_governed():
    # An "extra" key that collides with a base key is not an extra: the tuple
    # check still governs.
    assert P.is_living_body(200, {**SERVING, "serving": False}) is False


def test_disabled_with_non_str_reason_not_living():
    # The documented extra keeps its type check WHEN PRESENT.
    assert P.is_living_body(503, {**DISABLED, "reason": 42}) is False


@pytest.mark.parametrize("bad_main_reachable", [True, "false", 0, None])
def test_ok_shape_main_reachable_must_be_false_when_present(bad_main_reachable):
    assert P.is_living_body(200, {**_BASE, "main_reachable": bad_main_reachable}) is False


def test_disabled_without_reason_not_living():
    body = dict(DISABLED)
    del body["reason"]
    assert P.is_living_body(503, body) is False


@pytest.mark.parametrize("bad_enabled", ["yes", 1, None])
def test_wrong_bool_type_not_living(bad_enabled):
    assert P.is_living_body(200, {**SERVING, "enabled": bad_enabled}) is False


@pytest.mark.parametrize("body", [None, "garbage", [1, 2, 3], 42])
def test_non_dict_body_not_living(body):
    assert P.is_living_body(200, body) is False


def test_stale_wrong_tuple_not_living():
    # status stale-version but stale=False is not a documented shape
    assert P.is_living_body(503, {**STALE, "stale": False}) is False


# ── probe_liveness ──────────────────────────────────────────────────────
async def test_probe_living_via_mock_transport():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=SERVING))
    res = await P.probe_liveness("127.0.0.1", 19899, attempts=1, gap_s=0, transport=transport)
    assert res.living is True
    assert res.status_code == 200
    assert res.attempts == 1


async def test_probe_not_living_garbage():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"nope": True})
    )
    res = await P.probe_liveness("127.0.0.1", 19899, attempts=3, gap_s=0, transport=transport)
    assert res.living is False
    assert res.attempts == 3


async def test_probe_connection_error_not_living():
    def _raise(request):
        raise httpx.ConnectError("refused")

    transport = httpx.MockTransport(_raise)
    res = await P.probe_liveness("127.0.0.1", 19899, attempts=1, gap_s=0, transport=transport)
    assert res.living is False
    assert res.status_code is None


async def test_probe_timeout_not_living():
    def _timeout(request):
        raise httpx.TimeoutException("slow")

    transport = httpx.MockTransport(_timeout)
    res = await P.probe_liveness("127.0.0.1", 19899, attempts=1, gap_s=0, transport=transport)
    assert res.living is False


async def test_probe_stops_at_first_living():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, json=SERVING)

    res = await P.probe_liveness(
        "127.0.0.1", 19899, attempts=5, gap_s=0, transport=httpx.MockTransport(handler)
    )
    assert res.living is True
    assert calls["n"] == 1


@pytest.mark.parametrize(
    "bind_host,expected_host",
    [("0.0.0.0", "127.0.0.1"), ("", "127.0.0.1"), ("::", "::1")],
)
async def test_probe_wildcard_uses_loopback(bind_host, expected_host):
    seen = {}

    def handler(request):
        seen["host"] = request.url.host
        return httpx.Response(200, json=SERVING)

    await P.probe_liveness(
        bind_host, 19899, attempts=1, gap_s=0, transport=httpx.MockTransport(handler)
    )
    assert seen["host"] == expected_host


async def test_probe_uses_path():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json=SERVING)

    await P.probe_liveness(
        "127.0.0.1", 19899, path="/custom/livez", attempts=1, gap_s=0,
        transport=httpx.MockTransport(handler),
    )
    assert seen["path"] == "/custom/livez"


# ── S1: ambient proxy env must never affect the probe ──────────────────


class _CaptureClient:
    """Fake ``httpx.AsyncClient`` capturing constructor kwargs + serving 200."""

    last_kwargs: dict = {}

    def __init__(self, **kwargs):
        type(self).last_kwargs = dict(kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        return httpx.Response(200, json=SERVING)


async def test_probe_disables_ambient_proxy_env(monkeypatch):
    """S1: ``trust_env=False`` — ambient ``HTTP_PROXY``/``ALL_PROXY`` must never
    route the loopback probe through a proxy and turn a healthy satellite into
    "not living" (the kill path)."""
    _CaptureClient.last_kwargs = {}
    monkeypatch.setattr(httpx, "AsyncClient", _CaptureClient)
    res = await P.probe_liveness("127.0.0.1", 19899, attempts=1, gap_s=0)
    assert _CaptureClient.last_kwargs.get("trust_env") is False
    assert res.living is True


async def test_probe_disables_ambient_proxy_env_with_transport(monkeypatch):
    """S1: ``trust_env`` is False in the TRANSPORT-injected path too, and the
    injected transport still rides along."""
    _CaptureClient.last_kwargs = {}
    monkeypatch.setattr(httpx, "AsyncClient", _CaptureClient)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=SERVING))
    res = await P.probe_liveness(
        "127.0.0.1", 19899, attempts=1, gap_s=0, transport=transport
    )
    assert _CaptureClient.last_kwargs.get("trust_env") is False
    assert _CaptureClient.last_kwargs.get("transport") is transport
    assert res.living is True


# ── M7: a bad bind_port is a plain not-living result (inside the guard) ──
@pytest.mark.parametrize("bad_port", ["not-a-port", None, 0, -1, 70000, "99999"])
async def test_bad_bind_port_is_plain_not_living(bad_port):
    """M7: the port coercion/validation runs INSIDE the never-raise guard —
    a bad port returns a not-living ProbeResult, never a raw exception."""
    res = await P.probe_liveness("127.0.0.1", bad_port, attempts=1, gap_s=0)
    assert res.living is False
    assert res.status_code is None
    assert res.body is None
    assert res.attempts == 0
    assert "bind_port" in res.detail


async def test_string_port_is_still_coerced():
    """M7 keeps the coercion: a numeric-string port builds the same URL."""
    seen: dict = {}

    def handler(request):
        seen["port"] = request.url.port
        return httpx.Response(200, json=SERVING)

    res = await P.probe_liveness(
        "127.0.0.1", "19899", attempts=1, gap_s=0, transport=httpx.MockTransport(handler)
    )
    assert res.living is True
    assert seen["port"] == 19899


def test_build_url_rejects_out_of_range_port():
    with pytest.raises(ValueError):
        P._build_url("127.0.0.1", 0, "/views/livez")
    with pytest.raises(ValueError):
        P._build_url("127.0.0.1", 70000, "/views/livez")
