"""Network-free migration pins for the snapshot chat paths that moved onto
the shared embedded-LLM streaming helper.

Two migrated sites: ``snapshot_search_service._chat_call`` (stage-3
LLM selection) and ``snapshot_embedding_service._do_chat_call``
(trigger-query expansion behind ``generate_trigger_queries``).

Each site is exercised through the REAL helper via a wrapper that
injects an in-process ``httpx`` client (MockTransport) and forwards to
``daemon.services.embedded_llm_stream.stream_text`` — no network, no
live LLM. Parameter-contract pins lock the snapshot-specific knobs
(``per_attempt_timeout_s=600.0``, ``total_cap_s=45.0``) that differ from
the skill sites' 180/180.
"""

from __future__ import annotations

import pytest

import asyncio
import inspect
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from tests.unit.test_embedded_llm_stream import (
    WireTap,
    _sse_bytes,
    _chunk,
)

_PRIMARY = "https://primary.example/v1"
_BACKUP = "https://backup.example/v1"

import daemon.services.embedded_llm_stream as els
from daemon.services.embedded_llm_stream import stream_text as real_stream_text


def _assert_wire(tap, *, model=None, temperature=None, messages_roles=None):
    assert len(tap.bodies) == 1, f"expected one request, got {len(tap.bodies)}"
    body = tap.bodies[0]
    assert body.get("stream") is True, "outbound body must carry stream:true"
    headers = tap.headers[0]
    assert headers.get("x-proxy-app") == "ensemble", (
        f"missing x-proxy-app (got {headers.get('x-proxy-app')!r})"
    )
    assert headers.get("x-proxy-interleaved-thinking") == "True", (
        f"missing x-proxy-interleaved-thinking (got {headers.get('x-proxy-interleaved-thinking')!r})"
    )
    assert headers.get("x-llmproxy-buffer-response") == "true", (
        f"missing X-LLMProxy-Buffer-Response (got {headers.get('x-llmproxy-buffer-response')!r})"
    )
    if model is not None:
        assert body.get("model") == model
    if temperature is not None:
        assert body.get("temperature") == temperature
    if messages_roles is not None:
        assert [m.get("role") for m in body.get("messages", [])] == messages_roles


# =========================================================================
# Site 1 — snapshot search: _chat_call (production path) -> stream_text
# =========================================================================


def _search_service():
    from daemon.services.snapshot_search_service import SnapshotSearchService

    svc = SnapshotSearchService.__new__(SnapshotSearchService)
    svc._llm_config = {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
        "model": "snap-model",
    }
    return svc


def test_snapshot_search_chat_call_wire():
    from daemon.services import snapshot_search_service as sss

    svc = _search_service()
    tap = WireTap()
    captured: dict = {}

    def wrapper(**kw):
        captured.update(kw)
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    with patch.object(sss, "stream_text", wrapper):
        result = asyncio.run(svc._chat_call("sys-prompt", "user-prompt", client=None))

    _assert_wire(tap, model="snap-model", temperature=0.0, messages_roles=["system", "user"])
    assert tap.bodies[0]["messages"][0]["content"] == "sys-prompt"
    assert "user-prompt" in tap.bodies[0]["messages"][1]["content"]

    # parameter contract
    assert captured["total_cap_s"] == 45.0
    assert captured["per_attempt_timeout_s"] == 600.0
    assert captured["transient_max"] == 3
    assert captured["timeout_max"] == 2
    assert captured["sdk_max_retries"] == 0
    assert captured["site"] == "snapshot_search._llm_select"
    assert captured["llm_config"] == {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
    }


