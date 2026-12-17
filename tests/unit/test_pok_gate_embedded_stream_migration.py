"""Migration evidence for the POK write-gate judge's embedded-stream swap.

The judge's ONE LLM call (``daemon/services/pok_gate.py::_house_llm_call``)
used to build a raw ``openai.OpenAI`` client inside a factory re-entered by
``invoke_raw_with_failover``. It now makes ONE
``daemon.services.embedded_llm_stream.stream_text`` call — streaming on the
wire, the main agents' engine, the shared HA facade (which performs the
primary→backup swap itself). The judge's retry-once (T7.2/T7.10), the M1
shape/classification contract, the parser and the error contract are
UNCHANGED.

Everything here is NETWORK-FREE: the outbound request is intercepted at the
httpx transport boundary with ``httpx.MockTransport`` (in-process, no ports,
no sockets, no live model).

Verification map (the five legs the brief requires):

* (i)   WIRE leg THROUGH THE REAL HELPER: ``pok_gate.stream_text`` is
        monkeypatched with a wrapper that injects a MockTransport-backed
        ``http_client`` and forwards to the REAL ``stream_text`` — the body
        carries ``"stream": true``, the proxy identity pair + the buffer
        header, the model, temperature 0.0, the completion cap and the
        system+user messages.
* (ii)  DEADLINE-FENCE pins: the kwargs the judge hands the seam
        (``per_attempt_timeout_s = min(timeout_s, remaining)``,
        ``total_cap_s = remaining`` — never the 1.0 facade floor,
        ``cancel_grace_s=0.0``, ``transient_max=3``, ``timeout_max=2``,
        ``sdk_max_retries=0``, ``site="pok_gate.judge"``); a spent deadline
        raises ``POKGateUnavailable("timeout")`` BEFORE any request; a
        hanging SSE stream (endless heartbeats) under a 0.5 s deadline
        classifies ``timeout`` (``EmbeddedLLMTimeout`` is a
        ``TimeoutError``) and the cycle ends ``POKGateUnavailable("timeout")``;
        an http error and an empty response classify ``llm_error``.
* (iii) M1 shape pins: ``finish_reason="length"`` + parseable content is
        ACCEPTED; a parse failure with ``finish_reason="length"`` classifies
        ``truncated`` and the ONE retry is the ESCALATED attempt (bigger
        ``max_tokens`` + the JSON-only system clause); a reasoning-only
        response parses from the reasoning fallback.
* (iv)  DROP-THE-HEADER MUTATION: ``daemon.services.embedded_llm_stream.
        _proxy_default_headers`` patched to omit ``x-proxy-app`` turns the
        wire assertion RED; restored, it is GREEN again (both directions
        in-suite — the wire assertion is load-bearing).
* (v)   NEGATIVE PINS: no ``openai.OpenAI(`` and no ``import openai`` in
        ``pok_gate.py``; the migrated seam IS present.
"""

from __future__ import annotations

import json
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


# ---------------------------------------------------------------------------
# SSE wire fixtures
# ---------------------------------------------------------------------------

CONNECTED = b": connected\n\n"
HEARTBEAT = b": heartbeat\n\n"
DONE = b"data: [DONE]\n\n"

_USAGE = {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46}


def _chunk(
    delta: dict,
    finish_reason: str | None = None,
    usage: dict | None = None,
    model: str = "test-model",
    cid: str = "chatcmpl-pg-1",
) -> dict:
    """One ``chat.completion.chunk`` in the raw dict form backends put on
    the wire."""
    c: dict = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": 1735689600,
        "model": model,
        "choices": [
            {"index": 0, "delta": delta, "finish_reason": finish_reason}
        ],
    }
    if usage is not None:
        c["usage"] = usage
    return c


