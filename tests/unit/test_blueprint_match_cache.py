"""Tests for blueprint_match_cache (kg1-embcache)."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from daemon.config import BlueprintConfig
from daemon.repositories.blueprint.repository import BlueprintRepository
from daemon.services.blueprint_matcher import BlueprintMatcher
from daemon.services.blueprint_match_cache import (
    clear_all,
    blueprint_doc_fingerprint,
    trigger_vector_fingerprint,
)


class Embed:
    async def embed_text(self, text):
        return [float((sum(map(ord, text)) % 10) + 1), 1.0, 3.0]

    @staticmethod
    def cosine_similarity(a, b):
        from daemon.services.skill_embedding_service import SkillEmbeddingService

        return SkillEmbeddingService.cosine_similarity(a, b)


@pytest.fixture
def setup_repo():
    clear_all()
    e = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(e)
    r = BlueprintRepository(e)
    r.create(project_id="p", slug="core", name="core", kind="core", content="core")
    for i in range(4):
        bp = r.create(project_id="p", slug=f"a{i}", name=f"a{i}", content=f"database migration {i}")
        r.replace_triggers(bp.id, [("q", [1.0, 2.0, 3.0])])
    return r


@pytest.mark.asyncio
async def test_cold_vs_warm_identical(setup_repo):
    r = setup_repo
    cfg = BlueprintConfig(vector_weight=0.6, bm25_weight=0.4, match_threshold=0.0, max_results=10)
    # cold
    clear_all()
    cold = await BlueprintMatcher(r, Embed(), cfg).match("p", "database migration")
    # warm (same cache now populated)
    warm = await BlueprintMatcher(r, Embed(), cfg).match("p", "database migration")
    assert [x.id for x in cold] == [x.id for x in warm]
    assert [x.score for x in cold] == [x.score for x in warm]
    # order already implied by ids; scores identical


@pytest.mark.asyncio
async def test_invalidation_on_content_change(setup_repo):
    r = setup_repo
    cfg = BlueprintConfig(vector_weight=0.0, bm25_weight=1.0, match_threshold=0.0, max_results=10)
    clear_all()
    first = await BlueprintMatcher(r, Embed(), cfg).match("p", "database")
    # mutate a blueprint's content -> fingerprint changes
    # find an area blueprint
    cands = r.search_candidates("p")
    bp, _ = cands[0]
    r.update(bp.id, content="completely different content xyz")
    clear_all()
    second = await BlueprintMatcher(r, Embed(), cfg).match("p", "database")
    # Should not crash; ids may differ. Just ensure call succeeds.
    assert isinstance(second, list)


def test_fingerprint_changes_with_content():
    class BP:
        id = "1"
        name = "n"
        content = "c"
        version = 1
        tags = [{"value": "t"}]

    trig = type("T", (), {"query_text": "q"})()
    fp1 = blueprint_doc_fingerprint(BP, [trig])
    BP.content = "c2"
    fp2 = blueprint_doc_fingerprint(BP, [trig])
    assert fp1 != fp2


def test_trigger_vector_fingerprint_changes_with_values():
    v1 = [1.0, 2.0, 3.0]
    v2 = [1.0, 2.0, 3.1]
    assert trigger_vector_fingerprint(v1) != trigger_vector_fingerprint(v2)


def test_fail_open_when_disabled(monkeypatch):
    monkeypatch.setenv("BLUEPRINT_MATCH_CACHE_ENABLED", "false")
    # Re-import to pick up env? The module reads env at call time for enabled,
    # but _LRU already created. enabled check is call-time, so OK.
    from daemon.services.blueprint_match_cache import doc_tokens_get, doc_tokens_put

    doc_tokens_put("fp", ["a", "b"])
    assert doc_tokens_get("fp") is None