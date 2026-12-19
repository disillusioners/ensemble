"""Auth session auto-refresh — daemon half (Emperor-approved).

POST /api/auth/refresh: public-probe tagged, fail-closed cookie
validation, existing CSRF predicate when it applies (origin comparator
+ REQUIRED x-csrf-token echo), unconditional DB expiry extension, fresh
Set-Cookie ensemble_sid+ensemble_csrf (Max-Age=session_ttl_seconds),
/me-shaped 200 body, ONE [AuthAudit] success line (subject only).
"""

from __future__ import annotations

import warnings
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from daemon.api import create_app
from daemon.auth.cookie import SESSION_COOKIE_NAME, CSRF_COOKIE_NAME
from tests.helpers.auth_fixture import attach_auth_state, on_auth_config
from tests.helpers.fake_oidc_stub import FakeOidcStub


@pytest.fixture()
def env(tmp_path):
    warnings.filterwarnings("ignore")
    stub = FakeOidcStub()
    cfg = on_auth_config()
    app = create_app(auth_config=cfg)
    attach_auth_state(app, cfg, stub, tmp_path)
    client = TestClient(app, base_url="http://testserver", follow_redirects=False)
    return client, app, stub


def _login(client):
    r = client.get("/api/auth/login", follow_redirects=False)
    assert r.status_code == 302
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    r = client.get(
        f"/api/auth/callback?code=abc&state={state}", follow_redirects=False
    )
    assert r.status_code == 302
    assert client.cookies.get(SESSION_COOKIE_NAME)
    return client


# ── (a) fail-closed cookie validation ────────────────────────────────


class TestMissingOrInvalidCookie:
    def test_missing_cookie_401(self, env):
        client, _, _ = env
        r = client.post("/api/auth/refresh")
        assert r.status_code == 401
        assert r.json()["error"] == "AUTH_REQUIRED"

    def test_garbage_cookie_401(self, env):
        client, _, _ = env
        client.cookies.set(SESSION_COOKIE_NAME, "garbage-not-a-session")
        r = client.post("/api/auth/refresh")
        assert r.status_code == 401
        assert r.json()["error"] == "AUTH_REQUIRED"

    def test_expired_row_401(self, env):
        client, app, _ = env
        _login(client)
        engine = app.state.auth_session_repository._engine
        sid = client.cookies.get(SESSION_COOKIE_NAME)
        with Session(engine) as session:
            from daemon.repositories.auth_session.models import AuthSession

            row = session.get(AuthSession, sid)
            assert row is not None
            row.expires_at = (
                datetime.now(timezone.utc) - timedelta(seconds=5)
            ).isoformat()
            session.add(row)
            session.commit()
        r = client.post("/api/auth/refresh")
        assert r.status_code == 401
        assert r.json()["error"] == "AUTH_REQUIRED"


# ── (b) CSRF ─────────────────────────────────────────────────────────


class TestCsrf:
    def test_origin_present_no_token_403_token_mismatch(self, env):
        client, _, _ = env
        _login(client)
        r = client.post(
            "/api/auth/refresh",
            headers={"Origin": "http://testserver"},
        )
        assert r.status_code == 403
        assert r.json()["error"] == "CSRF_TOKEN_MISMATCH"

    def test_wrong_token_403(self, env):
        client, _, _ = env
        _login(client)
        r = client.post(
            "/api/auth/refresh",
            headers={
                "Origin": "http://testserver",
                "X-CSRF-Token": "definitely-wrong",
            },
        )
        assert r.status_code == 403
        assert r.json()["error"] == "CSRF_TOKEN_MISMATCH"

    def test_evil_origin_403_origin_mismatch(self, env):
        client, _, _ = env
        _login(client)
        csrf = client.cookies.get(CSRF_COOKIE_NAME)
        r = client.post(
            "/api/auth/refresh",
            headers={
                "Origin": "https://evil.example",
                "X-CSRF-Token": csrf,
            },
        )
        assert r.status_code == 403
        assert r.json()["error"] == "CSRF_ORIGIN_MISMATCH"

    def test_machine_lane_no_origin_200(self, env):
        client, _, _ = env
        _login(client)
        # No Origin/Referer → CSRF-exempt (existing predicate).
        r = client.post("/api/auth/refresh")
        assert r.status_code == 200, r.text


# ── (c) happy path ───────────────────────────────────────────────────


class TestHappy:
    def test_body_shape_and_cookies_and_extension(self, env, caplog):
        client, app, _ = env
        _login(client)
        engine = app.state.auth_session_repository._engine
        sid = client.cookies.get(SESSION_COOKIE_NAME)
        with Session(engine) as session:
            from daemon.repositories.auth_session.models import AuthSession

            before = session.get(AuthSession, sid)
            assert before is not None
            before_expiry = before.expires_at

        csrf = client.cookies.get(CSRF_COOKIE_NAME)
        with caplog.at_level("INFO"):
            r = client.post(
                "/api/auth/refresh",
                headers={
                    "Origin": "http://testserver",
                    "X-CSRF-Token": csrf,
                },
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body.keys()) == {"subject", "scopes", "auth_method", "expires_at"}
        assert body["auth_method"] == "session"
        assert isinstance(body["scopes"], list)

        # Max-Age on both cookies
        set_cookies = r.headers.get_list("set-cookie")
        joined = " | ".join(set_cookies).lower()
        assert "ensemble_sid=" in joined
        assert "ensemble_csrf=" in joined
        for sc in set_cookies:
            low = sc.lower()
            if "ensemble_sid=" in low or "ensemble_csrf=" in low:
                assert "max-age=28800" in low, sc

        # DB extended
        with Session(engine) as session:
            from daemon.repositories.auth_session.models import AuthSession

            after = session.get(AuthSession, sid)
            assert after is not None
            assert after.expires_at > before_expiry

        # audit line
        audit_lines = [
            rec.message for rec in caplog.records
            if "session_refreshed" in rec.message
        ]
        assert len(audit_lines) == 1
        assert body["subject"] in audit_lines[0]
        # no cookie value substring
        assert sid not in audit_lines[0]
        assert csrf not in audit_lines[0]


# ── (d) only-when-present semantics intact on other routes ────────────


class TestOnlyWhenPresentIntact:
    def test_me_and_nonauth_state_changing_pass_without_token(self, env):
        client, app, _ = env
        _login(client)

        @app.post("/api/_probe_no_token")
        async def _probe():
            return {"ok": True}

        r = client.get("/api/auth/me")
        assert r.status_code == 200

        r = client.post(
            "/api/_probe_no_token",
            headers={"Origin": "http://testserver"},
        )
        assert r.status_code == 200, r.text