def _sse_event(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode(
        "utf-8"
    )


def _sse_body(content: str | None, finish_reason: str = "stop") -> bytes:
    """A proxy-shaped SSE stream: ``: connected``, role chunk, the content
    delta (when any), the finish chunk with usage, then ``[DONE]``."""
    out: list[bytes] = [CONNECTED]
    out.append(_sse_event(_chunk({"role": "assistant"})))
    if content:
        out.append(_sse_event(_chunk({"content": content})))
        out.append(HEARTBEAT)
    out.append(
        _sse_event(_chunk({}, finish_reason=finish_reason, usage=_USAGE))
    )
    out.append(DONE)
    return b"".join(out)


def _json_completion(content: str | None) -> dict:
    return {
        "id": "chatcmpl-pg-1",
        "object": "chat.completion",
        "created": 1735689600,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": _USAGE,
    }


class _WireTap:
    """Transport handler that records every request and answers with a
    REAL-SHAPED SSE chunk stream (a single-JSON completion when the body
    does not carry ``stream: true`` — which would itself be a defect)."""

    def __init__(self, content: str | None = _JUDGE_JSON, finish_reason: str = "stop"):
        self.bodies: list[dict] = []
        self.headers: list[dict] = []
        self._content = content
        self._finish_reason = finish_reason

    def handler(self, request: httpx.Request) -> httpx.Response:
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
            content=json.dumps(_json_completion(self._content)).encode("utf-8"),
            request=request,
        )


class _ErrorTap:
    """Transport handler answering every request with an HTTP error."""

    def __init__(self, status_code: int = 500):
        self.status_code = status_code
        self.requests = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return httpx.Response(
            self.status_code,
            headers={"Content-Type": "application/json"},
            content=b'{"error": "boom"}',
            request=request,
        )


class _EndlessHeartbeat(httpx.SyncByteStream):
    """An in-flight SSE stream that NEVER finishes: it keeps emitting the
    proxy's heartbeat comments until it is cancelled/closed."""

    def __init__(self, interval_s: float = 0.02):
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

    def close(self) -> None:
        self._closed = True
        self.close_calls += 1


class _ScriptedTap:
    """Transport handler serving a fresh scripted stream per request."""

    def __init__(self, stream_factory):
        self._factory = stream_factory
        self.bodies: list[dict] = []
        self.streams: list = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        stream = self._factory()
        self.streams.append(stream)
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            stream=stream,
            request=request,
        )


def _mock_client(tap) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(tap.handler), base_url=PROXY_BASE_URL
    )


def _watchdog_client(tap) -> httpx.Client:
    """The production client shape: the watchdog transport registers the
    in-flight SSE response with the cancel scope (so the cap can CANCEL)."""
    return httpx.Client(
        transport=wd.WatchdogHTTPTransport(httpx.MockTransport(tap.handler)),
        base_url=PROXY_BASE_URL,
    )


# ---------------------------------------------------------------------------
# The seam installers
# ---------------------------------------------------------------------------


def _install_real_seam(monkeypatch, client) -> None:
    """Patch ``daemon.services.pok_gate.stream_text`` with a wrapper that
    injects ``http_client=client`` and forwards to the REAL helper — the
    wire legs exercise the production engine, not a fake."""
    real = els.stream_text

    def _wrapper(**kwargs):
        kwargs.setdefault("http_client", client)
        return real(**kwargs)

    monkeypatch.setattr(pok_gate, "stream_text", _wrapper)


def _make_aggregated(
    *,
    content=None,
    reasoning_content=None,
    finish_reason="stop",
    response_model=None,
    response_id=None,
    usage=None,
):
    """A fake AGGREGATED LangChain ``AIMessage``-shaped response (the shape
    ``stream_text`` reads: ``additional_kwargs`` / ``response_metadata`` /
    ``id`` / ``usage_metadata``)."""
    return type(
        "_A",
        (),
        {
            "content": content,
            "additional_kwargs": {"reasoning_content": reasoning_content},
            "response_metadata": {
                "finish_reason": finish_reason,
                "model_name": response_model,
            },
            "id": response_id,
            "usage_metadata": usage,
        },
    )()


