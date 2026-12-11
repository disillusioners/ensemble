"""Shared token encoder — neutral leaf at the ``daemon`` package root.

This module owns the ONLY in-process ``cl100k_base`` encoder the daemon hot
paths may use. It imports stdlib only (no ``tiktoken`` import at module
import time) and never resolves a BPE file on the render path.

The encoder is **published**, not resolved, on the hot path:

* :func:`publish_encoder` publishes an already-resolved encoder.
  ``daemon/loader.py`` calls it right after the encoder it already resolves
  for its own token counting, so the EXISTING (background, unawaited) boot
  warm populates the shared cache without any new fetch and without any
  awaited warm at daemon start.
* :func:`get_encoder` returns the published encoder or ``None``. It NEVER
  touches ``tiktoken`` and NEVER performs a network fetch.
* :func:`encoder_status` returns ``{"available", "source", "warmed_at"}``.
* :func:`estimate_tokens_conservative` is the CJK-safe byte-basis fallback
  used when no encoder has been published yet (e.g. a render that lands
  before the background boot warm completes). It OVER-counts — the contract
  the next cycle asserts is ``estimate_tokens_conservative(text) >=
  tiktoken_cl100k_count(text)`` over every fixture paragraph, a CJK sample
  AND a multi-emoji sample.
* :func:`conservative_token_bound` is the SAME provable byte basis WITHOUT
  the "no encoder published yet" warning: it is the bound used by the
  capped-estimate path in ``daemon/loader.py``, where the caller HAS an
  encoder and deliberately declines to encode the tail of a payload.

  The divisor is **1**: a token covers at least one byte, so the UTF-8 byte
  length is a PROVABLE upper bound on the token count for EVERY input
  (ASCII, CJK and emoji alike) — ``tokens <= byte_length`` always holds.
  Dividing by 2 was NOT safe: dense emoji (a 32-byte emoji string is 19
  ``cl100k_base`` tokens) under-counted at /2 and inverted the fail-open
  direction. Divisor 1 never under-counts; it over-counts by ~3-4x on
  natural text, which is the safe direction for a fail-open budget check.

  The estimate is measured in BYTES (not characters), so multibyte (CJK and
  emoji) text is counted correctly. A ONE-TIME WARNING is emitted the first
  time the estimator is used.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

#: The encoder, once published. ``None`` until :func:`publish_encoder` runs.
_ENCODER: Any = None

#: Where the published encoder came from: ``"loader"``, ``"explicit"``, or
#: ``""`` when none.
_ENCODER_SOURCE: str = ""

#: Monotonic time at which the encoder was published (0.0 when none).
_ENCODER_WARMED_AT: float = 0.0

#: One-time-warning guard for :func:`estimate_tokens_conservative`.
_CONSERVATIVE_WARNED: bool = False

#: The module-level lock guarding publication and reads.
_LOCK = threading.Lock()

#: Byte ratio for :func:`estimate_tokens_conservative`. A token covers at
#: least one byte, so the UTF-8 byte length is a PROVABLE upper bound on the
#: token count for every input — divisor 1 (``estimate == byte_length``)
#: therefore never under-counts (it over-counts, which is the fail-open
#: direction). A divisor of 2 under-counted dense emoji; 3 under-counted
#: dense code. Keep this at 1 unless a tighter bound is PROVEN safe.
_CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN: int = 1


def publish_encoder(encoder: Any, *, source: str = "explicit") -> None:
    """Publish an already-resolved encoder. Thread-safe. Never raises."""
    global _ENCODER, _ENCODER_SOURCE, _ENCODER_WARMED_AT
    try:
        with _LOCK:
            _ENCODER = encoder
            _ENCODER_SOURCE = source
            _ENCODER_WARMED_AT = time.monotonic()
    except Exception as exc:  # noqa: BLE001 — publication must never raise
        # Log the exception TYPE only — never the text (it can carry
        # agent-readable content).
        logger.warning(
            "token_encoder: publish_encoder failed (%s)", type(exc).__name__
        )


def get_encoder() -> Any | None:
    """Return the published encoder or ``None``. NEVER touches tiktoken.

    Thread-safe: acquires the publication lock so a concurrent
    :func:`publish_encoder` cannot race with the read.
    """
    with _LOCK:
        return _ENCODER


def encoder_status() -> dict[str, Any]:
    """Diagnostics: ``{"available", "source", "warmed_at"}``. Thread-safe."""
    with _LOCK:
        return {
            "available": _ENCODER is not None,
            "source": _ENCODER_SOURCE,
            "warmed_at": _ENCODER_WARMED_AT,
        }


def conservative_token_bound(text: str) -> int:
    """PROVABLE upper bound on the token count of ``text``. No encoder needed.

    The bound is the UTF-8 **byte length** of ``text`` (divisor
    ``_CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN``, currently 1): a cl100k token
    covers at least ONE byte, so ``tokens <= byte_length`` holds for every
    UTF-8 input (ASCII, CJK and emoji alike) and the bound NEVER
    under-counts.

    Same proof as :func:`estimate_tokens_conservative`, but WITHOUT the
    "no cl100k_base encoder published yet" WARNING: the caller HAS an
    encoder and deliberately chose the byte basis for the part of a payload
    it did NOT encode (the capped-estimate path in ``daemon/loader.py``).
    """
    data = str(text).encode("utf-8", errors="replace")
    divisor = _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN
    return (len(data) + divisor - 1) // divisor


def estimate_tokens_conservative(text: str) -> int:
    """CJK-safe conservative token estimate. Never touches tiktoken.

    Returns ``ceil(byte_length / _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN)`` —
    with the divisor at 1 that is the UTF-8 **byte length** itself, which is
    a PROVABLE upper bound on the token count (a token covers at least one
    byte, so ``tokens <= byte_length`` holds for every UTF-8 input: ASCII,
    CJK and emoji alike). The estimate therefore never under-counts and
    always over-counts, so a "fits the budget" verdict is always safe.

    Emits a ONE-TIME WARNING the first time it is used.
    """
    global _CONSERVATIVE_WARNED
    with _LOCK:
        if not _CONSERVATIVE_WARNED:
            _CONSERVATIVE_WARNED = True
            _warn = True
        else:
            _warn = False
    if _warn:
        logger.warning(
            "token_encoder: using the conservative byte-basis estimator "
            "(no cl100k_base encoder published yet)."
        )
    return conservative_token_bound(text)


__all__ = [
    "conservative_token_bound",
    "estimate_tokens_conservative",
    "encoder_status",
    "get_encoder",
    "publish_encoder",
]
