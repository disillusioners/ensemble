"""FIX-1 migration evidence: the POK judge reads finish_reason="length" intact.

Round 1 migrated ``_house_llm_call`` onto ``stream_text`` but left
``check_truncation`` at its default ``True``. The engine's Check 1
(``daemon/response_validation._is_truncated_response``) then raises
``LLMResponseValidationError`` inside the facade's retry scope (it is in
``TRANSIENT_EXCEPTIONS``), so the facade burned its transient budget and
re-raised; ``_house_llm_call`` only catches ``EmptyLLMResponseError``, so
``_call_judge_with_retry`` classified the answer ``llm_error``. Two
consequences: (a) a COMPLETE parseable verdict with finish_reason=length
was refused as llm_error (the exact 128-live-refusals defect M1 fixed);
(b) a parse failure with finish_reason=length classified llm_error, not
truncated, so the M1 escalated retry never fired. The M1 pins in round 1
used ``_install_scripted_seam`` and never reached ``validate_llm_response``
— that is why they stayed green.

The fix is ONE kwarg: ``check_truncation=False`` on the ``stream_text``
call, so the judge's M1 owns truncation classification. Everything else
is unchanged (total_cap_s=remaining, per_attempt=min(timeout_s,remaining),
cancel_grace_s=0.0, retry 3/2, sdk 0, site, sink, the pre-check, the error
contract, ``_call_judge_with_retry`` byte-identical).

Everything here is NETWORK-FREE: the outbound request is intercepted at the
httpx transport boundary with ``httpx.MockTransport`` (in-process, no ports,
no sockets, no live model). The M1 pins run through the ACTUAL facade —
``httpx.MockTransport`` SSE whose final chunk carries finish_reason="length",
NO ``_install_scripted_seam``, NO monkeypatching of
``validate_llm_response`` / ``classify_llm_errors`` / the facade; only
``http_client=`` is injected via the module-level ``stream_text`` wrapper
that forwards to the real helper.

Verification map:

* (1) length + COMPLETE parseable verdict JSON -> ``_call_judge_with_retry``
      ACCEPTS it on attempt 1 (verdict parsed; exactly ONE request; no
      retry; no POKGateUnavailable).
* (2) length + UNPARSEABLE body -> classified ``truncated`` -> the ONE
      retry is the ESCALATED attempt (attempt 2's request body carries the
      JSON-only clause in the system prompt and the larger max_tokens); if
      attempt 2 also fails -> POKGateUnavailable reason ``truncated``.
* (3) length + both fields empty -> ``truncated`` (M1's both-empty rule;
      exercised with the empty-response guard disabled, since with the
      guard ON the empty aggregate is Check 3 -> llm_error — see (5)).
* (4) MUTANTS (patch SOURCE -> RED -> restore byte-identical sha -> GREEN),
      both directions proven: M-1 remove ``check_truncation=False`` from the
      call -> (1) RED (llm_error) and (2) RED (llm_error instead of
      truncated/escalated); M-2 make ``_call_judge_with_retry`` classify a
      parse failure with finish_reason==length as ``unparsable`` instead of
      ``truncated`` -> (2) RED.
* (5) Check 3 unchanged through the wire: an empty response still ->
      llm_error (the existing empty test stays green).
* (6) exact-kwargs pin: ``check_truncation is False`` (everything else
      pinned as before); the drop-the-header mutation leg and the negative
      pins stay green.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

import httpx
import pytest

from daemon.services import embedded_llm_stream as els
from daemon.services import llm_stream_watchdog as wd
from daemon.services import pok_gate
from daemon.services.pok_gate import (
    JSON_ONLY_ESCALATION_CLAUSE,
    POKGateUnavailable,
    JudgePrompt,
    _call_judge_with_retry,
    _house_llm_call,
    parse_verdict_payload,
)
from daemon.services.pok_gate_timeout_resolver import (
    DEFAULT_GATE_MAX_TOKENS,
    reset_gate_timeout_resolver_for_tests,
)

# --- checkout-relative paths (portable) -------------------------------------
# The tree under test can live ANYWHERE (any checkout, any worktree). The
# file this module reads / mutates / restores is therefore derived from the
# module UNDER TEST — never from an absolute literal — so the tests run
# against the checkout that is actually executing them.
_POK_GATE_PATH = pathlib.Path(pok_gate.__file__).resolve()
_REPO_ROOT = _POK_GATE_PATH.parents[2]  # <repo>/daemon/services/pok_gate.py

PROXY_BASE_URL = "https://llm.test.local/v1"
SECRET_KEY = "sk-SECRET-KEY-4b8e"
MODEL = "quick"

SYSTEM_HALF = "SYSTEM-HALF: judge the write"
USER_HALF = "USER-HALF: slug s, body b, reason r"

_JUDGE_JSON = (
    '{"verdict": "ACCEPT", "family": "scope", "explanation": "ok", '
    '"alternative": null, "confidence": 0.9, "target_slug": null, '
    '"merged_body_proposal": null, "proposed_slug": null, "question": null}'
)

CONNECTED = b": connected\n\n"
HEARTBEAT = b": heartbeat\n\n"
DONE = b"data: [DONE]\n\n"

_USAGE = {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46}


def _chunk(delta, finish_reason=None, usage=None, model="test-model", cid="chatcmpl-pg-1"):
    c = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": 1735689600,
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    if usage is not None:
        c["usage"] = usage
    return c


def _sse_event(payload):
    return ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode("utf-8")


def _sse_body(content, finish_reason="stop"):
    out = [CONNECTED]
    out.append(_sse_event(_chunk({"role": "assistant"})))
    if content:
        out.append(_sse_event(_chunk({"content": content})))
        out.append(HEARTBEAT)
    out.append(_sse_event(_chunk({}, finish_reason=finish_reason, usage=_USAGE)))
    out.append(DONE)
    return b"".join(out)


class _WireTap:
    def __init__(self, content=_JUDGE_JSON, finish_reason="stop"):
        self.bodies = []
        self.headers = []
        self._content = content
        self._finish_reason = finish_reason

    def handler(self, request):
        body = json.loads(request.content)
        self.bodies.append(body)
        self.headers.append(dict(request.headers))
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=_sse_body(self._content, self._finish_reason),
                request=request,
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            content=json.dumps(
                {
                    "id": "chatcmpl-pg-1",
                    "object": "chat.completion",
                    "created": 1735689600,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": self._content},
                            "finish_reason": self._finish_reason,
                        }
                    ],
                    "usage": _USAGE,
                }
            ).encode("utf-8"),
            request=request,
        )


class _ErrorTap:
    def __init__(self, status_code=500):
        self.status_code = status_code
        self.requests = 0

    def handler(self, request):
        self.requests += 1
        return httpx.Response(
            self.status_code,
            headers={"Content-Type": "application/json"},
            content=b'{"error": "boom"}',
            request=request,
        )


class _CustomSseTap:
    """Transport handler serving a caller-built SSE body (records the
    bodies)."""

    def __init__(self, sse):
        self.bodies = []
        self._sse = sse

    def handler(self, request):
        self.bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=self._sse,
            request=request,
        )


class _EndlessHeartbeat(httpx.SyncByteStream):
    """An in-flight SSE stream that NEVER finishes: it keeps emitting the
    proxy's heartbeat comments until it is cancelled/closed."""

    def __init__(self, interval_s=0.02):
        self._interval = interval_s
        self._closed = False
        self.yields = 0
        self.close_calls = 0

    def __iter__(self):
        yield CONNECTED
        while not self._closed:
            time.sleep(self._interval)
            self.yields += 1
            yield HEARTBEAT

    def close(self):
        self._closed = True
        self.close_calls += 1


