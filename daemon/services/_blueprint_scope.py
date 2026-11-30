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
  ``file_refs`` (basename or path-prefix), paragraph text, and
  ``trigger_queries`` (per-blueprint +0.30 boost, same shape as the
  ``file_refs`` boost).
* **§4.3 scorer** — min-max normalised BM25 (mirroring
  ``daemon/services/blueprint_matcher.py:342-363``), computed PER PARAGRAPH
  over the AREA paragraphs (Core excluded), ADDITIVE with a pinned
  ``+0.30`` ``file_refs`` boost, capped at 1.0.
* **§4.4 Core** — ALWAYS ON, whole, never trimmed.
* **§4.5 fail-open** — eight rules; ANY of them returns today's full
  verbatim block (never a partial render).
* **§4.6 template** — the frozen render template (byte-level layout).

This module is a **LEAF**: standard library plus the neutral
``daemon._token_encoder`` leaf (no service-layer imports, no DB, no network,
no side effects at import time). The BM25 + tokenizer are local mirrors of
the production implementations (see :func:`_tokenize` / :func:`_bm25_score`)
— mirroring, not re-deriving, so the scoper stays importable from anywhere
without dragging the service import graph in.
"""

from __future__ import annotations

import logging
import math
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

# Phase 1a (tidier B2/B3): neutral leaves.
from .._token_encoder import (
    estimate_tokens_conservative,
    get_encoder,
)

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════
# Frozen constants
# ══════════════════════════════════════════════════════════════════════════

#: The scorer identifier — recorded in the T3b calibration artefact so a
#: re-calibration can tell whether the scoring implementation changed.
SCORER_ID: str = "minmax-bm25-paragraph-v1"

#: The canonical name of the scope-trim kill switch (M7 — single source).
#: ``daemon/services/context_messages.py`` and the harness import this
#: instead of re-declaring the string.
BLUEPRINT_SCOPE_ENV: str = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"

#: The FROZEN relevance threshold (τ). Calibrated by T3b on the committed
#: REAL corpus against the committed REAL 5-set fixture; see
#: ``tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json``.
#:
#: τ is a MIN-score threshold: τ 0.40 retains MORE paragraphs (the LESS
#: aggressive cut) and τ 0.70 retains FEWER (the MORE aggressive cut). Our
#: 28-text real corpus requires a HIGHER τ than the plan's 0.40, because a
#: LOWER τ keeps more paragraphs ⇒ a bigger render ⇒ the band is missed. The
#: rails are intact and the band is met (τ = 0.70 is the LOWEST swept value
#: that lands the AC13 mean ceiling; see the sweep in the calibration
#: artifact). §4.3-sanctioned deviation (plan: "τ ENVELOPE, not a
#: hard-coded value").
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
#: download whose cache (the tiktoken cache directory under the OS temp dir) is not durable, so resolving it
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


class BlueprintRowProtocol(Protocol):
    """The duck-typed shape of a matched blueprint row.

    TYPING ONLY — the runtime access stays ``getattr``-based so
    ``SimpleNamespace`` rows, dataclasses and mocks all keep working. The
    optional attributes (``triggers`` / ``trigger_queries``) may be absent.
    """

    id: str
    name: str
    kind: str
    content: str
    file_refs: list[str]
    score: float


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
_PARAGRAPH_INDEX_LOCK = threading.Lock()
#: Maximum number of distinct blueprint bodies cached by :func:`paragraph_index`.
#: A small bounded LRU-ish cache (cleared wholesale when full) keeps the
#: hot path allocation-free without unbounded memory growth.
_PARAGRAPH_INDEX_MAX_ENTRIES: int = 32


def paragraph_index(
    content: str,
) -> tuple[tuple[str, tuple[str, ...], dict[str, int]], ...]:
    """The cached ``(text, tokens, term counts)`` index of a blueprint body.

    Thread-safe: publication happens under ``_PARAGRAPH_INDEX_LOCK`` so a
    concurrent render cannot observe a half-built cache entry.
    """
    key = str(content or "")
    with _PARAGRAPH_INDEX_LOCK:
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
        if len(_PARAGRAPH_INDEX) >= _PARAGRAPH_INDEX_MAX_ENTRIES:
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


def file_refs_match(file_refs: object, path_tokens: list[str]) -> bool:
    """Whether a blueprint's ``file_refs`` intersect the inferred path tokens.

    §4.2 — the ``file_refs`` matching surface: **basename** OR
    **path-prefix** (the reference's directory prefix matches the token's
    directory prefix) OR the token is a directory prefix of the reference.
    """
    # TOTAL: a wrong-typed ``file_refs`` (e.g. an int) must not be iterated.
    if not isinstance(file_refs, (list, tuple)):
        return False
    refs = [str(ref) for ref in file_refs if str(ref or "").strip()]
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


def _trigger_queries_text(bp: BlueprintRowProtocol) -> str:
    """Extract the trigger-query text of a blueprint (duck-typed).

    §4.2 — ``trigger_queries`` is a MATCHING SURFACE (the plan lists it
    alongside ``file_refs`` and paragraph text). The matched row may carry
    them in two shapes (mirroring ``daemon/services/blueprint_matcher.py``,
    which reads ``getattr(t, "query_text", "")`` at :297-298):

    * a ``triggers`` sequence of objects exposing ``.query_text``;
    * a plain ``trigger_queries`` sequence of strings (or a single string).

    ABSENT ⇒ no trigger signal (the committed fixture carries NEITHER field,
    so on that fixture this boost is a no-op; production rows do carry them).
    The trigger signal is PER-BLUEPRINT (like the matcher's document
    composition), so it boosts that blueprint's paragraph scores.
    """
    triggers = _blueprint_attr(bp, "triggers", None)
    if isinstance(triggers, (list, tuple, set, frozenset)):
        parts = [str(getattr(t, "query_text", "") or "") for t in triggers]
        text = " ".join(p for p in parts if p.strip()).strip()
        if text:
            return text
    tq = _blueprint_attr(bp, "trigger_queries", None)
    if isinstance(tq, (list, tuple, set, frozenset)):
        parts = [str(x) for x in tq if str(x).strip()]
        text = " ".join(parts).strip()
        if text:
            return text
    if isinstance(tq, str) and tq.strip():
        return tq.strip()
    return ""


def row_is_malformed(bp: object) -> bool:
    """Whether a matched row is malformed (None row, or wrong-typed fields).

    A malformed row must DEGRADE, never raise: the scoper's fail-open
    contract requires that a bad row costs content, not the whole context
    block. ``None`` rows and wrong-typed ``name``/``kind``/``content``/
    ``file_refs`` fields are all counted here.
    """
    if bp is None:
        return True
    for attr in ("name", "kind", "content"):
        value = getattr(bp, attr, None)
        if value is not None and not isinstance(value, str):
            return True
    refs = getattr(bp, "file_refs", None)
    if refs is not None and not isinstance(refs, (list, tuple)):
        return True
    return False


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

def _measure_tokens(text: str) -> tuple[int, str]:
    """Measure ``text`` in tokens; returns ``(tokens, encoding_name)``.

    ``cl100k_base`` ONLY — via ``daemon._token_encoder.get_encoder()``, which
    NEVER touches ``tiktoken`` and NEVER performs a network fetch. If no
    encoder has been published yet (the boot warm is unawaited and may not
    have completed), the conservative byte-basis estimator is used and a
    ONE-TIME WARNING is emitted. This function never raises.
    """
    encoder = get_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(str(text))), "cl100k_base"
        except Exception as exc:  # noqa: BLE001 — degrade to the estimator
            # Log the exception TYPE only — never the text (it can carry
            # agent-readable content).
            logger.warning(
                "blueprint_scope: token encoding failed (%s); using the "
                "conservative byte-basis estimate",
                type(exc).__name__,
            )
    return estimate_tokens_conservative(str(text)), "bytes1"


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


def _blueprint_attr(bp: object, name: str, default: Any = "") -> Any:
    """Read a blueprint attribute defensively (duck-typed rows).

    TOTAL: a ``None`` row or a wrong-typed attribute never raises here —
    the value falls back to ``default``.
    """
    if bp is None:
        return default
    value = getattr(bp, name, default)
    return default if value is None else value


def safe_file_refs(bp: object) -> list[str]:
    """The row's ``file_refs`` as a list of strings — TOTAL.

    PUBLIC (shared with ``context_messages.py`` so the helper exists once).

    A missing, ``None`` or wrong-typed ``file_refs`` yields ``[]``; a
    wrong-typed value is never iterated (that would raise). Non-string
    elements are FILTERED OUT rather than stringified, so a mixed list like
    ``["ok", 7]`` yields ``["ok"]`` — a non-string ref must never render as
    a fake path.
    """
    refs = getattr(bp, "file_refs", None)
    if not isinstance(refs, (list, tuple)):
        return []
    return [ref for ref in refs if isinstance(ref, str)]


def _score_text(score: Any) -> str:
    """Format a blueprint score exactly like the full renderer (``{:.2f}``)."""
    try:
        return f"{float(score):.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _boosted_scores(
    area: list[BlueprintRowProtocol],
    area_paragraphs: list[list[_Paragraph]],
    raw: list[float],
    normalised: list[float],
    path_tokens: list[str],
    offsets: list[int],
    query_tokens: list[str],
) -> list[float]:
    """Apply the pinned ``file_refs`` (+0.30) and ``trigger_queries`` (+0.30)
    boosts to the paragraph scores.

    §4.2 / §4.3 — both boosts are ADDITIVE and capped at 1.0. They apply to
    PARAGRAPH scores and **never retain a whole blueprint by themselves**: each
    is only granted to paragraphs that already carry lexical evidence (a raw
    BM25 > 0). A blueprint whose signal matches but whose paragraphs share no
    term with the task text therefore stays omitted.

    * ``file_refs`` boost — fires when a blueprint's ``file_refs`` intersect
      the path tokens inferred from the task text (basename / path-prefix).
    * ``trigger_queries`` boost — fires when a blueprint's trigger queries
      share at least one token with the user query (mirroring the matcher's
      "content + trigger queries" BM25 document composition). Per-blueprint,
      the same shape as the file_refs boost.
    """
    scores = list(normalised)
    query_token_set = set(query_tokens)
    for pos, bp in enumerate(area):
        # --- file_refs boost ---
        refs = _blueprint_attr(bp, "file_refs", [])
        if refs and file_refs_match(refs, path_tokens):
            for offset, _paragraph in enumerate(area_paragraphs[pos]):
                index = offsets[pos] + offset
                if raw[index] <= 0:
                    continue
                scores[index] = min(1.0, scores[index] + FILE_REFS_BOOST)
        # --- trigger_queries boost (per-blueprint, same shape) ---
        trigger_text = _trigger_queries_text(bp)
        if trigger_text and (set(_tokenize(trigger_text)) & query_token_set):
            for offset, _paragraph in enumerate(area_paragraphs[pos]):
                index = offsets[pos] + offset
                if raw[index] <= 0:
                    continue
                scores[index] = min(1.0, scores[index] + FILE_REFS_BOOST)
    return scores


def _decide_fail_open(
    *,
    flat: list[_Paragraph],
    scores: list[float],
    area: list[BlueprintRowProtocol],
    retained: list[list[_Paragraph]],
    retained_trimmable: int,
    threshold: float,
    full_block_chars: int | None,
    scoped_text: str,
) -> str | None:
    """DECIDE phase (§4.5): which fail-open rule fires, or ``None``.

    Returns the rule identifier that fires, or ``None`` when the render is
    allowed to proceed. Order matters: rule 2 (scorer side) before rule 6
    (render side), rule 8 (oversized) before rule 3 (chars).
    """
    # rule 2 — the scorer side of the zero-contribution predicate
    if flat and max(scores) < threshold:
        return RULE_ZERO_PARAGRAPHS_CLEAR_TAU
    # rule 6 — the render side of the zero-contribution predicate
    if area and retained_trimmable == 0:
        return RULE_ZERO_CONTRIBUTION
    # rule 8 — a retained paragraph larger than the remaining budget
    for paragraph in (p for paragraphs in retained for p in paragraphs):
        if len(paragraph.text.encode("utf-8")) <= BUDGET_TOKENS_CL100K:
            continue
        tokens, _encoding = _measure_tokens(paragraph.text)
        if tokens > BUDGET_TOKENS_CL100K:
            return RULE_OVERSIZED_RETAINED_PARAGRAPH
    # rule 3 — scoping bought nothing
    if full_block_chars is not None and len(scoped_text) >= full_block_chars:
        return RULE_SCOPED_NOT_SMALLER
    return None


def build_scoped_blueprint_block(
    matched: list[BlueprintRowProtocol],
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

    all_rows = list(matched or [])
    # Malformed rows DEGRADE (never raise): count them — INCLUDING dropped
    # None rows, so they stay observable — and emit ONE summary log per call
    # (no per-row spam).
    malformed_rows = sum(1 for bp in all_rows if row_is_malformed(bp))
    if malformed_rows:
        detail["malformed_rows"] = malformed_rows
        logger.warning(
            "blueprint_scope: %d malformed matched row(s) degraded safely",
            malformed_rows,
        )

    # Drop None rows ONCE, before partitioning. _render_scoped receives THIS
    # filtered list, so area_pos[id(bp)] can never KeyError on a None row —
    # which would be swallowed by rule 4 and INFLATE the AC13 fallback rate.
    blueprints = [bp for bp in all_rows if bp is not None]

    core: list[BlueprintRowProtocol] = []
    area: list[BlueprintRowProtocol] = []
    for bp in blueprints:
        kind = str(_blueprint_attr(bp, "kind", "") or "")
        (core if kind == "core" else area).append(bp)

    # ── the AREA paragraphs (Core is excluded from scoring) ───────────
    area_paragraphs: list[list[_Paragraph]] = []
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
        area, area_paragraphs, raw, normalised, path_tokens, offsets, query_tokens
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

    # ── SCORE phase is complete above; DECIDE phase (§4.5) ─────────────
    text = _render_scoped(blueprints, core, area, area_paragraphs, retained)
    rule = _decide_fail_open(
        flat=flat,
        scores=scores,
        area=area,
        retained=retained,
        retained_trimmable=retained_trimmable,
        threshold=threshold,
        full_block_chars=full_block_chars,
        scoped_text=text,
    )
    if rule is not None:
        # Detail for the specific rule that fired.
        if rule == RULE_ZERO_PARAGRAPHS_CLEAR_TAU:
            detail["reason"] = "zero paragraphs cleared tau"
        elif rule == RULE_ZERO_CONTRIBUTION:
            detail["reason"] = (
                "the matcher admitted >= 1 area blueprint and the scoper retained "
                "zero trimmable paragraphs"
            )
        elif rule == RULE_OVERSIZED_RETAINED_PARAGRAPH:
            # Find the offending paragraph for diagnostics.
            for paragraph in (p for paragraphs in retained for p in paragraphs):
                if len(paragraph.text.encode("utf-8")) <= BUDGET_TOKENS_CL100K:
                    continue
                toks, enc = _measure_tokens(paragraph.text)
                if toks > BUDGET_TOKENS_CL100K:
                    detail["reason"] = (
                        f"a retained paragraph measures {toks} tok ({enc}) — larger "
                        f"than the remaining budget ({BUDGET_TOKENS_CL100K})"
                    )
                    detail["oversized_paragraph_tokens"] = toks
                    detail["oversized_paragraph_encoding"] = enc
                    break
        elif rule == RULE_SCOPED_NOT_SMALLER:
            detail["reason"] = (
                f"the scoped block ({len(text)} chars) is not smaller than the full "
                f"block ({full_block_chars} chars)"
            )
        return ScopeOutcome(None, rule, detail)

    # ── RENDER phase (plan §4.6 — the frozen template) ────────────────
    detail["scoped_chars"] = len(text)
    detail["reason"] = "scoped"
    return ScopeOutcome(text, None, detail)


# ══════════════════════════════════════════════════════════════════════════
# §4.6 frozen render template — a SINGLE NAMED CONSTANT set (M8).
# The SHAPE is FROZEN: the per-receiver sha256 values (scoped
# 9ab83b80e7993b4c…, compact e6f46df4ab480702…, full 2492177ede62aa4e…)
# MUST be unchanged by any edit here. Only these constants may be referenced
# by the renderer; do not inline a parallel f-string.
# ══════════════════════════════════════════════════════════════════════════
_SCOPED_HEADER = "Matched Project Blueprints (scoped — {retained} of {total} sections retained):"
_SCOPED_DIVIDER = "--- {name} ---"
_SCOPED_FILE_REFS = "For more detail read: {refs}"
_SCOPED_OMITTED_BLUEPRINT = "\u2713 {name} (score: {score}, source: {source}) \u2014 {k} sections omitted"
_SCOPED_OMITTED_PARAGRAPH = "- {title}"


def _render_scoped(
    blueprints: list[BlueprintRowProtocol],
    core: list[BlueprintRowProtocol],
    area: list[BlueprintRowProtocol],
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
        _SCOPED_HEADER.format(retained=retained_sections, total=total_sections),
    ]

    for bp in blueprints:
        kind = str(_blueprint_attr(bp, "kind", "") or "")
        if kind == "core":
            lines.append(_SCOPED_DIVIDER.format(name=_blueprint_attr(bp, "name", "")))
            lines.append(str(_blueprint_attr(bp, "content", "")))
            refs = safe_file_refs(bp)
            if refs:
                lines.append(_SCOPED_FILE_REFS.format(refs=", ".join(refs)))
            continue
        pos = area_pos[id(bp)]
        kept = retained[pos]
        if not kept:
            continue
        lines.append(_SCOPED_DIVIDER.format(name=_blueprint_attr(bp, "name", "")))
        for index, paragraph in enumerate(kept):
            if index:
                lines.append("")
            lines.append(paragraph.text)
        refs = safe_file_refs(bp)
        if refs:
            lines.append(_SCOPED_FILE_REFS.format(refs=", ".join(refs)))

    # The omitted index — one "✓" line per OMITTED blueprint.
    for pos, bp in enumerate(area):
        if retained[pos]:
            continue
        omitted = len(area_paragraphs[pos])
        # Only AREA blueprints reach the omitted index (Core is force-included
        # and never omitted), so the source tag is always "matched".
        source = "matched"
        lines.append(
            _SCOPED_OMITTED_BLUEPRINT.format(
                name=_blueprint_attr(bp, "name", ""),
                score=_score_text(_blueprint_attr(bp, "score", 0.0)),
                source=source,
                k=omitted,
            )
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
            lines.append(_SCOPED_OMITTED_PARAGRAPH.format(title=paragraph_title(paragraph.text)))

    return "\n".join(lines)


__all__ = [
    "ALL_RULES",
    "BLUEPRINT_SCOPE_ENV",
    "BlueprintRowProtocol",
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
    "row_is_malformed",
    "safe_file_refs",
    "split_paragraphs",
]
