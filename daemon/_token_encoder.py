"""Shared token encoder — neutral leaf at the ``daemon`` package root.

This module owns the ONLY in-process ``cl100k_base`` encoder the daemon hot
paths may use. It imports stdlib only (no ``tiktoken`` import at module
import time) and never resolves a BPE file on the render path.

The encoder is **published**, not resolved, on the hot path:

* :func:`warm_encoder` (called once at daemon start) does the actual
  ``tiktoken.get_encoding("cl100k_base")`` resolution in a DAEMON thread and
  joins it with a BOUND. It returns ``True`` if the encoder is published in
  time, ``False`` otherwise. It NEVER raises. On timeout/failure the encoder
  stays absent and the conservative estimator path is used (fail-open).
* :func:`publish_encoder` publishes an already-resolved encoder (``daemon/loader.py``
  calls this so the boot warm shares the object with the hot path).
* :func:`get_encoder` returns the published encoder or ``None``. It NEVER
  touches ``tiktoken`` and NEVER performs a network fetch.
* :func:`encoder_status` returns ``{"available", "source", "warmed_at"}``.
* :func:`estimate_tokens_conservative` is the CJK-safe byte-basis fallback
  used when no encoder is published. It OVER-counts (the contract the next
  cycle asserts): ``estimate_tokens_conservative(text) >=
  tiktoken_cl100k_count(text)`` over every fixture paragraph AND a CJK
  sample. A token covers at least one byte, so ``tokens <= byte_length(text)``
  is the provable upper bound; multiplying byte-length by 1 (i.e. returning
  the byte length) would be the tightest provable bound but is far too
  conservative for the rule-8 shortcut. We therefore use a byte-basis
  estimate of ``ceil(byte_length / _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN)``
  — that module constant is the SINGLE source of truth for the ratio (it is
  ``2`` bytes per token today) and it is named here, rather than restated as
  a literal, so this text cannot drift out of sync with the implementation.
  The estimate is measured in BYTES so multibyte (CJK) text is counted
  correctly (the previous chars/3 fallback UNDER-counted CJK because it
  counted characters, not bytes). A ONE-TIME WARNING is emitted the first
  time the estimator is used.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

#: The encoder, once published. ``None`` until :func:`warm_encoder` or
#: :func:`publish_encoder` runs.
_ENCODER: Any = None

#: Where the published encoder came from: ``"boot-warm"``, ``"loader"``,
#: ``"explicit"``, or ``""`` when none.
_ENCODER_SOURCE: str = ""

#: Monotonic time at which the encoder was published (0.0 when none).
_ENCODER_WARMED_AT: float = 0.0

#: One-time-warning guard for :func:`estimate_tokens_conservative`.
_CONSERVATIVE_WARNED: bool = False

#: The module-level lock guarding publication.
_LOCK = threading.Lock()

#: Byte ratio for :func:`estimate_tokens_conservative`. A token covers at
#: least one byte, so the byte length is a provable upper bound; dividing
#: by 2 (not 3) keeps the estimate conservative (over-counting) for both
#: ASCII code (cl100k produces ~3 bytes/token) and CJK (~4.5 bytes/token),
#: so ``estimate >= tiktoken_cl100k_count`` holds on every fixture paragraph
#: and on CJK samples. The previous /3 ratio under-counted dense code.
_CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN: int = 2


def publish_encoder(encoder: Any, *, source: str = "explicit") -> None:
    """Publish an already-resolved encoder. Thread-safe. Never raises."""
    global _ENCODER, _ENCODER_SOURCE, _ENCODER_WARMED_AT
    try:
        with _LOCK:
            _ENCODER = encoder
            _ENCODER_SOURCE = source
            _ENCODER_WARMED_AT = time.monotonic()
    except Exception:  # noqa: BLE001 — publication must never raise
        logger.warning("token_encoder: publish_encoder failed", exc_info=True)


def get_encoder() -> Any | None:
    """Return the published encoder or ``None``. NEVER touches tiktoken.

    Thread-safe: acquires the publication lock so a concurrent
    :func:`publish_encoder` / :func:`warm_encoder` cannot race with the read.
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


def warm_encoder(timeout_s: float = 5.0) -> bool:
    """HARD-warm the encoder in a daemon thread and join with a bound.

    Resolves ``tiktoken.get_encoding("cl100k_base")`` in a DAEMON thread and
    joins it with ``timeout_s``. Returns ``True`` if the encoder is published
    in time, ``False`` otherwise. NEVER raises. On timeout/failure the
    encoder stays absent (fail-safe ⇒ the conservative estimator path).

    A sync download cannot be bounded by ``asyncio.wait_for`` — the same
    lesson as the boot DB preflight note in ``daemon/__main__.py``. The
    thread is a DAEMON thread, so a hung download never blocks process exit.
    """
    global _ENCODER, _ENCODER_SOURCE, _ENCODER_WARMED_AT

    result: dict[str, Any] = {}

    def _worker() -> None:
        try:
            import tiktoken  # noqa: PLC0415 — only ever resolved here

            result["encoder"] = tiktoken.get_encoding("cl100k_base")
            result["ok"] = True
        except Exception as exc:  # noqa: BLE001
            result["exc"] = exc
            result["ok"] = False

    thread = threading.Thread(target=_worker, name="token-encoder-warm", daemon=True)
    thread.start()
    thread.join(timeout=timeout_s)

    if thread.is_alive():
        # Timed out: the thread is a daemon, so it will not block exit.
        logger.warning(
            "token_encoder: warm_encoder timed out after %.1fs; encoder left absent "
            "(conservative estimator path).",
            timeout_s,
        )
        return False

    if not result.get("ok"):
        exc = result.get("exc")
        logger.warning(
            "token_encoder: warm_encoder failed: %s", type(exc).__name__ if exc else "unknown"
        )
        return False

    encoder = result.get("encoder")
    if encoder is None:
        return False

    with _LOCK:
        _ENCODER = encoder
        _ENCODER_SOURCE = "boot-warm"
        _ENCODER_WARMED_AT = time.monotonic()
    return True


def estimate_tokens_conservative(text: str) -> int:
    """CJK-safe conservative token estimate. Never touches tiktoken.

    Returns ``ceil(byte_length / _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN)``
    — that module constant is the SINGLE source of truth for the byte ratio
    (it is ``2`` bytes per token today) and it is named here rather than
    restated as a literal, so this text cannot drift out of sync with the
    implementation. The estimate is measured in BYTES so multibyte (CJK)
    text is counted correctly (the previous chars/3 fallback UNDER-counted
    CJK because it counted characters, not bytes). A token covers at least
    one byte, so ``estimate <= byte_length`` is a provable upper bound; the
    ratio keeps the estimate conservative (over-counting) for both ASCII
    code and CJK. The estimator OVER-counts relative to cl100k_base, so
    ``estimate_tokens_conservative(text) >= tiktoken_cl100k_count(text)``.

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
            "(no cl100k_base encoder published)."
        )
    data = str(text).encode("utf-8", errors="replace")
    return (len(data) + _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN - 1) // _CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN


__all__ = [
    "estimate_tokens_conservative",
    "encoder_status",
    "get_encoder",
    "publish_encoder",
    "warm_encoder",
]
