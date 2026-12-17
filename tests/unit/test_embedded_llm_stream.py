"""Phase D evidence for ``daemon/services/embedded_llm_stream.py``.

The helper exists so every embedded (non-graph) LLM caller can make a
STREAMING chat call through the main agents' engine — llm-supervisor-proxy
emits SSE heartbeats only for ``"stream": true`` requests, and Cloudflare's
~125 s read window kills a silent POST with HTTP 524.

Everything here is NETWORK-FREE: the outbound request is intercepted at the
httpx transport boundary with ``httpx.MockTransport`` (in-process, no
ports, no sockets).

Verification map (the four legs the brief requires):

* (a) WIRE IDENTITY — the serialized POST body carries ``"stream": true``
  and the request carries the proxy identity headers
  (``x-proxy-app`` / ``x-proxy-interleaved-thinking`` /
  ``X-LLMProxy-Buffer-Response``).
* (b) SSE CONSUMPTION — a stream carrying ``: connected`` / ``: heartbeat``
  comment lines interleaved with ``data:`` chunks is consumed to the FINAL
  text; the comments never corrupt the aggregation.
* (c) DEADLINE SEPARATION — a stream that keeps heartbeating forever
  without finishing does NOT trip the per-attempt read deadline but DOES
  raise ``EmbeddedLLMTimeout`` at the total cap; a stream whose inter-byte
  gap stays under the cap completes normally; a stream that goes SILENT
  past the per-attempt read deadline trips the TRANSPORT deadline (not our
  total cap).
* (d) MUTATION — leg (a) is load-bearing: dropping the header / streaming
  injection turns leg (a) RED.

Plus the policy plumbing: ``sdk_max_retries`` (default 0) reaches the
client, and ``transient_max`` / ``timeout_max`` / ``wall_clock_cap_s``
reach the HA facade together with the ORIGINAL ``llm_config``.

HONEST NOTE on the simulated read deadline
------------------------------------------
``httpx.MockTransport`` has no socket, so httpx itself never enforces a
client timeout against it. The per-attempt read deadline is therefore
SIMULATED inside the fake stream (``_ScriptedStream``), which raises
``httpx.ReadTimeout`` when the gap between two yields exceeds the
configured ``per_attempt_timeout_s``. The helper's own layer — the total
cap and its ``EmbeddedLLMTimeout`` — is exercised for real.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from typing import Any, Callable

import httpx
import pytest

from daemon.services.embedded_llm_stream import (
    CANCEL_GRACE_S,
    EmbeddedLLMTimeout,
    stream_text,
)
from daemon.services import llm_stream_watchdog as wd

PROXY_BASE_URL = "https://llm.test.local/v1"

# Distinctive, never-logged-by-anyone strings: the observability pin
# asserts that NOTHING of the caller's data reaches the log line.
SECRET_PROMPT = "USER-SECRET-PROMPT-9f3c"
SECRET_COMPLETION = "COMPLETION-SECRET-TEXT-7a12"
SECRET_KEY = "sk-SECRET-KEY-4b8e"
SECRET_REASONING = "REASONING-SECRET-THINK-2d5f"

# --- SSE wire fixtures ------------------------------------------------------

CONNECTED = b": connected\n\n"
HEARTBEAT = b": heartbeat\n\n"
DONE = b"data: [DONE]\n\n"

V2_USAGE = {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46}


def _chunk(
    delta: dict,
    finish_reason: str | None = None,
    usage: dict | None = None,
    model: str = "test-model",
    cid: str = "chatcmpl-els-1",
) -> dict:
    """One ``chat.completion.chunk`` in the raw dict form backends put on the wire."""
    c: dict[str, Any] = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": 1735689600,
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    if usage is not None:
        c["usage"] = usage
    return c


def _sse_event(payload: dict) -> bytes:
    """One SSE ``data:`` event in the exact wire format."""
    return ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode("utf-8")


def _sse_bytes(chunks: list[dict], comments: bool = False) -> bytes:
    """Serialize chunks into an SSE body, optionally interleaving the proxy's
    ``: connected`` / ``: heartbeat`` comment lines between the events."""
    out: list[bytes] = []
    if comments:
        out.append(CONNECTED)
    for c in chunks:
        out.append(_sse_event(c))
        if comments:
            out.append(HEARTBEAT)
    out.append(DONE)
    return b"".join(out)


#: The deltas of the canonical fixture — the expected aggregation.
HELLO_CHUNKS = [
    _chunk({"role": "assistant"}),
    _chunk({"content": "Hello"}),
    _chunk({"content": " wor"}),
    _chunk({"content": "ld"}),
    _chunk({}, finish_reason="stop", usage=V2_USAGE),
]
HELLO_TEXT = "Hello world"


def _json_completion(content: str = HELLO_TEXT) -> dict:
    """A single-JSON chat.completion (what a NON-streamed request returns)."""
    return {
        "id": "chatcmpl-els-1",
        "object": "chat.completion",
        "created": 1735689600,
        "model": "test-model",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": content},
             "finish_reason": "stop"}
        ],
        "usage": V2_USAGE,
    }


def _llm_config(**extra: Any) -> dict:
    """A minimal daemon-shaped LLM config dict."""
    cfg = {
        "base_url": PROXY_BASE_URL,
        "api_key": SECRET_KEY,
        "model": "test-model",
    }
    cfg.update(extra)
    return cfg


class WireTap:
    """httpx transport handler that records every request and answers with
    REAL-SHAPED responses: an SSE chunk stream when the request body
    carries ``stream: true``, a single-JSON ChatCompletion otherwise."""

    def __init__(self, sse: bytes | None = None, json_payload: dict | None = None):
        self.bodies: list[dict] = []
        self.headers: list[dict] = []
        self._sse = sse if sse is not None else _sse_bytes(HELLO_CHUNKS)
        self._json = json_payload if json_payload is not None else _json_completion()

    @property
    def last(self) -> dict:
        return self.bodies[-1]

    @property
    def last_headers(self) -> dict:
        return self.headers[-1]

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        self.headers.append(dict(request.headers))
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=self._sse,
                request=request,
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            content=json.dumps(self._json).encode("utf-8"),
            request=request,
        )


class _ScriptedStream(httpx.SyncByteStream):
    """An httpx byte stream with a scripted schedule.

    Yields the given byte parts, one every ``interval_s`` seconds, and —
    when ``endless`` is set — keeps yielding heartbeat comments forever.

    The SIMULATED read deadline: if the gap between two yields exceeds
    ``read_deadline_s`` the stream raises ``httpx.ReadTimeout`` (this is
    what a real socket read deadline does). ``httpx.MockTransport`` never
    enforces client timeouts on its own, so the deadline is simulated
    here (see the module docstring).
    """

    def __init__(
        self,
        parts: list[bytes],
        interval_s: float = 0.05,
        read_deadline_s: float = 5.0,
        endless: bool = False,
        prefix: bytes = b"",
    ):
        self._parts = list(parts)
        self._interval = interval_s
        self._deadline = read_deadline_s
        self._endless = endless
        self._prefix = prefix
        self._closed = False
        self.yields = 0
        self.read_timeouts = 0
        self.max_gap = 0.0
        # How many times the stream's close hook fired — the observable
        # proof that the in-flight response was CANCELLED.
        self.close_calls = 0

    def __iter__(self):
        last = time.monotonic()
        if self._prefix:
            yield self._prefix
        for part in self._parts:
            if self._closed:
                return
            time.sleep(self._interval)
            now = time.monotonic()
            self.max_gap = max(self.max_gap, now - last)
            if now - last > self._deadline:
                self.read_timeouts += 1
                raise httpx.ReadTimeout("simulated read timeout", request=None)
            last = now
            self.yields += 1
            yield part
        while self._endless and not self._closed:
            time.sleep(self._interval)
            now = time.monotonic()
            self.max_gap = max(self.max_gap, now - last)
            if now - last > self._deadline:
                self.read_timeouts += 1
                raise httpx.ReadTimeout("simulated read timeout", request=None)
            last = now
            self.yields += 1
            yield HEARTBEAT

    def close(self) -> None:
        self._closed = True
        self.close_calls += 1


class ScriptedTap:
    """Transport handler serving a fresh scripted stream per request."""

    def __init__(self, stream_factory: Callable[[], _ScriptedStream]):
        self._factory = stream_factory
        self.bodies: list[dict] = []
        self.streams: list[_ScriptedStream] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        stream = self._factory()
        self.streams.append(stream)
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            stream=stream,
            request=request,
        )


def _client(tap: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(tap.handler), base_url=PROXY_BASE_URL)


# ---------------------------------------------------------------------------
# Leg (a) — the wire carries the proxy identity + "stream": true
# ---------------------------------------------------------------------------


def _assert_leg_a(tap: WireTap, expected_text: str = HELLO_TEXT) -> None:
    """The leg-(a) assertions, factored out so the mutation leg can prove
    they are load-bearing (they must FAIL when the injection is dropped)."""
    assert len(tap.bodies) == 1, f"expected exactly one request, got {len(tap.bodies)}"
    body = tap.bodies[0]
    assert body.get("stream") is True, (
        f"the outbound POST body must carry stream:true (got {body.get('stream')!r}) "
        "— a non-streamed request sends zero bytes until generation completes and "
        "dies at Cloudflare's ~125 s read window (HTTP 524)"
    )
    headers = tap.headers[0]
    assert headers.get("x-proxy-app") == "ensemble", (
        f"missing proxy identity header x-proxy-app (got {headers.get('x-proxy-app')!r})"
    )
    assert headers.get("x-proxy-interleaved-thinking") == "True", (
        "missing proxy identity header x-proxy-interleaved-thinking (got "
        f"{headers.get('x-proxy-interleaved-thinking')!r})"
    )
    assert headers.get("x-llmproxy-buffer-response") == "true", (
        "missing X-LLMProxy-Buffer-Response header (got "
        f"{headers.get('x-llmproxy-buffer-response')!r})"
    )


class TestLegAWireIdentity:
    def test_a1_proxy_identity_headers_and_stream_true_on_the_wire(self):
        """(a) The serialized POST body the transport received carries
        ``stream: true`` and the request carries the proxy identity pair +
        the buffer header. No network — the transport is in-process."""
        tap = WireTap()
        client = _client(tap)
        try:
            text = stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()

        _assert_leg_a(tap)
        assert text == HELLO_TEXT

    def test_a2_buffer_header_is_absent_when_explicitly_disabled(self):
        """The buffer header is OMITTED (never sent as "false") when the
        config disables it — the graph builder's rule."""
        tap = WireTap()
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(buffer_response_header=False),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()

        headers = tap.last_headers
        assert "x-llmproxy-buffer-response" not in headers, (
            "the buffer header must be ABSENT (never 'false') when disabled"
        )
        assert headers.get("x-proxy-app") == "ensemble"

    def test_a3_explicit_headers_are_merged_over_the_defaults(self):
        """An explicit ``headers=`` argument is merged OVER the proxy pair."""
        tap = WireTap()
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                headers={"x-proxy-app": "embedded-site", "x-els-test": "1"},
                http_client=client,
            )
        finally:
            client.close()

        headers = tap.last_headers
        assert headers.get("x-proxy-app") == "embedded-site"
        assert headers.get("x-els-test") == "1"
        assert headers.get("x-proxy-interleaved-thinking") == "True"

    def test_a4_daemon_internal_keys_never_reach_the_wire(self):
        """``model_vision`` / ``base_url_backup`` / ``buffer_response_header``
        are stripped by ``clean_llm_config`` — they would otherwise leak
        into ``model_kwargs`` and crash ``Completions.create()``."""
        tap = WireTap()
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(
                    model_vision="vision-model",
                    base_url_backup="https://backup.test.local/v1",
                    buffer_response_header=False,
                ),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()

        body = tap.bodies[0]
        for leaked in ("model_vision", "base_url_backup", "buffer_response_header"):
            assert leaked not in body, f"daemon-internal key {leaked!r} leaked onto the wire"