def test_snapshot_search_mutation_red():
    from daemon.services import snapshot_search_service as sss

    real_headers = els._proxy_default_headers

    def mutant(llm_config, headers):
        h = real_headers(llm_config, headers)
        h.pop("x-proxy-app", None)
        return h

    els._proxy_default_headers = mutant
    try:
        svc = _search_service()
        tap = WireTap()
        captured: dict = {}

        def wrapper(**kw):
            captured.update(kw)
            kw = dict(kw)
            client = httpx.Client(transport=httpx.MockTransport(tap.handler))
            kw["http_client"] = client
            try:
                return real_stream_text(**kw)
            finally:
                client.close()

        with patch.object(sss, "stream_text", wrapper):
            asyncio.run(svc._chat_call("sys", "usr", client=None))
        with pytest.raises(AssertionError):
            _assert_wire(tap)
    finally:
        els._proxy_default_headers = real_headers


def test_snapshot_search_mutation_green():
    from daemon.services import snapshot_search_service as sss

    svc = _search_service()
    tap = WireTap()

    def wrapper(**kw):
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    with patch.object(sss, "stream_text", wrapper):
        asyncio.run(svc._chat_call("sys", "usr", client=None))
    _assert_wire(tap)  # must not raise


# =========================================================================
# Site 2 — snapshot embedding: _do_chat_call -> stream_text
# =========================================================================


def _embedding_service():
    from daemon.services.snapshot_embedding_service import SnapshotEmbeddingService

    config = SimpleNamespace(
        embedding_model="text-embedding-test",
        embedding_base_url=None,
        embedding_api_key=None,
        chat_model="emb-model",
        chat_base_url=None,
        chat_api_key=None,
    )
    svc = SnapshotEmbeddingService(
        config=config,
        snapshot_repo=SimpleNamespace(),
        llm_config={
            "base_url": _PRIMARY,
            "base_url_backup": _BACKUP,
            "api_key": "sk-embed",
            "model": "gpt-test",
            "request_gzip": False,
        },
    )
    return svc


def test_snapshot_embedding_do_chat_call_wire():
    from daemon.services import snapshot_embedding_service as ses
    from daemon.services.snapshot_embedding_service import _do_chat_call

    tap = WireTap()
    captured: dict = {}

    def wrapper(**kw):
        captured.update(kw)
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    with patch.object(ses, "stream_text", wrapper):
        # drive through the real _do_chat_call
        result = _do_chat_call(
            chat_model="emb-model",
            chat_base_url=_PRIMARY,
            chat_api_key="sk-embed",
            system_prompt="sys-p",
            user_prompt="usr-p",
            chat_base_url_backup=_BACKUP,
        )

    _assert_wire(tap, model="emb-model", temperature=0.7, messages_roles=["system", "user"])
    assert tap.bodies[0]["messages"][0]["content"] == "sys-p"

    assert captured["total_cap_s"] == 45.0
    assert captured["per_attempt_timeout_s"] == 600.0
    assert captured["transient_max"] == 3
    assert captured["timeout_max"] == 2
    assert captured["sdk_max_retries"] == 0
    assert captured["site"] == "snapshot_embedding.trigger_queries"


def test_snapshot_embedding_generate_trigger_queries_wire():
    from daemon.services import snapshot_embedding_service as ses

    svc = _embedding_service()
    tap = WireTap(sse=_sse_bytes(
        [_chunk({"role": "assistant"}), _chunk({"content": '["query one","query two","query three"]'})],
        comments=False,
    ))
    captured: dict = {}

    def wrapper(**kw):
        captured.update(kw)
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    with patch.object(ses, "stream_text", wrapper):
        result = asyncio.run(svc.generate_trigger_queries(SimpleNamespace(
            title="t", task_summary="ts", digest={},
        )))

    _assert_wire(tap, model="emb-model", temperature=0.7, messages_roles=["system", "user"])
    assert captured["total_cap_s"] == 45.0
    assert captured["per_attempt_timeout_s"] == 600.0
    assert captured["transient_max"] == 3
    assert captured["timeout_max"] == 2
    assert captured["sdk_max_retries"] == 0
    assert captured["site"] == "snapshot_embedding.trigger_queries"
    assert result == ["query one", "query two", "query three"]