def _install_scripted_seam(monkeypatch, script) -> list:
    """Patch ``pok_gate.stream_text`` with a scripted fake that RECORDS the
    full kwargs and fills the REAL sink contract on success."""
    calls: list[dict] = []
    remaining = list(script)

    def _fake(**kwargs):
        calls.append(dict(kwargs))
        spec = dict(remaining.pop(0) if remaining else dict(script[-1]))
        message = _make_aggregated(**spec)
        text = message.content if isinstance(message.content, str) else ""
        sink = kwargs.get("response_sink")
        if sink is not None:
            sink.update(els._response_sink_fields(message, text))
        return text

    monkeypatch.setattr(pok_gate, "stream_text", _fake)
    return calls


def _llm_config(**extra) -> dict:
    cfg = {"api_key": SECRET_KEY, "base_url": PROXY_BASE_URL}
    cfg.update(extra)
    return cfg


def _prompt() -> JudgePrompt:
    return JudgePrompt(system=SYSTEM_HALF, user=USER_HALF)


def _gate_call(model: str = MODEL):
    return _call_judge_with_retry(
        _prompt(), llm_config=_llm_config(), llm_call=None, model=model
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _hermetic_gate_env(monkeypatch):
    """Reset the resolver knobs and neutralise the facade's real backoff
    sleeps (the WAIT is not under test anywhere in this file; with the
    MockTransport every attempt is in-process)."""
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


# ---------------------------------------------------------------------------
# (i) WIRE leg — through the REAL helper
# ---------------------------------------------------------------------------


def _assert_wire(tap: _WireTap) -> None:
    """The wire assertions, factored out so the mutation leg can prove
    they are load-bearing (they must FAIL when the header is dropped)."""
    assert len(tap.bodies) == 1, (
        f"expected exactly one request, got {len(tap.bodies)}"
    )
    body = tap.bodies[0]
    assert body.get("stream") is True, (
        "the outbound POST body must carry stream:true — a non-streamed "
        "request sends zero bytes until generation completes and dies at "
        "Cloudflare's ~125 s read window (HTTP 524)"
    )
    headers = tap.headers[0]
    assert headers.get("x-proxy-app") == "ensemble", (
        "missing proxy identity header x-proxy-app "
        f"(got {headers.get('x-proxy-app')!r})"
    )
    assert headers.get("x-proxy-interleaved-thinking") == "True", (
        "missing proxy identity header x-proxy-interleaved-thinking "
        f"(got {headers.get('x-proxy-interleaved-thinking')!r})"
    )
    assert headers.get("x-llmproxy-buffer-response") == "true", (
        "missing X-LLMProxy-Buffer-Response header "
        f"(got {headers.get('x-llmproxy-buffer-response')!r})"
    )
    assert body.get("model") == MODEL, (
        f"the outbound body must carry the purpose-bound model (got "
        f"{body.get('model')!r})"
    )
    assert body.get("temperature") == 0.0, (
        f"the judge runs at temperature 0.0 (got {body.get('temperature')!r})"
    )
    # LangChain maps ChatOpenAI's ``max_tokens`` onto the wire's
    # ``max_completion_tokens`` — accept whichever name the engine emits.
    wire_cap = body.get("max_tokens")
    if wire_cap is None:
        wire_cap = body.get("max_completion_tokens")
    assert wire_cap == DEFAULT_GATE_MAX_TOKENS, (
        f"the explicit completion cap must be on the wire (got {wire_cap!r})"
    )
    assert body.get("messages") == [
        {"role": "system", "content": SYSTEM_HALF},
        {"role": "user", "content": USER_HALF},
    ], f"system+user messages must reach the wire (got {body.get('messages')!r})"


class TestWireLegThroughTheRealHelper:
    def test_wire_carries_stream_identity_and_the_judge_request(
        self, monkeypatch
    ) -> None:
        """(i) ONE request through the REAL ``stream_text``: ``stream: true``,
        the proxy identity pair + buffer header, the model, temperature 0.0,
        the completion cap and the system+user messages — and the aggregated
        answer comes back as the JudgeAnswer."""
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
        # The shape sink carries today's exact key set + the aggregated
        # message shape (the helper's keys, plus ``model``).
        assert sink["model"] == MODEL
        assert sink["finish_reason"] == "stop"
        assert sink["content_len"] == len(_JUDGE_JSON)
        assert sink["reasoning_len"] == 0
        assert "response_model" in sink and "response_id" in sink
        # Known semantic delta (diagnostic-only): response_id is the
        # LangChain aggregated id, not the provider chatcmpl-… id.
        assert str(sink["response_id"]).startswith("lc_run--")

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


class TestDropTheHeaderMutationLeg:
    def test_dropping_x_proxy_app_turns_the_wire_assertion_red_then_green(
        self, monkeypatch
    ) -> None:
        """(iv) MUTATION: a ``_proxy_default_headers`` that omits
        ``x-proxy-app`` makes the wire assertion FAIL; restored, it PASSES
        again. Both directions in ONE suite run — the assertion is
        load-bearing, not decorative."""
        real_headers = els._proxy_default_headers

        def mutant(llm_config: dict, headers):
            out = real_headers(llm_config, headers)
            out.pop("x-proxy-app", None)
            return out

        els._proxy_default_headers = mutant  # type: ignore[assignment]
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
            els._proxy_default_headers = real_headers  # type: ignore[assignment]

        # The wire assertions MUST fail under the mutation.
        with pytest.raises(AssertionError):
            _assert_wire(tap)
        # The other headers still flow — the mutation dropped ONLY the id.
        assert "x-proxy-app" not in tap.headers[0]
        assert tap.headers[0].get("x-proxy-interleaved-thinking") == "True"

        # RESTORED → GREEN again.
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
# (ii) Deadline fences — the exact kwargs shipped to the seam
# ---------------------------------------------------------------------------


class TestDeadlineFencePins:
    def test_the_exact_stream_text_kwargs_shipped(self, monkeypatch) -> None:
        """(ii) With ``deadline = now + 0.5`` and ``timeout_s=600`` the seam
        is handed ``per_attempt_timeout_s == min(600, remaining)``,
        ``total_cap_s == remaining`` (NEVER the 1.0 facade floor),
        ``cancel_grace_s == 0.0``, the preserved retry budget, SDK retries
        off, and the lane label."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": _JUDGE_JSON, "finish_reason": "stop"}],
        )
        deadline = time.monotonic() + 0.5
        answer = _house_llm_call(
            _llm_config(base_url_backup="https://backup.test.local/v1"),
            _prompt(),
            model=MODEL,
            timeout_s=600.0,
            wall_clock_cap_s=600.0,
            deadline=deadline,
        )
        assert len(calls) == 1
        kwargs = calls[0]
        # The hard total cap IS the remaining wall — strictly (a cap above
        # it would let the call outlive the gate's deadline; the caller's
        # max(remaining, 1.0) floor must NOT be carried in).
        assert kwargs["total_cap_s"] <= 0.5 + 1e-3
        assert kwargs["total_cap_s"] > 0.0
        assert kwargs["total_cap_s"] < 1.0, (
            "the caller's 1.0 facade floor must not leak into the cap "
            f"(got {kwargs['total_cap_s']!r})"
        )
        # Today's min(...): the per-attempt timeout never exceeds the
        # remaining wall and stays below the requested 600 s.
        assert kwargs["per_attempt_timeout_s"] == min(
            600.0, kwargs["total_cap_s"]
        )
        assert kwargs["per_attempt_timeout_s"] < 600.0
        # A hard-deadline caller bounds the RETURN (the 2.0 s default
        # exit-wait would delay the return past the deadline).
        assert kwargs["cancel_grace_s"] == 0.0
        # The preserved retry policy (today's invoke_raw_with_failover
        # defaults) and the helper contract.
        assert kwargs["transient_max"] == 3
        assert kwargs["timeout_max"] == 2
        assert kwargs["sdk_max_retries"] == 0
        assert kwargs["site"] == "pok_gate.judge"
        # The request itself.
        assert kwargs["model"] == MODEL
        assert kwargs["temperature"] == 0.0
        assert kwargs["max_tokens"] == DEFAULT_GATE_MAX_TOKENS
        assert kwargs["messages"] == [
            {"role": "system", "content": SYSTEM_HALF},
            {"role": "user", "content": USER_HALF},
        ]
        # The dict today's facade was handed (:1401 pre-migration): the HA
        # facade performs the primary→backup swap itself.
        assert kwargs["llm_config"] == {
            "base_url": PROXY_BASE_URL,
            "base_url_backup": "https://backup.test.local/v1",
            "api_key": SECRET_KEY,
        }
        assert answer.content == _JUDGE_JSON

    def test_no_deadline_uses_the_calls_own_wall_window(self, monkeypatch) -> None:
        """(ii) ``deadline=None`` (a direct call outside the judge cycle):
        the wall window is measured from THIS call — the request is bounded
        either way."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": _JUDGE_JSON, "finish_reason": "stop"}],
        )
        _house_llm_call(
            _llm_config(),
            _prompt(),
            model=MODEL,
            timeout_s=30.0,
            wall_clock_cap_s=2.0,
        )
        kwargs = calls[0]
        assert 0.0 < kwargs["total_cap_s"] <= 2.0
        assert kwargs["per_attempt_timeout_s"] == min(
            30.0, kwargs["total_cap_s"]
        )

    def test_a_spent_deadline_aborts_before_any_request(self, monkeypatch) -> None:
        """(ii) The fail-closed pre-check, verbatim: a non-positive
        remaining wall raises ``POKGateUnavailable("timeout")`` BEFORE the
        seam is ever called."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": _JUDGE_JSON, "finish_reason": "stop"}],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=600.0,
                wall_clock_cap_s=600.0,
                deadline=time.monotonic() - 0.001,
            )
        assert excinfo.value.reason == "timeout"
        assert calls == [], "no request may be made once the wall is spent"

    def test_no_config_never_reaches_out(self, monkeypatch, caplog) -> None:
        """The no-config guard survives the swap: no base_url and no api_key
        ⇒ ``POKGateUnavailable("llm_error")`` with NO seam call."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": _JUDGE_JSON, "finish_reason": "stop"}],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            _house_llm_call(
                {}, _prompt(), model=MODEL, timeout_s=10.0, wall_clock_cap_s=10.0
            )
        assert excinfo.value.reason == "llm_error"
        assert calls == []


