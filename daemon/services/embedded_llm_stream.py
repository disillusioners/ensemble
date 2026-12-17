"""Shared streaming chat helper for embedded (non-graph) LLM callers.

Why this module exists
----------------------
Several daemon surfaces make an LLM chat call OUTSIDE the LangGraph agent
loop (title generation, keyword extraction, child-report summarization,
attestation judging, skill search, ...). Those call sites historically
either used the raw OpenAI SDK (no streaming, no proxy identity headers) or
constructed a LangChain client without the proxy headers. Both shapes have
the same fatal weakness: the outbound request carries no ``"stream": true``,
so llm-supervisor-proxy sends ZERO bytes until generation completes, and
Cloudflare's anycast proxy kills the silent POST with HTTP 524 at its
~125 s read window. The proxy emits ``: connected`` / ``: heartbeat`` SSE
comments ONLY for streamed requests — a non-streamed request cannot be
kept alive.

This module is the ONE shared seam that fixes that for every embedded
caller: text-in -> text-out, streaming on the wire, hard total deadline.

Reuse, never re-implement
--------------------------
The helper does NOT own any LLM machinery. It composes the daemon's EXISTING
engine pieces, in the same order every graph site uses:

1. :func:`daemon.graph.clean_llm_config` — the single choke point for every
   ``ThinkingChatOpenAI(**cfg)`` construction. It strips the daemon-internal
   keys (``model_vision`` / ``base_url_backup`` / ``buffer_response_header``)
   that would otherwise leak into ``model_kwargs`` and crash
   ``Completions.create()`` with an unexpected-kwarg ``TypeError``, and it
   injects the ``streaming`` / ``stream_usage`` / ``request_timeout``
   defaults.
2. :class:`daemon.graph.ThinkingChatOpenAI` — the main agents' engine
   subclass (reasoning_content capture included).
3. :func:`daemon.services.llm_failover.wrap_langchain_failover` — the shared
   HA facade (retry + primary/backup failover). It carries HA for ``invoke``
   ONLY; ``stream`` / ``ainvoke`` / ``batch`` / ``bind_tools`` are
   deliberately NOT proxied and are never reached from here.

Never construct a raw ``openai.OpenAI`` here, never re-implement the retry
ladder, and never send ``stream=False``.

OPERATOR KNOB (honest): the wire flag is INHERITED from
``clean_llm_config``'s injection, i.e. from the class var
``ThinkingChatOpenAI.default_streaming`` (operator knob
``OPENAI_STREAMING``). The helper never opts OUT of streaming itself, but
it does not override an operator who turned streaming OFF globally (nor a
caller whose config dict carries an explicit ``streaming`` key) — that
config already exposes the call to Cloudflare's ~125 s read window, and
that is the operator's explicit choice, not this helper's.

How the stream is consumed
--------------------------
``clean_llm_config`` injects ``streaming=True`` (from
``ThinkingChatOpenAI.default_streaming``), which puts ``"stream": true`` in
the outgoing POST body. LangChain then routes ``invoke()`` through its
streaming path (``BaseChatModel._generate_with_cache`` -> ``_should_stream``
-> ``_stream``) and aggregates the SSE chunks back into a single
``AIMessage`` — content / tool_calls / usage_metadata / reasoning_content
all preserved. That aggregation IS the consumption of the stream to
completion; there is no second code path.

Deadlines — and what actually cuts
----------------------------------
There are TWO deadlines, and they cut at DIFFERENT layers. This distinction
matters, so it is stated plainly:

* ``per_attempt_timeout_s`` -> ``cfg["request_timeout"]`` -> the httpx
  read deadline on the HTTP client. It fires when the connection goes
  SILENT for that long (no bytes at all). A proxy heartbeat every ~5 s
  keeps this deadline from ever tripping on a healthy long call.
* ``total_cap_s`` -> the HARD TOTAL wall-clock cap of the whole call
  (every attempt + every backoff wait). It is enforced here by running
  ``binding.invoke(messages)`` on a worker thread and bounding the wait.

CAP-CANCELLATION (the cap CUTS, it does not abandon)
---------------------------------------------------
The facade's own ``wall_clock_cap_s`` is a tenacity ``stop_after_delay``
— a BETWEEN-attempts stop. It is evaluated after an attempt fails,
before the next one starts, so it NEVER cuts a request that is already
in flight. The worker-thread cap in this module is therefore the ONLY
mid-flight cut in the stack.

When it expires, the call is now CANCELLED, not abandoned:

* the worker thread binds a :class:`~daemon.services.llm_stream_watchdog.
  StreamCancelScope` before it invokes the facade, and the watchdog
  transport registers every SSE response it opens on that thread with
  that scope;
* on cap expiry the caller calls ``scope.force_close(...)`` BEFORE
  raising, which cancels the in-flight response with the SAME
  spike-proven vehicle the stall sweeper uses (``registry.claim`` ->
  ``_find_network_sock`` -> ``sock.shutdown(socket.SHUT_RDWR)``, with a
  ``response.close()`` fallback — ``response.close()`` alone does NOT
  wake a blocked ``recv``);
* the caller then joins the worker for at most ``CANCEL_GRACE_S``
  seconds and logs whether the worker actually EXITED
  (``worker_exited=True/False``) in the cap warning. A caller whose wall
  must bound the RETURN time passes ``cancel_grace_s=0.0``: the
  cancellation is STILL issued before the (zero) wait, only the exit
  OBSERVATION is skipped — and the warning then says
  ``worker_exited=unknown``, because nothing was checked;
* a cancelled scope also makes the watchdog transport raise an httpx
  error class fail-fast for any LATER request on that thread, so a
  facade retry that sneaks past the wall never starts a new HTTP
  request.

HONEST LIMITS of the cancellation (read before relying on it):

* it only works when the request went out through a WATCHDOG-WRAPPED
  client — in production the daemon's module singleton
  (``clean_llm_config`` injects it). A caller-supplied ``http_client``
  that is NOT watchdog-wrapped registers NO registry entry, so there is
  nothing to cancel and the worker runs on exactly as before;
* a NON-SSE response (operator streaming OFF) registers no entry either
  — nothing to cancel;
* the cancel is BEST-EFFORT: when the pinned socket chain does not
  resolve (unknown transport shape / already torn down) or when
  ``shutdown()`` itself raises ``OSError``, the fallback is
  ``response.close()``, which does NOT wake a blocked ``recv`` — the
  worker may then outlive the grace (and say so:
  ``worker_exited=False``);
* the worker stays a DAEMON thread ON PURPOSE. The interpreter's
  shutdown joins every non-daemon thread, so a non-daemon worker would
  delay daemon exit by up to ``per_attempt_timeout_s`` — and forever
  when the transport never times out. A daemon thread cannot pin exit;
  the OS reclaims the socket when the process goes down.

Retry budget
------------
The SDK's own retry ladder stays OFF (``sdk_max_retries=0``, the default):
the facade already layers up to ``transient_max + timeout_max`` attempts on
top, and the openai SDK's default of 2 would silently turn ONE call into up
to 18 HTTP requests. The per-site retry policy is exposed as
``transient_max`` / ``timeout_max`` (both forwarded to the facade).

Observability — ONE content-free line per call
----------------------------------------------
Every call emits EXACTLY ONE INFO line, on EVERY exit path (success,
empty, each error class):

    [EmbeddedLLMStream] site=<site> model=<model> duration_s=<%.3f> outcome=<ok|timeout|total-cap|http-error|empty>

* ``site`` — the caller's lane label (the ``site=`` kwarg; default
  ``"embedded"``).
* ``model`` — the effective model from the CLEANED config.
* ``outcome`` — ``ok`` (non-empty text), ``empty`` (empty text, or the
  facade's empty-response error), ``timeout`` (a TRANSPORT timeout only),
  ``total-cap`` (our own hard cap fired), ``http-error`` (anything else).

The line carries NO prompt, NO completion, NO key, NO base URL and NO user
content — only the site label, the model name, the duration and the
outcome class. The format is applied lazily (the ``%``-args are only
formatted when INFO is enabled).

Response shape sink (in-process, never logged)
-----------------------------------------------
``response_sink=`` (a dict the caller owns) is updated AFTER a successful
invoke with the shape of the aggregated LangChain ``AIMessage``:
``content`` / ``reasoning_content`` / ``finish_reason`` /
``response_model`` / ``response_id`` / ``usage`` / ``content_len`` /
``reasoning_len``. The key set mirrors
``daemon/services/pok_gate.py::_house_llm_call``'s ``shape_sink`` —
except ``model`` (the caller knows the model it asked for) — plus the
extracted ``content`` and the ``reasoning_content`` string.

The values are read from the aggregated message: ``reasoning_content``
from ``additional_kwargs["reasoning_content"]`` (where
``ThinkingChatOpenAI`` puts it — see ``daemon/graph.py``'s
``_convert_delta_to_message_chunk``), ``finish_reason`` /
``model_name`` from ``response_metadata``, the message ``id`` for
``response_id`` and ``usage_metadata`` for ``usage``. The sink is
IN-PROCESS ONLY: it is never logged.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any, Sequence

import httpx

from ..response_validation import EmptyLLMResponseError
from .llm_stream_watchdog import (
    StreamCancelScope,
    StreamStalledError,
    bind_current_thread,
    unbind_current_thread,
)

logger = logging.getLogger(__name__)

__all__ = [
    "CANCEL_GRACE_S",
    "EmbeddedLLMTimeout",
    "stream_text",
]


# How long the caller waits for the worker thread to notice the
# cancellation before it gives up on it (and raises the cap timeout).
# The worker stays a DAEMON thread either way — this only bounds how
# long the CALLER blocks after the cap fired.
#
# It is the DEFAULT of ``stream_text``'s ``cancel_grace_s`` kwarg: a
# caller whose wall must bound the RETURN time (an external deadline)
# passes ``0.0`` and skips the exit OBSERVATION — the cancellation is
# still issued before the (zero) wait.
CANCEL_GRACE_S = 2.0


def _validate_cancel_grace_s(value: Any) -> float:
    """Validate the caller's ``cancel_grace_s`` — fail loud, never clamp.

    A finite number ``>= 0`` is accepted (and returned as a float).
    Anything else — a negative number, ``NaN``, ``+/-inf`` or a
    non-numeric value — raises :class:`ValueError` BEFORE any request
    is made. Silently clamping a bad value would hide the caller's
    mistake behind a different deadline than the one it asked for.
    """
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(
            f"cancel_grace_s must be a finite number >= 0, got {value!r}"
        )
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        raise ValueError(
            f"cancel_grace_s must be a finite number >= 0, got {value!r}"
        )
    if number < 0:
        raise ValueError(
            f"cancel_grace_s must be a finite number >= 0, got {value!r}"
        )
    return number


# Proxy identity header pair — mirrors the inline block in
# ``daemon/graph.py``'s graph builder (and the equivalent blocks in
# compaction.py / title_generation.py / keyword_extraction.py /
# child_reports.py / room_naming.py / attestation_report_judge.py).
_PROXY_APP_HEADER = "x-proxy-app"
_PROXY_APP_VALUE = "ensemble"
_PROXY_THINKING_HEADER = "x-proxy-interleaved-thinking"
_PROXY_THINKING_VALUE = "True"
# Buffering opt-out: llm-supervisor-proxy selects BUFFERED delivery when
# this header is present. It withholds CONTENT bytes, but the heartbeats
# still flow, so the connection survives Cloudflare's read window.
_PROXY_BUFFER_HEADER = "X-LLMProxy-Buffer-Response"
_PROXY_BUFFER_VALUE = "true"


class EmbeddedLLMTimeout(TimeoutError):
    """The HARD TOTAL wall-clock cap of one embedded LLM call expired.

    Raised by :func:`stream_text` when the call did not finish within
    ``total_cap_s`` seconds (all attempts + all backoff waits combined).

    Subclasses the builtin :class:`TimeoutError` so a caller's generic
    ``except TimeoutError`` catches it, while a caller that wants to
    distinguish "our total cap fired" from "the transport timed out" can
    catch :class:`EmbeddedLLMTimeout` specifically.

    On expiry the call is CANCELLED, not abandoned: the in-flight
    response is force-closed through the watchdog's cancel scope (see the
    module docstring "CAP-CANCELLATION"), and the caller waits at most
    ``CANCEL_GRACE_S`` seconds for the worker thread to notice. The
    worker is still a DAEMON thread — it can never pin the process exit,
    and the cap warning says plainly whether it exited
    (``worker_exited=True/False``).
    """


def _classify_outcome(exc: BaseException) -> str:
    """Map an exception to the observability outcome class.

    The classes are mutually exclusive and are checked in this order:

    * ``total-cap`` — our own hard cap fired (:class:`EmbeddedLLMTimeout`);
      it subclasses ``TimeoutError``, so it MUST be checked before the
      transport-timeout class;
    * ``empty`` — the facade's empty-response guard fired
      (:class:`~daemon.response_validation.EmptyLLMResponseError`);
    * ``timeout`` — a TRANSPORT timeout only (``TimeoutError``,
      ``httpx.TimeoutException`` — which covers ``StreamStalledError`` —
      and ``openai.APITimeoutError``);
    * ``http-error`` — anything else.
    """
    if isinstance(exc, EmbeddedLLMTimeout):
        return "total-cap"
    if isinstance(exc, EmptyLLMResponseError):
        return "empty"
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, StreamStalledError)):
        return "timeout"
    try:
        import openai

        if isinstance(exc, openai.APITimeoutError):
            return "timeout"
    except Exception:  # noqa: BLE001 — a missing optional dep must not mask
        pass
    return "http-error"


def _response_sink_fields(response: Any, text: str) -> dict[str, Any]:
    """Build the response-shape sink payload from the aggregated message.

    Read from the aggregated LangChain ``AIMessage``:

    * ``reasoning_content`` — ``additional_kwargs["reasoning_content"]``,
      where ``ThinkingChatOpenAI`` parks it (``daemon/graph.py``'s
      ``_convert_delta_to_message_chunk``); ``None`` when the model did
      not think out loud;
    * ``finish_reason`` / ``response_model`` — ``response_metadata``'
      ``finish_reason`` / ``model_name``;
    * ``response_id`` — the message ``id``;
    * ``usage`` — ``usage_metadata`` (``None`` when the backend sent no
      usage block).

    ``model`` is deliberately NOT set: the caller knows the model it
    asked for.
    """
    reasoning: str | None = None
    finish_reason: Any = None
    response_model: Any = None
    response_id: Any = None
    usage: Any = None
    if response is not None:
        additional = getattr(response, "additional_kwargs", None) or {}
        raw_reasoning = additional.get("reasoning_content")
        if raw_reasoning is None:
            raw_reasoning = getattr(response, "reasoning_content", None)
        if raw_reasoning is not None:
            reasoning = str(raw_reasoning)
        metadata = getattr(response, "response_metadata", None) or {}
        finish_reason = metadata.get("finish_reason")
        response_model = metadata.get("model_name")
        response_id = getattr(response, "id", None)
        usage = getattr(response, "usage_metadata", None)
    return {
        "content": text,
        "reasoning_content": reasoning,
        "finish_reason": finish_reason,
        "response_model": response_model,
        "response_id": response_id,
        "usage": usage,
        "content_len": len(text or ""),
        "reasoning_len": len(reasoning or ""),
    }


def _proxy_default_headers(
    llm_config: dict,
    headers: dict[str, str] | None,
) -> dict[str, str]:
    """Build the outbound ``default_headers`` for one embedded call.

    The proxy identity pair is ALWAYS present. ``X-LLMProxy-Buffer-Response:
    true`` is added unless the caller explicitly disabled it with
    ``buffer_response_header=False`` — the key is then ABSENT from the
    request (never sent as ``"false"``), matching the rule used by the
    graph builder in ``daemon/graph.py``.

    Note on the ``None`` case: the graph builder uses the truthy form
    ``llm_config.get("buffer_response_header", True)`` (an explicit ``None``
    disables the header); this helper uses the contract form
    ``llm_config.get("buffer_response_header") is False`` (an explicit
    ``None`` KEEPS the header). The two agree on every value the daemon
    can actually produce — ``LLMConfig.buffer_response_header`` is a bool
    field — and they differ only for a hand-written ``None``, where
    keeping the header is the safer direction (the header is what keeps
    the connection alive across Cloudflare's read window).

    An explicit ``headers=`` argument is MERGED OVER the defaults, so a
    caller can override any single header without losing the identity pair.
    """
    out: dict[str, str] = {
        _PROXY_APP_HEADER: _PROXY_APP_VALUE,
        _PROXY_THINKING_HEADER: _PROXY_THINKING_VALUE,
    }
    if llm_config.get("buffer_response_header") is not False:
        out[_PROXY_BUFFER_HEADER] = _PROXY_BUFFER_VALUE
    if headers:
        out.update(headers)
    return out


def _build_request_config(
    llm_config: dict,
    *,
    model: str | None,
    temperature: float | None,
    max_tokens: int | None,
    per_attempt_timeout_s: float,
    sdk_max_retries: int,
    http_client: Any | None,
    headers: dict[str, str] | None,
) -> dict:
    """Build the config dict handed to ``clean_llm_config`` / the client.

    Split out as a module-level seam so the mutation leg can drop the
    header / streaming injection and prove the wire assertions are
    load-bearing.

    Rules (all of them are contract, not preference):

    * ``default_headers`` — the proxy identity pair + the buffer header
      (see :func:`_proxy_default_headers`).
    * ``model`` / ``temperature`` / ``max_tokens`` — applied ONLY when the
      caller passed a non-``None`` value; an explicit ``None`` leaves the
      value from ``llm_config`` untouched.
    * ``request_timeout`` — always set to ``per_attempt_timeout_s`` (the
      per-attempt HTTP read deadline).
    * ``max_retries`` — always set to ``sdk_max_retries`` (SDK ladder off
      by default; the facade owns the retry budget).
    * ``http_client`` — passed through only when not ``None``. Passing it
      also opts the call out of the daemon's watchdog-wrapped default
      clients (``clean_llm_config``'s documented partial-override
      contract) — that is the outbound-gzip seam.
    """
    cfg = dict(llm_config)
    cfg["default_headers"] = _proxy_default_headers(llm_config, headers)
    if model is not None:
        cfg["model"] = model
    if temperature is not None:
        cfg["temperature"] = temperature
    if max_tokens is not None:
        cfg["max_tokens"] = max_tokens
    cfg["request_timeout"] = per_attempt_timeout_s
    cfg["max_retries"] = sdk_max_retries
    if http_client is not None:
        cfg["http_client"] = http_client
    return cfg


def _to_langchain_messages(messages: Sequence[Any]) -> list[Any]:
    """Normalize the caller's ``messages`` into LangChain message objects.

    The contract type is ``list[dict]`` (``{"role": ..., "content": ...}``).
    LangChain's own ``_convert_input`` understands that shape, but the
    daemon's empty-response guard (``daemon/response_validation.py``)
    scans the message list by ``message.type`` — a raw dict has no ``type``
    attribute and would silently degrade the turn-window scan. Converting
    here keeps the guard's semantics identical to the graph path.

    LangChain message objects are passed through untouched, so a caller
    that already built messages (e.g. with a tool-call id) keeps them
    byte-identical.
    """
    from langchain_core.messages import (
        AIMessage,
        HumanMessage,
        SystemMessage,
        ToolMessage,
    )

    out: list[Any] = []
    for message in messages:
        if hasattr(message, "type") and hasattr(message, "content"):
            out.append(message)
            continue
        if not isinstance(message, dict):
            raise TypeError(
                "stream_text() messages must be dicts "
                "({'role': ..., 'content': ...}) or LangChain message "
                f"objects; got {type(message).__name__}"
            )
        role = str(message.get("role") or "user").lower()
        content = message.get("content")
        if role == "system":
            out.append(SystemMessage(content=content))
        elif role == "assistant":
            out.append(AIMessage(content=content))
        elif role == "tool":
            out.append(
                ToolMessage(
                    content=content,
                    tool_call_id=str(message.get("tool_call_id") or ""),
                )
            )
        else:  # "user" / "human" — the default for a text-in call
            out.append(HumanMessage(content=content))
    return out


def _extract_text(response: Any) -> str:
    """Pull the final text out of the aggregated response.

    ``str`` -> returned verbatim. ``list`` -> the ``text`` parts are joined
    defensively (LangChain's v1 content-block shape is a list of dicts).
    ``None`` / empty -> ``""``.

    An empty result is NOT an error here: the callers keep their own
    empty-response guards and error strings. (The shared HA facade runs
    its own empty-response guard INSIDE the retry scope — an empty turn
    can therefore surface as ``EmptyLLMResponseError`` from the facade
    before this function ever sees the response. That is the facade's
    contract, deliberately not duplicated here.)
    """
    content = getattr(response, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def stream_text(
    *,
    llm_config: dict,
    messages: list[dict],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    per_attempt_timeout_s: float = 180.0,
    total_cap_s: float = 180.0,
    transient_max: int = 3,
    timeout_max: int = 2,
    sdk_max_retries: int = 0,
    http_client: Any | None = None,
    headers: dict[str, str] | None = None,
    site: str = "embedded",
    response_sink: dict | None = None,
    cancel_grace_s: float = CANCEL_GRACE_S,
    check_truncation: bool = True,
) -> str:
    """Make ONE streaming chat call through the MAIN agents' engine.

    Text-in -> text-out. The request goes out with ``"stream": true`` (so
    llm-supervisor-proxy emits SSE heartbeats and Cloudflare's ~125 s read
    window cannot kill the call), and the SSE stream is consumed to
    completion by LangChain's ``invoke()`` aggregation.

    Args:
        llm_config: The daemon LLM config dict (``base_url`` /
            ``api_key`` / ``model`` / ...). Copied, never mutated. The
            ORIGINAL dict (not the cleaned copy) is what reaches the HA
            facade — the facade reads ``base_url`` / ``base_url_backup``
            from it.
        messages: The conversation, as ``{"role": ..., "content": ...}``
            dicts (``"user"`` / ``"system"`` / ``"assistant"`` / ``"tool"``).
            LangChain message objects are accepted too.
        model: Optional model override (applied only when not ``None``).
        temperature: Optional temperature override (applied only when not
            ``None``).
        max_tokens: Optional max-tokens override (applied only when not
            ``None``).
        per_attempt_timeout_s: The per-attempt HTTP read deadline (also
            the httpx timeout on the outbound client). Default 180.0 s.
        total_cap_s: The HARD TOTAL wall-clock cap of the whole call
            (every attempt + every backoff wait). Default 180.0 s.
            Exceeding it raises :class:`EmbeddedLLMTimeout`.
        transient_max: Transient-error retry budget, forwarded to the HA
            facade. Default 3.
        timeout_max: Timeout-error retry budget, forwarded to the HA
            facade. Default 2.
        sdk_max_retries: The openai SDK's own retry ladder. Default 0 —
            the facade owns the retry budget (an SDK default of 2 on top
            would turn one call into up to 18 HTTP requests).
        http_client: Optional outbound httpx client (the gzip seam). When
            given it is passed to the client and the daemon's watchdog
            default clients are not injected.
        headers: Optional extra request headers, merged OVER the proxy
            identity pair.
        site: The caller's lane label, carried in the observability line
            (``[EmbeddedLLMStream] site=...``). Default ``"embedded"``.
            It is a LABEL, never content — it must not carry a prompt,
            a key or any user data.
        response_sink: Optional dict the caller owns. After a successful
            invoke it is UPDATED with the response shape
            (``content`` / ``reasoning_content`` / ``finish_reason`` /
            ``response_model`` / ``response_id`` / ``usage`` /
            ``content_len`` / ``reasoning_len``). IN-PROCESS ONLY — the
            sink is never logged. ``model`` is deliberately NOT set (the
            caller knows the model it asked for).
        cancel_grace_s: How long the caller waits for the worker thread
            to notice the cancellation, AFTER the cap fired (default
            ``CANCEL_GRACE_S`` = 2.0 s). The contract: the CANCELLATION
            is always issued BEFORE the wait — ``0.0`` skips the wait
            (``join(0)``) and therefore skips the exit OBSERVATION only;
            the in-flight call is still cut, and the worker still exits on
            its own (it stays a DAEMON thread). A caller whose wall must
            bound the RETURN time (an external deadline) passes ``0.0``:
            it trades the "thread returned" signal for a prompt return.
            The default 2.0 trades up to 2 s of caller latency for a
            VERIFIED "thread returned" signal, which the cap warning
            reports as ``worker_exited=True|False``. With ``0.0`` the
            warning reports ``worker_exited=unknown`` — the exit was not
            observed and must not be claimed. An invalid value (negative,
            ``NaN``, ``+/-inf`` or non-numeric) raises :class:`ValueError`
            before any request is made — never clamped silently. The
            daemon-thread property and the :class:`EmbeddedLLMTimeout`
            contract are unchanged either way.
        check_truncation: Check-1 (truncation) gate of the engine's own
            ``validate_llm_response``, forwarded to the HA facade
            (default ``True`` = unchanged for every caller). ``False``
            means THIS site owns its truncation semantics: a
            ``finish_reason="length"`` response is returned INTACT
            instead of raising ``LLMResponseValidationError`` after the
            facade burned its transient retry budget. Checks 2
            (malformed tool calls) and 3 (empty ->
            ``EmptyLLMResponseError``) are NEVER gated. Three callers
            pass ``False``: the POK judge (its M1 rule ACCEPTS a
            complete parseable verdict with finish_reason=length and
            classifies an unparsable one ``truncated`` to fire the
            escalated retry), snapshot search and snapshot embedding
            (raw-SDK parity: a truncated response surfaces to the
            caller). This suppresses the ENGINE's Check 1 per call; it
            does NOT re-implement validation.

    Returns:
        The aggregated assistant text (``""`` when the response carried no
        text).

    Raises:
        EmbeddedLLMTimeout: The total cap expired.
        Exception: Whatever the engine raised after the facade's retry
            budget was exhausted (auth errors, non-retryable statuses,
            connection errors, ...). Callers keep their own ``except``
            blocks and error strings.
    """
    # Lazy imports: ``daemon.graph`` imports services and services import
    # ``daemon.graph`` — importing the engine at module scope would close
    # the cycle. The existing embedded sites do the same.
    from ..graph import ThinkingChatOpenAI, clean_llm_config
    from .llm_failover import wrap_langchain_failover

    # The observability line carries the site label, the effective model,
    # the duration and the outcome class — and NOTHING else. The model
    # starts as the caller's own value and is refined below with the
    # EFFECTIVE model from the cleaned config.
    started = time.monotonic()
    model_label = str(llm_config.get("model") or "")
    outcome_class = "http-error"
    try:
        cancel_grace = _validate_cancel_grace_s(cancel_grace_s)
        cfg = _build_request_config(
            llm_config,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            per_attempt_timeout_s=per_attempt_timeout_s,
            sdk_max_retries=sdk_max_retries,
            http_client=http_client,
            headers=headers,
        )
        # The single choke point for client construction: strips the
        # daemon-internal keys (``model_vision`` / ``base_url_backup`` /
        # ``buffer_response_header``) that would otherwise leak into
        # ``model_kwargs`` and crash ``Completions.create()``, and injects the
        # ``streaming`` / ``stream_usage`` / ``request_timeout`` defaults.
        cleaned = clean_llm_config(cfg)
        model_label = str(cleaned.get("model") or model_label)
        llm = ThinkingChatOpenAI(**cleaned)

        # The facade gets the ORIGINAL config dict — it reads ``base_url`` /
        # ``base_url_backup`` from it (the cleaned copy has no backup key).
        binding = wrap_langchain_failover(
            llm,
            llm_config,
            transient_max=transient_max,
            timeout_max=timeout_max,
            wall_clock_cap_s=total_cap_s,
            check_truncation=check_truncation,
        )

        payload = _to_langchain_messages(messages)

        # HARD TOTAL CAP. The facade's own ``wall_clock_cap_s`` is a
        # BETWEEN-attempts stop (tenacity ``stop_after_delay``) and never cuts
        # a request that is already in flight — this thread cap is the only
        # mid-flight cut in the stack.
        #
        # The worker is a DAEMON thread ON PURPOSE. A NON-daemon worker
        # would pin the whole process: the interpreter's shutdown joins
        # every non-daemon thread, so an LLM call that outlived the cap
        # would delay daemon exit by up to ``per_attempt_timeout_s`` — and
        # forever when the transport never times out (a mock transport, a
        # backend that holds the socket open). A daemon thread cannot pin
        # exit; the OS reclaims the socket when the process goes down.
        #
        # The cancel scope is what turns "abandon" into "cut": the worker
        # binds it BEFORE invoking, so the watchdog transport registers the
        # in-flight SSE response with it — and the caller can then cancel
        # that response when the cap expires.
        scope = StreamCancelScope()
        call_outcome: dict[str, Any] = {}

        def _run() -> None:
            bind_current_thread(scope)
            try:
                call_outcome["value"] = binding.invoke(payload)
            except BaseException as exc:  # noqa: BLE001 — re-raised on the caller thread
                call_outcome["error"] = exc
            finally:
                unbind_current_thread()

        worker = threading.Thread(target=_run, name="els-stream", daemon=True)
        worker.start()
        worker.join(total_cap_s)
        if worker.is_alive():
            # CANCEL the in-flight call (best effort) BEFORE raising, then
            # give the worker a bounded moment to notice. The CANCELLATION
            # is always issued first — ``cancel_grace_s=0`` skips only the
            # wait (and therefore the exit OBSERVATION).
            closed = scope.force_close(
                f"embedded LLM total cap {total_cap_s}s expired"
            )
            worker.join(cancel_grace)
            if cancel_grace > 0:
                worker_exited = "True" if not worker.is_alive() else "False"
            else:
                # No wait -> the exit was NOT observed. Claiming True/False
                # here would be a claim nobody checked.
                worker_exited = "unknown"
            logger.warning(
                "[EmbeddedLLMStream] total cap %.1fs expired — cancelled the "
                "in-flight call (closed=%d stream(s), worker_exited=%s)",
                total_cap_s,
                closed,
                worker_exited,
            )
            raise EmbeddedLLMTimeout(
                f"embedded LLM call exceeded its total cap of {total_cap_s}s"
            )
        # The call finished (or raised) inside the cap — surface the real
        # outcome, including a transport-level TimeoutError, unmasked.
        if "error" in call_outcome:
            raise call_outcome["error"]
        aggregated = call_outcome.get("value")
        text = _extract_text(aggregated)
        outcome_class = "ok" if text else "empty"
        if response_sink is not None:
            response_sink.update(_response_sink_fields(aggregated, text))
    except BaseException as exc:  # noqa: BLE001 — re-raised unchanged
        outcome_class = _classify_outcome(exc)
        raise
    finally:
        # EXACTLY ONE content-free INFO line per call, on EVERY exit path.
        # Lazy %-formatting: the args are only rendered when INFO is on.
        logger.info(
            "[EmbeddedLLMStream] site=%s model=%s duration_s=%.3f outcome=%s",
            site,
            model_label,
            time.monotonic() - started,
            outcome_class,
        )
    return text