# ---------------------------------------------------------------------------
# Leg (b) — the SSE stream (comments included) is consumed to the final text
# ---------------------------------------------------------------------------


class TestLegBSseConsumption:
    def test_b1_comment_lines_do_not_corrupt_the_aggregation(self):
        """(b) A stream with ``: connected`` / ``: heartbeat`` comment lines
        interleaved between the ``data:`` chunks is consumed to the FINAL
        text — exactly the concatenation of the deltas."""
        sse = _sse_bytes(HELLO_CHUNKS, comments=True)
        assert b": connected" in sse and b": heartbeat" in sse, "fixture sanity"
        tap = WireTap(sse=sse)
        client = _client(tap)
        try:
            text = stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()

        assert text == HELLO_TEXT, (
            f"the aggregated text must be exactly the concatenation of the "
            f"deltas ({HELLO_TEXT!r}), got {text!r}"
        )
        for comment in (": connected", ": heartbeat", "connected", "heartbeat"):
            assert comment not in text, (
                f"the SSE comment {comment!r} leaked into the aggregated text"
            )
        assert tap.last.get("stream") is True

    def test_b2_multi_chunk_deltas_are_concatenated_in_order(self):
        """Several deltas across several events aggregate in order."""
        chunks = [
            _chunk({"role": "assistant"}),
            _chunk({"content": "a"}),
            _chunk({"content": "b"}),
            _chunk({"content": "c"}),
            _chunk({}, finish_reason="stop", usage=V2_USAGE),
        ]
        tap = WireTap(sse=_sse_bytes(chunks, comments=True))
        client = _client(tap)
        try:
            text = stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()
        assert text == "abc"