class _ScriptedTap:
    """Transport handler serving a fresh scripted stream per request."""

    def __init__(self, stream_factory):
        self._factory = stream_factory
        self.bodies = []
        self.streams = []

    def handler(self, request):
        self.bodies.append(json.loads(request.content))
        stream = self._factory()
        self.streams.append(stream)
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            stream=stream,
            request=request,
        )


def _watchdog_client(tap):
    """The production client shape: the watchdog transport registers the
    in-flight SSE response with the cancel scope (so the cap can CANCEL)."""
    return httpx.Client(
        transport=wd.WatchdogHTTPTransport(httpx.MockTransport(tap.handler)),
        base_url=PROXY_BASE_URL,
    )


def _mock_client(tap):
    return httpx.Client(transport=httpx.MockTransport(tap.handler), base_url=PROXY_BASE_URL)


def _install_real_seam(monkeypatch, client):
    real = els.stream_text

    def _wrapper(**kwargs):
        kwargs.setdefault("http_client", client)
        return real(**kwargs)

    monkeypatch.setattr(pok_gate, "stream_text", _wrapper)


def _llm_config(**extra):
    cfg = {"api_key": SECRET_KEY, "base_url": PROXY_BASE_URL}
    cfg.update(extra)
    return cfg


def _prompt():
    return JudgePrompt(system=SYSTEM_HALF, user=USER_HALF)


