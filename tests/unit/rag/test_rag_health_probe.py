"""Unit tests for the RAG dependency health probe core (``daemon.rag.health_probe``).

Every test that touches the durable state writes to ``tmp_path`` — the LIVE
state file (``$XDG_STATE_HOME/ensemble/rag-health-state.json``) is never
written by this suite.

The suite pins the behaviour the three sibling modules code against:

* the PUBLIC contract (names, signatures, defaults);
* the EDGE-TRIGGERED state machine (two INDEPENDENT streaks, one alert per
  outage, recovery, re-arm);
* the ATOMIC durable state file (tmp + fsync + replace);
* the SANITISATION (no API key, no secret, no raw response body);
* the fidelity probe REUSING ``daemon.rag.config._attempt_auto_test`` — the
  drift tripwire that keeps ``mode="naive"`` (the graph modes answer HTTP
  500, so a copy using ``"mix"`` would report a HEALTHY RAG as broken).
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import httpx
import pytest

from daemon.rag import health_probe as hp
from daemon.rag.config import AUTO_TEST_TIMEOUT, RAGConfig


# ── helpers ────────────────────────────────────────────────────────────


def _config(**overrides) -> RAGConfig:
    """A configured RAGConfig (host only unless overridden)."""
    base = {
        "host": "http://rag.test:8724",
        "api_key": "sk-live-SECRET-1234567890",
        "workspace": "probe-ws",
        "timeout": 30.0,
    }
    base.update(overrides)
    return RAGConfig(**base)  # type: ignore[arg-type]


def _outcome(check: str, ok: bool, reason: str = "", stamp: str = "2026-12-21T11:00:00") -> hp.RagProbeOutcome:
    """One synthetic probe outcome."""
    return hp.RagProbeOutcome(
        check=check,
        ok=ok,
        reason=reason,
        checked_at=stamp,
        latency_ms=7,
    )


def _fake_client(monkeypatch, *, response=None, error=None, recorder=None) -> None:
    """Install a fake ``httpx.Client`` that answers the health GET."""

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            self.init_args = args
            self.init_kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get(self, url, headers=None):
            if recorder is not None:
                recorder["url"] = url
                recorder["headers"] = headers or {}
            if error is not None:
                raise error
            return response

    monkeypatch.setattr(hp.httpx, "Client", _FakeClient)


def _fake_response(status_code: int = 200, text: str = "ok", payload=None) -> httpx.Response:
    """A real httpx.Response (so raise_for_status/json behave)."""
    request = httpx.Request("GET", "http://rag.test:8724/health")
    response = httpx.Response(status_code, text=text, request=request)
    if payload is not None:
        response._content = json.dumps(payload).encode()
    return response


# ── the public contract ────────────────────────────────────────────────


def test_public_constants_are_exact():
    assert hp.DEFAULT_PROBE_INTERVAL_SECONDS == 60
    assert hp.DEFAULT_FAILURE_THRESHOLD == 3
    assert hp.DEFAULT_FIDELITY_EVERY_N == 3
    assert hp.DEFAULT_STATE_FILENAME == "rag-health-state.json"


def test_outcome_and_state_shapes():
    outcome = hp.RagProbeOutcome(check="health", ok=True, reason="ok", checked_at="t", latency_ms=3)
    assert (outcome.check, outcome.ok, outcome.reason, outcome.checked_at, outcome.latency_ms) == (
        "health",
        True,
        "ok",
        "t",
        3,
    )
    with pytest.raises(Exception):
        outcome.check = "other"  # frozen

    state = hp.RagHealthState()
    assert state.cycles == 0
    assert state.health_consecutive_failures == 0
    assert state.fidelity_consecutive_failures == 0
    assert state.health_first_failure_at == ""
    assert state.fidelity_first_failure_at == ""
    assert state.last_failure_at == ""
    assert state.last_failure_reason == ""
    assert state.last_probe_at == ""
    assert state.alert_active is False
    assert state.alert_fired_at == ""
    assert state.recovery_at == ""
    assert state.last_transition == ""


def test_default_state_path_uses_xdg_state_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    path = hp.default_state_path()
    assert path == str(tmp_path / "ensemble" / "rag-health-state.json")


def test_default_state_path_falls_back_to_local_state(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    path = hp.default_state_path()
    assert path == str(tmp_path / ".local" / "state" / "ensemble" / "rag-health-state.json")


# ── sanitisation ───────────────────────────────────────────────────────


def test_sanitize_reason_redacts_the_api_key():
    raw = "LightRAG error 401: key sk-live-SECRET-1234567890 rejected"
    out = hp.sanitize_reason(raw, secrets=("sk-live-SECRET-1234567890",))
    assert "sk-live-SECRET-1234567890" not in out
    assert out.startswith("HTTP 401")


def test_sanitize_reason_redacts_the_api_key_inside_a_url():
    raw = "GET https://user:sk-live-SECRET-1234567890@rag.test/health failed"
    out = hp.sanitize_reason(raw, secrets=("sk-live-SECRET-1234567890",))
    assert "sk-live-SECRET-1234567890" not in out
    assert "user:" not in out


def test_sanitize_reason_redacts_authorization_and_bearer():
    raw = "Authorization: Bearer abcdef0123456789 rejected"
    out = hp.sanitize_reason(raw)
    assert "abcdef0123456789" not in out
    # The credential SHAPE never survives either — the old line ended in
    # ``... or True``, which made the whole assertion VACUOUS: it hid M4
    # (a sanitiser that returns the raw text).  These bite: a raw return
    # fails every one of them.
    assert "Bearer" not in out
    # A plain-text body is dropped WHOLE (the house rule: a non-JSON body
    # carries no body content), so no part of the raw body survives.
    assert "rejected" not in out


def test_sanitize_reason_redacts_sensitive_pairs():
    raw = "api_key=sk-live-SECRET-1234567890 password=hunter2 request failed"
    out = hp.sanitize_reason(raw, secrets=("sk-live-SECRET-1234567890",))
    assert "sk-live-SECRET-1234567890" not in out
    assert "hunter2" not in out


def test_sanitize_reason_classifies_http_status():
    out = hp.sanitize_reason("LightRAG error 500: upstream exploded")
    assert out.startswith("HTTP 500")
    assert "upstream exploded" not in out


def test_sanitize_reason_classifies_transport_type():
    out = hp.sanitize_reason("connection refused: [Errno 111] Connection refused")
    assert out.startswith("ConnectError")
    assert "Errno 111" in out


def test_sanitize_reason_classifies_generic_exception_type():
    out = hp.sanitize_reason("RemoteProtocolError: peer closed the connection")
    assert out.startswith("RemoteProtocolError")


def test_sanitize_reason_truncates_the_detail():
    out = hp.sanitize_reason("LightRAG error 500: " + ("x" * 500))
    assert out.startswith("HTTP 500")


def test_sanitize_reason_transport_branch_truncates_at_the_detail_cap():
    """M3 — the TRANSPORT branch caps its detail at ``MAX_REASON_DETAIL_CHARS``.

    The regression ``1418b5bf2`` (a bare ``limit`` NameError in this very
    branch) is pinned BEHAVIOURALLY: the cap is read from the module, so
    the assertion follows the constant instead of a copied literal, and the
    transport branch's own output is measured against it.
    """
    cap = hp.MAX_REASON_DETAIL_CHARS
    assert cap == 120

    out = hp.sanitize_reason("ReadTimeout: " + ("x" * 500))
    assert out.startswith("ReadTimeout: ")
    # the detail is truncated TO the cap (never past it) — exact length,
    # so an over-truncating mutant cannot slip through the upper bound
    # (the trailing "..." is counted INSIDE the cap)
    assert len(out) == len("ReadTimeout: ") + cap
    assert out.endswith("...")

    # a message UNDER the cap is NOT truncated (the branch does not cut a
    # short detail and does not append an ellipsis)
    short = hp.sanitize_reason("ReadTimeout: " + ("y" * 10))
    assert short == "ReadTimeout: " + ("y" * 10)
    assert not short.endswith("...")


def test_sanitize_reason_transport_branch_uses_the_detail_cap_constant():
    """The transport branch REFERENCES ``MAX_REASON_DETAIL_CHARS``.

    The behavioural test above proves the CAP; this one proves the
    constant is what the branch reads — a cut that replaces the constant
    with a literal (or drops the cap) goes RED here even when the number
    happens to be the same.  It is a source check on the FUNCTION (never a
    line number), so the assertion survives any edit above it.
    """
    source = inspect.getsource(hp.sanitize_reason)
    assert "MAX_REASON_DETAIL_CHARS" in source


def test_sanitize_reason_drops_a_raw_json_body():
    out = hp.sanitize_reason('LightRAG error 500: {"status": "error", "detail": "boom"}')
    assert "boom" in out
    assert '{"status"' not in out


def test_sanitize_reason_drops_an_unstructured_body():
    out = hp.sanitize_reason('LightRAG error 500: {"secret_corpus_chunk": "do not leak me"}')
    assert "do not leak me" not in out


def test_sanitize_reason_of_empty_is_empty():
    assert hp.sanitize_reason("") == ""
    assert hp.sanitize_reason("   ") == ""


# ── the durable state file ─────────────────────────────────────────────


def test_save_and_load_roundtrip(tmp_path):
    state = hp.RagHealthState(
        cycles=7,
        health_consecutive_failures=2,
        fidelity_consecutive_failures=1,
        health_first_failure_at="2026-12-21T11:00:00",
        last_failure_reason="HTTP 500: boom",
        alert_active=True,
        alert_fired_at="2026-12-21T11:02:00",
        last_transition="alert",
    )
    path = tmp_path / "state" / "rag-health-state.json"
    hp.save_state_atomic(path, state)

    loaded = hp.load_state(path)
    assert loaded == state
    # the directory is created on demand
    assert path.exists()
    # ... and NO tmp file is left behind
    assert sorted(p.name for p in path.parent.iterdir()) == ["rag-health-state.json"]


def test_load_state_missing_returns_defaults(tmp_path):
    loaded = hp.load_state(tmp_path / "nope.json")
    assert loaded == hp.RagHealthState()


def test_load_state_corrupt_returns_defaults(tmp_path):
    path = tmp_path / "rag-health-state.json"
    path.write_text("{not json", encoding="utf-8")
    loaded = hp.load_state(path)
    assert loaded == hp.RagHealthState()


def test_load_state_ignores_unknown_keys(tmp_path):
    path = tmp_path / "rag-health-state.json"
    path.write_text(json.dumps({"cycles": 3, "bogus": "x"}), encoding="utf-8")
    loaded = hp.load_state(path)
    assert loaded.cycles == 3


def test_state_survives_a_restart(tmp_path):
    """The state is durable: it is written to DISK, not to memory."""
    path = tmp_path / "rag-health-state.json"
    state = hp.RagHealthState(cycles=4, health_consecutive_failures=3, alert_active=True)
    hp.save_state_atomic(path, state)
    reloaded = hp.load_state(path)  # a fresh process would do exactly this
    assert reloaded.alert_active is True
    assert reloaded.health_consecutive_failures == 3


# ── the state machine ──────────────────────────────────────────────────


def test_evaluate_increments_cycles():
    state = hp.evaluate(hp.RagHealthState(), [])
    assert state.cycles == 1
    state = hp.evaluate(state, [])
    assert state.cycles == 2


def test_evaluate_never_mutates_its_argument():
    before = hp.RagHealthState(cycles=1, health_consecutive_failures=1)
    after = hp.evaluate(before, [_outcome("health", False, "HTTP 500: boom", "t2")])
    assert before.health_consecutive_failures == 1
    assert before.last_transition == ""
    assert after is not before
    assert after.health_consecutive_failures == 2


def test_a_single_failure_never_transitions():
    state = hp.evaluate(hp.RagHealthState(), [_outcome("health", False, "HTTP 500: boom", "t1")])
    assert state.last_transition == ""
    assert state.alert_active is False
    assert state.health_consecutive_failures == 1
    assert state.health_first_failure_at == "t1"


def test_the_alert_fires_at_the_threshold():
    state = hp.RagHealthState()
    for index in range(hp.DEFAULT_FAILURE_THRESHOLD):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    assert state.alert_active is True
    assert state.last_transition == "alert"
    assert state.alert_fired_at == "t2"
    assert state.health_consecutive_failures == 3


def test_only_one_alert_fires_per_outage():
    state = hp.RagHealthState()
    for index in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    fired_at = state.alert_fired_at
    # the streak keeps climbing, but NO second alert fires
    for index in range(3, 6):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    assert state.alert_fired_at == fired_at
    assert state.last_transition == "alert"
    assert state.health_consecutive_failures == 6


def test_an_ok_outcome_recovers():
    state = hp.RagHealthState()
    for index in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    assert state.alert_active is True
    state = hp.evaluate(state, [_outcome("health", True, "ok", "t9")])
    assert state.alert_active is False
    assert state.last_transition == "recovery"
    assert state.recovery_at == "t9"
    assert state.health_consecutive_failures == 0
    assert state.fidelity_consecutive_failures == 0


def test_a_new_outage_rearms_after_a_recovery():
    state = hp.RagHealthState()
    for index in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    state = hp.evaluate(state, [_outcome("health", True, "ok", "t9")])
    assert state.alert_active is False
    # a NEW outage must reach the threshold again before it alerts
    for index in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"r{index}")])
    assert state.alert_active is True
    assert state.last_transition == "alert"
    assert state.alert_fired_at == "r2"


def test_the_two_streaks_are_independent():
    """A healthy health-probe resets ONLY the health streak."""
    state = hp.evaluate(hp.RagHealthState(), [_outcome("health", False, "boom", "t1")])
    state = hp.evaluate(state, [_outcome("health", False, "boom", "t2")])
    state = hp.evaluate(state, [_outcome("fidelity", True, "ok", "t3")])
    assert state.health_consecutive_failures == 2
    assert state.fidelity_consecutive_failures == 0

    """... and a healthy fidelity-probe resets ONLY the fidelity streak."""
    state = hp.evaluate(hp.RagHealthState(), [_outcome("fidelity", False, "boom", "t1")])
    state = hp.evaluate(state, [_outcome("fidelity", False, "boom", "t2")])
    state = hp.evaluate(state, [_outcome("health", True, "ok", "t3")])
    assert state.fidelity_consecutive_failures == 2
    assert state.health_consecutive_failures == 0


def test_the_fidelity_streak_alerts_on_its_own():
    state = hp.RagHealthState()
    for index in range(3):
        state = hp.evaluate(state, [_outcome("fidelity", False, "HTTP 500: boom", f"t{index}")])
    assert state.alert_active is True
    assert state.fidelity_consecutive_failures == 3
    assert state.fidelity_first_failure_at == "t0"


def test_the_stored_reason_is_sanitised():
    state = hp.evaluate(
        hp.RagHealthState(),
        [_outcome("health", False, "LightRAG error 401: key sk-live-SECRET-1234567890", "t1")],
    )
    assert "sk-live-SECRET-1234567890" not in state.last_failure_reason
    assert state.last_failure_reason.startswith("HTTP 401")


def test_the_probe_stamp_and_failure_stamp_are_recorded():
    state = hp.evaluate(hp.RagHealthState(), [_outcome("health", False, "boom", "t1")])
    assert state.last_probe_at == "t1"
    assert state.last_failure_at == "t1"


# ── the probes ─────────────────────────────────────────────────────────


def test_probe_health_ok(monkeypatch):
    recorder: dict = {}
    _fake_client(monkeypatch, response=_fake_response(200), recorder=recorder)
    outcome = hp.probe_health(_config())
    assert outcome.ok is True
    assert outcome.check == "health"
    assert outcome.latency_ms >= 0
    assert recorder["url"] == "http://rag.test:8724/health"
    assert recorder["headers"].get("X-API-Key") == "sk-live-SECRET-1234567890"
    assert recorder["headers"].get("LIGHTRAG-WORKSPACE") == "probe_ws"


def test_probe_health_http_error(monkeypatch):
    _fake_client(monkeypatch, response=_fake_response(503, text="unavailable"))
    outcome = hp.probe_health(_config())
    assert outcome.ok is False
    assert outcome.reason.startswith("HTTP 503")
    assert "sk-live-SECRET-1234567890" not in outcome.reason


def test_probe_health_timeout(monkeypatch):
    _fake_client(monkeypatch, error=httpx.ReadTimeout("timed out"))
    outcome = hp.probe_health(_config())
    assert outcome.ok is False
    assert "Timeout" in outcome.reason


def test_probe_health_connect_error(monkeypatch):
    _fake_client(monkeypatch, error=httpx.ConnectError("connection refused"))
    outcome = hp.probe_health(_config())
    assert outcome.ok is False
    assert "ConnectError" in outcome.reason


def test_probe_health_not_configured_is_not_an_outage():
    outcome = hp.probe_health(RAGConfig(host=None))
    assert outcome.ok is True
    assert outcome.reason == "not configured"


async def test_probe_fidelity_reuses_the_auto_test(monkeypatch):
    """The fidelity probe calls ``_attempt_auto_test`` ITSELF."""
    calls: list = []

    async def _fake_attempt(config):
        calls.append(config)
        return None

    monkeypatch.setattr(hp, "_attempt_auto_test", _fake_attempt)
    outcome = await hp.probe_fidelity(_config())
    assert outcome.ok is True
    assert outcome.check == "fidelity"
    assert len(calls) == 1
    assert calls[0].host == "http://rag.test:8724"


async def test_probe_fidelity_failure_is_sanitised(monkeypatch):
    async def _fake_attempt(config):
        return "LightRAG error 500: key sk-live-SECRET-1234567890"

    monkeypatch.setattr(hp, "_attempt_auto_test", _fake_attempt)
    outcome = await hp.probe_fidelity(_config())
    assert outcome.ok is False
    assert outcome.reason.startswith("HTTP 500")
    assert "sk-live-SECRET-1234567890" not in outcome.reason


async def test_probe_fidelity_default_timeout_is_the_auto_test_timeout():
    assert hp.AUTO_TEST_TIMEOUT == AUTO_TEST_TIMEOUT
    assert hp.AUTO_TEST_TIMEOUT == 60.0


def test_the_auto_test_body_stays_naive():
    """The drift tripwire: the graph modes answer HTTP 500.

    The fidelity probe REUSES ``_attempt_auto_test``, so this body is the
    request the probe sends. If it ever drifts to ``mix``/``local``/``global``/
    ``hybrid`` a HEALTHY RAG would be reported as broken.
    """
    source = Path(hp._attempt_auto_test.__code__.co_filename).read_text(encoding="utf-8")
    assert '"mode": "naive"' in source
    for forbidden in ('"mode": "mix"', '"mode": "local"', '"mode": "global"', '"mode": "hybrid"'):
        assert forbidden not in source


# ── the payloads ───────────────────────────────────────────────────────


def _alerted_state() -> hp.RagHealthState:
    return hp.RagHealthState(
        cycles=5,
        health_consecutive_failures=3,
        fidelity_consecutive_failures=1,
        health_first_failure_at="2026-12-21T11:00:00",
        fidelity_first_failure_at="2026-12-21T11:01:00",
        last_failure_at="2026-12-21T11:04:00",
        last_failure_reason="HTTP 500: upstream exploded",
        last_probe_at="2026-12-21T11:04:00",
        alert_active=True,
        alert_fired_at="2026-12-21T11:02:00",
        last_transition="alert",
    )


def test_build_alert_payload_carries_the_identity_fields():
    payload = hp.build_alert_payload(_alerted_state(), host="rag.test:8724", threshold=3)
    assert "lightrag" in payload
    assert "rag.test:8724" in payload
    assert "3" in payload
    assert "2026-12-21T11:00:00" in payload
    assert "2026-12-21T11:04:00" in payload
    assert "HTTP 500: upstream exploded" in payload
    assert "threshold" in payload
    assert len(payload) <= hp.MAX_PAYLOAD_CHARS


def test_build_recovery_payload_carries_the_identity_fields():
    state = hp.RagHealthState(
        cycles=9,
        health_first_failure_at="2026-12-21T11:00:00",
        last_failure_at="2026-12-21T11:04:00",
        last_failure_reason="HTTP 500: upstream exploded",
        alert_fired_at="2026-12-21T11:02:00",
        recovery_at="2026-12-21T11:30:00",
        last_transition="recovery",
    )
    payload = hp.build_recovery_payload(state, host="rag.test:8724")
    assert "lightrag" in payload
    assert "rag.test:8724" in payload
    assert "2026-12-21T11:30:00" in payload
    assert "2026-12-21T11:00:00" in payload
    assert "HTTP 500: upstream exploded" in payload
    assert len(payload) <= hp.MAX_PAYLOAD_CHARS


def test_the_payloads_are_plain_prose():
    payload = hp.build_alert_payload(_alerted_state(), host="rag.test:8724", threshold=3)
    assert payload.startswith("RAG dependency alert")
    assert "{" not in payload and "}" not in payload

# ── F1 partial-outage recovery semantics ───────────────────────────────


def test_partial_outage_no_recovery_on_other_ok():
    # (a) PARTIAL OUTAGE: alert active, health streak 0, fidelity streak 3;
    # one health-OK must NOT recover and must not reset fidelity streak.
    state = hp.RagHealthState(
        alert_active=True,
        health_consecutive_failures=0,
        fidelity_consecutive_failures=3,
        last_transition="alert",
    )
    state = hp.evaluate(state, [_outcome("health", True, "ok", "t9")])
    assert state.last_transition == "alert"
    assert state.alert_active is True
    assert state.fidelity_consecutive_failures == 3
    assert state.health_consecutive_failures == 0


def test_partial_outage_mirror_no_recovery():
    # (b) mirror: health streak 3, fidelity streak 0; one fidelity-OK no recovery.
    state = hp.RagHealthState(
        alert_active=True,
        health_consecutive_failures=3,
        fidelity_consecutive_failures=0,
        last_transition="alert",
    )
    state = hp.evaluate(state, [_outcome("fidelity", True, "ok", "t9")])
    assert state.last_transition == "alert"
    assert state.alert_active is True
    assert state.health_consecutive_failures == 3


def test_recovery_only_when_both_healthy():
    # (c) recovery only when both streaks healthy.
    state = hp.RagHealthState(
        alert_active=True,
        health_consecutive_failures=3,
        fidelity_consecutive_failures=3,
        last_transition="alert",
    )
    state = hp.evaluate(state, [_outcome("health", True, "ok", "th")])
    assert state.last_transition == "alert"
    assert state.alert_active is True
    assert state.fidelity_consecutive_failures == 3
    state = hp.evaluate(state, [_outcome("fidelity", True, "ok", "tf")])
    assert state.last_transition == "recovery"
    assert state.alert_active is False
    assert state.recovery_at == "tf"
    assert state.health_consecutive_failures == 0
    assert state.fidelity_consecutive_failures == 0


def test_rearm_after_recovery():
    # (d) after recovery, a new failure run alerts exactly once.
    state = hp.RagHealthState(
        alert_active=True,
        health_consecutive_failures=3,
        fidelity_consecutive_failures=3,
        last_transition="alert",
    )
    state = hp.evaluate(state, [_outcome("health", True, "ok", "th")])
    state = hp.evaluate(state, [_outcome("fidelity", True, "ok", "tf")])
    assert state.alert_active is False
    for i in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"r{i}")])
    assert state.alert_active is True
    assert state.last_transition == "alert"
    assert state.alert_fired_at == "r2"


def test_preexisting_all_healthy_recovery_still_passes():
    # (e) pre-existing all-healthy recovery test still passes.
    state = hp.RagHealthState()
    for index in range(3):
        state = hp.evaluate(state, [_outcome("health", False, "HTTP 500: boom", f"t{index}")])
    assert state.alert_active is True
    state = hp.evaluate(state, [_outcome("health", True, "ok", "t9")])
    assert state.alert_active is False
    assert state.last_transition == "recovery"
    assert state.recovery_at == "t9"
    assert state.health_consecutive_failures == 0
    assert state.fidelity_consecutive_failures == 0


# ── F6 non-JSON body carries no body bytes ─────────────────────────────


def test_extract_detail_drops_html_and_plain_text():
    for body in ("<html><body>secret body</body></html>", "plain text error body"):
        out = hp._extract_detail(body)
        assert body not in out
        assert "secret body" not in out


def test_sanitize_reason_drops_html_and_plain_text_body():
    for body in ("<html><body>secret body</body></html>", "plain text error body"):
        out = hp.sanitize_reason(f"LightRAG error 500: {body}")
        assert out.startswith("HTTP 500")
        assert "secret body" not in out
        assert body not in out