# ---------------------------------------------------------------------------
# Leg (c) — read-timeout-between-bytes vs the TOTAL cap
# ---------------------------------------------------------------------------


class TestLegCDeadlineSeparation:
    def test_c1_endless_heartbeats_hit_the_total_cap_not_the_read_deadline(self):
        """(c) A stream that keeps heartbeating forever without finishing
        does NOT trip the per-attempt read deadline (bytes keep flowing) but
        DOES raise ``EmbeddedLLMTimeout`` at ``total_cap_s`` — AND the cap
        CANCELS the in-flight response (the worker is released, not
        abandoned)."""
        per_attempt = 5.0
        total_cap = 1.0
        stream = _ScriptedStream([], interval_s=0.05, read_deadline_s=per_attempt,
                                 endless=True, prefix=CONNECTED)
        tap = ScriptedTap(lambda: stream)
        # The WATCHDOG-wrapped client — the production shape — so the
        # in-flight SSE response is registered and can be CANCELLED.
        client = _watchdog_client(tap)
        started = time.monotonic()
        try:
            with pytest.raises(EmbeddedLLMTimeout):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    per_attempt_timeout_s=per_attempt,
                    total_cap_s=total_cap,
                    http_client=client,
                )
            elapsed = time.monotonic() - started
        finally:
            client.close()
            wd.reset_registry()

        assert elapsed >= total_cap * 0.8, (
            f"the cap must not fire early (elapsed {elapsed:.2f}s, cap {total_cap}s)"
        )
        assert elapsed < per_attempt, (
            f"the total cap ({total_cap}s) must fire BEFORE the per-attempt read "
            f"deadline ({per_attempt}s) — elapsed {elapsed:.2f}s"
        )
        assert stream.read_timeouts == 0, (
            "the per-attempt read deadline must NOT have fired — bytes kept "
            "flowing (heartbeats)"
        )
        assert stream.yields > 5, (
            f"the stream must have kept producing bytes (got {stream.yields} yields)"
        )
        # The cap CANCELLED the in-flight response: the stream's close hook
        # fired (the response was closed under the worker's feet).
        assert stream.close_calls >= 1, (
            "the total cap must close the in-flight stream — the abandoned "
            "worker would keep the socket open until its own httpx deadline"
        )
        # Stop the worker's stream if it is still spinning.
        stream.close()

    def test_c2_small_inter_byte_gap_completes_normally(self):
        """(c) A stream whose inter-byte gap stays under the cap completes
        normally and returns the aggregated text."""
        parts = [
            _sse_event(_chunk({"role": "assistant"})),
            _sse_event(_chunk({"content": "Hello"})),
            _sse_event(_chunk({"content": " world"})),
            _sse_event(_chunk({}, finish_reason="stop", usage=V2_USAGE)),
            DONE,
        ]
        per_attempt = 5.0
        stream = _ScriptedStream(parts, interval_s=0.05, read_deadline_s=per_attempt,
                                 prefix=CONNECTED)
        tap = ScriptedTap(lambda: stream)
        client = _client(tap)
        try:
            text = stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                per_attempt_timeout_s=per_attempt,
                total_cap_s=20.0,
                http_client=client,
            )
        finally:
            client.close()

        assert text == HELLO_TEXT
        assert stream.read_timeouts == 0
        assert stream.max_gap < per_attempt

    def test_c3_a_silent_stream_trips_the_transport_deadline_not_our_cap(self):
        """(c) The other half of the distinction: a stream that goes SILENT
        for longer than the per-attempt read deadline trips the TRANSPORT
        deadline — it is NOT converted into our ``EmbeddedLLMTimeout``."""
        per_attempt = 0.2
        parts = [
            _sse_event(_chunk({"role": "assistant"})),
            _sse_event(_chunk({"content": "Hello"})),
        ]
        # interval 0.5s > the 0.2s read deadline -> the simulated read
        # timeout fires on the second gap.
        stream = _ScriptedStream(parts, interval_s=0.5, read_deadline_s=per_attempt)
        tap = ScriptedTap(lambda: stream)
        client = _client(tap)
        try:
            with pytest.raises(Exception) as excinfo:
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": "hi"}],
                    per_attempt_timeout_s=per_attempt,
                    total_cap_s=20.0,
                    transient_max=1,
                    timeout_max=1,
                    http_client=client,
                )
        finally:
            client.close()

        assert not isinstance(excinfo.value, EmbeddedLLMTimeout), (
            "a transport-level read timeout must NOT be masked as our total cap"
        )
        assert stream.read_timeouts >= 1, (
            "the simulated per-attempt read deadline must have fired"
        )


# ---------------------------------------------------------------------------
# Leg (d) — the mutation leg (leg (a) is load-bearing)
# ---------------------------------------------------------------------------


class TestMutationLeg:
    def test_d1_dropping_the_header_and_streaming_injection_turns_leg_a_red(self):
        """(d) MUTATION: drop the header / streaming injection -> the leg-(a)
        assertions FAIL. The mutated seam is the module's own request-config
        builder, so this is the exact defect the mutation leg hunts."""
        import daemon.services.embedded_llm_stream as els

        real_builder = els._build_request_config

        def mutant(*args, **kwargs):
            cfg = real_builder(*args, **kwargs)
            cfg.pop("default_headers", None)
            cfg["streaming"] = False
            return cfg

        els._build_request_config = mutant  # type: ignore[assignment]
        try:
            tap = WireTap()
            client = _client(tap)
            try:
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": "hi"}],
                    http_client=client,
                )
            finally:
                client.close()
        finally:
            els._build_request_config = real_builder  # type: ignore[assignment]

        # The leg-(a) assertions MUST fail under the mutation.
        with pytest.raises(AssertionError):
            _assert_leg_a(tap)
        assert tap.bodies[0].get("stream") is False, (
            "the mutated build must put stream:false on the wire"
        )
        assert "x-proxy-app" not in tap.headers[0]
        assert "x-llmproxy-buffer-response" not in tap.headers[0]

    def test_d2_leg_a_is_green_without_the_mutation(self):
        """The GREEN control for the mutation leg: without the mutation the
        leg-(a) assertions hold."""
        tap = WireTap()
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                http_client=client,
            )
        finally:
            client.close()
        _assert_leg_a(tap)


# ---------------------------------------------------------------------------
# Policy plumbing — the retry budget reaches the client and the facade
# ---------------------------------------------------------------------------


class _RecordingFacade:
    """Stand-in for ``wrap_langchain_failover`` that records what it was
    handed and returns a stub binding."""

    def __init__(self) -> None:
        self.client: Any = None
        self.llm_config: Any = None
        self.kwargs: dict[str, Any] = {}
        self.calls: list[Any] = []

    def __call__(self, chat_client: Any, llm_config: dict, **kwargs: Any):
        self.client = chat_client
        self.llm_config = llm_config
        self.kwargs = kwargs
        facade = self

        class _Binding:
            def invoke(self, messages):
                facade.calls.append(messages)
                return _StubResponse("stub-text")

        return _Binding()