def _gate_call():
    return _call_judge_with_retry(
        _prompt(), llm_config=_llm_config(), llm_call=None, model=MODEL
    )


@pytest.fixture(autouse=True)
def _hermetic_gate_env(monkeypatch):
    import os

    from daemon.services import llm_failover
    from tenacity import wait_none

    for var in (
        "ENSEMBLE_POK_GATE_TIMEOUT_S",
        "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
        "POK_GATE_MAX_TOKENS",
    ):
        os.environ.pop(var, None)
    reset_gate_timeout_resolver_for_tests()
    monkeypatch.setattr(
        llm_failover, "wait_exponential_jitter", lambda: wait_none()
    )
    yield
    for var in (
        "ENSEMBLE_POK_GATE_TIMEOUT_S",
        "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
        "POK_GATE_MAX_TOKENS",
    ):
        os.environ.pop(var, None)
    reset_gate_timeout_resolver_for_tests()


def _fast_wall(monkeypatch, cap_s=5.0):
    monkeypatch.setattr(pok_gate, "get_gate_wall_clock_cap_s", lambda: cap_s)
    monkeypatch.setattr(pok_gate, "get_gate_timeout_s", lambda: cap_s)
    monkeypatch.setattr(pok_gate, "get_gate_max_retries", lambda: 1)


def _assert_wire(tap):
    assert len(tap.bodies) == 1
    body = tap.bodies[0]
    assert body.get("stream") is True
    headers = tap.headers[0]
    assert headers.get("x-proxy-app") == "ensemble"
    assert headers.get("x-proxy-interleaved-thinking") == "True"
    assert headers.get("x-llmproxy-buffer-response") == "true"
    assert body.get("model") == MODEL
    assert body.get("temperature") == 0.0
    wire_cap = body.get("max_tokens")
    if wire_cap is None:
        wire_cap = body.get("max_completion_tokens")
    assert wire_cap == DEFAULT_GATE_MAX_TOKENS
    assert body.get("messages") == [
        {"role": "system", "content": SYSTEM_HALF},
        {"role": "user", "content": USER_HALF},
    ]


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# (i) WIRE leg through the REAL helper
# ---------------------------------------------------------------------------


class TestWireLegThroughTheRealHelper:
    def test_wire_carries_stream_identity_and_the_judge_request(
        self, monkeypatch
    ) -> None:
        """(i) ONE request through the REAL ``stream_text``: ``stream: true``,
        the proxy identity pair + buffer header, the model, temperature 0.0,
        the completion cap and the system+user messages — and the aggregated
        answer comes back as the JudgeAnswer. The shape sink carries the
        content-free shape key set (never the verdict text)."""
        tap = _WireTap()
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        sink: dict = {}
        try:
            answer = _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=10.0,
                wall_clock_cap_s=10.0,
                shape_sink=sink,
            )
        finally:
            client.close()

        _assert_wire(tap)
        assert parse_verdict_payload(answer)["verdict"] == "ACCEPT"
        assert sink["model"] == MODEL
        assert sink["finish_reason"] == "stop"
        assert sink["content_len"] == len(_JUDGE_JSON)
        assert sink["reasoning_len"] == 0
        assert "response_model" in sink and "response_id" in sink
        # Known semantic delta (diagnostic-only): response_id is the
        # LangChain aggregated id, not the provider chatcmpl-… id.
        assert str(sink["response_id"]).startswith("lc_run--")
        # CONTENT-FREE sink: the verdict text never lands in the shape sink.
        assert "content" not in sink
        assert "reasoning_content" not in sink

    def test_a_judge_payload_streamed_in_chunks_parses_to_the_verdict(
        self, monkeypatch
    ) -> None:
        """(i) The verdict arrives through the SSE aggregation (comments
        interleaved) and survives to the parser."""
        tap = _WireTap()
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        try:
            answer = _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=10.0,
                wall_clock_cap_s=10.0,
            )
        finally:
            client.close()
        assert parse_verdict_payload(answer)["verdict"] == "ACCEPT"
        assert parse_verdict_payload(answer)["family"] == "scope"