# =========================================================================
# (v) SSE heartbeat-interleaved body aggregates end-to-end through _llm_select
# =========================================================================


def test_snapshot_search_sse_interleaved_aggregates_through_llm_select():
    from daemon.services import snapshot_search_service as sss
    from daemon.services.snapshot_search_service import SnapshotSearchService

    snap = SimpleNamespace(id="s1", title="t", task_summary="ts", digest={}, domain_tags=[])
    svc = SnapshotSearchService.__new__(SnapshotSearchService)
    svc._llm_config = {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
        "model": "snap-model",
    }
    # embed service not needed for _llm_select (it only uses _chat_call)
    svc._repo = None
    svc._embedding_service = None
    svc._staleness_fn = lambda s: {}
    svc._decision_overlay = None

    sse = _sse_bytes(
        [_chunk({"role": "assistant"}), _chunk({"content": '{"selected": ["s1"]}'})],
        comments=True,
    )
    tap = WireTap(sse=sse)

    def wrapper(**kw):
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    with patch.object(sss, "stream_text", wrapper):
        result = asyncio.run(svc._llm_select("q", [(snap, 0.5)], limit=5, client=None))

    assert result == [snap], f"expected [snap], got {result!r}"


# =========================================================================
# (iv) Negative pins
# =========================================================================


def test_negative_pins():
    from daemon.services import snapshot_search_service, snapshot_embedding_service

    search_src = inspect.getsource(snapshot_search_service)
    assert "openai.OpenAI(" not in search_src, "snapshot_search must have no openai.OpenAI("
    assert "import openai" not in search_src, "snapshot_search must not import openai"

    embed_src = inspect.getsource(snapshot_embedding_service)
    import re
    # _do_chat_call's source must contain no raw SDK construction.
    # Find the function source.
    mod = snapshot_embedding_service
    fn_src = inspect.getsource(mod._do_chat_call)
    assert "openai.OpenAI(" not in fn_src
    assert "chat.completions.create" not in fn_src


# =========================================================================
# FIX-1 (M1) — the Check-1 opt-out on the REAL WIRE
#
# A ``finish_reason="length"`` response with COMPLETE, parseable content
# must reach the caller intact: pre-migration the raw SDK returned it, so
# the helper's default Check-1 would be a REGRESSION at these two sites.
# The request goes through the ACTUAL production chain
#   wrapper -> stream_text -> clean_llm_config -> ThinkingChatOpenAI
#     -> wrap_langchain_failover -> classify_llm_errors
#       -> validate_llm_response
# with ONLY ``http_client=`` injected (httpx.MockTransport SSE). Nothing is
# mocked: not validate_llm_response, not classify_llm_errors, not the facade.
# =========================================================================


def _length_chunks(content: str) -> list[dict]:
    """Final chunk says finish_reason=length while the content is COMPLETE."""
    return [
        _chunk({"role": "assistant"}),
        _chunk({"content": content}),
        _chunk({}, finish_reason="length"),
    ]


def _search_llm_select_service():
    """A SnapshotSearchService bare enough to drive ``_llm_select``."""
    from daemon.services.snapshot_search_service import SnapshotSearchService

    svc = SnapshotSearchService.__new__(SnapshotSearchService)
    svc._llm_config = {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
        "model": "snap-model",
    }
    svc._repo = None
    svc._embedding_service = None
    svc._staleness_fn = lambda s: {}
    svc._decision_overlay = None
    return svc


def _wire_wrapper(tap):
    """Module-level stream_text wrapper: injects ONLY ``http_client=``."""

    def wrapper(**kw):
        kw = dict(kw)
        client = httpx.Client(transport=httpx.MockTransport(tap.handler))
        kw["http_client"] = client
        try:
            return real_stream_text(**kw)
        finally:
            client.close()

    return wrapper