class _StubResponse:
    def __init__(self, content: Any) -> None:
        self.content = content


def _real_wrap_langchain_failover():
    """The REAL HA facade factory (imported lazily so the module import
    order stays clean)."""
    from daemon.services.llm_failover import wrap_langchain_failover

    return wrap_langchain_failover


def _FacadeReturning(content: Any) -> _RecordingFacade:
    """A facade stub whose ``invoke`` returns ``content``."""

    class _Facade(_RecordingFacade):
        def __call__(self, chat_client, llm_config, **kwargs):
            facade = self

            class _Binding:
                def invoke(self, messages):
                    facade.calls.append(messages)
                    return _StubResponse(content)

            facade.client = chat_client
            facade.llm_config = llm_config
            facade.kwargs = kwargs
            return _Binding()

    return _Facade()


def _FacadeRaising(exc: BaseException) -> _RecordingFacade:
    """A facade stub whose ``invoke`` raises ``exc``."""

    class _Facade(_RecordingFacade):
        def __call__(self, chat_client, llm_config, **kwargs):
            facade = self

            class _Binding:
                def invoke(self, messages):
                    facade.calls.append(messages)
                    raise exc

            facade.client = chat_client
            facade.llm_config = llm_config
            facade.kwargs = kwargs
            return _Binding()

    return _Facade()


def _FacadeHanging() -> _RecordingFacade:
    """A facade stub whose ``invoke`` never returns (the total cap must
    fire)."""

    class _Facade(_RecordingFacade):
        def __call__(self, chat_client, llm_config, **kwargs):
            facade = self

            class _Binding:
                def invoke(self, messages):
                    facade.calls.append(messages)
                    time.sleep(30)
                    return _StubResponse("never")

            facade.client = chat_client
            facade.llm_config = llm_config
            facade.kwargs = kwargs
            return _Binding()

    return _Facade()


class TestPolicyPlumbing:
    def test_sdk_max_retries_defaults_to_zero_and_reaches_the_client(self, monkeypatch):
        """The SDK's own retry ladder stays OFF (default 0) and the value
        reaches the constructed client."""
        recorder = _RecordingFacade()
        monkeypatch.setattr("daemon.services.llm_failover.wrap_langchain_failover", recorder)

        out = stream_text(
            llm_config=_llm_config(),
            messages=[{"role": "user", "content": "hi"}],
        )

        assert out == "stub-text"
        assert recorder.client is not None
        assert recorder.client.max_retries == 0, (
            f"sdk_max_retries must default to 0 (got {recorder.client.max_retries!r}) — "
            "the SDK ladder on top of the facade's 6-attempt ladder would turn "
            "one call into up to 18 HTTP requests"
        )
        assert recorder.client.request_timeout == 180.0

    def test_policy_overrides_reach_the_client_and_the_facade(self, monkeypatch):
        """``transient_max`` / ``timeout_max`` / ``wall_clock_cap_s`` reach
        the facade; ``model`` / ``temperature`` / ``max_tokens`` /
        ``per_attempt_timeout_s`` / ``sdk_max_retries`` reach the client."""
        recorder = _RecordingFacade()
        monkeypatch.setattr("daemon.services.llm_failover.wrap_langchain_failover", recorder)

        llm_config = _llm_config()
        stream_text(
            llm_config=llm_config,
            messages=[{"role": "user", "content": "hi"}],
            model="other-model",
            temperature=0.25,
            max_tokens=64,
            per_attempt_timeout_s=12.0,
            total_cap_s=30.0,
            transient_max=5,
            timeout_max=4,
            sdk_max_retries=7,
        )

        assert recorder.kwargs["transient_max"] == 5
        assert recorder.kwargs["timeout_max"] == 4
        assert recorder.kwargs["wall_clock_cap_s"] == 30.0
        assert recorder.llm_config is llm_config, (
            "the facade must receive the ORIGINAL llm_config (it reads "
            "base_url / base_url_backup from it)"
        )
        assert recorder.client.max_retries == 7
        assert recorder.client.request_timeout == 12.0
        assert recorder.client.model_name == "other-model"
        assert recorder.client.temperature == 0.25
        assert recorder.client.max_tokens == 64
        headers = recorder.client.default_headers or {}
        assert headers.get("x-proxy-app") == "ensemble"
        assert headers.get("x-proxy-interleaved-thinking") == "True"
        assert headers.get("X-LLMProxy-Buffer-Response") == "true"

    def test_facade_receives_normalized_langchain_messages(self, monkeypatch):
        """The message list handed to the facade is LangChain message
        objects (the daemon's empty-response guard scans by ``.type``)."""
        recorder = _RecordingFacade()
        monkeypatch.setattr("daemon.services.llm_failover.wrap_langchain_failover", recorder)

        stream_text(
            llm_config=_llm_config(),
            messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
        )

        sent = recorder.calls[0]
        assert [m.type for m in sent] == ["system", "human"]
        assert sent[1].content == "u"


# ---------------------------------------------------------------------------
# Response text extraction (contract item 7)
# ---------------------------------------------------------------------------


class TestTextExtraction:
    @pytest.mark.parametrize(
        "content,expected",
        [
            ("plain text", "plain text"),
            ("", ""),
            (None, ""),
            ([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}], "ab"),
            (["x", "y"], "xy"),
            ([{"type": "text", "text": "z"}, {"type": "image_url"}], "z"),
            (123, ""),
        ],
    )
    def test_content_shapes(self, monkeypatch, content, expected):
        """str -> verbatim; list -> the text parts joined defensively;
        None / empty -> "" (never an exception — the callers keep their own
        empty-response guards and error strings)."""

        class _Facade(_RecordingFacade):
            def __call__(self, chat_client, llm_config, **kwargs):
                facade = self

                class _Binding:
                    def invoke(self, messages):
                        return _StubResponse(content)

                facade.client = chat_client
                facade.llm_config = llm_config
                facade.kwargs = kwargs
                return _Binding()

        monkeypatch.setattr("daemon.services.llm_failover.wrap_langchain_failover", _Facade())
        assert stream_text(
            llm_config=_llm_config(),
            messages=[{"role": "user", "content": "hi"}],
        ) == expected


# ---------------------------------------------------------------------------
# The hard total cap itself
# ---------------------------------------------------------------------------


