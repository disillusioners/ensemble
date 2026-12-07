"""Transport-safe fingerprinting of cl100k_base special tokens.

Motivation
----------
cl100k_base (the daemon's token encoder) has a small set of *special* tokens
(e.g. ``<|endoftext|>``). When such a literal appears in a payload,
``tiktoken``'s ``encode()`` raises ``ValueError`` under the default
``disallowed_special="all"``. The daemon's error-reporting helpers historically
ran the raw token string through an HTML-tag stripper
(``re.sub(r"<[^>]+>", ...)``) that DELETED it, so a special token rendered
EMPTY in transport and the defect was invisible in the logs.

This module provides ONE transport-safe identifier for a matched special token
that never contains the raw ``<...>`` form, so it survives any transport that
mangles angle brackets.

Fingerprint format
------------------
    cl100k_special idx=<n> len=<bytes> sha256=<16-hex>

``idx`` is the token's 0-based position in the cl100k_base special-token set
**sorted by UTF-8 bytes ascending** (a stable, documented ordering for a given
tokenizer contract). The ordering-independent authority is the ``sha256``
prefix of the token's UTF-8 bytes. Example (``<|endoftext|>``)::

    cl100k_special idx=1 len=13 sha256=3d0c1cf596181258
"""

from __future__ import annotations

import hashlib

# cl100k_base's special tokens (stable public OpenAI tokenizer contract).
_CL100K_SPECIAL_TOKENS: tuple[str, ...] = (
    "<|endoftext|>",
    "<|fim_prefix|>",
    "<|fim_middle|>",
    "<|fim_suffix|>",
    "<|endofprompt|>",
)

# Deterministic ordinal: sorted by UTF-8 bytes ascending.
_SPECIAL_TOKENS_BY_BYTES: tuple[str, ...] = tuple(
    sorted(_CL100K_SPECIAL_TOKENS, key=lambda t: t.encode("utf-8"))
)
_SPECIAL_INDEX: dict[str, int] = {
    tok: i for i, tok in enumerate(_SPECIAL_TOKENS_BY_BYTES)
}

# Every special token begins with this 2-char prefix. One substring scan is the
# cheap fast-path guard so token-free text pays almost nothing.
_SPECIAL_PREFIX = "<|"

assert _SPECIAL_INDEX["<|endoftext|>"] == 1  # pin the documented ordinal


def _fingerprint(token: str) -> str:
    """Return the transport-safe fingerprint for one special token."""
    raw = token.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:16]
    return (
        f"cl100k_special idx={_SPECIAL_INDEX[token]} "
        f"len={len(raw)} sha256={digest}"
    )


def find_special_tokens(text: str) -> list[tuple[str, str]]:
    """Return ``[(raw_token, fingerprint), ...]`` for each special token present.

    Cheap fast-path: text without ``"<|"`` returns ``[]`` after one substring
    scan. Never raises.
    """
    if not text or _SPECIAL_PREFIX not in text:
        return []
    hits: list[tuple[str, str]] = []
    for tok in _SPECIAL_TOKENS_BY_BYTES:
        if tok in text:
            hits.append((tok, _fingerprint(tok)))
    return hits


def fingerprint_special_tokens(text: str) -> str:
    """Replace every cl100k special token in ``text`` with its fingerprint.

    Returns ``text`` unchanged when none are present. The returned string
    contains no ``<``/``>`` that originated from a special token, so it
    survives an HTML-tag stripper and any angle-bracket-mangling transport.
    """
    hits = find_special_tokens(text)
    if not hits:
        return text
    for tok, fp in hits:
        text = text.replace(tok, fp)
    return text