_RERANKED = [
    (SimpleNamespace(id="s_high"), 0.9),
    (SimpleNamespace(id="s_mid"), 0.5),
    (SimpleNamespace(id="s_low"), 0.1),
]


def test_fix1_i_llm_select_returns_picked_order_from_truncated_parseable(caplog):
    """(i) Truncated-but-parseable: the LLM-PICKED order wins over the
    rerank fallback, the malformed warning is NOT logged, ONE request."""
    import logging

    from daemon.services import snapshot_search_service as sss

    svc = _search_llm_select_service()
    # The picked order deliberately REVERSES the rerank order, so a
    # fallback to reranked[:limit] is distinguishable by id order.
    tap = WireTap(sse=_sse_bytes(_length_chunks('{"selected": ["s_low", "s_high"]}')))
    with patch.object(sss, "stream_text", _wire_wrapper(tap)), caplog.at_level(
        logging.WARNING, logger="daemon.services.snapshot_search_service"
    ):
        got = asyncio.run(svc._llm_select("q", list(_RERANKED), limit=5, client=None))

    assert [s.id for s in got] == ["s_low", "s_high"], (
        f"expected the LLM-picked order, got {[s.id for s in got]}"
    )
    assert not [
        r for r in caplog.records
        if "malformed" in r.getMessage().lower()
        or "LLM select failed" in r.getMessage()
    ], "the truncated-but-parseable body must not take any fallback path"
    assert len(tap.bodies) == 1, (
        f"exactly ONE request expected (no retry burn), got {len(tap.bodies)}"
    )


def test_fix1_ii_trigger_queries_from_truncated_parseable():
    """(ii) Truncated-but-parseable: the parsed queries come back, ONE request."""
    from daemon.services import snapshot_embedding_service as ses

    svc = _embedding_service()
    tap = WireTap(
        sse=_sse_bytes(
            _length_chunks('["query one","query two","query three"]')
        )
    )
    with patch.object(ses, "stream_text", _wire_wrapper(tap)):
        got = asyncio.run(
            svc.generate_trigger_queries(
                SimpleNamespace(title="t", task_summary="ts", digest={})
            )
        )

    assert got == ["query one", "query two", "query three"], (
        f"expected the parsed queries, got {got!r} (empty = pre-fix regression)"
    )
    assert len(tap.bodies) == 1, (
        f"exactly ONE request expected (no retry burn), got {len(tap.bodies)}"
    )


def test_fix1_iii_truncated_unparseable_keeps_local_fallbacks(caplog):
    """(iii) Truncated + UNPARSEABLE keeps the pre-migration local paths:
    ``_llm_select`` -> parser None -> ``reranked[:limit]`` (LEG-A contract);
    trigger queries -> the existing parse fallback ([])."""
    import logging

    from daemon.services import (
        snapshot_embedding_service as ses,
        snapshot_search_service as sss,
    )

    search_svc = _search_llm_select_service()
    search_tap = WireTap(sse=_sse_bytes(_length_chunks("not json at all")))
    with patch.object(sss, "stream_text", _wire_wrapper(search_tap)), caplog.at_level(
        logging.WARNING, logger="daemon.services.snapshot_search_service"
    ):
        got = asyncio.run(
            search_svc._llm_select("q", list(_RERANKED), limit=2, client=None)
        )
    assert [s.id for s in got] == ["s_high", "s_mid"], (
        f"expected reranked[:limit], got {[s.id for s in got]}"
    )
    assert [
        r for r in caplog.records if "malformed" in r.getMessage().lower()
    ], "the malformed site must log its own warning"
    assert len(search_tap.bodies) == 1

    emb_svc = _embedding_service()
    emb_tap = WireTap(sse=_sse_bytes(_length_chunks("no list here at all")))
    with patch.object(ses, "stream_text", _wire_wrapper(emb_tap)):
        queries = asyncio.run(
            emb_svc.generate_trigger_queries(
                SimpleNamespace(title="t", task_summary="ts", digest={})
            )
        )
    assert queries == [], (
        f"an unparseable body must keep the [] fallback, got {queries!r}"
    )
    assert len(emb_tap.bodies) == 1


