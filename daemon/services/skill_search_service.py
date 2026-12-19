r"""Three-stage skill search: BM25 -> Embedding re-rank -> LLM selection.

Phase 2 of the Skill Evolution System. Given an incoming user
message, this service ranks the project's active skills (plus the
global library) by relevance so the resolver can inject the most
useful skills into the agent's prompt.

The pipeline runs three filters in sequence, each gracefully
falling back to the previous stage on failure:

1. **BM25 keyword prefilter.** Pure-Python BM25 (k1=1.5, b=0.75)
   over the concatenation of ``name + description + content`` for
   every active skill in the project. Returns the top
   ``config.bm25_top_k`` rows. Cheap, deterministic, and tolerant
   of typos / synonyms so far fewer rows make it to the next
   stage.
2. **Embedding re-rank.** The user message is embedded via
   :meth:`SkillEmbeddingService.embed_user_message` and scored
   against the cached per-skill trigger embeddings (one row per
   skill, up to ``config.bm25_top_k`` candidates). The score is
   the **MAX** cosine similarity across all cached embeddings for
   a skill — choosing the best-matching trigger. Returns the top
   ``config.llm_select_top_k`` rows.
3. **LLM selection.** A chat-completion call asks the LLM to pick
   up to ``max_results`` (``config.max_inject_skills``) of the
   re-ranked candidates. The LLM returns JSON; we map names back
   to skill objects and emit the final ``{"injected": [...],
   "low_match": [...]}`` dict.

Graceful degradation rules:

* Stage 2 failure (embedding API down or per-skill error) ->
  falls back to BM25-only with all similarity scores set to 0.0.
* Stage 3 failure (LLM down or malformed JSON) -> falls back to
  :meth:`_degraded_select`, which treats the top ``max_results``
  from stage 2 as ``injected`` and the next three as ``low_match``.
* Stage 1 failure (no active skills, query has no shared terms)
  -> returns ``{"injected": [], "low_match": []}``.

The service is constructed with the project's existing
``SkillRepository`` and ``SkillEmbeddingRepository`` (Phase 1
sync; bridged to async via ``asyncio.to_thread`` by call sites
that hand us a thread-pool handle — this service treats them as
duck-typed sync interfaces and leaves the threading decision to
the caller). The :class:`SkillEmbeddingService` is the same one
the Phase 2 embedding pipeline uses, so vector math and cached
embeddings are shared.

Design notes
------------

* **No numpy, no external BM25 library.** Per ``ensemble.spec``,
  the build excludes ``numpy``. BM25 and cosine similarity are
  pure Python. The BM25 impl deliberately drops stopwords (the
  spec's "_tokenize" is minimal; the team's existing
  ``SkillRepository.search_bm25`` does the same).
* **Duck-typed dependencies.** The constructor accepts
  ``Any`` for repos / services — this service does not import
  ``SkillRepository`` directly so it stays decoupled from the
  engine factory. Tests pass ``MagicMock`` instances with the
  expected method names.
* **LLM client injection.** :meth:`_llm_select` accepts an
  optional ``client`` parameter so unit tests can supply a
  ``MagicMock`` client directly. The production call path
  routes through the shared embedded-LLM streaming helper
  (:func:`daemon.services.embedded_llm_stream.stream_text`):
  the request goes out with ``"stream": true`` (so the proxy's
  SSE heartbeats keep it alive past Cloudflare's ~125 s read
  window), the HA facade is owned by the helper, and the
  returned text feeds the same parser as before.
* **Defensive JSON parsing.** The LLM is asked to return JSON;
  the parser tolerates markdown code fences (``\`\`\`json ...
  \`\`\``), surrounding prose, and malformed JSON by falling
  back to :meth:`_degraded_select` rather than crashing the
  daemon.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from collections import Counter
from typing import Any

from .embedded_llm_stream import stream_text
from .project_skill_source.model import ADDRESS_PREFIX, SOURCE_PROJECT_FILE

logger = logging.getLogger(__name__)


# ============================================================
# Project-file search fusion (Phase 2 — project-skill-loader)
# ============================================================

#: Fallback max number of NON-shadowing file skills appended to the
#: fused corpus when ``self._config`` carries no override. Shadowing
#: file skills are EXEMPT from this budget (architect A7, MUST,
#: CRITICAL — the "both hidden under overflow" variant is FORBIDDEN
#: by planner ruling N7: it hides the canonical replacement exactly
#: when the repo is largest). The DB fetch keeps its own 200/bucket
#: cap untouched — neither source can crowd the other out of stage 1.
FILE_CORPUS_BUDGET = 50

#: ``source`` tag stamped on every fused result entry (additive key).
SOURCE_DB = "db"
#: ``SOURCE_PROJECT_FILE`` is imported from
#: ``project_skill_source.model`` — the SINGLE DEFINITION (council W2
#: fold). It used to be spelled out here AND in
#: ``skill_search_service``; a one-sided edit would have silently
#: re-introduced this lane's defect on one path. The module-level
#: ``skill_search_service.SOURCE_PROJECT_FILE`` name is retained as a
#: re-export so existing importers keep working.

#: Result-entry keys added by the fusion (additive — consumers that
#: ignore unknown keys keep working; pinned in the fusion pack).
_TAG_KEY_SOURCE = "source"
_TAG_KEY_ADDRESS = "address"
_TAG_KEY_SHADOWS = "shadows"


def _own_name_key(value: Any) -> str:
    """Normalize a query or skill name for the own-name exact match.

    The ONE normalization shared by the ownership-filter exemption
    (:meth:`SkillSearchService._filter_owner_private`) and the
    exact-name pin (:meth:`SkillSearchService._exact_name_matches` /
    stage 1 / stage 2 / stage 3): ``str(value or "").strip().lower()``.
    Keeping a single helper means the three call sites cannot drift
    (a query the filter deems "own name" but the pin does not would
    silently re-open the cut this pin closes).

    Args:
        value: Raw query or skill name. ``None`` / non-strings are
            tolerated (rendered through ``str``).

    Returns:
        The normalized key; empty string when nothing usable remains.
    """
    return str(value or "").strip().lower()


def _pin_key(skill: Any) -> tuple[str, Any]:
    """Stable identity key for pin bookkeeping.

    Uses ``skill.id`` when present (so a re-fetched or equal row
    collapses onto the same key instead of being treated as a new
    pinned entry), falling back to ``id(skill)`` (object identity)
    when no id is available. The leading discriminator tag makes the
    key collision-safe across the two fallback classes (an id value
    can never collide with an object-identity integer).
    """
    skill_id = getattr(skill, "id", None)
    if skill_id is not None:
        return ("id", skill_id)
    return ("obj", id(skill))


def _is_project_file_skill(skill: Any) -> bool:
    """True iff *skill* came from the file-backed project source.

    Uses the ``pf:`` address prefix as the discriminator (a DB row can
    never carry one — the ``pf:`` address namespace belongs to the
    file source, see ``project_skill_source.model``), falling back to
    the duck-typed ``source`` tag. Deliberately duck-typed: the
    pipeline is duck-typed end to end and tests use light fakes.
    """
    address = getattr(skill, "address", None)
    if isinstance(address, str) and address.startswith(ADDRESS_PREFIX):
        return True
    return getattr(skill, "source", None) == SOURCE_PROJECT_FILE


# ============================================================
# Module-level helpers
# ============================================================


def _tokenize(text: str) -> list[str]:
    """Lowercase ``text`` and split on non-alphanumeric boundaries.

    Pure Python — used by the BM25 prefilter for both query and
    document tokenization. Mirrors the spec's lightweight regex:

    * Lowercase the whole string.
    * Split on runs of characters that aren't ``[a-z0-9]``.
    * Drop empty tokens.

    No stopword removal here — the spec's BM25 is the
    "small-corpus, no-NLP-stemming" variant. ``SkillRepository``'s
    own ``search_bm25`` strips English stopwords; we keep this
    service's implementation pure-spec so it stays short and the
    test cases can reason about exact token counts.

    Args:
        text: Input string. May contain punctuation, whitespace,
            or be empty.

    Returns:
        A list of lowercase tokens with empty strings removed.
        Empty list for an empty / whitespace-only input.
    """
    return [tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if tok]


def _bm25_score(
    query_tokens: list[str],
    doc_tokens: list[str],
    doc_freqs: dict[str, int],
    total_docs: int,
    avg_doc_len: float,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    """Standard BM25 scoring function.

    Computes the BM25 score of a single document against the
    query terms. The IDF formula mirrors the spec's BM25+:

        idf = log((N - df + 0.5) / (df + 0.5) + 1)

    The ``+1`` smoothing keeps the IDF term positive even when a
    query term is in the majority of documents (avoids negative
    scores that would otherwise demote very common terms).

    The per-term contribution is the standard length-normalized
    BM25 term-frequency weight:

        idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))

    where ``dl`` is the current document's length and ``avgdl``
    is the average document length across the corpus.

    Args:
        query_tokens: Pre-tokenized query terms.
        doc_tokens: Pre-tokenized document terms. Order does not
            matter — only counts are used.
        doc_freqs: Map from term -> number of documents in the
            corpus containing that term. Pre-computed by the
            caller.
        total_docs: Total number of documents in the corpus.
        avg_doc_len: Average document length (in tokens) across
            the corpus. Caller-computed.
        k1: BM25 term-frequency saturation. Default ``1.5`` —
            the literature-standard value.
        b: BM25 length-normalization strength. Default ``0.75``
            — the literature-standard value.

    Returns:
        The BM25 score. Zero when no query term appears in the
        document.
    """
    doc_len = len(doc_tokens)
    if doc_len == 0:
        return 0.0
    doc_counter = Counter(doc_tokens)
    score = 0.0
    for term in query_tokens:
        tf = doc_counter.get(term, 0)
        if tf == 0:
            continue
        df = doc_freqs.get(term, 0)
        idf = math.log((total_docs - df + 0.5) / (df + 0.5) + 1)
        # Length normalization: penalize longer docs proportionally
        # to how much they exceed the corpus average.
        length_norm = 1 - b + b * (doc_len / avg_doc_len)
        score += idf * (tf * (k1 + 1)) / (tf + k1 * length_norm)
    return score


def _bm25_rank(
    corpus: list[Any],
    query: str,
    limit: int | None = None,
) -> list[tuple[float, Any]]:
    """Rank *corpus* against *query* with BM25 — the ONE scoring loop.

    A3(b) (tidier fold): this loop existed THREE times (the DB
    prefilter in this module, the Phase-2 fusion prefilter, and
    ``daemon/tools/skill_tools.py::_file_only_bm25_search``) and the
    ``avgdl`` form had already drifted between the copies
    (``total_tokens / n_docs if n_docs else 1.0`` vs an unguarded
    ``sum(len(t) …) / n_docs``). Every caller now ranks through HERE:

    * document text = ``name + description + content`` — the three
      attributes every corpus object in this codebase exposes.
    * ``df`` is tracked over QUERY terms only (no other term's
      statistics are needed).
    * ``avgdl = total_tokens / n_docs if n_docs else 1.0`` — the
      zero-doc-safe form.
    * only ``score > 0`` survives, ordered descending; ties keep
      corpus order (``list.sort`` is stable).

    Args:
        corpus: Objects exposing ``name`` / ``description`` /
            ``content`` (``Skill`` or ``ProjectFileSkill``).
        query: Raw query text — tokenized here so every caller gets
            the same tokenizer.
        limit: Cap on the returned pairs. ``None`` returns the FULL
            scored list, which callers that render a low-match tail
            (``_file_only_bm25_search``) slice themselves.

    Returns:
        ``(score, obj)`` pairs, highest score first. Empty when the
        query yields no tokens or no document shares a term.
    """
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    tokenized_docs: list[tuple[Any, list[str]]] = []
    for skill in corpus:
        doc_text = (
            f"{getattr(skill, 'name', '') or ''} "
            f"{getattr(skill, 'description', '') or ''} "
            f"{getattr(skill, 'content', '') or ''}"
        )
        tokenized_docs.append((skill, _tokenize(doc_text)))
    if not tokenized_docs:
        return []

    # Document frequency per term across the corpus. Only query
    # terms are tracked — we don't need global stats for any other
    # term.
    df: dict[str, int] = {}
    for _, tokens in tokenized_docs:
        unique_terms = set(tokens)
        for term in query_tokens:
            if term in unique_terms:
                df[term] = df.get(term, 0) + 1

    n_docs = len(tokenized_docs)
    total_tokens = sum(len(tokens) for _, tokens in tokenized_docs)
    avgdl = total_tokens / n_docs if n_docs else 1.0

    scored: list[tuple[float, Any]] = []
    for skill, tokens in tokenized_docs:
        score = _bm25_score(
            query_tokens=query_tokens,
            doc_tokens=tokens,
            doc_freqs=df,
            total_docs=n_docs,
            avg_doc_len=avgdl,
        )
        if score > 0:
            scored.append((float(score), skill))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored if limit is None else scored[:limit]


def _extract_json_object(text: str) -> str | None:
    r"""Pull the first JSON object out of ``text``.

    Tolerant of:

    * Markdown-fenced JSON (```json { ... } ```).
    * Surrounding prose ("Here you go: {...} hope that helps!").
    * Leading whitespace.

    Args:
        text: Arbitrary LLM response text.

    Returns:
        The matched JSON object as a string, or ``None`` when
        no ``{...}`` block can be located. Returns the FIRST
        complete object only (greedy match).
    """
    if not text:
        return None
    # Strip markdown code fences if present.
    fenced = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE
    )
    if fenced:
        return fenced.group(1)
    # Otherwise find the first balanced-looking JSON object.
    start = text.find("{")
    if start == -1:
        return None
    # Walk forward, tracking string + brace depth, to find the
    # matching closing brace. Falls back to the index of the last
    # ``}`` if the walker can't balance — best-effort.
    depth = 0
    in_string = False
    escape = False
    end = -1
    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
            continue
        if in_string:
            if ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end == -1:
        # Fallback — last ``}`` in the substring.
        last = text.rfind("}")
        if last > start:
            return text[start : last + 1]
        return None
    return text[start:end]


# ============================================================
# SkillSearchService
# ============================================================


class SkillSearchService:
    r"""Three-stage skill search: BM25 -> Embedding re-rank -> LLM selection.

    Constructor parameters are duck-typed (``Any``) so this
    service can be constructed in tests with lightweight mocks
    and in production with the real repository + embedding
    service instances. The actual classes live in
    :mod:`daemon.repositories.skill.repository` and
    :mod:`daemon.services.skill_embedding_service` — we don't
    import them so this module is unit-testable without the
    SQLModel engine or a running OpenAI client.

    Attributes:
        _skill_repo: Duck-typed
            :class:`~daemon.repositories.skill.repository.SkillRepository`.
            Expected method: ``list(project_id, active_only=True,
            limit, offset) -> (items, total)``.
        _embedding_repo: Duck-typed
            :class:`~daemon.repositories.skill.repository.SkillEmbeddingRepository`.
            Expected method: ``get_by_skill(skill_id) ->
            list[SkillEmbedding]``.
        _embedding_service: Duck-typed
            :class:`~daemon.services.skill_embedding_service.SkillEmbeddingService`.
            Expected methods: ``embed_user_message(text)`` (async)
            and ``cosine_similarity(a, b)`` (sync).
        _llm_config: Dict with at least ``api_key`` and
            ``base_url``. Stage 3 (``_llm_select``) resolves the
            model from the ``selector_model`` key — populated by the
            manager from ``SkillEvolutionConfig.selector_model``
            (env ``SKILL_EVOLUTION_SELECTOR_MODEL``, literal default
            ``"quick"``) and falling back to ``"quick"`` here when
            the key is missing. The selector never rides the main
            ``model`` key. Used by stage 3 to construct the
            OpenAI-compatible client.
        _config: Duck-typed
            :class:`~daemon.config.SkillEvolutionConfig`. Held
            but not heavily used by this service — the BM25 and
            re-rank cutoffs are passed in via the search call's
            keyword arguments and default to the ``config``
            values when not provided.
    """

    def __init__(
        self,
        skill_repo: Any,
        embedding_repo: Any,
        embedding_service: Any,
        llm_config: dict[str, Any],
        config: Any,  # SkillEvolutionConfig
        skill_bank_repo: Any = None,
        file_source: Any = None,
    ) -> None:
        """Store dependencies for the three pipeline stages.

        Args:
            skill_repo: See :attr:`_skill_repo`.
            embedding_repo: See :attr:`_embedding_repo`.
            embedding_service: See :attr:`_embedding_service`.
            llm_config: See :attr:`_llm_config`.
            config: See :attr:`_config`.
            skill_bank_repo: Duck-typed
                :class:`~daemon.repositories.skill.skill_bank_repository.SkillBankRepository`
                used ONLY by the agent-ownership filter
                (:meth:`_filter_owner_private`). Optional —
                ``None`` (and any repo without
                ``get_agent_owners``) disables the filter,
                preserving the pre-fix behavior for unit-test
                mocks and older wiring. Expected method:
                ``get_agent_owners(item_ids) -> dict[str, str | None]``.
            file_source: Duck-typed
                :class:`~daemon.services.project_skill_source.service.ProjectSkillSourceService`
                (Phase 2 of the project-skill-loader commission).
                Optional — ``None`` (the default) means NO fusion and
                keeps this service byte-identical to its pre-fusion
                behavior (NFR-COMPAT-1). Two methods are used:
                ``resolve_active_project(instance_id, explicit_project_id)``
                (the sanctioned scope reader — architect A13) and
                ``corpus_for(project_id, root)`` (fresh disk reads,
                index-backed + stat-gated). Every fusion failure is
                caught locally at the seam (architect A8): a broken
                file source degrades the search to DB-only results and
                must NEVER surface as a failed search.
        """
        self._skill_repo = skill_repo
        self._embedding_repo = embedding_repo
        self._embedding_service = embedding_service
        # Defensive shallow copy — let callers keep mutating
        # their own dict without surprising us.
        self._llm_config = dict(llm_config) if llm_config else {}
        self._config = config
        self._skill_bank_repo = skill_bank_repo
        self._file_source = file_source
        # Advisory per-assembly snapshot (root census / overflow
        # counters / last fusion error). Read by the readiness advisory
        # in Phase 4. Concurrent searches may interleave — the snapshot
        # is last-writer-wins BY DESIGN (advisory only, never a
        # correctness input).
        self._last_file_corpus_stats: dict[str, Any] = {}

    # --------------------------------------------------------
    # Public accessors (Phase-4 observability)
    # --------------------------------------------------------

    @property
    def has_db_corpus(self) -> bool:
        """Whether the DB skill corpus is wired (``skill_repo`` set).

        ``False`` in the B1 None-safe file-only construction (M10) —
        the readiness advisory's ``db_stack_present`` reads this, and
        the tool layer can distinguish "file-only degraded" from
        "full fusion" without poking privates.
        """
        return self._skill_repo is not None

    @property
    def last_file_corpus_stats(self) -> dict[str, Any]:
        """Last-writer-wins advisory snapshot of the last fusion pass
        (roots seen, shadowing ids, overflow counts + names, errors).

        Read by the readiness advisory (``detail.skill_sources``).
        Empty dict when no fusion has run yet — an honest zero.

        A3(a): DELEGATES to :meth:`file_corpus_stats` — one tolerant
        form in one place. The two accessors had drifted (this one
        guarded a ``None`` snapshot, the method did not), so a
        ``None``-assigned snapshot raised on exactly one of the two
        paths.
        """
        return self.file_corpus_stats()

    # --------------------------------------------------------
    # Public API
    # --------------------------------------------------------

    async def search(
        self,
        user_message: str,
        project_id: str | None = None,
        max_results: int = 2,
        agent_id: str | None = None,
        instance_id: str | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Run the full three-stage search pipeline.

        Stages are best-effort; a failure in stage 2 or 3 falls
        back to the previous stage rather than raising. Returns
        the standard ``{"injected": [...], "low_match": [...]}``
        dict so the resolver can decide how much context to
        inject.

        Exact-name pin (2026-12-19): when the normalized query IS a
        candidate's normalized name (``_own_name_key``), that row is
        guaranteed into ``injected`` regardless of the stage-2 rerank
        slice, a 0.0 no-embedding score, or the selector's free-form
        choice (see :meth:`_pin_reranked` / :meth:`_pin_injected`).
        Descriptive queries are unaffected.

        Args:
            user_message: The incoming user message to match
                against the skill corpus.
            project_id: The active project ID. ``None`` for
                global-only search (skills with
                ``project_id IS NULL``).
            max_results: Maximum number of skills to surface in
                the ``injected`` list. Defaults to ``2`` to match
                ``SkillEvolutionConfig.max_inject_skills``.
            agent_id: The agent requesting the search (the
                receiving instance's ``agent_id``). When set,
                bank-cloned skills owned by a DIFFERENT agent are
                excluded from the corpus (agent-ownership filter,
                2026-10-21 — e.g. a worker's search must not
                surface the tidier agent's own ``auto_load``
                planner). ``None`` disables the filter (legacy /
                admin callers with no agent context). Organic
                project skills (no ``source_skill_bank_id``) and
                generic/shared bank templates
                (``skill_bank.agent_id IS NULL``) are never
                filtered.
            instance_id: The requesting instance (Phase 2 of the
                project-skill-loader commission). Used ONLY by the
                file-source scope resolver — ``None`` (the default)
                means no instance-derived project scope, so the file
                corpus is invisible for this call (this is what keeps
                the REST search route file-blind in v1: the router
                has no instance context, architect A6 / leader ruling
                D1). DB results are unaffected either way.

        Returns:
            Dict with keys:

            * ``injected`` — list of ``{"skill": Skill,
              "score": float}`` dicts. Sorted by descending
              relevance. Capped at ``max_results``.
            * ``low_match`` — list of ``{"name": str, "score":
              float, "description": str}`` dicts for skills that
              were close but didn't make the cut. Capped at 3.

            Both lists are empty when the corpus is empty or no
            skill scores above zero.

            When a file source is wired, every entry in BOTH lists
            additionally carries ``"source": "db" | "project-file"``
            (additive key); file entries also carry ``"address"`` and,
            when they shadow a same-name DB skill, ``"shadows"``.
        """
        # Stage 1 — BM25. A9/B1 (Phase 4): in the None-config
        # (file-only, M10) construction the stage-1 cut is pinned to
        # ``max_results`` — the deterministic degraded semantics have
        # no config-derived pre-cut before the degraded select.
        stage1_top_k = (
            max_results
            if self._config is None
            else getattr(self._config, "bm25_top_k", 10)
        )
        candidates = await self._bm25_prefilter(
            user_message,
            project_id,
            top_k=stage1_top_k,
            agent_id=agent_id,
            instance_id=instance_id,
        )
        if not candidates:
            return {"injected": [], "low_match": []}

        # Exact-name pin (2026-12-19): a query that IS a skill's name is
        # an explicit by-name ask. Stage 1 already keeps such rows past
        # its top_k slice; stages 2 and 3 must not drop them either
        # (all-zero embedding score, rerank slice, LLM not selecting
        # them). Computed once and threaded through the remainder.
        pinned = self._exact_name_matches(candidates, user_message)

        # Stage 2 — Embedding re-rank (best-effort). B1 None-tolerance
        # delta (i), Phase 4: SKIPPED explicitly when no embedding
        # service is wired (the None-safe M10 construction) — neutral
        # scores, never a try/except lottery on ``None.embed_user_message``.
        if self._embedding_service is None:
            if self._config is None:
                # File-only: stage 1 already capped at ``max_results``
                # — keep every candidate (a stage-2-shape cut would
                # silently under-deliver).
                reranked = [(s, 0.0) for s in candidates]
            else:
                _skip_k = getattr(self._config, "llm_select_top_k", 5)
                reranked = [(s, 0.0) for s in candidates[:_skip_k]]
        else:
            try:
                reranked = await self._embedding_rerank(
                    user_message,
                    candidates,
                    top_k=getattr(self._config, "llm_select_top_k", 5),
                )
            except Exception as e:
                logger.warning(
                    "[SkillSearch] Embedding re-rank failed, falling "
                    f"back to BM25: {e}"
                )
                reranked = [(s, 0.0) for s in candidates[:5]]

        # Exact-name pin, stage 2: re-insert any pinned row the rerank
        # slice (or a 0.0 no-embedding score) pushed out. Runs on ALL
        # branches above so the guarantee does not depend on which
        # fallback fired.
        reranked = self._pin_reranked(reranked, pinned)

        if not reranked:
            return {"injected": [], "low_match": []}

        # Stage 3 — LLM final selection (best-effort). B1
        # None-tolerance delta (ii), Phase 4: ``_config is None`` (the
        # None-safe file-only construction) ⇒ SKIPPED deterministically
        # — degraded selection over the BM25 order plus the
        # ``degraded: "file_only"`` marker on the result dict (the A9
        # pinned semantics; identical shape to the tool-layer
        # ``_file_only_bm25_search`` marker).
        if self._config is None:
            result = self._degraded_select(reranked, max_results)
            result["degraded"] = "file_only"
        else:
            try:
                result = await self._llm_select(
                    user_message, reranked, max_results
                )
            except Exception as e:
                logger.warning(
                    "[SkillSearch] LLM select failed, falling back "
                    f"to embedding/BM25: {e}"
                )
                result = self._degraded_select(reranked, max_results)
        # Exact-name pin, stage 3: the selector is free-form and may not
        # pick the requested row even when it is in the prompt. Force it
        # into ``injected`` (front, rerank score or 0.0) and keep the
        # list within ``max_results`` by trimming from the end.
        result = self._pin_injected(result, reranked, pinned, max_results)
        return self._tag_result_sources(result, candidates)

    # --------------------------------------------------------
    # Stage 1 — BM25
    # --------------------------------------------------------

    async def _filter_owner_private(
        self,
        items: list[Any],
        agent_id: str | None,
        query: str | None = None,
    ) -> list[Any]:
        """Exclude bank-cloned skills owned by a different agent.

        The agent-ownership leak fix (2026-10-21). Project-scope
        skill search has no agent dimension of its own: a bank
        template owned by agent A (e.g. the tidier dispatcher's
        ``auto_load=True`` ``tidier-strategy`` planner)
        materializes into the project ``skills`` table through
        ``ensure_all_skills_sync`` and is then a BM25 candidate
        for EVERY agent's search in that project. This method
        restores ownership scoping by joining
        ``skills.source_skill_bank_id -> skill_bank.id`` and
        dropping rows whose template owner differs from the
        requesting agent.

        Deliberately NOT filtered:

        * Organic project skills — no ``source_skill_bank_id``
          (created directly in project scope via ``skill_create``).
        * Generic / shared templates — ``skill_bank.agent_id IS
          NULL`` (e.g. cross-agent foundational skills) and
          orphans whose bank row no longer exists.
        * Own-name handoff (2026-12-19): an owner-private row is
          KEPT when the normalized query is exactly the
          normalized skill name (``query.strip().lower() ==
          skill.name.strip().lower()``). The ownership filter
          still governs ranked/incidental surfacing — the
          2026-10-21 planner leak stays closed for descriptive
          queries — but an own-name query is an explicit
          by-name handoff, consistent with the already-unfiltered
          ``load_skill`` path: a general bank-clone skill (e.g.
          ``worktree-reclaim`` owned by another agent) must be
          reachable by name for a non-owner agent inside the
          owning project.

        The explicit ``load_skill`` dispatch path
        (:meth:`~daemon.services.skill_injection_service.SkillInjectionService.inject_explicit_skill`
        → clone-on-miss) is intentionally untouched: a dispatcher
        may still hand a worker any skill by name.

        Filtering happens BEFORE tokenization so the BM25 corpus
        statistics (DF, avgdl) are computed on the visible set
        only — a dropped skill cannot inflate scores for the
        remaining ones.

        Fail-open contract: ``agent_id is None`` (no caller
        context), a missing bank repo, or a bank-lookup error all
        return ``items`` unchanged — the pre-fix behavior. Search
        is best-effort by design; a transient DB fault must not
        strip an agent's entire skill corpus.

        Args:
            items: Merged project + global candidate rows (see
                :meth:`_bm25_prefilter`).
            agent_id: Requesting agent, or ``None`` to disable.
            query: The raw search query. Used ONLY for the
                own-name handoff exemption (normalized exact
                match against ``skill.name``); ``None`` applies
                the ownership filter without the exemption.

        Returns:
            The visible subset of ``items``, original order
            preserved.
        """
        if not agent_id or not items:
            return items
        bank_repo = self._skill_bank_repo
        if bank_repo is None or not hasattr(bank_repo, "get_agent_owners"):
            return items

        source_ids = [
            str(getattr(skill, "source_skill_bank_id", None))
            for skill in items
            if getattr(skill, "source_skill_bank_id", None)
        ]
        if not source_ids:
            return items

        try:
            owners = await asyncio.to_thread(
                bank_repo.get_agent_owners, source_ids
            )
        except Exception as e:
            logger.warning(
                "[SkillSearch] ownership lookup failed (agent=%r) — "
                "searching unfiltered: %s",
                agent_id,
                e,
            )
            return items

        visible: list[Any] = []
        dropped: list[str] = []
        # Own-name handoff exemption (2026-12-19): a query that IS
        # the skill's name is an explicit by-name ask, not incidental
        # surfacing. Normalized exact match only (strip + lowercase) —
        # descriptive queries still go through the ownership filter.
        query_key = _own_name_key(query)
        for skill in items:
            source_id = getattr(skill, "source_skill_bank_id", None)
            if not source_id:
                # Organic project skill — no bank owner.
                visible.append(skill)
                continue
            owner = owners.get(str(source_id))
            # owner None → generic/shared (agent_id IS NULL) or
            # orphaned bank row; both stay visible.
            if owner is None or owner == agent_id:
                visible.append(skill)
                continue
            name_key = _own_name_key(getattr(skill, "name", ""))
            if query_key and name_key and query_key == name_key:
                # Explicit by-name handoff for this skill.
                logger.info(
                    "[SkillSearch] ownership filter kept %r for "
                    "agent=%r: own-name query (bank owner=%r)",
                    name_key,
                    agent_id,
                    owner,
                )
                visible.append(skill)
                continue
            dropped.append(getattr(skill, "name", "?"))

        if dropped:
            logger.info(
                "[SkillSearch] ownership filter dropped %d "
                "owner-private skill(s) for agent=%r: %s",
                len(dropped),
                agent_id,
                ", ".join(sorted(str(n) for n in dropped)),
            )
        return visible

    @staticmethod
    def _exact_name_matches(items: list[Any], query: str) -> list[Any]:
        """Rows whose normalized name IS the normalized query.

        The exact-name pin's single matcher, shared by all three
        stages (stage 1 keeps these rows through the ``top_k`` slice,
        stage 2 pins them through the rerank slice, stage 3 forces them
        into ``injected``). Normalization is :func:`_own_name_key` —
        the same key the ownership-filter exemption uses.

        Args:
            items: Candidate rows (anything with a ``name`` attr).
            query: The raw search query.

        Returns:
            Matching rows in input order. Empty when the query has no
            usable key (empty / whitespace) or nothing matches.
        """
        query_key = _own_name_key(query)
        if not query_key:
            return []
        seen: set[tuple[str, Any]] = set()
        result: list[Any] = []
        for item in items:
            if _own_name_key(getattr(item, "name", "")) != query_key:
                continue
            key = _pin_key(item)
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result

    @staticmethod
    def _pin_reranked(
        reranked: list[tuple[Any, float]],
        pinned: list[Any],
    ) -> list[tuple[Any, float]]:
        """Re-insert pinned rows dropped by the stage-2 rerank slice.

        Runs on every stage-2 branch (real rerank, no-embedding-service
        skip, exception fallback) so the exact-name guarantee does not
        depend on which path fired. Pinned rows that already survived
        are left untouched (including their similarity score).

        ORDERING: a pinned row that was dropped is PREPENDED to the
        list (in ``pinned`` order) with score ``0.0`` — the score a
        no-embedding row would carry. Prepending (rather than
        re-sorting by 0.0) keeps the surviving similarity order intact
        and puts the explicitly-requested row first for the stage-3
        prompt, which only ever sees a truncated head of this list.
        Duplicates are removed by object identity.

        Args:
            reranked: ``(skill, score)`` pairs from stage 2.
            pinned: Exact-name matches from :meth:`_exact_name_matches`.

        Returns:
            ``reranked`` unchanged when nothing is pinned or every
            pinned row survived; otherwise the pinned misses prepended.
        """
        if not pinned:
            return reranked
        present = {_pin_key(skill) for skill, _ in reranked}
        missing = [skill for skill in pinned if _pin_key(skill) not in present]
        if not missing:
            return reranked
        return [(skill, 0.0) for skill in missing] + list(reranked)

    @staticmethod
    def _pin_injected(
        result: dict[str, list[dict[str, Any]]],
        reranked: list[tuple[Any, float]],
        pinned: list[Any],
        max_results: int,
    ) -> dict[str, list[dict[str, Any]]]:
        """Force pinned rows into ``injected``, trimming to ``max_results``.

        Stage 3 (the LLM selector or the degraded select) may omit the
        exact-name row even when it was in the prompt. This closes the
        last cut point: every pinned row missing from ``injected`` is
        INSERTED AT THE FRONT (order among pins preserved), carrying its
        stage-2 score when it has one and ``0.0`` otherwise; the list is
        then trimmed from the END back to ``max_results``.

        Args:
            result: Stage-3 output dict.
            reranked: Stage-2 pairs (score source for the inserted rows).
            pinned: Exact-name matches from :meth:`_exact_name_matches`.
            max_results: Cap on ``injected`` length.

        Returns:
            A new dict with the pinned rows guaranteed in ``injected``.
        """
        if not pinned:
            return result
        injected = list(result.get("injected") or [])
        present = {
            _pin_key(entry.get("skill"))
            for entry in injected
            if isinstance(entry, dict) and entry.get("skill") is not None
        }
        missing = [skill for skill in pinned if _pin_key(skill) not in present]
        score_by_id = {_pin_key(skill): float(score) for skill, score in reranked}
        front = [
            {"skill": skill, "score": score_by_id.get(_pin_key(skill), 0.0)}
            for skill in missing
        ]
        merged = front + injected
        if max_results is not None and max_results >= 0:
            merged = merged[:max_results]
        # B2: keep injected and low_match disjoint — drop any low_match
        # entry whose normalized name equals a pinned skill's normalized
        # name (order preserved, cap honored for the rest).
        pinned_name_keys = {
            _own_name_key(getattr(skill, "name", "")) for skill in pinned
        }
        low_match = list(result.get("low_match") or [])
        filtered_low: list[Any] = []
        for entry in low_match:
            name = entry.get("name") if isinstance(entry, dict) else getattr(entry, "name", "")
            if _own_name_key(name) in pinned_name_keys:
                continue
            filtered_low.append(entry)
        out = dict(result)
        out["injected"] = merged
        out["low_match"] = filtered_low
        return out

    # --------------------------------------------------------
    # Phase 2 — project-file corpus fusion
    # --------------------------------------------------------

    def file_corpus_stats(self) -> dict[str, Any]:
        """Advisory snapshot of the LAST corpus assembly (never a
        correctness input).

        Consumed by the Phase-4 readiness advisory
        (``detail.skill_sources``) and by the overflow pins. Keys:
        ``project_id``, ``roots`` (roots that contributed), ``refused``
        (A6 explicit-conflict refusal), ``file_total`` (in-canon file
        skills seen), ``file_included`` (post-budget appended),
        ``shadowing`` (shadow-exempt file skills), ``budget_dropped``
        (non-shadowing overflow — the budget counter), and
        ``shadowed_db_ids`` / ``last_error``.

        A3(a): the SINGLE tolerant form — ``dict(... or {})`` — so a
        ``None`` snapshot reads as the honest empty zero instead of
        raising. :attr:`last_file_corpus_stats` delegates here.
        """
        return dict(self._last_file_corpus_stats or {})

    async def _merge_project_file_corpus(
        self,
        items: list[Any],
        project_id: str | None,
        instance_id: str | None,
    ) -> tuple[list[Any], dict[str, Any]]:
        """Fuse the file-backed corpus into the DB corpus (A7 order).

        ORDER (architect A7, MUST, CRITICAL — the load-bearing part):

        1. Append source corpus: the file corpus is read for every
           resolved root (:meth:`corpus_for` — index-backed, stat-gated,
           fresh body reads; zero directory re-walks per search).
        2. FULL-corpus shadow pass, computed BEFORE any budget
           truncation: every in-scope DB name matching ANY in-canon
           file skill is shadowed (case-insensitive, FR-P4-1) and
           dropped from the DB corpus. Its ids are stamped on the file
           twin's ``shadows`` field.
        3. Budget: the ``FILE_CORPUS_BUDGET`` cap applies to
           NON-shadowing file skills ONLY. Shadowing names are EXEMPT
           (A7 preferred variant, mandated by planner ruling N7 — the
           "both hidden under overflow" variant is FORBIDDEN because it
           hides the canonical replacement exactly when the repo is
           largest). Overflow is counted in the returned stats.
        4. Tokenization happens in the caller on the MERGED list — zero
           scoring-code changes.

        Scope (architect A6/A13): the project is derived through the
        sanctioned resolver — ``explicit_project_id`` may only CONFIRM
        the instance-derived project, never widen it. A conflicting
        explicit value (or any explicit value with no instance context —
        the REST shape) refuses the file corpus for this call; DB
        results are unaffected. That refusal is what keeps
        ``POST /api/skills/search`` file-blind in v1 (leader ruling D1).

        Args:
            items: Post-ownership-filter DB corpus (may be empty).
            project_id: The DB search's project scope (agent-lane
                derived or caller-supplied).
            instance_id: The requesting instance, or ``None``.

        Returns:
            ``(merged_items, stats)``. ``merged_items`` is the DB corpus
            minus shadowed rows, plus the budgeted file corpus. On ANY
            failure the DB corpus is returned unchanged (A8 degradation
            is applied by the caller's local guard; per-root read
            failures are absorbed here).
        """
        stats: dict[str, Any] = {
            "project_id": None,
            "roots": [],
            "refused": False,
            "file_total": 0,
            "file_included": 0,
            "shadowing": 0,
            "budget_dropped": 0,
            "budget_dropped_names": [],
            "shadowed_db_ids": [],
            "last_error": None,
        }
        if self._file_source is None:
            return items, stats

        resolution = await self._file_source.resolve_active_project(
            instance_id=instance_id,
            explicit_project_id=project_id,
        )
        scope_pid = getattr(resolution, "project_id", None)
        roots = [r for r in (getattr(resolution, "roots", None) or []) if r]
        stats["project_id"] = str(scope_pid) if scope_pid else None
        if getattr(resolution, "refused", False):
            # A6: explicit-widening attempt refused. DB results stand.
            stats["refused"] = True
            logger.info(
                "[SkillSearch] project-file corpus refused for this call "
                "(A6 explicit-conflict; reason=%s) — DB-only results",
                getattr(resolution, "refusal_reason", None),
            )
            self._last_file_corpus_stats = stats
            return items, stats
        if not scope_pid or not roots:
            # FR-P2-4 / FR-P3-3: no resolvable project or root ⇒ the file
            # corpus contributes nothing. Never an error.
            logger.debug(
                "[SkillSearch] no resolvable project/root for the file "
                "corpus (project_id=%r instance_id=%r) — DB-only results",
                project_id,
                instance_id,
            )
            self._last_file_corpus_stats = stats
            return items, stats

        file_skills: list[Any] = []
        seen_pseudo_ids: set[str] = set()
        seen_names: set[str] = set()
        for root in roots:
            try:
                corpus = await self._file_source.corpus_for(scope_pid, root)
            except Exception as exc:  # per-root resilience (A8 layer 1)
                logger.warning(
                    "[SkillSearch] project-file corpus failed for root=%s: "
                    "%s — continuing with the remaining roots",
                    root,
                    exc,
                )
                stats["last_error"] = f"{type(exc).__name__}: {exc}"
                continue
            stats["roots"].append(str(root))
            for file_skill in corpus or []:
                pseudo_id = str(getattr(file_skill, "id", "") or "")
                name_key = (
                    str(getattr(file_skill, "name", "") or "").strip().lower()
                )
                if pseudo_id and pseudo_id in seen_pseudo_ids:
                    continue
                if name_key and name_key in seen_names:
                    # Two roots carrying the same skill name: the first
                    # contributing root wins (resolver root order).
                    continue
                if pseudo_id:
                    seen_pseudo_ids.add(pseudo_id)
                if name_key:
                    seen_names.add(name_key)
                file_skills.append(file_skill)

        stats["file_total"] = len(file_skills)
        if not file_skills:
            self._last_file_corpus_stats = stats
            return items, stats

        # ---- A7 step 2: FULL-corpus shadow pass (PRE-budget) ----------
        db_by_name: dict[str, list[Any]] = {}
        for skill in items:
            name_key = str(getattr(skill, "name", "") or "").strip().lower()
            if name_key:
                db_by_name.setdefault(name_key, []).append(skill)

        # Deterministic budget ordinal: namespace then name. Independent
        # of root order / directory iteration order.
        ordered = sorted(
            file_skills,
            key=lambda s: (
                str(getattr(s, "namespace", "") or ""),
                str(getattr(s, "name", "") or ""),
            ),
        )

        merged_files: list[Any] = []
        shadowed_db_ids: set[str] = set()
        non_shadowing_count = 0
        budget_dropped = 0
        for file_skill in ordered:
            name_key = str(getattr(file_skill, "name", "") or "").strip().lower()
            db_twins = db_by_name.get(name_key) or []
            if db_twins:
                twin_ids = [
                    str(getattr(twin, "id", "") or "") for twin in db_twins
                ]
                try:
                    file_skill.shadows = twin_ids
                except Exception:  # pragma: no cover — frozen custom objects
                    pass
                shadowed_db_ids.update(t for t in twin_ids if t)
                stats["shadowing"] += 1
                merged_files.append(file_skill)
                # A18.3: shadowing is the only non-additive effect in the
                # surface — greppable at WARNING by an operator who does
                # not know to look.
                logger.warning(
                    "[SkillSearch] project-file shadowing: file skill %r "
                    "(%s) retires DB skill(s) %s",
                    getattr(file_skill, "name", ""),
                    getattr(file_skill, "address", ""),
                    ", ".join(t for t in twin_ids if t) or "?",
                )
                continue
            if non_shadowing_count < FILE_CORPUS_BUDGET:
                non_shadowing_count += 1
                merged_files.append(file_skill)
            else:
                # Budget applies to NON-shadowing file skills only.
                budget_dropped += 1
                # S5: name the overflow-dropped skills so the readiness
                # advisory can distinguish them (shadowing names are
                # EXEMPT from the budget by A7 — an operator seeing a
                # dropped name here knows it is ordinary overflow, not
                # a shadowed replacement going missing).
                stats["budget_dropped_names"].append(
                    str(getattr(file_skill, "name", "") or "")
                )

        stats["budget_dropped"] = budget_dropped
        stats["file_included"] = len(merged_files)
        stats["shadowed_db_ids"] = sorted(shadowed_db_ids)
        self._last_file_corpus_stats = stats

        if budget_dropped:
            logger.info(
                "[SkillSearch] project-file corpus budget: kept %d "
                "non-shadowing file skill(s) (budget=%d), dropped %d; "
                "%d shadowing skill(s) exempt",
                non_shadowing_count,
                FILE_CORPUS_BUDGET,
                budget_dropped,
                stats["shadowing"],
            )

        # ---- A7 step 3: drop the shadowed DB rows, append files ------
        merged: list[Any] = [
            skill
            for skill in items
            if str(getattr(skill, "id", "") or "") not in shadowed_db_ids
        ]
        merged.extend(merged_files)
        return merged, stats

    def _tag_result_sources(
        self,
        result: dict[str, list[dict[str, Any]]],
        candidates: list[Any],
    ) -> dict[str, list[dict[str, Any]]]:
        """Stamp ``source`` (and file-only ``address`` / ``shadows``) on
        the result entries, then run the defensive post-stage-3 dedupe.

        Additive keys only: with ``file_source=None`` the result dict is
        returned UNTOUCHED (NFR-COMPAT-1 — pre-existing callers and
        tests see byte-identical output). Consumers that ignore unknown
        keys keep working; the fusion pack pins that tolerance.

        The dedupe is belt-and-suspenders (task 4): the corpus shadow
        pass should already have prevented a DB twin from reaching stage
        3, but if one arrives anyway (a synthetic drift — e.g. a stale
        stage-3 name map or a candidate built outside the seam) the DB
        twin is DROPPED and the file shadow survives (P4 in every code
        path). The reverse never happens.
        """
        if self._file_source is None:
            return result

        file_by_name: dict[str, Any] = {}
        for skill in candidates or []:
            if not _is_project_file_skill(skill):
                continue
            name_key = str(getattr(skill, "name", "") or "").strip().lower()
            if name_key:
                file_by_name[name_key] = skill

        def _stamp_file(entry: dict[str, Any], file_skill: Any) -> None:
            entry[_TAG_KEY_SOURCE] = SOURCE_PROJECT_FILE
            address = getattr(file_skill, "address", None)
            if address:
                entry[_TAG_KEY_ADDRESS] = str(address)
            shadows = list(getattr(file_skill, "shadows", None) or [])
            if shadows:
                entry[_TAG_KEY_SHADOWS] = shadows

        injected: list[dict[str, Any]] = []
        for entry in result.get("injected") or []:
            tagged = dict(entry)
            skill = tagged.get("skill")
            if _is_project_file_skill(skill):
                _stamp_file(tagged, skill)
            else:
                tagged[_TAG_KEY_SOURCE] = SOURCE_DB
            injected.append(tagged)

        low_match: list[dict[str, Any]] = []
        for entry in result.get("low_match") or []:
            tagged = dict(entry)
            name_key = str(tagged.get("name") or "").strip().lower()
            file_skill = file_by_name.get(name_key)
            if file_skill is not None:
                _stamp_file(tagged, file_skill)
            else:
                tagged[_TAG_KEY_SOURCE] = SOURCE_DB
            low_match.append(tagged)

        # ---- Defensive post-stage-3 dedupe (P4 belt-and-suspenders) --
        file_names: set[str] = set()
        for entry in injected:
            if entry.get(_TAG_KEY_SOURCE) == SOURCE_PROJECT_FILE:
                skill = entry.get("skill")
                name_key = str(getattr(skill, "name", "") or "").strip().lower()
                if name_key:
                    file_names.add(name_key)
        for entry in low_match:
            if entry.get(_TAG_KEY_SOURCE) == SOURCE_PROJECT_FILE:
                name_key = str(entry.get("name") or "").strip().lower()
                if name_key:
                    file_names.add(name_key)
        if file_names:
            kept_injected: list[dict[str, Any]] = []
            for entry in injected:
                skill = entry.get("skill")
                name_key = str(getattr(skill, "name", "") or "").strip().lower()
                if (
                    entry.get(_TAG_KEY_SOURCE) == SOURCE_DB
                    and name_key in file_names
                ):
                    continue
                kept_injected.append(entry)
            kept_low: list[dict[str, Any]] = []
            for entry in low_match:
                name_key = str(entry.get("name") or "").strip().lower()
                if (
                    entry.get(_TAG_KEY_SOURCE) == SOURCE_DB
                    and name_key in file_names
                ):
                    continue
                kept_low.append(entry)
            dropped = (len(injected) - len(kept_injected)) + (
                len(low_match) - len(kept_low)
            )
            if dropped:
                logger.info(
                    "[SkillSearch] post-stage-3 dedupe dropped %d DB "
                    "twin(s) shadowed by file skills: %s",
                    dropped,
                    ", ".join(sorted(file_names)),
                )
            injected, low_match = kept_injected, kept_low

        # Preserve any ADDITIVE result keys (``degraded`` from the B1
        # file-only path, future markers) — the tagged dict is the
        # caller's dict plus re-stamped lists, never a lossy rebuild.
        out: dict[str, Any] = {
            k: v
            for k, v in result.items()
            if k not in ("injected", "low_match")
        }
        out["injected"] = injected
        out["low_match"] = low_match
        return out

    async def _bm25_prefilter(
        self,
        query: str,
        project_id: str | None,
        top_k: int = 10,
        agent_id: str | None = None,
        instance_id: str | None = None,
    ) -> list[Any]:
        """BM25 keyword prefilter over active skills.

        Loads every active skill for the project (or global-only
        when ``project_id`` is ``None``) and ranks them by BM25
        score over the concatenation of ``name + description +
        content``. Pure Python — no numpy, no external BM25
        library.

        Exact-name pin (2026-12-19): rows whose normalized name
        equals the normalized query are never cut by the ``top_k``
        slice (the ranking is computed unbounded and the pinned rows
        re-inserted at their score position). The result may exceed
        ``top_k`` by at most the number of such rows; non-exact-name
        rows and their order are unchanged.

        Args:
            query: User message to match against.
            project_id: Project to scope the corpus to. ``None``
                searches global skills only.
            top_k: Maximum number of candidates to return. Skill
                rows with BM25 score ``<= 0`` (no overlapping
                terms) are filtered out before the cutoff, so
                the result list may be shorter than ``top_k``.
            agent_id: Requesting agent for the ownership filter —
                see :meth:`_filter_owner_private`. ``None``
                disables the filter.
            instance_id: Requesting instance, forwarded to the
                file-source scope resolver
                (:meth:`_merge_project_file_corpus`). ``None``
                keeps the file corpus invisible.

        Returns:
            List of :class:`Skill` (and, when a file source is
            wired, :class:`~daemon.services.project_skill_source.model.ProjectFileSkill`)
            instances ordered by BM25 score descending. Empty when
            no skill shares any tokens with the query, or when the
            active-skill set is empty.
        """
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        # ``SkillRepository.list(project_id, ...)`` returns ONLY
        # rows where ``Skill.project_id == project_id`` — it does
        # NOT auto-merge globals. To match the active project's
        # skills PLUS the global library, fetch project-scoped
        # rows when ``project_id`` is set and overlay global rows
        # (``project_id IS NULL``) on top, deduping by ``skill.id``
        # so the project version wins on collisions.
        async def _fetch(pid: str | None) -> list[Any]:
            if self._skill_repo is None:
                # ``skill_repo=None`` is the explicit FILE-ONLY corpus
                # signal (Phase-4 None-safe construction, approver B1):
                # there is no DB stack to read. Returning [] here — before
                # the thread-pool hop — avoids an AttributeError that
                # would otherwise be swallowed as a spurious
                # "BM25 failed to fetch skills" WARNING on every call.
                return []
            try:
                items, _ = await asyncio.to_thread(
                    self._skill_repo.list,
                    project_id=pid,
                    active_only=True,
                    limit=200,
                )
                return list(items or [])
            except TypeError:
                # Fallback for repos whose ``list`` method doesn't
                # accept keyword args (test mocks sometimes use
                # positional signatures).
                items, _ = await asyncio.to_thread(
                    self._skill_repo.list,
                    pid,
                    True,
                    200,
                )
                return list(items or [])
            except Exception as e:
                logger.warning(
                    f"[SkillSearch] BM25 failed to fetch skills "
                    f"(project_id={pid!r}): {e}"
                )
                return []

        if project_id is None:
            # Global-only search — single fetch.
            items = await _fetch(None)
        else:
            # Project + global overlay — fetch both, then merge
            # with project rows winning on duplicate ids.
            # Fetch globals first so the project call is the most
            # recent (preserves ``repo.list.call_args.kwargs``
            # observability for unit tests).
            global_items = await _fetch(None)
            project_items = await _fetch(project_id)
            seen_ids: set[Any] = set()
            items: list[Any] = []
            for skill in project_items:
                skill_id = getattr(skill, "id", None)
                if skill_id is not None and skill_id in seen_ids:
                    continue
                if skill_id is not None:
                    seen_ids.add(skill_id)
                items.append(skill)
            for skill in global_items:
                skill_id = getattr(skill, "id", None)
                if skill_id is None:
                    # No id to dedupe against — keep the row.
                    items.append(skill)
                    continue
                if skill_id in seen_ids:
                    # Project-scoped row already wins — skip global.
                    continue
                seen_ids.add(skill_id)
                items.append(skill)

        if not items and self._file_source is None:
            return []

        # Agent-ownership filter (2026-10-21): drop bank-cloned
        # skills owned by a DIFFERENT agent. This is the search-layer
        # half of the owner-private planner leak fix — an
        # ``auto_load=True`` owner-agent template (e.g.
        # ``tidier-strategy``) materialized into project scope must
        # never be injectable into a non-owner worker's context.
        # ``query`` rides along for the own-name handoff exemption
        # (2026-12-19) — see :meth:`_filter_owner_private`.
        items = await self._filter_owner_private(items, agent_id, query)

        # ------------------------------------------------------------
        # Project-file corpus fusion (Phase 2 — project-skill-loader).
        # Seam: post-ownership-filter, pre-tokenization. One corpus, one
        # scorer — file skills inherit BM25 normalization for free and
        # the stage-3 ``name.lower()`` collision window is closed at the
        # root (Q4). A8: the whole call is locally guarded — a broken
        # file source degrades to DB-only results and never escapes as a
        # failed search.
        # ------------------------------------------------------------
        # A8 LOCAL GUARD (architect, MUST, CRITICAL): an unguarded escape
        # would propagate out of this method ⇒ ``search`` raises ⇒ the
        # tool returns the user-visible ``"ERROR: skill_search failed"``
        # string (``skill_tools.py:167``). A broken file source must
        # degrade to DB-only results instead.
        try:
            items, corpus_stats = await self._merge_project_file_corpus(
                items, project_id, instance_id
            )
        except Exception as exc:
            logger.warning(
                "[SkillSearch] project-file corpus fusion failed — "
                "searching DB-only: %s",
                exc,
            )
            self._last_file_corpus_stats = {
                "project_id": None,
                "roots": [],
                "refused": False,
                "file_total": 0,
                "file_included": 0,
                "shadowing": 0,
                "budget_dropped": 0,
                "shadowed_db_ids": [],
                "last_error": f"{type(exc).__name__}: {exc}",
            }
            corpus_stats = self._last_file_corpus_stats
        logger.debug("[SkillSearch] corpus assembly: %s", corpus_stats)
        if not items:
            return []

        # A3(b): ranking runs through :func:`_bm25_rank` — the single
        # scoring loop shared with ``_file_only_bm25_search``. This
        # method owns only the corpus-assembly semantics around it
        # (project + global overlay, ownership filter, file fusion).
        #
        # Exact-name pin (2026-12-19, stage-2 cut risk): a query that
        # IS a skill's name is an explicit by-name ask, so that row
        # must never be cut by the ``top_k`` slice even when more than
        # ``top_k`` competitors outscore it. Rank once with no limit,
        # keep the top_k prefix, then re-insert any exact-name match
        # that fell outside it (score-descending order preserved;
        # non-exact-name rows and their order are unchanged).
        ranked = _bm25_rank(items, query, None)
        pinned = self._exact_name_matches(items, query)
        if not pinned:
            return [skill for _, skill in ranked[:top_k]]

        order = {_pin_key(skill): pos for pos, (_, skill) in enumerate(ranked)}
        head = [skill for _, skill in ranked[:top_k]]
        head_ids = {_pin_key(skill) for skill in head}
        extra = [skill for skill in pinned if _pin_key(skill) not in head_ids]
        if not extra:
            return head
        # Merge by the original ranking position so the pinned rows
        # land where their score says they belong (a pin is a
        # guarantee of presence, not a promotion to #1). A pinned row
        # with zero BM25 score is unranked and sorts last. The result
        # may exceed ``top_k`` by at most the number of pinned rows.
        merged = head + extra
        merged.sort(key=lambda skill: order.get(_pin_key(skill), len(ranked)))
        return merged

    # --------------------------------------------------------
    # Stage 2 — Embedding re-rank
    # --------------------------------------------------------

    async def _embedding_rerank(
        self,
        query: str,
        candidates: list[Any],
        top_k: int = 5,
    ) -> list[tuple[Any, float]]:
        """Re-rank BM25 candidates by cosine similarity to the query.

        Embeds ``query`` via
        :meth:`SkillEmbeddingService.embed_user_message` (the
        OpenAI-compatible ``/embeddings`` endpoint), then scores
        each candidate skill against its cached per-skill
        embeddings. The score is the **MAX** cosine similarity
        across all cached embeddings for the skill — taking the
        best-matching trigger phrase handles the "any-of"
        semantics of cached triggers without any custom logic.

        Args:
            query: User message to match against. Embedded once
                per call.
            candidates: BM25-prefiltered skill rows from
                :meth:`_bm25_prefilter`. Order is preserved
                among ties (descending score → stable).
            top_k: Maximum number of (skill, score) pairs to
                return. Default ``5`` matches
                ``SkillEvolutionConfig.llm_select_top_k``.

        Returns:
            List of ``(skill, max_similarity)`` tuples ordered
            by similarity descending. Capped at ``top_k``
            entries. Empty when ``candidates`` is empty.

        Raises:
            Exception: Propagates any exception raised by
                :meth:`embed_user_message` or by the embedding
                fetch — :meth:`search` catches and falls back.
        """
        if not candidates:
            return []

        # Embed the query exactly once. Cache the result for
        # the loop below.
        query_emb = await self._embedding_service.embed_user_message(
            query
        )

        scored: list[tuple[Any, float]] = []
        for skill in candidates:
            skill_id = getattr(skill, "id", None)
            if not skill_id:
                scored.append((skill, 0.0))
                continue

            # Per-skill embeddings: list of embedding rows. Fetch is
            # sync; bridge through the thread pool. DUAL-SOURCE
            # (Phase 4, leader-commissioned): a file skill's cached
            # trigger embeddings live in the DEDICATED
            # ``project_skill_embeddings`` table (A1 — the legacy
            # ``skill_embeddings`` table is FK-walled against ``pf-``
            # ids), read through the file source's fail-soft adapter.
            # DB skills keep their EXISTING fetch path byte-identical —
            # this seam only gives file skills the same rerank
            # participation DB skills already had (pre-adapter they
            # scored neutral 0.0).
            if _is_project_file_skill(skill) and self._file_source is not None:
                # W2 (code-review fix-cycle): ``file_embeddings_for`` is
                # a SYNC DB read on the dedicated table — the exact
                # v0.27.14 on-loop-DB defect class. Bridge it through
                # the thread pool exactly like the DB sibling below;
                # the adapter is fail-soft so the bridge inherits that.
                embeddings = await asyncio.to_thread(
                    self._file_source.file_embeddings_for, skill_id
                )
            else:
                try:
                    embeddings = await asyncio.to_thread(
                        self._embedding_repo.get_by_skill, skill_id
                    )
                except Exception as e:
                    logger.warning(
                        "[SkillSearch] embedding fetch failed for "
                        f"skill id={skill_id}: {e}"
                    )
                    embeddings = []

            if not embeddings:
                # No cached embeddings yet (the skill hasn't
                # been through the embed pipeline) — give it a
                # neutral score so it stays in the ranking by
                # BM25 position.
                scored.append((skill, 0.0))
                continue

            # Per-skill max similarity across all cached
            # triggers. The service's cosine_similarity is the
            # single source of truth for vector math — pure
            # Python, no numpy.
            best = max(
                self._embedding_service.cosine_similarity(
                    query_emb, e.embedding
                )
                for e in embeddings
            )
            scored.append((skill, best))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    # --------------------------------------------------------
    # Stage 3 — LLM selection
    # --------------------------------------------------------

    async def _llm_select(
        self,
        query: str,
        candidates: list[tuple[Any, float]],
        max_results: int = 2,
        client: Any = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """LLM final selection from the re-ranked candidates.

        Builds a chat-completion prompt listing each candidate's
        ``name`` and ``description`` (NOT ``content`` — too
        verbose for a short context window) and asks the model
        to return JSON with ``selected`` and ``low_match``
        arrays.

        The ``client`` parameter is optional so tests can supply
        a pre-built :class:`MagicMock` client. In production it
        defaults to ``None`` and the call routes through the shared
        embedded-LLM streaming helper (:func:`stream_text`) with the
        failover config derived from ``self._llm_config``.

        Args:
            query: The original user message. Echoed back to the
                LLM so the model can ground its relevance calls.
            candidates: ``(skill, score)`` tuples from stage 2,
                already in descending similarity order.
            max_results: Maximum number of skills to surface in
                ``injected``. Default ``2``.
            client: Optional pre-built OpenAI-compatible client.
                When ``None``, the method constructs one from
                ``self._llm_config`` (production path).

        Returns:
            ``{"injected": [...], "low_match": [...]}`` dict.
            Selected skills are mapped back to their original
            :class:`Skill` rows by name; unmatched names are
            skipped with a warning.

        Raises:
            Exception: Propagates any exception from the LLM
                call or JSON parser. :meth:`search` catches
                and falls back to :meth:`_degraded_select`.
        """
        if not candidates:
            return {"injected": [], "low_match": []}

        # Build the candidate list — ``name`` + ``description``
        # only (no content). Cap at top 5 so the prompt stays
        # short even when LLM stage receives a wider rerank.
        top_candidates = candidates[: max(5, max_results)]
        candidate_lines = []
        name_to_skill: dict[str, Any] = {}
        for idx, (skill, _score) in enumerate(top_candidates, start=1):
            name = getattr(skill, "name", "") or ""
            description = getattr(skill, "description", "") or ""
            candidate_lines.append(f"{idx}. {name} — {description}")
            if name:
                name_to_skill[name.lower()] = skill

        system_prompt = (
            "You are a skill selector. Given the user message and a "
            "list of candidate skills (name + one-line description "
            "only), pick the most relevant skills. "
            f"Return JSON exactly in this shape (no prose, no markdown "
            "fences): "
            '{"selected": [{"name": "<skill_name>", "score": '
            '<0.0-1.0>}, ...], '
            '"low_match": [{"name": "<skill_name>", "score": '
            '<0.0-1.0>, "description": "<description>"}, ...]}.\n'
            f'Pick up to {max_results} for "selected" and up to 3 '
            'for "low_match".'
        )
        user_prompt = (
            f"User message: {query}\n\n"
            f"Candidate skills:\n" + "\n".join(candidate_lines)
        )

        # Dedicated Stage-3 selector model — key ``selector_model`` is
        # populated from ``SkillEvolutionConfig.selector_model`` (env
        # ``SKILL_EVOLUTION_SELECTOR_MODEL``) with a LITERAL default of
        # "quick". The selector deliberately does NOT fall back to the
        # main ``model`` key: an unconfigured selector resolves to the
        # cheap "quick" tier, never the main OPENAI_MODEL.
        model = self._llm_config.get("selector_model") or "quick"

        if client is None:
            # Production path: the shared embedded-LLM streaming helper.
            # See ``daemon.services.embedded_llm_stream`` — it composes
            # ``clean_llm_config`` + ``ThinkingChatOpenAI`` + the
            # LangChain HA facade, sends ``"stream": true`` on the wire
            # (proxy SSE heartbeats keep the connection alive past
            # Cloudflare's ~125 s read window), and owns the retry
            # budget (SDK retries are OFF: ``sdk_max_retries=0``).
            primary_url = self._llm_config.get("base_url")
            backup_url = self._llm_config.get("base_url_backup")
            failover_config = {
                "base_url": primary_url,
                "base_url_backup": backup_url,
                "api_key": self._llm_config.get("api_key"),
            }
            # Opt-in outbound request-body gzip compression — see
            # ``daemon.services.llm_gzip.resolve_gzip_client`` for the
            # full rationale.
            from .llm_gzip import resolve_gzip_client

            gzip_http_client = resolve_gzip_client(
                bool(self._llm_config.get("request_gzip"))
            )

            response = await asyncio.to_thread(
                stream_text,
                llm_config=failover_config,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                model=model,
                temperature=0.2,
                per_attempt_timeout_s=180.0,
                total_cap_s=180.0,
                transient_max=3,
                timeout_max=2,
                sdk_max_retries=0,
                http_client=gzip_http_client,
            )
        else:
            # Test path: a ``MagicMock`` client was injected — bypass
            # the helper entirely. The injection pattern is preserved
            # for unit tests that hand the service a fake client.
            response = await asyncio.to_thread(
                client.chat.completions.create,
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
            )

        raw_text = self._extract_chat_content(response)
        parsed = self._parse_llm_selection(raw_text)
        if parsed is None:
            # Parse failure — raise so the caller's try/except
            # routes us into degraded_select instead of
            # returning a half-formed dict.
            raise ValueError(
                f"Could not parse LLM selection JSON: {raw_text[:200]!r}"
            )

        selected_raw = parsed.get("selected") or []
        low_match_raw = parsed.get("low_match") or []

        injected: list[dict[str, Any]] = []
        for sel in selected_raw[:max_results]:
            name = (sel.get("name") or "").lower()
            score_raw = sel.get("score", 0.0)
            try:
                score = float(score_raw)
            except (TypeError, ValueError):
                score = 0.0
            skill = name_to_skill.get(name)
            if skill is None:
                # The LLM invented a skill name. Skip silently —
                # nothing to inject, and we'd rather under-inject
                # than mis-inject.
                continue
            injected.append({"skill": skill, "score": score})

        low_match: list[dict[str, Any]] = []
        for lm in low_match_raw[:3]:
            name = (lm.get("name") or "").lower()
            score_raw = lm.get("score", 0.0)
            try:
                score = float(score_raw)
            except (TypeError, ValueError):
                score = 0.0
            description = lm.get("description") or ""
            # Prefer the live description off the skill row
            # over whatever the LLM hallucinated — the skill
            # object is the source of truth.
            skill = name_to_skill.get(name)
            if skill is not None:
                description = getattr(skill, "description", "") or description
            low_match.append(
                {"name": name, "score": score, "description": description}
            )

        return {"injected": injected, "low_match": low_match}

    # --------------------------------------------------------
    # Degraded fallback
    # --------------------------------------------------------

    def _degraded_select(
        self,
        candidates: list[tuple[Any, float]],
        max_results: int,
    ) -> dict[str, list[dict[str, Any]]]:
        """Pick results when the LLM is unavailable.

        Used by :meth:`search` when stage 3 raises. Treats the
        top ``max_results`` from stage 2 as ``injected`` and the
        next three as ``low_match`` so the resolver still has
        *some* ranked context to attach to the prompt.

        Args:
            candidates: ``(skill, score)`` tuples from stage 2.
                Already ordered by descending similarity.
            max_results: Maximum number of skills to surface in
                ``injected``.

        Returns:
            ``{"injected": [...], "low_match": [...]}`` dict.
            ``injected`` carries the full ``Skill`` object so
            callers can render the body. ``low_match`` carries
            just the name + description (the resolver shows
            these in the "you may want" sidebar) and never
            embeds the skill object directly.
        """
        injected = [
            {"skill": skill, "score": float(score)}
            for skill, score in candidates[:max_results]
        ]
        low_match = [
            {
                "name": getattr(skill, "name", "") or "",
                "score": float(score),
                "description": getattr(skill, "description", "") or "",
            }
            for skill, score in candidates[
                max_results : max_results + 3
            ]
        ]
        return {"injected": injected, "low_match": low_match}

    # --------------------------------------------------------
    # Internal helpers
    # --------------------------------------------------------

    @staticmethod
    def _extract_chat_content(response: Any) -> str:
        """Pull text content out of a chat-completion response.

        Handles the standard ``response.choices[0].message.content``
        shape and a list-of-content-blocks variant some
        providers emit. Returns an empty string when nothing
        usable comes back so the JSON parser can fail
        gracefully.

        A plain ``str`` is accepted and returned verbatim: that is
        the shape the production path produces — the shared
        embedded-LLM helper (:func:`stream_text`) aggregates the SSE
        chunks into the final text before handing it back, so there
        is no response object to unwrap. The injected-``client`` test
        path still passes a response object.

        Args:
            response: A chat-completion response object (real
                or mock), or the already-extracted text string.

        Returns:
            The model's text. May be empty.
        """
        if isinstance(response, str):
            return response
        try:
            choices = getattr(response, "choices", None) or []
            if not choices:
                return ""
            first = choices[0]
            message = getattr(first, "message", None)
            content = ""
            if message is not None:
                content = getattr(message, "content", "") or ""
            else:
                content = getattr(first, "text", "") or ""
        except Exception:
            return ""

        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, dict):
                    text = block.get("text", "")
                    if text:
                        parts.append(str(text))
                else:
                    text = getattr(block, "text", "")
                    if text:
                        parts.append(str(text))
            return " ".join(parts)
        return str(content or "")

    @staticmethod
    def _parse_llm_selection(raw_text: str) -> dict[str, Any] | None:
        """Parse the LLM's selected/low_match JSON.

        Tolerant of:

        * Markdown-fenced JSON (```json { ... } ```).
        * Bare JSON objects anywhere in the response.
        * Surrounding prose ("Here you go: {...}").

        Args:
            raw_text: The LLM response text.

        Returns:
            Parsed dict, or ``None`` when nothing usable comes
            back. Callers should fall back to
            :meth:`_degraded_select` on ``None``.
        """
        if not raw_text:
            return None
        json_str = _extract_json_object(raw_text)
        if not json_str:
            return None
        try:
            parsed = json.loads(json_str)
        except (ValueError, TypeError):
            return None
        if not isinstance(parsed, dict):
            return None
        # Coerce ``selected`` / ``low_match`` to lists — model
        # may have dropped them when no skills qualified.
        if "selected" not in parsed:
            parsed["selected"] = []
        if "low_match" not in parsed:
            parsed["low_match"] = []
        return parsed
