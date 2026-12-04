"""The M1 vocabulary + row builder (learning-engine Phase 3, T3.2).

PURE MODULE — dormant, import-time-side-effect-free.

It holds the CLOSED vocabularies the sink is pinned to and the row
builder that turns an invoke response into an M1 row dict. It imports
nothing from ``daemon.repositories`` (the model is the OTHER half of
the pinned contract; a test pins the two to the same column set) and
nothing from the engine package (the learning-engine package must not
import the engine at module import time).

**THE ELEVEN LABELS (D3.2 / ``phase3-plan.md`` §3.1)** — the closed
``site`` vocabulary, in the plan's table order. One label per site; a
label with no site (or a site with no label) is RED (the completeness
pin, G3.2).

**THE DUAL USAGE READER** — ``usage_metadata`` (the field the
streaming converter populates at ``daemon/graph.py:3890-3944``) OR the
raw SDK's ``response.usage.{prompt,completion,total}_tokens``. The
raw-SDK site (``skill_selector``) reports the latter; every other
site reports the former. Neither ⇒ ``usage_missing = TRUE`` with NULL
token columns — the CALL is recorded, its tokens are never invented.

**``total_tokens`` IS DERIVED** when the provider reports input and
output but no total: the value is the arithmetic sum of two REPORTED
numbers, never a guess. When the provider reports nothing at all, the
token columns stay NULL and ``usage_missing`` is TRUE.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

__all__ = [
    "SITE_LABELS",
    "DROP_LABELS",
    "SINK_ERROR_LABEL",
    "UNKNOWN_SITE_LABEL",
    "LATE_ARRIVAL_LABEL",
    "M1_COLUMNS",
    "M1_ROW_COLUMNS",
    "read_usage",
    "read_model_label",
    "build_row",
]


#: The ELEVEN closed ``site`` labels (D3.2 / phase3-plan.md §3.1), in
#: the plan's table order. The order is PINNED: the completeness pin
#: asserts the census matches it one-to-one.
SITE_LABELS: tuple[str, ...] = (
    "dispatch",
    "dispatch_heal_retry",
    "post_compaction",
    "post_compaction_heal_retry",
    "pre_terminal_repair",
    "summarizer_loop_repair",
    "watchover_check",
    "watchover_snapshot",
    "summarizer_compaction",
    "summarizer_symptom",
    "skill_selector",
)

#: The CLOSED drop-label set (D3.3). Every dropped row is counted
#: under exactly one of these three labels.
DROP_LABELS: tuple[str, ...] = (
    "buffer_full",
    "db_error",
    "drainer_dead",
)

#: The containment counter for a usage-read / row-build FAILURE inside
#: the helper (G3.2 demands "one counted drop" for a forced sink
#: exception; D3.3's closed set has no label for it). It is NOT one of
#: the three policy labels and is NEVER mapped onto them — see the
#: phase-3 report's GAP 1.
SINK_ERROR_LABEL = "sink_error"

#: The counter for a call whose ``site`` is outside the closed
#: vocabulary. The row is DROPPED (never written with an unknown
#: label), and the drop is COUNTED.
UNKNOWN_SITE_LABEL = "unknown_site"

#: The counter for a call that reaches the sink AFTER ``stop()`` has
#: made the stop sticky (B1 / Window 4, ruled 2026-12-04). The call is
#: dropped BEFORE a row is built — ``rows_enqueued`` never sees it —
#: and the drainer is never resurrected. It is a CALL extra like
#: ``sink_error`` / ``unknown_site``: NEVER mapped onto a policy label
#: and NEVER folded into ``drop_total()`` (a CALL summed as a lost ROW
#: would let it mask a genuinely lost row — the exact defect the extras
#: exist to prevent).
LATE_ARRIVAL_LABEL = "late_arrival"

#: The PINNED column set of the M1 table (T3.1). ``id`` is the
#: autoincrement primary key; a row dict carries the rest.
M1_COLUMNS: tuple[str, ...] = (
    "id",
    "instance_id",
    "site",
    "call_ordinal",
    "model",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "attempt",
    "usage_missing",
    "created_at",
)

#: The columns a ROW dict carries (``id`` excluded — the database
#: assigns it).
M1_ROW_COLUMNS: tuple[str, ...] = M1_COLUMNS[1:]


def _as_int(value: Any) -> Optional[int]:
    """Coerce a reported token count to ``int``; anything else ⇒ None.

    Only real numbers are accepted. A non-numeric value (a mock, a
    string, a bool) is treated as ABSENT rather than raising — the
    reader must never turn a malformed provider payload into a
    propagated exception.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return int(value)
    return None