# (1) length + complete parseable verdict -> ACCEPTED on attempt 1
# ---------------------------------------------------------------------------


class TestLengthCompleteVerdictAccepted:
    def test_length_with_complete_parseable_verdict_is_accepted_on_attempt_one(
        self, monkeypatch
    ):
        tap = _WireTap(content=_JUDGE_JSON, finish_reason="length")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            raw = _gate_call()
        finally:
            client.close()
        assert parse_verdict_payload(raw)["verdict"] == "ACCEPT"
        assert parse_verdict_payload(raw)["family"] == "scope"
        # exactly ONE request, no retry, no POKGateUnavailable
        assert len(tap.bodies) == 1


# ---------------------------------------------------------------------------
# (2) length + unparseable -> truncated, escalated retry
# ---------------------------------------------------------------------------


class TestLengthUnparseableTruncatedEscalates:
    def test_length_with_unparseable_body_classifies_truncated_and_escalates(
        self, monkeypatch
    ):
        tap = _WireTap(content="total garbage not json", finish_reason="length")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "truncated"
        assert len(tap.bodies) == 2
        # escalated attempt: JSON-only clause in the system prompt + bigger cap
        assert tap.bodies[1]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        assert not tap.bodies[0]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        cap0 = tap.bodies[0].get("max_tokens")
        if cap0 is None:
            cap0 = tap.bodies[0].get("max_completion_tokens")
        cap1 = tap.bodies[1].get("max_tokens")
        if cap1 is None:
            cap1 = tap.bodies[1].get("max_completion_tokens")
        assert cap1 > cap0
        assert cap1 == 16384


# ---------------------------------------------------------------------------
# (3) length + both fields empty -> truncated (guard disabled)
# ---------------------------------------------------------------------------


class TestLengthBothEmptyTruncated:
    def test_length_with_both_fields_empty_is_truncated(self, monkeypatch):
        from daemon.response_validation import install_empty_guard_config

        install_empty_guard_config(enabled=False, compaction_skip=False)
        try:
            tap = _WireTap(content="", finish_reason="length")
            client = _mock_client(tap)
            _install_real_seam(monkeypatch, client)
            _fast_wall(monkeypatch)
            try:
                with pytest.raises(POKGateUnavailable) as excinfo:
                    _gate_call()
            finally:
                client.close()
            assert excinfo.value.reason == "truncated"
        finally:
            install_empty_guard_config(enabled=True, compaction_skip=False)
            reset_gate_timeout_resolver_for_tests()


# ---------------------------------------------------------------------------
# (5) Check 3 unchanged through the wire: empty -> llm_error
# ---------------------------------------------------------------------------


class TestEmptyResponseStillLlmError:
    def test_an_empty_response_classifies_llm_error(self, monkeypatch):
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "llm_error"

    def test_an_empty_response_records_the_empty_shape_and_the_typed_valueerror(
        self, monkeypatch
    ):
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        sink = {}
        try:
            with pytest.raises(ValueError) as excinfo:
                _house_llm_call(
                    _llm_config(),
                    _prompt(),
                    model=MODEL,
                    timeout_s=10.0,
                    wall_clock_cap_s=10.0,
                    shape_sink=sink,
                )
        finally:
            client.close()
        assert "pok_gate_response_empty: no choices" in str(excinfo.value)
        assert sink["model"] == MODEL
        assert sink["content_len"] == 0
        assert sink["reasoning_len"] == 0
        assert sink["finish_reason"] is None
        # content-free sink: no raw text leaked
        assert "content" not in sink
        assert "reasoning_content" not in sink


# ---------------------------------------------------------------------------
# (6) exact-kwargs pin (real seam)
# ---------------------------------------------------------------------------


