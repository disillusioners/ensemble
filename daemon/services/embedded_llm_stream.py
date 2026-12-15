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

HONEST CAVEAT (the facade's cap is NOT a mid-flight cut): the facade's
``wall_clock_cap_s`` is a tenacity ``stop_after_delay`` — a
BETWEEN-attempts stop. It is evaluated after an attempt fails, before the
next one starts, so it NEVER cuts a request that is already in flight. The
worker-thread cap in this module is therefore the ONLY mid-flight cut in
the stack. If it expires, the underlying HTTP request is NOT cancelled:
the abandoned worker thread keeps running until its own httpx timeout (or
the proxy closes the connection) fires. The worker is a DAEMON thread and
is deliberately not joined, so a hung call can never pin the caller's
thread — nor the process: the interpreter's shutdown joins every
non-daemon thread, so a non-daemon worker would delay daemon exit by up
to ``per_attempt_timeout_s`` (forever, when the transport never times
out).

Retry budget
------------
The SDK's own retry ladder stays OFF (``sdk_max_retries=0``, the default):
the facade already layers up to ``transient_max + timeout_max`` attempts on
top, and the openai SDK's default of 2 would silently turn ONE call into up
to 18 HTTP requests. The per-site retry policy is exposed as
``transient_max`` / ``timeout_max`` (both forwarded to the facade).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Sequence

logger = logging.getLogger(__name__)

__all__ = [
    "EmbeddedLLMTimeout",
    "stream_text",
]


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

    The abandoned worker thread is NOT cancelled — it keeps running until
    its own httpx read deadline (``per_attempt_timeout_s``) fires. It is a
    DAEMON thread, so it can never pin the process exit. See the module
    docstring "Deadlines — and what actually cuts".
    """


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
    llm = ThinkingChatOpenAI(**cleaned)

    # The facade gets the ORIGINAL config dict — it reads ``base_url`` /
    # ``base_url_backup`` from it (the cleaned copy has no backup key).
    binding = wrap_langchain_failover(
        llm,
        llm_config,
        transient_max=transient_max,
        timeout_max=timeout_max,
        wall_clock_cap_s=total_cap_s,
    )

    payload = _to_langchain_messages(messages)

    # HARD TOTAL CAP. The facade's own ``wall_clock_cap_s`` is a
    # BETWEEN-attempts stop (tenacity ``stop_after_delay``) and never cuts
    # a request that is already in flight — this thread cap is the only
    # mid-flight cut in the stack.
    #
    # The worker is a DAEMON thread ON PURPOSE. The call is abandoned, not
    # cancelled: it keeps running until its own httpx read deadline fires.
    # A NON-daemon worker would pin the whole process: the interpreter's
    # shutdown joins every non-daemon thread, so an abandoned LLM call
    # would delay daemon exit by up to ``per_attempt_timeout_s`` — and
    # forever when the transport never times out (a mock transport, a
    # backend that holds the socket open). A daemon thread cannot pin
    # exit; the OS reclaims the socket when the process goes down.
    outcome: dict[str, Any] = {}

    def _run() -> None:
        try:
            outcome["value"] = binding.invoke(payload)
        except BaseException as exc:  # noqa: BLE001 — re-raised on the caller thread
            outcome["error"] = exc

    worker = threading.Thread(target=_run, name="els-stream", daemon=True)
    worker.start()
    worker.join(total_cap_s)
    if worker.is_alive():
        logger.warning(
            "[EmbeddedLLMStream] total cap %.1fs expired — abandoning the "
            "in-flight call (the daemon worker thread keeps running until "
            "its own httpx timeout)",
            total_cap_s,
        )
        raise EmbeddedLLMTimeout(
            f"embedded LLM call exceeded its total cap of {total_cap_s}s"
        )
    # The call finished (or raised) inside the cap — surface the real
    # outcome, including a transport-level TimeoutError, unmasked.
    if "error" in outcome:
        raise outcome["error"]
    return _extract_text(outcome.get("value"))