def _read_mapping(source: Any, *keys: str) -> Optional[Any]:
    """Read the first present key from a mapping-ish object."""
    if source is None:
        return None
    getter = getattr(source, "get", None)
    if callable(getter):
        for key in keys:
            try:
                value = getter(key)
            except Exception:  # noqa: BLE001 — a hostile payload is ABSENT
                continue
            if value is not None:
                return value
        return None
    for key in keys:
        value = getattr(source, key, None)
        if value is not None:
            return value
    return None


def read_usage(response: Any) -> tuple[Optional[int], Optional[int], Optional[int]]:
    """Read the token split off a response — the DUAL reader.

    Args:
        response: The invoke response. A LangChain message carries
            ``usage_metadata`` (``{"input_tokens": .., "output_tokens":
            .., "total_tokens": ..}``); a raw-SDK chat completion
            carries ``usage`` (``prompt_tokens`` / ``completion_tokens``
            / ``total_tokens``).

    Returns:
        ``(input_tokens, output_tokens, total_tokens)``. All three are
        ``None`` when the response reported no usage at all (the
        caller then sets ``usage_missing``).
    """
    meta = getattr(response, "usage_metadata", None)
    if meta is not None:
        inp = _as_int(_read_mapping(meta, "input_tokens"))
        out = _as_int(_read_mapping(meta, "output_tokens"))
        tot = _as_int(_read_mapping(meta, "total_tokens"))
        if inp is not None or out is not None or tot is not None:
            if tot is None and inp is not None and out is not None:
                tot = inp + out
            return inp, out, tot

    usage = getattr(response, "usage", None)
    if usage is not None:
        inp = _as_int(_read_mapping(usage, "prompt_tokens", "input_tokens"))
        out = _as_int(_read_mapping(usage, "completion_tokens", "output_tokens"))
        tot = _as_int(_read_mapping(usage, "total_tokens"))
        if inp is not None or out is not None or tot is not None:
            if tot is None and inp is not None and out is not None:
                tot = inp + out
            return inp, out, tot

    return None, None, None


def read_model_label(response: Any) -> Optional[str]:
    """Read the model / cluster label off a response (NULLABLE).

    A LangChain message carries ``response_metadata["model_name"]``; a
    raw-SDK completion carries ``.model``. Anything else ⇒ ``None``
    (the column is nullable; a missing label is never invented).
    """
    meta = getattr(response, "response_metadata", None)
    if meta is not None:
        label = _read_mapping(meta, "model_name", "model", "model_id")
        if isinstance(label, str) and label:
            return label
    label = getattr(response, "model", None)
    if isinstance(label, str) and label:
        return label
    return None


def build_row(
    response: Any,
    *,
    instance_id: Optional[str],
    site: str,
    call_ordinal: int,
    attempt: int = 1,
) -> dict[str, Any]:
    """Build the M1 row dict for one invoke response.

    A NULL ``instance_id`` is RECORDED (never skipped): a skipped row
    corrupts the global total while the per-instance rollup excludes
    NULLs. A response with no usage yields NULL token columns and
    ``usage_missing = True``.
    """
    inp, out, tot = read_usage(response)
    usage_missing = inp is None and out is None and tot is None
    return {
        "instance_id": instance_id,
        "site": site,
        "call_ordinal": call_ordinal,
        "model": read_model_label(response),
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": tot,
        "attempt": attempt,
        "usage_missing": usage_missing,
        "created_at": datetime.now(timezone.utc),
    }