class TestExactKwargsShipped:
    def test_the_exact_stream_text_kwargs_shipped(self, monkeypatch):
        # scripted seam is fine here: this pins the kwargs the judge HANDS
        # the seam, which are computed before any wire traffic.
        calls = []
        remaining_script = [{"content": _JUDGE_JSON, "finish_reason": "stop"}]

        def _fake(**kwargs):
            calls.append(dict(kwargs))
            return _JUDGE_JSON

        monkeypatch.setattr(pok_gate, "stream_text", _fake)
        deadline = time.monotonic() + 0.5
        _house_llm_call(
            _llm_config(base_url_backup="https://backup.test.local/v1"),
            _prompt(),
            model=MODEL,
            timeout_s=600.0,
            wall_clock_cap_s=600.0,
            deadline=deadline,
        )
        assert len(calls) == 1
        kwargs = calls[0]
        assert kwargs["total_cap_s"] <= 0.5 + 1e-3
        assert kwargs["total_cap_s"] > 0.0
        assert kwargs["total_cap_s"] < 1.0
        assert kwargs["per_attempt_timeout_s"] == min(600.0, kwargs["total_cap_s"])
        assert kwargs["per_attempt_timeout_s"] < 600.0
        assert kwargs["cancel_grace_s"] == 0.0
        assert kwargs["transient_max"] == 3
        assert kwargs["timeout_max"] == 2
        assert kwargs["sdk_max_retries"] == 0
        assert kwargs["site"] == "pok_gate.judge"
        assert kwargs["check_truncation"] is False
        assert kwargs["model"] == MODEL
        assert kwargs["temperature"] == 0.0
        assert kwargs["max_tokens"] == DEFAULT_GATE_MAX_TOKENS
        assert kwargs["messages"] == [
            {"role": "system", "content": SYSTEM_HALF},
            {"role": "user", "content": USER_HALF},
        ]
        assert kwargs["llm_config"] == {
            "base_url": PROXY_BASE_URL,
            "base_url_backup": "https://backup.test.local/v1",
            "api_key": SECRET_KEY,
        }


# ---------------------------------------------------------------------------
class TestDeadlineFencePins:
    def test_no_deadline_uses_the_calls_own_wall_window(self, monkeypatch) -> None:
        """(ii) ``deadline=None`` (a direct call outside the judge cycle):
        the wall window is measured from THIS call — the request is bounded
        either way. Driven through the REAL wire: the call completes inside
        the 2 s wall and exactly one request is made."""
        tap = _WireTap()
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        try:
            answer = _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=30.0,
                wall_clock_cap_s=2.0,
            )
        finally:
            client.close()
        assert parse_verdict_payload(answer)["verdict"] == "ACCEPT"
        assert len(tap.bodies) == 1

    def test_a_spent_deadline_aborts_before_any_request(self, monkeypatch) -> None:
        """(ii) The fail-closed pre-check, verbatim: a non-positive
        remaining wall raises ``POKGateUnavailable("timeout")`` BEFORE any
        request is made (the transport sees ZERO requests)."""
        tap = _WireTap()
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _house_llm_call(
                    _llm_config(),
                    _prompt(),
                    model=MODEL,
                    timeout_s=600.0,
                    wall_clock_cap_s=600.0,
                    deadline=time.monotonic() - 0.001,
                )
        finally:
            client.close()
        assert excinfo.value.reason == "timeout"
        assert tap.bodies == [], "no request may be made once the wall is spent"

    def test_no_config_never_reaches_out(self, monkeypatch) -> None:
        """The no-config guard survives the swap: no base_url and no api_key
        ⇒ ``POKGateUnavailable("llm_error")`` with NO request on the wire."""
        tap = _WireTap()
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _house_llm_call(
                    {}, _prompt(), model=MODEL, timeout_s=10.0, wall_clock_cap_s=10.0
                )
        finally:
            client.close()
        assert excinfo.value.reason == "llm_error"
        assert tap.bodies == []


