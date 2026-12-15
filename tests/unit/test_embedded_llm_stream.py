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
import time
from typing import Any, Callable

import httpx
import pytest

from daemon.services.embedded_llm_stream import (
    EmbeddedLLMTimeout,
    stream_text,
)

PROXY_BASE_URL = "https://llm.test.local/v1"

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
        "api_key": "test-key",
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
        DOES raise ``EmbeddedLLMTimeout`` at ``total_cap_s``."""
        per_attempt = 5.0
        total_cap = 1.0
        stream = _ScriptedStream([], interval_s=0.05, read_deadline_s=per_attempt,
                                 endless=True, prefix=CONNECTED)
        tap = ScriptedTap(lambda: stream)
        client = _client(tap)
        started = time.monotonic()
        try:
            with pytest.raises(EmbeddedLLMTimeout):
                stream_text(
                    llm_config=_llm_config(),
                    messages=[{"role": "user", "content": "hi"}],
                    per_attempt_timeout_s=per_attempt,
                    total_cap_s=total_cap,
                    http_client=client,
                )
            elapsed = time.monotonic() - started
        finally:
            client.close()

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
        # Stop the abandoned worker's stream (the worker is a daemon thread
        # and dies with the process, but the fake stream should not keep
        # spinning for the rest of the session).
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