class TestTotalCap:
    def test_total_cap_raises_embedded_llm_timeout(self, monkeypatch):
        """A call that never finishes inside ``total_cap_s`` raises
        ``EmbeddedLLMTimeout`` (a ``TimeoutError`` subclass)."""

        class _HangingFacade(_RecordingFacade):
            def __call__(self, chat_client, llm_config, **kwargs):
                import time as _time

                class _Binding:
                    def invoke(self, messages):
                        _time.sleep(30)
                        return _StubResponse("never")

                return _Binding()

        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover", _HangingFacade()
        )
        with pytest.raises(EmbeddedLLMTimeout):
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                total_cap_s=0.5,
            )

    def test_embedded_llm_timeout_is_a_timeout_error(self):
        """Callers can catch it with a generic ``except TimeoutError``."""
        assert issubclass(EmbeddedLLMTimeout, TimeoutError)

    def test_the_worker_thread_is_a_daemon(self, monkeypatch):
        """The abandoned worker must NEVER pin the process exit.

        The interpreter's shutdown joins every NON-daemon thread, so a
        non-daemon worker would delay daemon exit by up to
        ``per_attempt_timeout_s`` — and forever when the transport never
        times out. This pin makes the daemon-thread choice load-bearing.
        """
        import threading

        seen: dict[str, Any] = {}

        class _HangingFacade(_RecordingFacade):
            def __call__(self, chat_client, llm_config, **kwargs):
                class _Binding:
                    def invoke(self, messages):
                        seen["thread"] = threading.current_thread()
                        time.sleep(30)
                        return _StubResponse("never")

                return _Binding()

        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover", _HangingFacade()
        )
        with pytest.raises(EmbeddedLLMTimeout):
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": "hi"}],
                total_cap_s=0.5,
            )
        worker = seen["thread"]
        assert worker.daemon is True, (
            "the abandoned LLM worker must be a DAEMON thread — a non-daemon "
            "worker pins the interpreter shutdown"
        )
        assert worker.name == "els-stream"


# ---------------------------------------------------------------------------
# (a) OBSERVABILITY — exactly ONE content-free INFO line per helper call
# ---------------------------------------------------------------------------


def _observability_lines(caplog) -> list[str]:
    """The observability lines (INFO only — the cap WARNING is a different
    record and must not be confused with the outcome line)."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if rec.levelno == logging.INFO
        and rec.getMessage().startswith("[EmbeddedLLMStream] site=")
    ]


def _assert_observability(
    caplog,
    *,
    site: str,
    model: str,
    outcome: str,
) -> str:
    """Assert EXACTLY ONE observability line, with the right fields.

    Returns the line's message so the caller can assert on the duration.
    """
    lines = _observability_lines(caplog)
    assert len(lines) == 1, (
        f"expected EXACTLY ONE observability line, got {len(lines)}: {lines!r}"
    )
    msg = lines[0]
    assert f"site={site}" in msg, f"the site label is missing from {msg!r}"
    assert f"model={model}" in msg, f"the effective model is missing from {msg!r}"
    assert f"outcome={outcome}" in msg, (
        f"the outcome class must be {outcome!r} in {msg!r}"
    )
    assert "duration_s=" in msg, f"the duration is missing from {msg!r}"
    # The duration is a float with three decimals.
    tail = msg.split("duration_s=", 1)[1]
    number = tail.split(" ", 1)[0]
    assert len(number.split(".")[1]) == 3, (
        f"the duration must be formatted with three decimals (got {number!r})"
    )
    float(number)
    return msg


def _no_secrets_in_records(caplog) -> None:
    """No prompt, no completion, no reasoning, no key — EVER."""
    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    for secret in (SECRET_PROMPT, SECRET_COMPLETION, SECRET_REASONING, SECRET_KEY):
        assert secret not in joined, (
            f"the observability line leaked caller data ({secret!r})"
        )


class TestObservability:
    """(a) ONE content-free INFO line per call, on EVERY exit path."""

    def test_ok_outcome_line(self, caplog):
        """The happy path emits exactly one INFO line with
        ``outcome=ok``."""
        tap = WireTap()
        client = _client(tap)
        try:
            with caplog.at_level(
                logging.INFO, logger="daemon.services.embedded_llm_stream"
            ):
                text = stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                    site="snapshot_search._llm_select",
                )
        finally:
            client.close()

        assert text == HELLO_TEXT
        _assert_observability(
            caplog,
            site="snapshot_search._llm_select",
            model="test-model",
            outcome="ok",
        )

    def test_empty_outcome_line(self, caplog, monkeypatch):
        """An empty answer is ``outcome=empty`` (not an error)."""
        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeReturning(""),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            assert stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": SECRET_PROMPT}],
            ) == ""
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="empty"
        )

    def test_empty_response_error_outcome_line(self, caplog, monkeypatch):
        """The facade's empty-response error is ``outcome=empty`` too."""
        from daemon.response_validation import EmptyLLMResponseError

        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeRaising(EmptyLLMResponseError("empty turn")),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            with pytest.raises(EmptyLLMResponseError):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                )
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="empty"
        )

    def test_total_cap_outcome_line(self, caplog, monkeypatch):
        """Our own hard cap is ``outcome=total-cap`` — NOT ``timeout``
        (the cap is a TimeoutError subclass, so the order matters)."""
        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeHanging(),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            with pytest.raises(EmbeddedLLMTimeout):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    total_cap_s=0.3,
                )
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="total-cap"
        )

    def test_transport_timeout_outcome_line(self, caplog, monkeypatch):
        """A TRANSPORT timeout is ``outcome=timeout``."""
        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeRaising(httpx.ReadTimeout("transport read timeout")),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            with pytest.raises(httpx.ReadTimeout):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                )
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="timeout"
        )

    def test_http_error_outcome_line(self, caplog, monkeypatch):
        """Anything else is ``outcome=http-error``."""
        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeRaising(RuntimeError("boom")),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            with pytest.raises(RuntimeError):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                )
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="http-error"
        )

    def test_the_line_carries_no_caller_data(self, caplog):
        """The line is CONTENT-FREE: no prompt, no completion, no key, no
        base URL."""
        chunks = [
            _chunk({"role": "assistant"}),
            _chunk({"content": SECRET_COMPLETION}),
            _chunk({}, finish_reason="stop", usage=V2_USAGE),
        ]
        tap = WireTap(sse=_sse_bytes(chunks))
        client = _client(tap)
        try:
            with caplog.at_level(
                logging.INFO, logger="daemon.services.embedded_llm_stream"
            ):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                )
        finally:
            client.close()

        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="ok"
        )
        _no_secrets_in_records(caplog)
        els_lines = "\n".join(
            rec.getMessage()
            for rec in caplog.records
            if rec.name == "daemon.services.embedded_llm_stream"
        )
        assert PROXY_BASE_URL not in els_lines, (
            "the base URL must never reach the observability line"
        )

    def test_observability_mutation_never_logs_turns_it_red(
        self, caplog, monkeypatch
    ):
        """MUTATION: a helper that never logs must turn the observability
        pin RED — and the restored helper must be GREEN again."""
        import daemon.services.embedded_llm_stream as els

        real_logger = els.logger

        class _SilentLogger:
            def info(self, *args, **kwargs):  # noqa: D401 — a test double
                return None

            def warning(self, *args, **kwargs):
                return None

            def debug(self, *args, **kwargs):
                return None

            def exception(self, *args, **kwargs):
                return None

            def isEnabledFor(self, level):  # noqa: N802 — logging API
                return True

        tap = WireTap()
        client = _client(tap)
        monkeypatch.setattr(els, "logger", _SilentLogger())
        try:
            with caplog.at_level(
                logging.INFO, logger="daemon.services.embedded_llm_stream"
            ):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                )
        finally:
            client.close()

        # The mutant emits NO line — the pin MUST fail.
        with pytest.raises(AssertionError):
            _assert_observability(
                caplog, site="embedded", model="test-model", outcome="ok"
            )

        # GREEN control: with the logger restored the line is back.
        monkeypatch.setattr(els, "logger", real_logger)
        caplog.clear()
        tap2 = WireTap()
        client2 = _client(tap2)
        try:
            with caplog.at_level(
                logging.INFO, logger="daemon.services.embedded_llm_stream"
            ):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client2,
                )
        finally:
            client2.close()
        _assert_observability(
            caplog, site="embedded", model="test-model", outcome="ok"
        )