class TestClassificationThroughTheRealHelper:
    def _pin_fast_wall(self, monkeypatch, cap_s=5.0):
        """Drive the judge cycle with a fast wall (the resolver clamps env
        values up to 30 s, so the getters are patched directly)."""
        monkeypatch.setattr(pok_gate, "get_gate_wall_clock_cap_s", lambda: cap_s)
        monkeypatch.setattr(pok_gate, "get_gate_timeout_s", lambda: cap_s)
        monkeypatch.setattr(pok_gate, "get_gate_max_retries", lambda: 1)

    def test_a_hanging_sse_stream_classifies_timeout(self, monkeypatch) -> None:
        """(ii) An SSE stream that only ever heartbeats under a 0.5 s
        deadline: the helper's hard cap fires (``EmbeddedLLMTimeout`` — a
        ``TimeoutError``, hence the gate's timeout leg), the cycle retries
        once, and the spent wall ends the gate with
        ``POKGateUnavailable("timeout")``. ONE request is made; the retry
        dies at the wall, not at the provider."""
        assert issubclass(els.EmbeddedLLMTimeout, TimeoutError)
        stream = _EndlessHeartbeat()
        tap = _ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        monkeypatch.setattr(pok_gate, "get_gate_wall_clock_cap_s", lambda: 0.5)
        monkeypatch.setattr(pok_gate, "get_gate_timeout_s", lambda: 600.0)
        monkeypatch.setattr(pok_gate, "get_gate_max_retries", lambda: 1)
        _install_real_seam(monkeypatch, client)
        started = time.monotonic()
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
            elapsed = time.monotonic() - started
        finally:
            client.close()
            wd.reset_registry()

        assert excinfo.value.reason == "timeout"
        assert excinfo.value.code == "pok_gate_unavailable"
        # The cap fired (not an instant error) and the whole cycle stayed
        # near the 0.5 s wall — never a full per-attempt budget.
        assert elapsed >= 0.4, f"the cap must not fire early ({elapsed:.2f}s)"
        assert elapsed < 5.0, (
            f"the cycle outlived the wall ({elapsed:.2f}s) — the per-attempt "
            "timeout ran instead of the total cap"
        )
        assert stream.yields > 3, "the stream must have kept heartbeating"
        # ONE request: the gate's retry found the wall spent and aborted.
        assert len(tap.bodies) == 1

    def test_an_http_error_classifies_llm_error(self, monkeypatch) -> None:
        """(ii) An HTTP error exhausts the facade's retry budget and the
        gate classifies it ``llm_error`` (D2 fail-closed), then retries once
        before surfacing."""
        tap = _ErrorTap(500)
        client = _mock_client(tap)
        self._pin_fast_wall(monkeypatch)
        _install_real_seam(monkeypatch, client)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "llm_error"
        assert tap.requests >= 1


# drop-the-header mutation leg (kept green)
# ---------------------------------------------------------------------------


class TestDropTheHeaderMutationLeg:
    def test_dropping_x_proxy_app_turns_the_wire_assertion_red_then_green(
        self, monkeypatch
    ):
        real_headers = els._proxy_default_headers

        def mutant(llm_config, headers):
            out = real_headers(llm_config, headers)
            out.pop("x-proxy-app", None)
            return out

        els._proxy_default_headers = mutant
        try:
            tap = _WireTap()
            client = _mock_client(tap)
            _install_real_seam(monkeypatch, client)
            try:
                _house_llm_call(
                    _llm_config(),
                    _prompt(),
                    model=MODEL,
                    timeout_s=10.0,
                    wall_clock_cap_s=10.0,
                )
            finally:
                client.close()
        finally:
            els._proxy_default_headers = real_headers

        with pytest.raises(AssertionError):
            _assert_wire(tap)
        assert "x-proxy-app" not in tap.headers[0]

        tap2 = _WireTap()
        client2 = _mock_client(tap2)
        _install_real_seam(monkeypatch, client2)
        try:
            _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=10.0,
                wall_clock_cap_s=10.0,
            )
        finally:
            client2.close()
        _assert_wire(tap2)


# ---------------------------------------------------------------------------
# (4) MUTANTS — patch SOURCE -> RED -> restore byte-identical sha -> GREEN
# ---------------------------------------------------------------------------


