"""Bounded, thread-safe caches for the blueprint matching hot path.

This module exists to make ``BlueprintMatcher._match_area`` proportional to
the QUERY rather than to the corpus:

* ``doc_tokens`` cache — tokenized BM25 document tokens per blueprint,
  keyed by a fingerprint of ``content + name + tags + trigger texts``
  (plus id/version for belt-and-braces). A blueprint edit or trigger
  re-embed changes the fingerprint, so a stale entry is never served.
* ``trigger_norm`` cache — per-trigger embedding norm, keyed by a hash
  of the trigger vector's values. Re-embedding produces a new vector
  hash, invalidating the stale norm.

Both caches are LRU-bounded (``BLUEPRINT_MATCH_CACHE_MAX_ENTRIES``,
default 1024 entries per cache) and guarded by a reentrant lock so a
later lane can call into them from a worker thread. Every public accessor
fails OPEN: on any exception it returns ``None`` / no-ops so the caller
falls back to the original computation.

Configuration (env only — ``daemon/config.py`` is out of scope for this
lane):

* ``BLUEPRINT_MATCH_CACHE_ENABLED`` — master switch (default ``true``).
* ``BLUEPRINT_MATCH_CACHE_MAX_ENTRIES`` — LRU cap per cache (default 1024).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import threading
from collections import OrderedDict
from typing import Any

_MISS = object()


def _env_enabled() -> bool:
    raw = os.environ.get("BLUEPRINT_MATCH_CACHE_ENABLED", "true")
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _env_max_entries() -> int:
    raw = os.environ.get("BLUEPRINT_MATCH_CACHE_MAX_ENTRIES", "1024")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 1024
    if value < 1:
        value = 1024
    return value


class _LRU:
    """Thread-safe bounded LRU mapping."""

    def __init__(self, maxsize: int) -> None:
        self._maxsize = max(1, int(maxsize))
        self._data: OrderedDict[Any, Any] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key: Any) -> Any:
        # Returns _MISS when absent.
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                return self._data[key]
            return _MISS

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = value
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


_MAX_ENTRIES = _env_max_entries()
_doc_cache = _LRU(_MAX_ENTRIES)
_norm_cache = _LRU(_MAX_ENTRIES)


# ---------------------------------------------------------------------
# Fingerprint helpers
# ---------------------------------------------------------------------


def blueprint_doc_fingerprint(bp: Any, triggers: Any = None) -> str:
    """Fingerprint of the BM25 document inputs for a blueprint.

    Covers ``content + name + tags + trigger query texts`` plus the
    blueprint id/version so an edit (or re-embed) can never serve a
    stale tokenization.
    """
    name = getattr(bp, "name", "") or ""
    content = getattr(bp, "content", "") or ""
    bp_id = getattr(bp, "id", "") or ""
    version = getattr(bp, "version", "") or ""
    tags = getattr(bp, "tags", None) or []
    try:
        tags_repr = json.dumps(tags, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001 - fail open
        tags_repr = repr(tags)
    trigger_text = " ".join(
        getattr(t, "query_text", "") or "" for t in (triggers or [])
    )
    canonical = "\x1f".join(
        [str(bp_id), str(version), str(name), str(content), tags_repr, trigger_text]
    )
    return hashlib.sha256(canonical.encode("utf-8", "replace")).hexdigest()


def trigger_vector_fingerprint(vec: Any) -> str:
    """Fingerprint of a trigger embedding vector (identity + hash)."""
    try:
        length = len(vec)
    except Exception:  # noqa: BLE001 - fail open
        return hashlib.sha256(repr(vec).encode("utf-8", "replace")).hexdigest()
    try:
        packed = struct.pack(f"{length}d", *map(float, vec))
        return hashlib.sha256(packed).hexdigest()
    except Exception:  # noqa: BLE001 - fail open
        try:
            return hashlib.sha256(
                json.dumps([float(x) for x in vec], separators=(",", ":")).encode()
            ).hexdigest()
        except Exception:  # noqa: BLE001 - fail open
            return hashlib.sha256(repr(vec).encode("utf-8", "replace")).hexdigest()


def vector_norm(vec: Any) -> float:
    """Pure-Python L2 norm (no numpy)."""
    return math.sqrt(sum(float(x) * float(x) for x in (vec or [])))


# ---------------------------------------------------------------------
# Public accessors (fail open)
# ---------------------------------------------------------------------


def doc_tokens_get(fingerprint: str) -> Any:
    """Return cached token list or None on miss/disabled/error."""
    if not _env_enabled():
        return None
    try:
        value = _doc_cache.get(fingerprint)
    except Exception:  # noqa: BLE001 - fail open
        return None
    if value is _MISS:
        return None
    return value


def doc_tokens_put(fingerprint: str, tokens: Any) -> None:
    if not _env_enabled():
        return
    try:
        _doc_cache.put(fingerprint, list(tokens) if tokens is not None else [])
    except Exception:  # noqa: BLE001 - fail open
        return


def trigger_norm_get(vector_hash: str) -> Any:
    if not _env_enabled():
        return None
    try:
        value = _norm_cache.get(vector_hash)
    except Exception:  # noqa: BLE001 - fail open
        return None
    if value is _MISS:
        return None
    return value


def trigger_norm_put(vector_hash: str, norm: Any) -> None:
    if not _env_enabled():
        return
    try:
        _norm_cache.put(vector_hash, float(norm))
    except Exception:  # noqa: BLE001 - fail open
        return


def clear_all() -> None:
    """Clear both caches (test helper)."""
    try:
        _doc_cache.clear()
    except Exception:  # noqa: BLE001
        pass
    try:
        _norm_cache.clear()
    except Exception:  # noqa: BLE001
        pass