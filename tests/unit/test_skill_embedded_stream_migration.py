"""Network-free parameter-contract pins for the skill chat paths that
were migrated onto the shared embedded-LLM streaming helper.

One test per migrated site — skill search (``_llm_select``), skill
evolution (``_call_llm``) and skill embedding
(``generate_trigger_queries``). Each patches
``daemon.services.<module>.stream_text`` plus the gzip-client resolver,
drives the REAL production call path, and asserts EVERY parameter the
helper receives:

* the failover-bearing ``llm_config`` (primary URL, backup URL, key),
* ``messages`` in the site's original shape,
* the site's ``model`` and ``temperature``,
* ``per_attempt_timeout_s=180.0`` (per-attempt read deadline),
* ``total_cap_s=180.0`` (the hard total cap),
* ``transient_max=3`` / ``timeout_max=2`` (facade retry budget),
* ``sdk_max_retries=0`` (the SDK retry ladder stays OFF),
* the gzip ``http_client`` passthrough.

A final negative pin asserts no ``openai.OpenAI(...)`` chat-path
construction is left on these modules (the embeddings path in
``skill_embedding_service`` is explicitly out of scope and keeps its
raw-SDK client).

No network traffic: the helper itself is mocked at the module seam, so
nothing constructs an HTTP client.
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from unittest.mock import patch

#: Identity sentinel handed back by the patched gzip resolver — the
#: tests assert it reaches the helper VERBATIM as ``http_client=``.
_GZIP_SENTINEL = object()

_PRIMARY = "https://primary.example/v1"
_BACKUP = "https://backup.example/v1"


# ═══════════════════════════════════════════════════════════════════
# Site 1 — skill search: _llm_select → stream_text
# ═══════════════════════════════════════════════════════════════════


def test_skill_search_llm_select_calls_stream_text_with_contract():
    from daemon.services import skill_search_service as sss

    svc = sss.SkillSearchService.__new__(sss.SkillSearchService)
    svc._llm_config = {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
        "selector_model": "sel-model",
        "request_gzip": True,
    }
    skill = SimpleNamespace(name="test_skill", id="s1", description="desc")

    with patch.object(
        sss,
        "stream_text",
        return_value='{"selected": [], "low_match": []}',
    ) as mock_stream, patch(
        "daemon.services.llm_gzip.resolve_gzip_client",
        return_value=_GZIP_SENTINEL,
    ) as mock_gzip:
        result = asyncio.run(
            svc._llm_select("find me a skill", candidates=[(skill, 0.9)])
        )

    assert result == {"injected": [], "low_match": []}
    mock_gzip.assert_called_once_with(True)

    kw = mock_stream.call_args.kwargs
    assert kw["llm_config"] == {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-search",
    }
    assert [m["role"] for m in kw["messages"]] == ["system", "user"]
    assert "find me a skill" in kw["messages"][1]["content"]
    assert kw["model"] == "sel-model"
    assert kw["temperature"] == 0.2
    assert kw["per_attempt_timeout_s"] == 180.0
    assert kw["total_cap_s"] == 180.0
    assert kw["transient_max"] == 3
    assert kw["timeout_max"] == 2
    assert kw["sdk_max_retries"] == 0
    assert kw["http_client"] is _GZIP_SENTINEL


# ═══════════════════════════════════════════════════════════════════
# Site 2 — skill evolution: _call_llm → stream_text
# ═══════════════════════════════════════════════════════════════════


def test_skill_evolution_call_llm_calls_stream_text_with_contract():
    from daemon.services import skill_evolution_service as evo

    svc = evo.SkillEvolutionService.__new__(evo.SkillEvolutionService)
    svc._llm_config = {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-evo",
        "model": "gpt-test",
        "request_gzip": True,
    }

    # The canned text carries a <think> block: the migrated path must
    # still strip it (the extraction contract survived the migration).
    with patch.object(
        evo,
        "stream_text",
        return_value="<think>internal reasoning</think>analyzed",
    ) as mock_stream, patch(
        "daemon.services.llm_gzip.resolve_gzip_client",
        return_value=_GZIP_SENTINEL,
    ) as mock_gzip:
        out = asyncio.run(svc._call_llm("analyze this", model="evo-model"))

    assert out == "analyzed"
    mock_gzip.assert_called_once_with(True)

    kw = mock_stream.call_args.kwargs
    assert kw["llm_config"] == {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-evo",
    }
    assert kw["messages"] == [{"role": "user", "content": "analyze this"}]
    assert kw["model"] == "evo-model"
    assert kw["temperature"] == 0.7
    assert kw["per_attempt_timeout_s"] == 180.0
    assert kw["total_cap_s"] == 180.0
    assert kw["transient_max"] == 3
    assert kw["timeout_max"] == 2
    assert kw["sdk_max_retries"] == 0
    assert kw["http_client"] is _GZIP_SENTINEL


# ═══════════════════════════════════════════════════════════════════
# Site 3 — skill embedding: generate_trigger_queries → stream_text
# ═══════════════════════════════════════════════════════════════════


def test_skill_embedding_generate_trigger_queries_calls_stream_text_with_contract():
    from daemon.services.skill_embedding_service import SkillEmbeddingService

    config = SimpleNamespace(
        embedding_model="text-embedding-test",
        embedding_base_url=None,
        embedding_api_key=None,
    )
    svc = SkillEmbeddingService(
        config=config,
        embedding_repo=SimpleNamespace(),
        llm_config={
            "base_url": _PRIMARY,
            "base_url_backup": _BACKUP,
            "api_key": "sk-embed",
            "model": "gpt-test",
            "request_gzip": True,
        },
    )
    skill = SimpleNamespace(
        id="skill-1", name="test-skill", description="desc", content="body"
    )

    with patch(
        "daemon.services.skill_embedding_service.stream_text",
        return_value='["q1","q2","q3"]',
    ) as mock_stream, patch(
        "daemon.services.llm_gzip.resolve_gzip_client",
        return_value=_GZIP_SENTINEL,
    ) as mock_gzip:
        out = asyncio.run(svc.generate_trigger_queries(skill))

    assert out == ["q1", "q2", "q3"]
    mock_gzip.assert_called_once_with(True)

    kw = mock_stream.call_args.kwargs
    assert kw["llm_config"] == {
        "base_url": _PRIMARY,
        "base_url_backup": _BACKUP,
        "api_key": "sk-embed",
    }
    assert [m["role"] for m in kw["messages"]] == ["system", "user"]
    assert "test-skill" in kw["messages"][1]["content"]
    assert kw["model"] == "gpt-test"
    assert kw["temperature"] == 0.7
    assert kw["per_attempt_timeout_s"] == 180.0
    assert kw["total_cap_s"] == 180.0
    assert kw["transient_max"] == 3
    assert kw["timeout_max"] == 2
    assert kw["sdk_max_retries"] == 0
    assert kw["http_client"] is _GZIP_SENTINEL


# ═══════════════════════════════════════════════════════════════════
# Negative pin — no raw-SDK chat client left on the migrated modules
# ═══════════════════════════════════════════════════════════════════


def test_no_raw_sdk_chat_construction_left_on_migrated_modules():
    from daemon.services import (
        skill_embedding_service,
        skill_evolution_service,
        skill_search_service,
    )

    # Search + evolution: the chat path was the ONLY raw-SDK site, so
    # neither the construction nor the SDK import survives.
    for mod in (skill_search_service, skill_evolution_service):
        source = inspect.getsource(mod)
        assert "openai.OpenAI(" not in source, (
            f"{mod.__name__} must have no openai.OpenAI(...) construction "
            "left after the streaming migration"
        )
        assert "import openai" not in source, (
            f"{mod.__name__} must not import the raw SDK any more"
        )

    # Embedding: the EMBEDDINGS path is out of scope and keeps exactly
    # one raw-SDK construction, inside ``_do_embed_call``.
    embed_source = inspect.getsource(skill_embedding_service)
    assert embed_source.count("client = openai.OpenAI(") == 1, (
        "skill_embedding_service must keep exactly ONE raw-SDK client "
        "construction — the embeddings path (out of scope)"
    )
    assert "_do_embed_call" in embed_source
    assert "_do_chat_call" not in embed_source, (
        "the chat helper must be gone now that the chat path streams "
        "through stream_text"
    )
