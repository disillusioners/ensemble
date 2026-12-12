"""Multi-algorithm blueprint matcher: BM25 + vector fusion + threshold gate.

Phase 1.6 of the Project Blueprint subsystem. Given a task's query
text, this service ranks the project's active blueprints (the
``core.md`` plus zero-or-more ``area`` blueprints) by relevance so
the caller can inject the matched blueprint content into the agent's
context.

The pipeline is a two-stage fusion (deliberately simpler than
:class:`~daemon.services.skill_search_service.SkillSearchService`):

1. **core.md — reserved slot.** The project's ``core`` blueprint is
   **always** included (unconditionally, score ``1.0``) as slot 1,
   regardless of the query. This guarantees the agent always sees the
   project's core conventions.

2. **Area matches — BM25 + vector fusion.** For every ``area``
   blueprint the repository surfaces (paired with its
   :class:`BlueprintTrigger` rows), we compute:

   * a **BM25** keyword score over ``content + trigger queries + name
     + tags`` (reusing the proven ``_bm25_score`` /
     ``_tokenize`` from :mod:`skill_search_service`), min-max
     normalized to ``[0, 1]``;
   * a **vector** score = the **MAX** cosine similarity between the
     query embedding and each trigger's embedding (reusing
     :meth:`SkillEmbeddingService.embed_text` /
     :meth:`SkillEmbeddingService.cosine_similarity`).

   The two are fused with configurable weights
   (``final = alpha*bm25_norm + beta*vector``), threshold-gated at
   ``config.match_threshold`` (default ``0.30``), and capped at
   ``max_results`` (default ``5``).

There is **no LLM re-rank stage** — that is deferred to Phase 6.

Graceful degradation
--------------------

* If the embedding API fails, the vector stage is skipped
  (``query_emb = None``) and ranking falls back to BM25-only with
  every vector contribution set to ``0.0``.
* If there are no area candidates, or the query has no shared terms,
  only the reserved ``core`` slot is returned.

Design notes
------------

* **Reuse, don't reimplement.** BM25 / tokenization / cosine
  similarity are imported from the existing, production-proven skill
  services. No duplicate math lives here.
* **Duck-typed dependencies.** Like ``SkillSearchService``, the
  constructor accepts ``Any`` for the repository and embedding
  service so this module stays unit-testable with lightweight mocks
  and decoupled from the engine factory.
* **Sync repo, async matcher.** ``match`` is ``async`` (it awaits the
  embedding API). The repository is sync, so each repo call is wrapped
  in :func:`asyncio.to_thread` individually — the whole ``match`` is
  never shoved into a thread.
* **The CPU stage can be moved OFF the loop.** The DB load is off-loop
  (``asyncio.to_thread``); the remaining per-match CPU — tokenization,
  BM25 and the pure-Python cosine over ``candidates x triggers x dims``
  — CAN be handed to the DEDICATED, BOUNDED offload pool in
  :mod:`daemon.services.loop_offload` (never the shared default
  executor). The embedding call stays on the loop because it is async
  I/O. It is opt-in per consumer — see THE PER-CONSUMER SWITCH below.
* **Named degradation.** A ``slow`` / ``failed`` / ``queue_full``
  outcome NEVER raises into context assembly and NEVER yields an empty
  list dressed as success: the matcher falls back to the cached-path
  result when one is fresh, otherwise to the BM25-only result (the
  vector stage skipped). The path that produced the result is carried on
  the returned :class:`BlueprintMatchResult`.

THE PER-CONSUMER SWITCH — DEFAULT OFF
--------------------------------------
Moving the CPU stage off the loop is a CAPABILITY, not a free win. On
the live shape (44 blueprints x 10 triggers x 1536 dims) the SAME
``BlueprintMatcher._score_area`` call costs **96.7 ms of CPU on the loop
thread and 189.2 ms of CPU in the off-load worker — 1.96x CPU and 1.96x
wall for IDENTICAL work** (measured on the merged tree; the inline calls
ran first, so their caches were cold and the penalty is if anything
under-stated). The mechanism: with a live asyncio loop the worker and
the loop contend for the GIL, so the same pure-Python work burns about
twice the CPU when it runs in the worker.

The consequence that buys is loop-granular **time-to-first-turn
~84 ms -> ~0.1 ms** (event-loop lag p99 932 ms -> 8.6 ms on the loaded
bench leg). The CPU is the proxy; time-to-first-turn is the consequence.

Why this consumer's switch is **OFF by default**
(``LOOP_OFFLOAD_BLUEPRINT_ENABLED``, default ``false``; the global
master ``LOOP_OFFLOAD_ENABLED``, default ``true``, only arms the seam):

* the live sustained-CPU captures attribute **18 of 22** captures to THIS
  path and the wedge's CPU threshold (95% over 30 s) is armed — the
  off-load DOUBLES this path's CPU, so shipping it on by default pushes
  the daemon toward that threshold;
* the multi-second live stalls are the **journal lock wait and the
  compaction encoder** — NOT this path. The ~97 ms of loop blockage per
  instance-start that this move relieves buys NO multi-second stall
  class in the evidence;
* the class-(ii) criterion is already closed by the step-1 CACHE
  (measured -24% per-message CPU, live).

The front door can enable the capability with ONE env var at the next
restart; the shared measurement lives in
``daemon/services/loop_offload.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from daemon.services.skill_search_service import _bm25_score, _tokenize
# ^ Reuse the EXACT BM25 + tokenizer already proven in production.
#   Do NOT reimplement them here.

from daemon.services.loop_offload import (
    cache_lookup,
    cache_store,
    counters,
    offload_call,
    offload_enabled,
)

# Optional match cache (fail open).
try:
    from daemon.services.blueprint_match_cache import (
        blueprint_doc_fingerprint,
        trigger_vector_fingerprint,
        trigger_norm_get,
        trigger_norm_put,
        doc_tokens_get,
        doc_tokens_put,
        vector_norm,
    )
    _MATCH_CACHE_AVAILABLE = True
except Exception:  # noqa: BLE001 - fail open
    blueprint_doc_fingerprint = None
    trigger_vector_fingerprint = None
    trigger_norm_get = None
    trigger_norm_put = None
    doc_tokens_get = None
    doc_tokens_put = None
    vector_norm = None
    _MATCH_CACHE_AVAILABLE = False

logger = logging.getLogger(__name__)


# ============================================================
# Named outcome paths — WHICH PATH produced the result
# ============================================================

#: The full (vector + BM25) path produced the result.
PATH_FULL = "full"
#: A cached result (same corpus signature, inside the TTL) produced it.
PATH_CACHED = "cached"
#: The BM25-only path produced it (the vector stage was skipped).
PATH_BM25_ONLY = "bm25_only"


# ============================================================
# Per-consumer off-load switch
# ============================================================

#: This consumer's own switch. DEFAULT OFF — see the module docstring
#: for the measurement (1.96x CPU) and the reasoning.
ENV_BLUEPRINT_OFFLOAD_ENABLED = "LOOP_OFFLOAD_BLUEPRINT_ENABLED"
DEFAULT_BLUEPRINT_OFFLOAD_ENABLED = False


def blueprint_offload_enabled() -> bool:
    """Is the blueprint area-match CPU stage off-loaded? DEFAULT OFF.

    TWO switches, and BOTH must allow it:

    * the GLOBAL master ``LOOP_OFFLOAD_ENABLED`` (default ``true``) —
      the kill switch for the whole off-load seam;
    * this PER-CONSUMER switch ``LOOP_OFFLOAD_BLUEPRINT_ENABLED``
      (default **false**).

    The per-consumer switch is OFF by default because the off-load
    DOUBLES this path's CPU (measured 1.96x for identical work) on the
    one path the live sustained-CPU captures attribute to, while the
    multi-second live stalls live elsewhere. The module docstring
    carries the full measurement and the reasoning; the front door can
    flip this with one env var at the next restart.
    """
    if not offload_enabled():
        # The global master kill switch wins over everything.
        return False
    raw = os.environ.get(ENV_BLUEPRINT_OFFLOAD_ENABLED)
    if raw is None or str(raw).strip() == "":
        return DEFAULT_BLUEPRINT_OFFLOAD_ENABLED
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _corpus_signature(candidates: Any) -> str:
    """A cheap, deterministic fingerprint of the matchable corpus.

    Covers, per candidate: the blueprint id, its version (bumped by the
    repository on every content / file_refs / tags / trigger_queries
    edit) and every trigger's id + query text. A trigger replacement
    deletes and re-inserts the rows, so the trigger ids change too.

    The EMBEDDINGS are deliberately NOT hashed: hashing 1536 floats per
    trigger would put the very CPU we are removing back on the loop.

    The same function is used by the worker (success path) and by the
    loop (degraded path), so both agree on the signature.
    """
    digest = hashlib.sha256()
    for candidate in candidates or []:
        try:
            blueprint, triggers = candidate
        except (TypeError, ValueError):
            continue
        digest.update(str(getattr(blueprint, "id", "") or "").encode("utf-8"))
        digest.update(b"\x1f")
        digest.update(
            str(getattr(blueprint, "version", "") or "").encode("utf-8")
        )
        digest.update(b"\x1e")
        for trigger in triggers or []:
            digest.update(
                str(getattr(trigger, "id", "") or "").encode("utf-8")
            )
            digest.update(b"\x1f")
            digest.update(
                (getattr(trigger, "query_text", "") or "").encode("utf-8")
            )
            digest.update(b"\x1e")
        digest.update(b"\x1d")
    return digest.hexdigest()


# ============================================================
# Result dataclass
# ============================================================


@dataclass
class MatchedBlueprint:
    """One blueprint selected by the matcher for injection.

    AUTHORITATIVE fields (per task spec): ``id``, ``name``, ``kind``,
    ``version``, ``content``, ``file_refs``, ``score``. Do NOT use
    ``blueprint_id`` or ``lineage``.

    Attributes:
        id: The blueprint's primary key.
        name: Human-readable blueprint name.
        kind: ``"core"`` for the reserved core slot, ``"area"`` for
            matched area blueprints.
        version: Blueprint revision number.
        content: The markdown body to inject.
        file_refs: File paths referenced by the blueprint (for
            context-loading downstream).
        score: Fusion score (``1.0`` for the always-included core;
            the ``alpha*bm25 + beta*vector`` value for area matches).
    """

    id: str
    name: str
    kind: str
    version: int
    content: str
    file_refs: list[str] = field(default_factory=list)
    score: float = 0.0


class BlueprintMatchResult(list):
    """The ordered match set PLUS the marker of the path that produced it.

    It IS a :class:`list` — every existing caller keeps working
    (``len()``, indexing, iteration, truthiness, ``for bp in matched``)
    — and it additionally carries:

    Attributes:
        path: WHICH path produced the result —
            ``"full"`` (the normal vector + BM25 path), ``"cached"``
            (a fresh cached-path result served after a degradation) or
            ``"bm25_only"`` (the vector stage was skipped).
        reason: The NAMED failure that forced the degradation —
            ``"slow"`` / ``"failed"`` / ``"queue_full"`` — or ``None``
            when the result came from the normal path.
        detail: Human-readable detail of that failure (empty when there
            was no degradation).
    """

    def __init__(
        self,
        items: Any = (),
        *,
        path: str = PATH_FULL,
        reason: str | None = None,
        detail: str = "",
    ) -> None:
        super().__init__(items)
        self.path = path
        self.reason = reason
        self.detail = detail

    @property
    def degraded(self) -> bool:
        """True when the result came from a degraded path."""
        return self.reason is not None


@dataclass
class _AreaOutcome:
    """The outcome of the area stage: the matches, the path, the reason."""

    matched: list[MatchedBlueprint] = field(default_factory=list)
    top_scores: list[float] = field(default_factory=list)
    path: str = PATH_FULL
    reason: str | None = None
    detail: str = ""


# ============================================================
# BlueprintMatcher
# ============================================================


class BlueprintMatcher:
    """Multi-algorithm blueprint matcher: BM25 + vector fusion + threshold gate.

    Architectural parallel of
    :class:`~daemon.services.skill_search_service.SkillSearchService`
    but with TWO differences:

      1. **No LLM re-rank stage** (deferred to Phase 6).
      2. **core.md is ALWAYS included** (reserved slot 1,
         unconditional, score ``1.0``).

    Constructor dependencies are duck-typed (``Any``) so this is
    unit-testable with lightweight mocks, exactly like
    ``SkillSearchService``.

    Args:
        repository: ``BlueprintRepository`` instance (sync). Methods
            used: ``get_core(project_id)``, ``search_candidates(project_id)``.
        embedding_service: ``SkillEmbeddingService`` instance (reused).
            Methods used: ``embed_text`` (async),
            ``cosine_similarity`` (staticmethod).
        config: ``BlueprintConfig`` instance owning
            ``bm25_weight``, ``vector_weight``,
            ``match_threshold``, ``max_results``.
    """

    def __init__(
        self,
        repository: Any,          # BlueprintRepository
        embedding_service: Any,   # SkillEmbeddingService (reused)
        config: Any,              # BlueprintConfig
    ) -> None:
        self._repo = repository
        self._embedding_service = embedding_service
        self._config = config

    # --------------------------------------------------------
    # Public API
    # --------------------------------------------------------

    async def match(
        self,
        project_id: str,
        query: str,
        max_results: int = 5,
    ) -> list[MatchedBlueprint]:
        """Rank blueprints for ``query`` and return the injection set.

        The core blueprint is always slot 1 (score ``1.0``); area
        blueprints fill the remaining slots by BM25+vector fusion,
        gated at ``config.match_threshold``. The combined result is
        capped at ``max_results``.

        Args:
            project_id: Project to match within.
            query: The task's query text (v1: only the user query is
                available). May be empty — in that case only the core
                slot is returned.
            max_results: Override for ``config.max_results`` (default
                ``5``). ``core`` always counts as one slot.

        Returns:
            Ordered :class:`BlueprintMatchResult` (core first), length
            ``<= max_results``. The result carries the marker of the
            path that produced it (``path`` / ``reason``).
        """
        t0 = time.perf_counter()

        # Resolve config defaults (max_results param defaults to 5 per
        # signature, but the canonical source is config when callers
        # rely on the default).
        cfg_max = int(getattr(self._config, "max_results", 5) or 5)
        effective_max = max_results if max_results != 5 else cfg_max
        threshold = float(getattr(self._config, "match_threshold", 0.30) or 0.30)
        alpha = float(getattr(self._config, "bm25_weight", 0.4) or 0.4)
        beta = float(getattr(self._config, "vector_weight", 0.6) or 0.6)

        matched: list[MatchedBlueprint] = []
        core_id: str | None = None

        # --- Slot 1: core.md (reserved, always included) -----------
        core = await asyncio.to_thread(self._repo.get_core, project_id)
        if core is not None:
            core_id = core.id
            matched.append(
                MatchedBlueprint(
                    id=core.id,
                    name=core.name,
                    kind="core",
                    version=core.version,
                    content=core.content,
                    file_refs=list(core.file_refs or []),
                    score=1.0,
                )
            )

        # --- Slots 2+: area matches (BM25 + vector fusion) ---------
        candidates = await asyncio.to_thread(
            self._repo.search_candidates, project_id
        )

        # Which path produced the result (the marker on the outcome).
        path = PATH_FULL
        reason: str | None = None
        detail = ""

        if candidates:
            # Deduplicate against core up front so the reserved slot
            # can't also appear as an area match.
            if core_id is not None:
                candidates = [
                    (bp, triggers)
                    for (bp, triggers) in candidates
                    if getattr(bp, "id", None) != core_id
                ]

            max_area = effective_max - len(matched)
            if max_area > 0 and query and query.strip():
                area = await self._match_area(
                    project_id=project_id,
                    query=query,
                    candidates=candidates,
                    alpha=alpha,
                    beta=beta,
                    threshold=threshold,
                    max_area=max_area,
                )
                matched.extend(area.matched)
                path = area.path
                reason = area.reason
                detail = area.detail

        latency_ms = (time.perf_counter() - t0) * 1000.0

        logger.info(
            "blueprint_match",
            extra={
                "project_id": project_id,
                "query_source": "task_only",  # v1: only user_query available
                "query_length": len(query),
                "matched_count": len(matched),
                "matched_ids": [b.id for b in matched[:5]],
                "top_score": matched[0].score if matched else 0.0,
                "latency_ms": round(latency_ms, 2),
                "path": path,
                "degradation_reason": reason,
            },
        )

        return BlueprintMatchResult(
            matched, path=path, reason=reason, detail=detail
        )

    # --------------------------------------------------------
    # Stage — BM25 + vector fusion for area candidates
    # --------------------------------------------------------

    async def _match_area(
        self,
        *,
        project_id: str,
        query: str,
        candidates: list[tuple[Any, list[Any]]],
        alpha: float,
        beta: float,
        threshold: float,
        max_area: int,
    ) -> _AreaOutcome:
        """Score the area candidates with the CPU stage OFF the event loop.

        The EMBEDDING call is async I/O and therefore stays on the loop.
        The pure-CPU stage (tokenization + BM25 + the cosine fusion) is
        handed to the DEDICATED, BOUNDED offload pool in
        :mod:`daemon.services.loop_offload` — never the shared
        default executor.

        On a NAMED failure (``slow`` / ``failed`` / ``queue_full``) the
        stage NEVER raises into context assembly and NEVER returns an
        empty list dressed as success: it degrades to the CACHED-PATH
        result when a fresh one exists, otherwise to the BM25-ONLY
        result (the vector stage skipped).

        Args:
            project_id: Project id (part of the result-cache key).
            query: The task query text.
            candidates: ``[(Blueprint, [BlueprintTrigger, ...]), ...]``
                from ``search_candidates``.
            alpha: BM25 fusion weight.
            beta: Vector fusion weight.
            threshold: Minimum fused score to keep a candidate.
            max_area: Max area matches to return.

        Returns:
            An :class:`_AreaOutcome` carrying the matches, the path that
            produced them and (on a degradation) the named reason.
        """
        query_tokens = _tokenize(query)
        if not query_tokens:
            return _AreaOutcome(matched=[], top_scores=[], path=PATH_FULL)

        # The embedding is ASYNC I/O — it stays on the loop. A failure
        # degrades to BM25-only, exactly as before the offload.
        query_emb = await self._embed_query(query)

        if not blueprint_offload_enabled():
            # The PER-CONSUMER switch (default OFF) or the global master
            # kill switch: the CPU stage runs INLINE on the loop (the
            # pre-offload shape — the default for this consumer).
            matched, top_scores = self._score_area(
                query_tokens=query_tokens,
                query_emb=query_emb,
                candidates=candidates,
                alpha=alpha,
                beta=beta,
                threshold=threshold,
                max_area=max_area,
            )
            return _AreaOutcome(
                matched=matched, top_scores=top_scores, path=PATH_FULL
            )

        def _work() -> tuple[str, list[MatchedBlueprint], list[float]]:
            """The OFF-LOOP unit of work (pure CPU, no loop affinity)."""
            signature = _corpus_signature(candidates)
            matched, top_scores = self._score_area(
                query_tokens=query_tokens,
                query_emb=query_emb,
                candidates=candidates,
                alpha=alpha,
                beta=beta,
                threshold=threshold,
                max_area=max_area,
            )
            return (signature, matched, top_scores)

        outcome = await offload_call(_work)
        if outcome.ok:
            signature, matched, top_scores = outcome.value
            # Remember the fresh result so a later degradation can serve
            # the CACHED-PATH result for this exact corpus.
            cache_store(
                (project_id, query, signature), (matched, top_scores)
            )
            return _AreaOutcome(
                matched=matched, top_scores=top_scores, path=PATH_FULL
            )

        # --- NAMED DEGRADATION -------------------------------------
        reason = outcome.reason
        detail = outcome.detail

        # (1) The CACHED-PATH result — a FRESH result for THIS corpus.
        signature = _corpus_signature(candidates)
        cached = cache_lookup((project_id, query, signature))
        if cached is not None:
            matched, top_scores = cached
            self._log_degradation(reason, PATH_CACHED, detail, project_id)
            return _AreaOutcome(
                matched=matched,
                top_scores=top_scores,
                path=PATH_CACHED,
                reason=reason,
                detail=detail,
            )

        # (2) The BM25-ONLY result — the vector stage is skipped. This
        # is a REAL result (the same shape the matcher produces today
        # when the embedding is unavailable), never an empty list.
        matched, top_scores = self._score_area(
            query_tokens=query_tokens,
            query_emb=None,
            candidates=candidates,
            alpha=alpha,
            beta=beta,
            threshold=threshold,
            max_area=max_area,
        )
        self._log_degradation(reason, PATH_BM25_ONLY, detail, project_id)
        return _AreaOutcome(
            matched=matched,
            top_scores=top_scores,
            path=PATH_BM25_ONLY,
            reason=reason,
            detail=detail,
        )

    async def _embed_query(self, query: str) -> list[float] | None:
        """Embed the query text; ``None`` on failure (graceful degrade).

        Identical semantics to the pre-offload inline path: any failure
        (including a missing embedding service) degrades the vector
        stage to ``0.0`` rather than raising.
        """
        try:
            return await self._embedding_service.embed_text(query)
        except Exception as e:  # noqa: BLE001 - intentional broad guard
            logger.warning("blueprint_embed_failed: %s", e)
            return None

    def _log_degradation(
        self,
        reason: str | None,
        path: str,
        detail: str,
        project_id: str,
    ) -> None:
        """ONE warning line naming the reason, the path and the counters."""
        logger.warning(
            "blueprint_match_degraded: reason=%s path=%s project_id=%s "
            "detail=%s counters=%s",
            reason,
            path,
            project_id,
            detail,
            counters(),
        )

    def _score_area(
        self,
        *,
        query_tokens: list[str],
        query_emb: list[float] | None,
        candidates: list[tuple[Any, list[Any]]],
        alpha: float,
        beta: float,
        threshold: float,
        max_area: int,
    ) -> tuple[list[MatchedBlueprint], list[float]]:
        """The pure-CPU scoring stage — NO awaits, no loop affinity.

        This is the exact math of the pre-offload inline path, so a
        successful offloaded match is SEMANTICALLY IDENTICAL to the old
        inline result (same ids, same order, same scores).

        ``query_emb=None`` reproduces today's graceful degradation (the
        embedding is unavailable -> every vector contribution is ``0.0``)
        and is what the NAMED degradation paths fall back to.

        Args:
            query_tokens: The tokenized query (already computed).
            query_emb: The query embedding, or ``None``.
            candidates: ``[(Blueprint, [BlueprintTrigger, ...]), ...]``.
            alpha: BM25 fusion weight.
            beta: Vector fusion weight.
            threshold: Minimum fused score to keep a candidate.
            max_area: Max area matches to return.

        Returns:
            ``(matched, top_scores)`` — the surviving matches and the
            fused scores BEFORE the threshold cut (for logging).
        """
        # --- Build the per-blueprint document for BM25 -------------
        # doc = content + trigger queries + name + tags(flattened)
        tokenized_docs: list[tuple[Any, list[str]]] = []
        for bp, triggers in candidates:
            name = getattr(bp, "name", "") or ""
            content = getattr(bp, "content", "") or ""
            trigger_text = " ".join(
                getattr(t, "query_text", "") or "" for t in (triggers or [])
            )
            # tags is list[dict] with category:value — flatten to values
            tags = getattr(bp, "tags", None) or []
            tags_text = " ".join(
                str(t.get("value", "")) for t in tags if isinstance(t, dict)
            )
            doc_text = f"{content} {trigger_text} {name} {tags_text}"

            # Cache the tokenized document per blueprint (fail open).
            tokens = None
            if _MATCH_CACHE_AVAILABLE:
                try:
                    fp = blueprint_doc_fingerprint(bp, triggers)
                    tokens = doc_tokens_get(fp)
                    if tokens is None:
                        tokens = _tokenize(doc_text)
                        doc_tokens_put(fp, tokens)
                except Exception:  # noqa: BLE001 - fail open
                    tokens = None
            if tokens is None:
                tokens = _tokenize(doc_text)
            tokenized_docs.append((bp, list(tokens)))

        # --- Document frequency per query term across the corpus ---
        df: dict[str, int] = {}
        for _, tokens in tokenized_docs:
            unique_terms = set(tokens)
            for term in query_tokens:
                if term in unique_terms:
                    df[term] = df.get(term, 0) + 1

        n_docs = len(tokenized_docs)
        total_tokens = sum(len(toks) for _, toks in tokenized_docs)
        avgdl = total_tokens / n_docs if n_docs else 1.0

        # --- BM25 raw scores --------------------------------------
        bm25_raw: dict[int, float] = {}  # candidate index -> raw bm25
        for idx, (_, tokens) in enumerate(tokenized_docs):
            score = _bm25_score(
                query_tokens=query_tokens,
                doc_tokens=tokens,
                doc_freqs=df,
                total_docs=n_docs,
                avg_doc_len=avgdl,
            )
            bm25_raw[idx] = score

        # --- Vector stage -----------------------------------------
        # The query embedding was computed on the loop; ``None`` means
        # the embedding was unavailable (graceful degradation).
        # Query-side norm computed ONCE per match.
        query_norm = 0.0
        if query_emb is not None:
            try:
                if vector_norm is not None:
                    query_norm = vector_norm(query_emb)
                else:
                    query_norm = math.sqrt(sum(float(x) * float(x) for x in query_emb))
            except Exception:  # noqa: BLE001 - fail open
                query_norm = math.sqrt(sum(float(x) * float(x) for x in query_emb))

        # --- Min-max normalize BM25 to [0,1] ----------------------
        raw_values = list(bm25_raw.values())
        bm25_min = min(raw_values) if raw_values else 0.0
        bm25_max = max(raw_values) if raw_values else 0.0
        span = bm25_max - bm25_min

        # --- Fuse + collect scored candidates ---------------------
        scored: list[tuple[float, int]] = []  # (final, candidate idx)
        for idx, (bp, triggers) in enumerate(candidates):
            # Normalize BM25 to [0,1].
            if span > 0:
                bm25_norm = (bm25_raw[idx] - bm25_min) / span
            elif bm25_raw[idx] > 0:
                # G6: single-candidate or all-equal edge case.
                # A non-zero raw BM25 score means the candidate has
                # relevant terms. With no spread to normalize
                # against, treat it as fully relevant (1.0).
                bm25_norm = 1.0
            else:
                # Genuinely zero score (no relevant terms /
                # no candidate match).
                bm25_norm = 0.0

            # Vector score = MAX cosine similarity over trigger embeddings.
            vec_score = 0.0
            if query_emb is not None:
                for t in (triggers or []):
                    t_emb = getattr(t, "embedding", None)
                    if not t_emb:
                        continue
                    try:
                        dot = sum(x * y for x, y in zip(query_emb, t_emb))
                        # Cached trigger norm (fail open).
                        t_norm = None
                        if _MATCH_CACHE_AVAILABLE:
                            try:
                                vh = trigger_vector_fingerprint(t_emb)
                                t_norm = trigger_norm_get(vh)
                                if t_norm is None:
                                    t_norm = (
                                        vector_norm(t_emb)
                                        if vector_norm is not None
                                        else math.sqrt(sum(float(y) * float(y) for y in t_emb))
                                    )
                                    trigger_norm_put(vh, t_norm)
                            except Exception:  # noqa: BLE001 - fail open
                                t_norm = None
                        if t_norm is None:
                            t_norm = (
                                vector_norm(t_emb)
                                if vector_norm is not None
                                else math.sqrt(sum(float(y) * float(y) for y in t_emb))
                            )
                        if query_norm == 0 or t_norm == 0:
                            sim = 0.0
                        else:
                            sim = dot / (query_norm * t_norm)
                    except Exception:  # noqa: BLE001 - per-trigger guard
                        continue
                    if sim > vec_score:
                        vec_score = sim
            # Clip vector to [0,1].
            vec_score = max(0.0, min(1.0, vec_score))

            final = alpha * bm25_norm + beta * vec_score
            scored.append((final, idx))

        # top_scores = all fused values before the threshold cut (for logging)
        top_scores = [s for s, _ in scored]

        # Sort descending by final.
        scored.sort(key=lambda pair: pair[0], reverse=True)

        # Threshold gate + cap.
        matched: list[MatchedBlueprint] = []
        for final, idx in scored:
            if final < threshold:
                continue
            bp, _ = candidates[idx]
            matched.append(
                MatchedBlueprint(
                    id=bp.id,
                    name=bp.name,
                    kind="area",
                    version=bp.version,
                    content=bp.content,
                    file_refs=list(bp.file_refs or []),
                    score=round(final, 4),
                )
            )
            if len(matched) >= max_area:
                break

        return (matched, top_scores)