# ---------------------------------------------------------------------------
# (b) CAP-CANCELLATION — the cap CUTS the in-flight call
# ---------------------------------------------------------------------------


class _FakeSock:
    """Socket-like stub that RECORDS its shutdown() calls."""

    def __init__(self) -> None:
        self.shutdowns: list[int] = []

    def fileno(self) -> int:
        return 7

    def shutdown(self, how: int) -> None:
        self.shutdowns.append(how)


def _watchdog_client(tap: Any) -> httpx.Client:
    """A client whose transport is the WATCHDOG-wrapped mock — the shape
    the production singleton has (so the transport registers the in-flight
    SSE response with the cancel scope)."""
    return httpx.Client(
        transport=wd.WatchdogHTTPTransport(httpx.MockTransport(tap.handler)),
        base_url=PROXY_BASE_URL,
    )


class TestCapCancellation:
    """(b) The total cap CANCELS the in-flight response."""

    def test_cap_cancels_the_in_flight_stream_and_the_worker_exits(
        self, caplog, monkeypatch
    ):
        """The cap expiry CANCELS the in-flight SSE response: the stream's
        close hook fires, the worker exits within the grace, and the cap
        warning says so."""
        seen: dict[str, Any] = {}
        real_wrap = _real_wrap_langchain_failover()

        def capturing_wrap(chat_client, llm_config, **kwargs):
            binding = real_wrap(chat_client, llm_config, **kwargs)
            facade = self

            class _Proxy:
                def invoke(self, messages):
                    seen["thread"] = threading.current_thread()
                    return binding.invoke(messages)

            return _Proxy()

        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover", capturing_wrap
        )

        per_attempt = 5.0
        total_cap = 0.6
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        http_client=client,
                    )
        finally:
            client.close()
            wd.reset_registry()

        # The in-flight response was CANCELLED: the stream's close hook
        # fired (the response was closed under the worker's feet).
        assert stream.close_calls >= 1, (
            "the cap expiry must close the in-flight stream (the close hook "
            "never fired)"
        )
        # The worker thread is GONE within the grace.
        worker = seen.get("thread")
        assert worker is not None, "the worker thread was never observed"
        assert not worker.is_alive(), (
            "the worker must have exited within the cancel grace"
        )
        warning = "\n".join(
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
        )
        assert "total cap" in warning, "the cap warning must be emitted"
        assert "worker_exited=True" in warning, (
            f"the cap warning must report the worker's exit: {warning!r}"
        )

    def test_cap_cancellation_mutation_never_cancels_turns_it_red(
        self, caplog, monkeypatch
    ):
        """MUTATION: a scope whose ``force_close`` never cancels must turn
        the cancellation pin RED — and the restored scope must be GREEN."""
        per_attempt = 5.0
        total_cap = 0.6

        def run_once() -> str:
            stream = _ScriptedStream(
                [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
                prefix=CONNECTED,
            )
            tap = ScriptedTap(lambda: stream)
            client = _watchdog_client(tap)
            try:
                with caplog.at_level(
                    logging.WARNING, logger="daemon.services.embedded_llm_stream"
                ):
                    with pytest.raises(EmbeddedLLMTimeout):
                        stream_text(
                            llm_config=_llm_config(),
                            messages=[{"role": "user", "content": SECRET_PROMPT}],
                            per_attempt_timeout_s=per_attempt,
                            total_cap_s=total_cap,
                            http_client=client,
                        )
            finally:
                client.close()
                wd.reset_registry()
            return stream

        # THE MUTATION: the scope never cancels anything.
        monkeypatch.setattr(
            wd.StreamCancelScope, "force_close", lambda self, reason: 0
        )
        mutated_stream = run_once()
        assert mutated_stream.close_calls == 0, (
            "the mutant must NOT close the in-flight stream"
        )
        warning = "\n".join(
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
        )
        assert "worker_exited=False" in warning, (
            f"with no cancellation the worker cannot exit: {warning!r}"
        )

        # GREEN control: the restored scope cancels the in-flight call.
        monkeypatch.undo()
        caplog.clear()
        restored_stream = run_once()
        assert restored_stream.close_calls >= 1, (
            "the restored scope must close the in-flight stream"
        )

    def test_cap_cancellation_uses_the_socket_shutdown_vehicle(
        self, caplog, monkeypatch
    ):
        """The socket-like leg: when the response's socket chain resolves,
        the cancel shuts the socket down with ``SHUT_RDWR`` — EXACTLY
        once — and the close() fallback does not run."""
        sock = _FakeSock()
        real_find = wd._find_network_sock
        monkeypatch.setattr(wd, "_find_network_sock", lambda obj: sock)

        per_attempt = 5.0
        total_cap = 0.5
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        http_client=client,
                    )
        finally:
            client.close()
            wd.reset_registry()
            stream.close()

        assert sock.shutdowns == [socket.SHUT_RDWR], (
            f"the socket must be shutdown exactly once with SHUT_RDWR "
            f"(got {sock.shutdowns!r})"
        )

    def test_skip_the_shutdown_mutant_turns_the_vehicle_pin_red(
        self, caplog, monkeypatch
    ):
        """MUTATION: a vehicle that skips the socket shutdown (falls back to
        ``response.close()``) must turn the vehicle pin RED — the close-only
        path does NOT wake a blocked recv."""
        sock = _FakeSock()
        monkeypatch.setattr(wd, "_find_network_sock", lambda obj: None)

        per_attempt = 5.0
        total_cap = 0.5
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        http_client=client,
                    )
        finally:
            client.close()
            wd.reset_registry()
            stream.close()

        assert sock.shutdowns == [], (
            "the mutant must not shut the socket down — the pin must go RED"
        )

    def test_the_cancel_grace_is_bounded(self):
        """The cancel grace is a module constant (2.0 s) — the caller
        blocks for at most that long after the cap fired."""
        assert CANCEL_GRACE_S == 2.0

    def test_cancel_grace_zero_returns_at_the_cap_and_still_cancels(
        self, caplog
    ):
        """``cancel_grace_s=0.0`` skips the exit WAIT (and the exit
        OBSERVATION) — the caller returns at the cap, and the in-flight
        call is STILL cancelled (the cancel is issued before the join)."""
        per_attempt = 5.0
        total_cap = 0.6
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        started = time.monotonic()
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        cancel_grace_s=0.0,
                        http_client=client,
                    )
            elapsed = time.monotonic() - started
        finally:
            client.close()
            wd.reset_registry()
            stream.close()

        assert elapsed < total_cap + 0.5, (
            f"cancel_grace_s=0.0 must return at the cap (elapsed {elapsed:.2f}s "
            f"for a {total_cap}s cap) — the caller must not pay the default "
            "2.0 s grace"
        )
        assert stream.close_calls >= 1, (
            "the cancellation is issued BEFORE the join — the in-flight "
            "stream must still be closed with cancel_grace_s=0.0"
        )

    def test_cancel_grace_zero_reports_worker_exited_unknown(self, caplog):
        """With no wait the exit was NOT observed — the warning must say
        ``worker_exited=unknown`` and must NOT claim True/False."""
        per_attempt = 5.0
        total_cap = 0.5
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        cancel_grace_s=0.0,
                        http_client=client,
                    )
        finally:
            client.close()
            wd.reset_registry()
            stream.close()

        warning = "\n".join(
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
        )
        assert "worker_exited=unknown" in warning, (
            f"with no wait the exit must be reported as unknown: {warning!r}"
        )
        assert "worker_exited=True" not in warning
        assert "worker_exited=False" not in warning

    def test_the_default_grace_is_two_seconds_and_is_observed(self, caplog):
        """The default is 2.0 s AND the default path reports a real
        observation (``worker_exited=True|False``), never ``unknown``."""
        import inspect

        params = inspect.signature(stream_text).parameters
        assert params["cancel_grace_s"].default == 2.0, (
            "the default cancel grace must stay 2.0 s "
            f"(got {params['cancel_grace_s'].default!r})"
        )

        per_attempt = 5.0
        total_cap = 0.5
        stream = _ScriptedStream(
            [], interval_s=0.05, read_deadline_s=per_attempt, endless=True,
            prefix=CONNECTED,
        )
        tap = ScriptedTap(lambda: stream)
        client = _watchdog_client(tap)
        try:
            with caplog.at_level(
                logging.WARNING, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(EmbeddedLLMTimeout):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        per_attempt_timeout_s=per_attempt,
                        total_cap_s=total_cap,
                        http_client=client,
                    )
        finally:
            client.close()
            wd.reset_registry()
            stream.close()

        warning = "\n".join(
            rec.getMessage()
            for rec in caplog.records
            if rec.levelno == logging.WARNING
        )
        assert "worker_exited=unknown" not in warning, (
            f"the default path WAITS — it must report an observation: {warning!r}"
        )
        assert "worker_exited=" in warning

    @pytest.mark.parametrize(
        "bad",
        [
            -1.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            "2.0",
        ],
    )
    def test_invalid_cancel_grace_is_rejected(self, bad, caplog):
        """An invalid ``cancel_grace_s`` fails LOUD (ValueError) before
        any request is made — never clamped silently."""
        tap = WireTap()
        client = _client(tap)
        try:
            with caplog.at_level(
                logging.INFO, logger="daemon.services.embedded_llm_stream"
            ):
                with pytest.raises(ValueError):
                    stream_text(
                        llm_config=_llm_config(),
                        messages=[{"role": "user", "content": SECRET_PROMPT}],
                        cancel_grace_s=bad,
                        http_client=client,
                    )
        finally:
            client.close()

        assert tap.bodies == [], (
            "an invalid cancel_grace_s must be rejected BEFORE any request "
            "goes out"
        )