# ---------------------------------------------------------------------------
# (ii) Classification legs — through the REAL helper + MockTransport
# ---------------------------------------------------------------------------


class TestClassificationThroughTheRealHelper:
    def _pin_fast_wall(self, monkeypatch, cap_s: float = 5.0) -> None:
        """Drive the judge cycle with a fast wall (the resolver clamps env
        values up to 30 s, so the getters are patched directly)."""
        monkeypatch.setattr(
            pok_gate, "get_gate_wall_clock_cap_s", lambda: cap_s
        )
        monkeypatch.setattr(
            pok_gate, "get_gate_timeout_s", lambda: cap_s
        )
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
        monkeypatch.setattr(
            pok_gate, "get_gate_wall_clock_cap_s", lambda: 0.5
        )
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

    def test_an_empty_response_classifies_llm_error(self, monkeypatch) -> None:
        """(ii) An EMPTY aggregated answer: the facade's empty-response
        guard raises ``EmptyLLMResponseError``; the judge maps it to the
        pre-migration ``pok_gate_response_empty`` ValueError, which the gate
        classifies ``llm_error``."""
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        self._pin_fast_wall(monkeypatch)
        _install_real_seam(monkeypatch, client)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "llm_error"

    def test_an_empty_response_records_the_empty_shape_and_the_typed_valueerror(
        self, monkeypatch
    ) -> None:
        """(ii) The empty path keeps today's outcome shape AND the typed
        error: ``ValueError("pok_gate_response_empty: no choices")`` with
        the sink recording content_len 0 / reasoning_len 0."""
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        sink: dict = {}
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