def test_fix1_iv_check_truncation_false_at_both_sites():
    """(iv) The exact-kwargs contract pin: ``check_truncation is False`` at
    both sites, everything else pinned as before."""
    from daemon.services import snapshot_embedding_service as ses
    from daemon.services.snapshot_embedding_service import _do_chat_call
    from daemon.services import snapshot_search_service as sss

    search_captured: dict = {}
    search_tap = WireTap()

    def search_wrapper(**kw):
        search_captured.update(kw)
        return _wire_wrapper(search_tap)(**kw)

    with patch.object(sss, "stream_text", search_wrapper):
        asyncio.run(_search_llm_select_service()._llm_select(
            "q", list(_RERANKED), limit=5, client=None
        ))

    emb_captured: dict = {}
    emb_tap = WireTap()

    def emb_wrapper(**kw):
        emb_captured.update(kw)
        return _wire_wrapper(emb_tap)(**kw)

    with patch.object(ses, "stream_text", emb_wrapper):
        _do_chat_call(
            chat_model="emb-model",
            chat_base_url=_PRIMARY,
            chat_api_key="sk-embed",
            system_prompt="s",
            user_prompt="u",
            chat_base_url_backup=_BACKUP,
        )

    for captured, site in (
        (search_captured, "snapshot_search._llm_select"),
        (emb_captured, "snapshot_embedding.trigger_queries"),
    ):
        assert captured["check_truncation"] is False, (
            f"{site}: check_truncation must be False (raw-SDK parity)"
        )
        assert captured["total_cap_s"] == 45.0
        assert captured["per_attempt_timeout_s"] == 600.0
        assert captured["transient_max"] == 3
        assert captured["timeout_max"] == 2
        assert captured["sdk_max_retries"] == 0
        assert captured["site"] == site


def test_fix1_vi_header_mutation_and_negative_pins_stay_green():
    """(vi) The drop-the-header mutation leg still bites and the negative
    pins still hold after the FIX-1 change."""
    from daemon.services import snapshot_search_service as sss

    real_headers = els._proxy_default_headers

    def mutant(llm_config, headers):
        out = real_headers(llm_config, headers)
        out.pop("x-proxy-app", None)
        return out

    els._proxy_default_headers = mutant
    try:
        tap = WireTap()
        with patch.object(sss, "stream_text", _wire_wrapper(tap)):
            asyncio.run(_search_llm_select_service()._llm_select(
                "q", list(_RERANKED), limit=5, client=None
            ))
        with pytest.raises(AssertionError):
            _assert_wire(tap)
    finally:
        els._proxy_default_headers = real_headers

    # restored: GREEN
    tap = WireTap()
    with patch.object(sss, "stream_text", _wire_wrapper(tap)):
        asyncio.run(_search_llm_select_service()._llm_select(
            "q", list(_RERANKED), limit=5, client=None
        ))
    _assert_wire(tap)

    # negative pins re-asserted after the change
    assert "openai.OpenAI(" not in inspect.getsource(sss)
    assert "import openai" not in inspect.getsource(sss)
    from daemon.services import snapshot_embedding_service as ses_mod

    fn_src = inspect.getsource(ses_mod._do_chat_call)
    assert "openai.OpenAI(" not in fn_src
    assert "chat.completions.create" not in fn_src


def test_fix1_docstring_truth_pin():
    """The stale raw-SDK docstring is gone; the helper contract is named."""
    from daemon.services import snapshot_search_service as sss

    doc = sss.SnapshotSearchService._chat_call.__doc__ or ""
    assert "openai.OpenAI" not in doc, "stale raw-SDK docstring still present"
    assert "stream_text" in doc
    assert "check_truncation=False" in doc
    assert "client=" in doc, "the test-injection seam must stay documented"
