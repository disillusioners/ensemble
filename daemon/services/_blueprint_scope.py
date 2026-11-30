"""Phase 1a — blueprint SCOPE-TRIM for roles WITHOUT ``blueprint_get``.

A role that cannot call ``blueprint_get`` receives the whole matched blueprint
set verbatim (measured: 6,905 tokens on the live 5-blueprint set) and
can never pull the rest on demand. This module implements the scoped
alternative: keep the paragraphs that are relevant to the task text, drop the
rest, and list what was dropped — WITHOUT ever injecting less than the role
needs.

Contract (``phase1a-plan.md`` §4, §5):

* **§4.1 scoping unit** — a blueprint PARAGRAPH (``content`` split on blank
  lines). Retention granularity is WHOLE-paragraph; a paragraph is never
  partially truncated (anti front-slice).
* **§4.2 relevance inputs** — ``user_query`` ONLY (no path list reaches the
  seam). Path tokens are INFERRED from the task text. Matching surfaces:
  ``file_refs`` (basename or path-prefix) and paragraph text.
* **§4.3 scorer** — min-max normalised BM25 (mirroring
  ``daemon/services/blueprint_matcher.py:342-363``), computed PER PARAGRAPH
  over the AREA paragraphs (Core excluded), ADDITIVE with a pinned
  ``+0.30`` ``file_refs`` boost, capped at 1.0.
* **§4.4 Core** — ALWAYS ON, whole, never trimmed.
* **§4.5 fail-open** — eight rules; ANY of them returns today's full
  verbatim block (never a partial render).
* **§4.6 template** — the frozen render template (byte-level layout).

This module is a **LEAF**: standard library only, no daemon imports, no DB, no
network, no side effects at import time. The BM25 + tokenizer are local
mirrors of the production implementations (see :func:`_tokenize` /
:func:`_bm25_score`) — mirroring, not re-deriving, so the scoper stays
importable from anywhere without dragging the service import graph in.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

# ══════════════════════════════════════════════════════════════════════════
# Frozen constants
# ══════════════════════════════════════════════════════════════════════════

#: The scorer identifier — recorded in the T3b calibration artefact so a
#: re-calibration can tell whether the scoring implementation changed.
SCORER_ID: str = "minmax-bm25-paragraph-v1"

#: The FROZEN relevance threshold (τ). Calibrated by T3b on the committed
#: REAL corpus against the committed REAL 5-set fixture; see
#: ``tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json``.
#:
#: τ = 0.70 is a DEVIATION from the plan's 0.40 reference point, taken with
#: the sweep evidence (plan §4.3 "τ ENVELOPE, not a hard-coded value"): the
#: committed 28-text corpus falls back on 4 texts (14.3 %, the §4.5 rule-1
#: floor), so every fallback pays the full 6,905 tok and drags the MEAN up
#: hard, while the corpus' task texts are this project's OWN architectural
#: text — the paragraphs that genuinely match ARE the large ones.
SCOPE_TAU: float = 0.70

#: §4.3 — the pinned ``file_refs`` boost. Applied to PARAGRAPH scores; it
#: NEVER retains a whole blueprint by itself (see :func:`_boosted_scores`).
FILE_REFS_BOOST: float = 0.30

#: §4.5 rule 1 — the task-text floor ("< 6 tokens or < 40 chars").
FLOOR_TOKENS: int = 6
FLOOR_CHARS: int = 40

#: §4.6 — the paragraph-title head cap ("100 chars + '…'"), so every title
#: is at most 101 characters long.
TITLE_MAX_CHARS: int = 100

#: §4.5 rule 8 — the budget left for TRIMMABLE content once Core is
#: force-included: the band ceiling (3,452 tok) minus the measured Core render
#: (1,096 / 1,087 tokens on the two bases). A RETAINED paragraph larger than
#: this cannot be trimmed ⇒ today's full block.
#:
#: PRODUCTION BASIS = ``cl100k_base`` ONLY — the daemon resolves that encoder
#: in-process at boot, while o200k_base is a SEPARATE ~3.6 MB tiktoken
#: download whose cache (/tmp/data-gym-cache) is not durable, so resolving it
#: here would put a NETWORK FETCH (no timeout) inside the injection path. The
#: constant below is the cl100k_base equivalent, scaled by the MEASURED
#: Core-render pair: 2356 × 1087/1096 = 2338.
BUDGET_TOKENS_CL100K: int = 2338

#: The fail-open rule identifiers (plan §4.5). Each rule is individually
#: reachable — the scoper reports the rule that fired.
RULE_TASK_TEXT_BELOW_FLOOR: str = "rule1_task_text_below_floor"
RULE_ZERO_PARAGRAPHS_CLEAR_TAU: str = "rule2_zero_paragraphs_clear_tau"
RULE_SCOPED_NOT_SMALLER: str = "rule3_scoped_not_smaller_than_full"
RULE_SCOPER_EXCEPTION: str = "rule4_scoper_exception"
RULE_SCOPE_SWITCH_OFF: str = "rule5_scope_switch_off"
RULE_ZERO_CONTRIBUTION: str = "rule6_zero_contribution"
RULE_AMBIGUOUS_CAPABILITY: str = "rule7_ambiguous_capability"
RULE_OVERSIZED_RETAINED_PARAGRAPH: str = "rule8_oversized_retained_paragraph"

#: Every rule identifier, in plan order.
ALL_RULES: tuple[str, ...] = (
    RULE_TASK_TEXT_BELOW_FLOOR,
    RULE_ZERO_PARAGRAPHS_CLEAR_TAU,
    RULE_SCOPED_NOT_SMALLER,
    RULE_SCOPER_EXCEPTION,
    RULE_SCOPE_SWITCH_OFF,
    RULE_ZERO_CONTRIBUTION,
    RULE_AMBIGUOUS_CAPABILITY,
    RULE_OVERSIZED_RETAINED_PARAGRAPH,
)


# ══════════════════════════════════════════════════════════════════════════
# Outcomes
# ══════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class ScopeOutcome:
    """The result of one scoping attempt.

    Attributes:
        text: The scoped block, or ``None`` when a fail-open rule fired (the
            caller then renders today's full verbatim block).
        rule: The identifier of the fail-open rule that fired, or ``None``
            when the render was scoped.
        detail: Diagnostics (τ, per-blueprint counts, measured sizes).
    """

    text: str | None
    rule: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def scoped(self) -> bool:
        """Whether a scoped block was produced."""
        return self.text is not None


# ══════════════════════════════════════════════════════════════════════════
# Tokenizer + BM25 — local mirrors of the production implementations
# ══════════════════════════════════════════════════════════════════════════


def _tokenize(text: str) -> list[str]:
    """Lowercase and split on non-alphanumeric boundaries.

    Mirrors ``daemon/services/skill_search_service.py:201-225`` (``_tokenize``)
    EXACTLY — the same regex, the same lower-casing, the same empty-token
    drop — so the paragraph scorer ranks on the same terms the blueprint
    matcher does.
    """
    return [tok for tok in re.split(r"[^a-z0-9]+", str(text).lower()) if tok]


def _bm25_score(
    query_tokens: list[str],
    doc_tokens: list[str],
    doc_freqs: dict[str, int],
    total_docs: int,
    avg_doc_len: float,
    k1: float = 1.5,
    b: float = 0.75,
    doc_counts: dict[str, int] | None = None,
) -> float:
    """Standard BM25 score of one document against the query terms.

    Mirrors ``daemon/services/skill_search_service.py:228-290`` (``_bm25_score``)
    EXACTLY — the same IDF smoothing, the same length normalisation, the same
    ``k1``/``b`` defaults.

    ``doc_counts`` is an optional pre-computed term-frequency map (the
    paragraph index caches it); when omitted it is derived from
    ``doc_tokens`` exactly as the production implementation does.
    """
    doc_len = len(doc_tokens)
    if doc_len == 0:
        return 0.0
    if doc_counts is None:
        doc_counts = {}
        for token in doc_tokens:
            doc_counts[token] = doc_counts.get(token, 0) + 1
    score = 0.0
    for term in query_tokens:
        tf = doc_counts.get(term, 0)
        if tf == 0:
            continue
        df = doc_freqs.get(term, 0)
        idf = math.log((total_docs - df + 0.5) / (df + 0.5) + 1)
        length_norm = 1 - b + b * (doc_len / avg_doc_len)
        score += idf * (tf * (k1 + 1)) / (tf + k1 * length_norm)
    return score


def _min_max_normalise(raw: list[float]) -> list[float]:
    """Min-max normalise raw BM25 scores into ``[0, 1]``.

    Mirrors ``daemon/services/blueprint_matcher.py:342-363``:

    * ``span > 0`` → ``(raw - min) / span``;
    * ``span == 0`` and the common value is > 0 → ``1.0`` (the matcher's G6
      edge: a non-zero score means relevant terms);
    * ``span == 0`` and the common value is 0 → ``0.0`` (genuinely zero).
    """
    if not raw:
        return []
    low = min(raw)
    high = max(raw)
    span = high - low
    if span > 0:
        return [(value - low) / span for value in raw]
    if high > 0:
        return [1.0 for _ in raw]
    return [0.0 for _ in raw]


# ══════════════════════════════════════════════════════════════════════════
# Paragraphs
# ══════════════════════════════════════════════════════════════════════════

_BLANK_LINE_RE = re.compile(r"\n\s*\n")


def split_paragraphs(content: str) -> list[str]:
    """Split a blueprint body into paragraphs (blank-line separated).

    §4.1 — the scoping unit. The split is on blank lines; each paragraph is
    stripped (so it stays a verbatim substring of the source content) and
    empty paragraphs are dropped.
    """
    if not content:
        return []
    return [chunk.strip() for chunk in _BLANK_LINE_RE.split(str(content)) if chunk.strip()]


#: The cached per-blueprint paragraph index: ``content`` → the paragraphs with
#: their tokens and term counts. The index is QUERY-INDEPENDENT, so it is
#: computed once per blueprint body and reused across renders (the scoper's
#: cost budget is 2 ms per render; the tokenisation is the dominant cost).
_PARAGRAPH_INDEX: dict[str, tuple[tuple[str, tuple[str, ...], dict[str, int]], ...]] = {}
_PARAGRAPH_INDEX_LIMIT: int = 32


def paragraph_index(
    content: str,
) -> tuple[tuple[str, tuple[str, ...], dict[str, int]], ...]:
    """The cached ``(text, tokens, term counts)`` index of a blueprint body."""
    key = str(content or "")
    cached = _PARAGRAPH_INDEX.get(key)
    if cached is not None:
        return cached
    paragraphs: list[tuple[str, tuple[str, ...], dict[str, int]]] = []
    for text in split_paragraphs(key):
        tokens = tuple(_tokenize(text))
        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        paragraphs.append((text, tokens, counts))
    if len(_PARAGRAPH_INDEX) >= _PARAGRAPH_INDEX_LIMIT:
        _PARAGRAPH_INDEX.clear()
    _PARAGRAPH_INDEX[key] = tuple(paragraphs)
    return _PARAGRAPH_INDEX[key]


_TITLE_SENTENCE_RE = re.compile(r"^(.+?[.!?])(?:\s+|$)", re.DOTALL)


def paragraph_title(text: str) -> str:
    """The omitted-index title of a paragraph.

    §4.6 — the FIRST SENTENCE, whitespace-collapsed, head-capped at 100 chars
    plus "…" (so every title is <= 101 characters).
    """
    collapsed = " ".join(str(text or "").split())
    match = _TITLE_SENTENCE_RE.match(collapsed)
    title = match.group(1) if match else collapsed
    if len(title) > TITLE_MAX_CHARS:
        title = title[:TITLE_MAX_CHARS] + "…"
    return title


# ══════════════════════════════════════════════════════════════════════════
# Path inference (the only relevance input besides the paragraph text)
# ══════════════════════════════════════════════════════════════════════════

#: A path-like token: one or more ``/``-separated segments. The look-behind /
#: look-ahead keep the match from starting or ending mid-path.
_PATH_TOKEN_RE = re.compile(
    r"(?<![\w./-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+/?)(?![\w./-])"
)


def _looks_like_path(token: str) -> bool:
    """Whether an inferred token is path-shaped enough to match a ``file_ref``.

    Keeps ``and/or``-style prose out of the reference set while still
    admitting directory tokens (``daemon/services/``) and extension-less
    paths (``daemon/services``).
    """
    trimmed = token.rstrip("/")
    if not trimmed:
        return False
    last = trimmed.rsplit("/", 1)[-1]
    if "." in last:
        extension = last.rsplit(".", 1)[-1]
        if extension.isalnum() and 1 <= len(extension) <= 8:
            return True
    # A directory-ish token: at least two segments, the last one non-trivial.
    return trimmed.count("/") >= 1 and len(last) >= 2


def infer_path_tokens(text: str) -> list[str]:
    """Infer path-like tokens from the task text.

    §4.2 — no path list reaches the seam, so the paths are INFERRED from the
    task text: file paths (``daemon/services/context_messages.py``) and
    directory tokens (``daemon/services/``).
    """
    seen: list[str] = []
    for match in _PATH_TOKEN_RE.finditer(str(text or "")):
        token = match.group(1)
        if not _looks_like_path(token):
            continue
        if token not in seen:
            seen.append(token)
    return seen


def _basename(path: str) -> str:
    """The last segment of a path (``""`` for an empty path)."""
    trimmed = str(path or "").rstrip("/")
    return trimmed.rsplit("/", 1)[-1] if trimmed else ""


def _dirname(path: str) -> str:
    """The directory prefix of a path (``""`` when there is none)."""
    trimmed = str(path or "").rstrip("/")
    if "/" not in trimmed:
        return ""
    return trimmed.rsplit("/", 1)[0]


def file_refs_match(file_refs: Any, path_tokens: list[str]) -> bool:
    """Whether a blueprint's ``file_refs`` intersect the inferred path tokens.

    §4.2 — the ``file_refs`` matching surface: **basename** OR
    **path-prefix** (the reference's directory prefix matches the token's
    directory prefix) OR the token is a directory prefix of the reference.
    """
    refs = [str(ref) for ref in (file_refs or []) if str(ref or "").strip()]
    if not refs or not path_tokens:
        return False
    for ref in refs:
        ref_base = _basename(ref)
        ref_dir = _dirname(ref)
        for token in path_tokens:
            if ref_base and ref_base == _basename(token):
                return True
            if token.endswith("/") and ref.startswith(token):
                return True
            token_dir = _dirname(token)
            if token_dir and ref_dir and token_dir == ref_dir:
                return True
    return False


# ══════════════════════════════════════════════════════════════════════════
# Capability (plan §4.5 rule 7)
# ══════════════════════════════════════════════════════════════════════════


def capability_is_ambiguous(agent_meta: Any) -> bool:
    """Whether the role's capability is AMBIGUOUS (plan §4.5 rule 7).

    ``tools.allow`` empty or absent ⇒ the runtime grants EVERY tool
    (``daemon/registry.py:124``) ⇒ the role may in fact hold
    ``blueprint_get`` while the gate says it does not. Such a role is NEVER
    scoped — the fail-open direction is the safe one.

    A missing ``agent_meta`` is treated as ambiguous (the safe direction).
    """
    if agent_meta is None:
        return True
    tools = getattr(agent_meta, "tools", None)
    if isinstance(tools, dict):
        allow = tools.get("allow")
    else:
        allow = getattr(tools, "allow", None)
    if not isinstance(allow, (list, tuple, set, frozenset)):
        return True
    return len(allow) == 0


def clears_task_text_floor(text: str) -> bool:
    """Whether the task text clears the §4.5 rule-1 floor.

    The floor is "< 6 tokens or < 40 chars" — the token count is the
    whitespace-split count, matching the harness' rule-1 attribution
    (``tests/benchmarks/measure_tokens.py`` ``RULE1_FLOOR_TOKENS`` /
    ``RULE1_FLOOR_CHARS``).
    """
    cleaned = str(text or "")
    if len(cleaned) < FLOOR_CHARS:
        return False
    return len(cleaned.split()) >= FLOOR_TOKENS


# ══════════════════════════════════════════════════════════════════════════
# Token measurement (plan §4.5 rule 8)
# ══════════════════════════════════════════════════════════════════════════

_ENCODERS: dict[str, Any] = {}


def _measure_tokens(text: str) -> tuple[int, str]:
    """Measure ``text`` in tokens; returns ``(tokens, encoding_name)``.

    ``cl100k_base`` ONLY — the encoder the daemon already resolves in-process
    at boot; o200k_base is never resolved here because it is a separate
    ~3.6 MB tiktoken download (no timeout) that would put a NETWORK FETCH
    inside the context-assembly path.

    If the encoder cannot be loaded at all, a conservative 3-chars-per-token
    estimate is used — it OVER-counts, so the budget check trips more
    readily and the scoper fails OPEN. This function never raises.
    """
    encoder = _ENCODERS.get("cl100k_base")
    if encoder is None:
        try:
            import tiktoken  # noqa: PLC0415 — lazy: keeps this module a leaf

            encoder = tiktoken.get_encoding("cl100k_base")
        except Exception:  # noqa: BLE001 — any encoder failure degrades
            encoder = False
        _ENCODERS["cl100k_base"] = encoder
    if encoder:
        try:
            return len(encoder.encode(str(text))), "cl100k_base"
        except Exception:  # noqa: BLE001 — degrade to the estimate
            pass
    return (len(str(text)) + 2) // 3, "chars3"


# ══════════════════════════════════════════════════════════════════════════
# The scoper
# ══════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, eq=False)
class _Paragraph:
    """One paragraph of one AREA blueprint."""

    blueprint_pos: int
    index: int
    text: str
    tokens: tuple[str, ...]
    counts: dict[str, int]


def _blueprint_attr(bp: Any, name: str, default: Any = "") -> Any:
    """Read a blueprint attribute defensively (duck-typed rows)."""
    value = getattr(bp, name, default)
    return default if value is None else value


def _score_text(score: Any) -> str:
    """Format a blueprint score exactly like the full renderer (``{:.2f}``)."""
    try:
        return f"{float(score):.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _boosted_scores(
    area: list[Any],
    area_paragraphs: list[list[_Paragraph]],
    raw: list[float],
    normalised: list[float],
    path_tokens: list[str],
    offsets: list[int],
) -> list[float]:
    """Apply the pinned ``file_refs`` boost to the paragraph scores.

    §4.3 — the boost is ADDITIVE (+0.30) and capped at 1.0. It applies to
    PARAGRAPH scores and **never retains a whole blueprint by itself**: it is
    only granted to paragraphs that already carry lexical evidence (a raw
    BM25 > 0). A blueprint whose ``file_refs`` match but whose paragraphs
    share no term with the task text therefore stays omitted.
    """
    scores = list(normalised)
    for pos, bp in enumerate(area):
        refs = _blueprint_attr(bp, "file_refs", [])
        if not refs:
            continue
        if not file_refs_match(refs, path_tokens):
            continue
        for offset, _paragraph in enumerate(area_paragraphs[pos]):
            index = offsets[pos] + offset
            if raw[index] <= 0:
                continue
            scores[index] = min(1.0, scores[index] + FILE_REFS_BOOST)
    return scores


def build_scoped_blueprint_block(
    matched: list,
    user_query: str,
    *,
    agent_meta: Any = None,
    full_block_chars: int | None = None,
    tau: float | None = None,
) -> ScopeOutcome:
    """Build the scoped blueprint block, or fail open.

    Args:
        matched: The matcher's rows (duck-typed: ``name``, ``kind``,
            ``content``, ``file_refs``, ``score``).
        user_query: The task text — the ONLY relevance input (§4.2).
        agent_meta: The recipient's agent metadata (rule 7 — capability).
        full_block_chars: The character length of today's full verbatim
            block (rule 3 — "scoping bought nothing"). ``None`` skips the
            check.
        tau: Override the frozen :data:`SCOPE_TAU` (the T3b calibration
            sweep only; production never overrides it).

    Returns:
        A :class:`ScopeOutcome`. ``text`` is ``None`` when a fail-open rule
        fired — the caller then renders today's full verbatim block.
    """
    threshold = SCOPE_TAU if tau is None else float(tau)
    detail: dict[str, Any] = {"tau": threshold, "scorer": SCORER_ID}

    # ── rule 1 — the task-text floor ──────────────────────────────────
    if not clears_task_text_floor(user_query):
        detail["reason"] = "task text below the floor (< 6 tokens or < 40 chars)"
        return ScopeOutcome(None, RULE_TASK_TEXT_BELOW_FLOOR, detail)

    # ── rule 7 — ambiguous capability ─────────────────────────────────
    if capability_is_ambiguous(agent_meta):
        detail["reason"] = "role capability is ambiguous (tools.allow empty/absent)"
        return ScopeOutcome(None, RULE_AMBIGUOUS_CAPABILITY, detail)

    blueprints = list(matched or [])
    core: list[Any] = []
    area: list[Any] = []
    for bp in blueprints:
        kind = str(_blueprint_attr(bp, "kind", "") or "")
        (core if kind == "core" else area).append(bp)

    # ── the AREA paragraphs (Core is excluded from scoring) ───────────
    area_paragraphs: list[list[_Paragraph]] = []
    offsets: list[int] = []
    for pos, bp in enumerate(area):
        paragraphs: list[_Paragraph] = []
        index_of = paragraph_index(_blueprint_attr(bp, "content", ""))
        for index, (text, tokens, counts) in enumerate(index_of):
            paragraphs.append(_Paragraph(pos, index, text, tokens, counts))
        area_paragraphs.append(paragraphs)
    flat = [p for paragraphs in area_paragraphs for p in paragraphs]
    offsets = []
    running = 0
    for paragraphs in area_paragraphs:
        offsets.append(running)
        running += len(paragraphs)

    query_tokens = _tokenize(user_query)
    raw: list[float] = []
    normalised: list[float] = []
    if flat:
        doc_freqs: dict[str, int] = {}
        for paragraph in flat:
            for term in query_tokens:
                if term in paragraph.counts:
                    doc_freqs[term] = doc_freqs.get(term, 0) + 1
        total_docs = len(flat)
        total_tokens = sum(len(p.tokens) for p in flat)
        avg_doc_len = total_tokens / total_docs if total_docs else 1.0
        raw = [
            _bm25_score(
                query_tokens,
                list(p.tokens),
                doc_freqs,
                total_docs,
                avg_doc_len,
                doc_counts=p.counts,
            )
            for p in flat
        ]
        normalised = _min_max_normalise(raw)

    path_tokens = infer_path_tokens(user_query)
    scores = _boosted_scores(
        area, area_paragraphs, raw, normalised, path_tokens, offsets
    )

    # ── retention (whole paragraphs only) ─────────────────────────────
    retained: list[list[_Paragraph]] = [[] for _ in area]
    for index, paragraph in enumerate(flat):
        if scores[index] >= threshold:
            retained[paragraph.blueprint_pos].append(paragraph)
    retained_trimmable = sum(len(paragraphs) for paragraphs in retained)
    detail["path_tokens"] = path_tokens
    detail["retained_trimmable_paragraphs"] = retained_trimmable
    detail["area_paragraphs"] = len(flat)

    # ── rule 2 — the SCORER side of the zero-contribution predicate ───
    if flat and max(scores) < threshold:
        detail["reason"] = "zero paragraphs cleared tau"
        return ScopeOutcome(None, RULE_ZERO_PARAGRAPHS_CLEAR_TAU, detail)

    # ── rule 6 — the RENDER side of the zero-contribution predicate ───
    if area and retained_trimmable == 0:
        detail["reason"] = (
            "the matcher admitted >= 1 area blueprint and the scoper retained "
            "zero trimmable paragraphs"
        )
        return ScopeOutcome(None, RULE_ZERO_CONTRIBUTION, detail)

    # ── rule 8 — a retained paragraph larger than the remaining budget ─
    for paragraph in (p for paragraphs in retained for p in paragraphs):
        # PROVABLE shortcut (cl100k_base basis): a token covers at least one
        # character, so a body of N characters is at most N tokens. A
        # paragraph no longer than the budget (2,338 tok cl100k_base) can
        # therefore never EXCEED it, and needs no measurement. Only a longer
        # paragraph is measured — and the measurement is cl100k_base only
        # (never a network fetch; see :func:`_measure_tokens`).
        if len(paragraph.text) <= BUDGET_TOKENS_CL100K:
            continue
        tokens, encoding = _measure_tokens(paragraph.text)
        if tokens > BUDGET_TOKENS_CL100K:
            detail["reason"] = (
                f"a retained paragraph measures {tokens} tok ({encoding}) — larger "
                f"than the remaining budget ({BUDGET_TOKENS_CL100K})"
            )
            detail["oversized_paragraph_tokens"] = tokens
            detail["oversized_paragraph_encoding"] = encoding
            return ScopeOutcome(None, RULE_OVERSIZED_RETAINED_PARAGRAPH, detail)

    # ── the render (plan §4.6 — the frozen template) ──────────────────
    text = _render_scoped(blueprints, core, area, area_paragraphs, retained)
    detail["scoped_chars"] = len(text)

    # ── rule 3 — scoping bought nothing ───────────────────────────────
    if full_block_chars is not None and len(text) >= full_block_chars:
        detail["reason"] = (
            f"the scoped block ({len(text)} chars) is not smaller than the full "
            f"block ({full_block_chars} chars)"
        )
        return ScopeOutcome(None, RULE_SCOPED_NOT_SMALLER, detail)

    detail["reason"] = "scoped"
    return ScopeOutcome(text, None, detail)


def _render_scoped(
    blueprints: list[Any],
    core: list[Any],
    area: list[Any],
    area_paragraphs: list[list[_Paragraph]],
    retained: list[list[_Paragraph]],
) -> str:
    """Render the scoped block (plan §4.6 — the frozen template).

    ``Matched Project Blueprints (scoped — {retained} of {total} sections retained):``
    ``--- {name} ---``
    ``{paragraph text — WHOLE, verbatim}``
    ``For more detail read: {file_refs}``
    ``[omitted index]``
    ``✓ {name} (score: {score:.2f}, source: {source}) — {k} sections omitted``
    ``- {title}``

    * The Core blueprint is force-included WHOLE (§4.4).
    * The ``For more detail read:`` line is kept for RETAINED blueprints and
      omitted for omitted ones.
    * The index carries titles only — never a blueprint id, never a
      ``blueprint_get`` pointer.
    """
    total_sections = 0
    for bp in blueprints:
        total_sections += len(paragraph_index(_blueprint_attr(bp, "content", "")))
    retained_sections = 0
    for bp in core:
        retained_sections += len(paragraph_index(_blueprint_attr(bp, "content", "")))
    for paragraphs in retained:
        retained_sections += len(paragraphs)

    # Identity map — two blueprints may compare EQUAL, so positions are keyed
    # by object identity, never by ``==``.
    area_pos = {id(bp): pos for pos, bp in enumerate(area)}

    lines: list[str] = [
        f"Matched Project Blueprints (scoped — {retained_sections} of "
        f"{total_sections} sections retained):"
    ]

    for bp in blueprints:
        kind = str(_blueprint_attr(bp, "kind", "") or "")
        if kind == "core":
            lines.append(f"--- {_blueprint_attr(bp, 'name', '')} ---")
            lines.append(str(_blueprint_attr(bp, "content", "")))
            refs = _blueprint_attr(bp, "file_refs", [])
            if refs:
                lines.append(f"For more detail read: {', '.join(str(r) for r in refs)}")
            continue
        pos = area_pos[id(bp)]
        kept = retained[pos]
        if not kept:
            continue
        lines.append(f"--- {_blueprint_attr(bp, 'name', '')} ---")
        for index, paragraph in enumerate(kept):
            if index:
                lines.append("")
            lines.append(paragraph.text)
        refs = _blueprint_attr(bp, "file_refs", [])
        if refs:
            lines.append(f"For more detail read: {', '.join(str(r) for r in refs)}")

    # The omitted index — one "✓" line per OMITTED blueprint.
    for pos, bp in enumerate(area):
        if retained[pos]:
            continue
        omitted = len(area_paragraphs[pos])
        source = "core" if str(_blueprint_attr(bp, "kind", "") or "") == "core" else "matched"
        lines.append(
            f"✓ {_blueprint_attr(bp, 'name', '')} "
            f"(score: {_score_text(_blueprint_attr(bp, 'score', 0.0))}, source: {source}) "
            f"— {omitted} sections omitted"
        )

    # One "- {title}" line per omitted paragraph INSIDE a retained blueprint.
    for pos, bp in enumerate(area):
        kept = retained[pos]
        if not kept:
            continue
        kept_texts = {paragraph.text for paragraph in kept}
        for paragraph in area_paragraphs[pos]:
            if paragraph.text in kept_texts:
                continue
            lines.append(f"- {paragraph_title(paragraph.text)}")

    return "\n".join(lines)


__all__ = [
    "ALL_RULES",
    "BUDGET_TOKENS_CL100K",
    "FILE_REFS_BOOST",
    "FLOOR_CHARS",
    "FLOOR_TOKENS",
    "RULE_AMBIGUOUS_CAPABILITY",
    "RULE_OVERSIZED_RETAINED_PARAGRAPH",
    "RULE_SCOPE_SWITCH_OFF",
    "RULE_SCOPED_NOT_SMALLER",
    "RULE_SCOPER_EXCEPTION",
    "RULE_TASK_TEXT_BELOW_FLOOR",
    "RULE_ZERO_CONTRIBUTION",
    "RULE_ZERO_PARAGRAPHS_CLEAR_TAU",
    "SCOPE_TAU",
    "SCORER_ID",
    "ScopeOutcome",
    "TITLE_MAX_CHARS",
    "build_scoped_blueprint_block",
    "capability_is_ambiguous",
    "clears_task_text_floor",
    "file_refs_match",
    "infer_path_tokens",
    "paragraph_index",
    "paragraph_title",
    "split_paragraphs",
]