# ---------------------------------------------------------------------------
# (iii) M1 shape pins — unchanged semantics through the new seam
# ---------------------------------------------------------------------------


class TestM1ShapePins:
    def test_length_finish_with_parseable_content_is_accepted(self, monkeypatch) -> None:
        """(iii) A COMPLETE parseable verdict with finish_reason="length" is
        ACCEPTED (the 128-live-refusals defect stays fixed)."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": _JUDGE_JSON, "finish_reason": "length"}],
        )
        raw = _gate_call()
        assert parse_verdict_payload(raw)["verdict"] == "ACCEPT"
        assert len(calls) == 1

    def test_parse_failure_with_length_is_truncated_and_the_retry_escalates(
        self, monkeypatch
    ) -> None:
        """(iii) A parse failure with finish_reason="length" classifies
        ``truncated``; the ONE retry is the ESCALATED attempt — a bigger
        completion cap plus the JSON-only SYSTEM clause appended."""
        calls = _install_scripted_seam(
            monkeypatch,
            [{"content": None, "reasoning_content": None, "finish_reason": "length"}],
        )
        with pytest.raises(POKGateUnavailable) as excinfo:
            _gate_call()
        assert excinfo.value.reason == "truncated"
        assert len(calls) == 2, "the truncated cycle makes exactly two calls"
        assert calls[0]["max_tokens"] == DEFAULT_GATE_MAX_TOKENS
        assert calls[1]["max_tokens"] > calls[0]["max_tokens"]
        assert calls[1]["max_tokens"] == 16384
        # The JSON-only escalation clause rides the SYSTEM half of the retry.
        assert not calls[0]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        assert calls[1]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        assert calls[1]["messages"][1]["content"] == USER_HALF

    def test_a_reasoning_only_response_parses_from_the_reasoning_fallback(
        self, monkeypatch
    ) -> None:
        """(iii) The verdict in ``reasoning_content`` (content empty) parses
        through the reasoning fallback — reasoning survives the streaming
        aggregation via ``additional_kwargs["reasoning_content"]``."""
        calls = _install_scripted_seam(
            monkeypatch,
            [
                {
                    "content": "",
                    "reasoning_content": _JUDGE_JSON,
                    "finish_reason": "stop",
                }
            ],
        )
        raw = _gate_call()
        assert parse_verdict_payload(raw)["verdict"] == "ACCEPT"
        assert len(calls) == 1


# ---------------------------------------------------------------------------
# (v) Negative pins — the raw engine is GONE from the module
# ---------------------------------------------------------------------------

_POK_GATE_SOURCE = __import__("pathlib").Path(pok_gate.__file__).read_text()


class TestNegativePins:
    def test_no_raw_openai_client_in_pok_gate(self) -> None:
        assert "openai.OpenAI(" not in _POK_GATE_SOURCE, (
            "the migrated judge must never construct a raw openai.OpenAI "
            "client"
        )

    def test_no_openai_import_in_pok_gate(self) -> None:
        assert "import openai" not in _POK_GATE_SOURCE, (
            "the migrated judge must not import the openai SDK directly"
        )

    def test_the_migrated_seam_is_present(self) -> None:
        """Non-vacuity: the migration actually landed (the pins above could
        not both pass on a module that never had the factory)."""
        assert "stream_text(" in _POK_GATE_SOURCE
        assert 'site="pok_gate.judge"' in _POK_GATE_SOURCE
        assert "total_cap_s=remaining" in _POK_GATE_SOURCE
        assert "cancel_grace_s=0.0" in _POK_GATE_SOURCE