# ---------------------------------------------------------------------------
# (c) RESPONSE-SHAPE SINK — the aggregated message's shape
# ---------------------------------------------------------------------------


class TestResponseSink:
    """(c) The response sink carries the aggregated message's shape."""

    def _sink_wire_call(self, sink: dict, chunks: list[dict] | None = None):
        chunks = chunks or [
            _chunk({"role": "assistant"}),
            _chunk({"content": SECRET_COMPLETION}),
            _chunk({}, finish_reason="stop", usage=V2_USAGE),
        ]
        tap = WireTap(sse=_sse_bytes(chunks))
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": SECRET_PROMPT}],
                http_client=client,
                response_sink=sink,
            )
        finally:
            client.close()

    def test_the_sink_carries_every_key(self):
        """Every documented key is present — and ``model`` is NOT (the
        caller knows the model it asked for)."""
        sink: dict[str, Any] = {}
        self._sink_wire_call(sink)

        assert set(sink) == {
            "content",
            "reasoning_content",
            "finish_reason",
            "response_model",
            "response_id",
            "usage",
            "content_len",
            "reasoning_len",
        }, f"the sink's key set moved: {sorted(sink)!r}"
        assert "model" not in sink, (
            "the sink must NOT carry 'model' — the caller knows the model "
            "it requested"
        )
        assert sink["content"] == SECRET_COMPLETION
        assert sink["content_len"] == len(SECRET_COMPLETION)
        assert sink["finish_reason"] == "stop"
        assert sink["response_model"] == "test-model"
        assert isinstance(sink["response_id"], str) and sink["response_id"]
        assert sink["usage"]["total_tokens"] == 46

    def test_the_sink_is_not_written_when_the_call_fails(self, caplog, monkeypatch):
        """A failed call leaves the sink untouched — the sink describes a
        SUCCESSFUL invoke only."""
        sink: dict[str, Any] = {}
        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover",
            _FacadeRaising(RuntimeError("boom")),
        )
        with caplog.at_level(
            logging.INFO, logger="daemon.services.embedded_llm_stream"
        ):
            with pytest.raises(RuntimeError):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    response_sink=sink,
                )
        assert sink == {}, f"the sink must stay empty on failure (got {sink!r})"

    def test_reasoning_content_survives_the_streaming_aggregation(self):
        """THE EMPIRICAL PROOF: a ``reasoning_content`` delta on the wire
        survives the streaming aggregation and is carried by
        ``additional_kwargs["reasoning_content"]`` (the path
        ``ThinkingChatOpenAI._convert_delta_to_message_chunk`` writes)."""
        captured: dict[str, Any] = {}
        real_wrap = _real_wrap_langchain_failover()

        def capturing_wrap(chat_client, llm_config, **kwargs):
            binding = real_wrap(chat_client, llm_config, **kwargs)

            class _Proxy:
                def invoke(self, messages):
                    result = binding.invoke(messages)
                    captured["message"] = result
                    return result

            return _Proxy()

        chunks = [
            _chunk(
                {"role": "assistant", "content": "", "reasoning_content": SECRET_REASONING}
            ),
            _chunk({"content": SECRET_COMPLETION}),
            _chunk({}, finish_reason="stop", usage=V2_USAGE),
        ]
        sink: dict[str, Any] = {}
        tap = WireTap(sse=_sse_bytes(chunks))
        client = _client(tap)
        import daemon.services.llm_failover as lf

        original = lf.wrap_langchain_failover
        lf.wrap_langchain_failover = capturing_wrap
        try:
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": SECRET_PROMPT}],
                http_client=client,
                response_sink=sink,
            )
        finally:
            lf.wrap_langchain_failover = original
            client.close()

        message = captured["message"]
        assert message.additional_kwargs.get("reasoning_content") == SECRET_REASONING, (
            "the reasoning MUST survive the streaming aggregation in "
            "additional_kwargs['reasoning_content']"
        )
        assert getattr(message, "reasoning_content", None) is None, (
            "the reasoning is NOT a top-level attribute — the carrier path is "
            "additional_kwargs"
        )
        assert sink["reasoning_content"] == SECRET_REASONING
        assert sink["reasoning_len"] == len(SECRET_REASONING)