def _run_pytest(nodeids):
    """Run the given nodeids in a subprocess; return the return code."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *nodeids,
        "-q",
        "--timeout=300",
        "-p",
        "no:cacheprovider",
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(_REPO_ROOT),
            "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
        },
    )
    return proc.returncode, proc.stdout + proc.stderr


class TestMutants:
    def test_m1_removing_check_truncation_false_turns_the_real_wire_red(
        self, monkeypatch
    ):
        """M-1: dropping ``check_truncation=False`` from the call makes
        (1) classify llm_error (the verdict is refused) and (2) classify
        llm_error instead of truncated/escalated. The restored WIRE pin
        (a plain finish_reason="stop" answer) stays GREEN under M-1, so
        only the length legs prove the mutation. RED with the mutation,
        GREEN once the source is restored byte-identical."""
        original = open(_POK_GATE_PATH, "rb").read()
        original_sha = hashlib.sha256(original).hexdigest()
        mutated = original.replace(b"            check_truncation=False,\n", b"")
        assert mutated != original, "the mutation must actually change the file"
        open(_POK_GATE_PATH, "wb").write(mutated)
        try:
            rc, out = _run_pytest(
                [
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthCompleteVerdictAccepted",
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
                ]
            )
            assert rc != 0, (
                "M-1 must turn the real-wire pins RED\n" + out[-1500:]
            )
        finally:
            open(_POK_GATE_PATH, "wb").write(original)
        assert hashlib.sha256(open(_POK_GATE_PATH, "rb").read()).hexdigest() == original_sha
        rc, out = _run_pytest(
            [
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthCompleteVerdictAccepted",
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
            ]
        )
        assert rc == 0, "restore must be GREEN\n" + out[-1500:]

    def test_m2_classifying_length_as_unparsable_turns_the_escalation_red(
        self, monkeypatch
    ):
        """M-2: if ``_call_judge_with_retry`` classified a parse failure
        with finish_reason==length as ``unparsable`` instead of
        ``truncated``, the escalated retry never fires -> (2) RED."""
        original = open(_POK_GATE_PATH, "rb").read()
        original_sha = hashlib.sha256(original).hexdigest()
        needle = b'            if finish_reason == "length" or both_empty:'
        replacement = b'            if both_empty:'
        assert needle in original
        mutated = original.replace(needle, replacement)
        assert mutated != original
        open(_POK_GATE_PATH, "wb").write(mutated)
        try:
            rc, out = _run_pytest(
                [
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
                ]
            )
            assert rc != 0, "M-2 must turn the escalation pin RED\n" + out[-1500:]
        finally:
            open(_POK_GATE_PATH, "wb").write(original)
        assert hashlib.sha256(open(_POK_GATE_PATH, "rb").read()).hexdigest() == original_sha
        rc, out = _run_pytest(
            [
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
            ]
        )
        assert rc == 0, "restore must be GREEN\n" + out[-1500:]


# ---------------------------------------------------------------------------
# negative pins
# ---------------------------------------------------------------------------


@pytest.fixture
def pok_gate_source():
    """The source of the module under test, read AT CALL TIME.

    The read used to happen at MODULE scope, so the whole file died during
    COLLECTION in any checkout where the (then hardcoded) path did not
    exist. It is function-scoped now: the file is opened inside the test
    that asserts on it, from the path derived above.
    """
    return _POK_GATE_PATH.read_text()


class TestM1ShapePins:
    def test_a_reasoning_only_response_parses_from_the_reasoning_fallback(
        self, monkeypatch
    ) -> None:
        """(iii) The verdict in ``reasoning_content`` (content empty) parses
        through the reasoning fallback. REAL WIRE: the SSE delta carries
        ONLY ``reasoning_content``; reasoning survives the streaming
        aggregation via ``additional_kwargs["reasoning_content"]``."""
        sse = (
            CONNECTED
            + _sse_event(_chunk({"role": "assistant"}))
            + _sse_event(_chunk({"reasoning_content": _JUDGE_JSON}))
            + HEARTBEAT
            + _sse_event(_chunk({}, finish_reason="stop", usage=_USAGE))
            + DONE
        )
        tap = _CustomSseTap(sse)
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        try:
            raw = _gate_call()
        finally:
            client.close()
        assert parse_verdict_payload(raw)["verdict"] == "ACCEPT"
        assert len(tap.bodies) == 1


class TestNegativePins:
    def test_no_raw_openai_client_in_pok_gate(self, pok_gate_source):
        assert "openai.OpenAI(" not in pok_gate_source

    def test_no_openai_import_in_pok_gate(self, pok_gate_source):
        assert "import openai" not in pok_gate_source

    def test_the_fix_landed(self, pok_gate_source):
        assert "check_truncation=False" in pok_gate_source
        assert 'site="pok_gate.judge"' in pok_gate_source
        assert "total_cap_s=remaining" in pok_gate_source
        assert "cancel_grace_s=0.0" in pok_gate_source