# ---------------------------------------------------------------------------
# FIX-1: check_truncation — the Check-1 opt-out, proven on the REAL WIRE
# ---------------------------------------------------------------------------
#
# These legs deliberately use NO scripted seam: the request goes through
# the ACTUAL production chain
#   stream_text -> clean_llm_config -> ThinkingChatOpenAI
#     -> wrap_langchain_failover -> classify_llm_errors
#     -> validate_llm_response
# with only ``http_client=`` injected (an httpx.MockTransport serving SSE).
# The last chunk carries finish_reason="length" with COMPLETE content.


def _length_chunks(content: str = "VERDICT: pass") -> list[dict]:
    """An SSE chunk series whose final chunk says finish_reason=length
    while the content is COMPLETE (the POK judge's M1 shape)."""
    return [
        _chunk({"role": "assistant"}),
        _chunk({"content": content}),
        _chunk({}, finish_reason="length"),
    ]


def _request_counting_client(chunks: list[dict]):
    """A MockTransport client that COUNTS requests and serves ``chunks``."""
    tap = WireTap(sse=_sse_bytes(chunks))
    return _client(tap), tap


class TestCheckTruncationRealWire:
    """The Check-1 opt-out on the real chain (no scripted seam)."""

    def test_a_opt_out_returns_the_text_with_no_retry_burn(self):
        """(a) ``check_truncation=False``: the truncated-but-complete text is
        RETURNED, the sink records finish_reason=length, and the transport
        saw EXACTLY ONE request (the facade did not retry)."""
        client, tap = _request_counting_client(_length_chunks())
        sink: dict[str, Any] = {}
        try:
            text = stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": SECRET_PROMPT}],
                http_client=client,
                check_truncation=False,
                response_sink=sink,
                total_cap_s=60.0,
                transient_max=2,
                timeout_max=1,
            )
        finally:
            client.close()

        assert text == "VERDICT: pass", (
            f"the complete content must be returned, got {text!r}"
        )
        assert sink["finish_reason"] == "length", (
            "the caller must SEE finish_reason=length in the shape "
            f"(got {sink['finish_reason']!r})"
        )
        assert len(tap.bodies) == 1, (
            f"exactly ONE request expected (no retry burn), got {len(tap.bodies)}"
        )

    def test_b_default_still_raises_and_the_facade_retries(self):
        """(b) The DEFAULT (True) is unchanged: ``LLMResponseValidationError``
        is raised and the transport shows the facade RETRIED."""
        from daemon.response_validation import LLMResponseValidationError

        client, tap = _request_counting_client(_length_chunks())
        try:
            with pytest.raises(LLMResponseValidationError):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                    total_cap_s=60.0,
                    transient_max=2,
                    timeout_max=1,
                )
        finally:
            client.close()

        assert len(tap.bodies) > 1, (
            "the default path must burn the facade's transient budget "
            f"(requests={len(tap.bodies)}) — this is the defect the knob closes"
        )

    def test_c_check_3_still_raises_with_the_opt_out(self):
        """(c) Check 3 is NEVER gated: an EMPTY response still raises
        ``EmptyLLMResponseError`` with ``check_truncation=False``."""
        from daemon.response_validation import EmptyLLMResponseError

        empty_chunks = [
            _chunk({"role": "assistant", "content": ""}),
            _chunk({}, finish_reason="stop"),
        ]
        client, tap = _request_counting_client(empty_chunks)
        try:
            with pytest.raises(EmptyLLMResponseError):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                    check_truncation=False,
                    total_cap_s=60.0,
                    transient_max=1,
                    timeout_max=1,
                )
        finally:
            client.close()

    def test_c_check_2_still_raises_with_the_opt_out(self):
        """(c) Check 2 is NEVER gated: a malformed tool call (empty function
        name) still raises ``LLMResponseValidationError`` with
        ``check_truncation=False``."""
        from daemon.response_validation import LLMResponseValidationError

        bad_tool_chunks = [
            _chunk({"role": "assistant", "content": ""}),
            _chunk(
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "", "arguments": '{"x": 1}'},
                        }
                    ]
                }
            ),
            _chunk({}, finish_reason="tool_calls"),
        ]
        client, tap = _request_counting_client(bad_tool_chunks)
        try:
            with pytest.raises(LLMResponseValidationError) as excinfo:
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": SECRET_PROMPT}],
                    http_client=client,
                    check_truncation=False,
                    total_cap_s=60.0,
                    transient_max=1,
                    timeout_max=1,
                )
        finally:
            client.close()
        assert not type(excinfo.value).__name__ == "EmptyLLMResponseError"
        assert "tool calls" in str(excinfo.value).lower()

    def test_check_truncation_reaches_the_facade(self, monkeypatch):
        """The helper FORWARDS the kwarg to ``wrap_langchain_failover``."""
        recorded: dict[str, Any] = {}
        real = _real_wrap_langchain_failover()

        def capturing(chat_client, llm_config, **kwargs):
            recorded.update(kwargs)
            return real(chat_client, llm_config, **kwargs)

        monkeypatch.setattr(
            "daemon.services.llm_failover.wrap_langchain_failover", capturing
        )
        tap = WireTap()
        client = _client(tap)
        try:
            stream_text(
                llm_config=_llm_config(),
                messages=[{"role": "user", "content": SECRET_PROMPT}],
                http_client=client,
                check_truncation=False,
            )
        finally:
            client.close()
        assert recorded["check_truncation"] is False, (
            f"the helper must forward check_truncation verbatim (got {recorded!r})"
        )
