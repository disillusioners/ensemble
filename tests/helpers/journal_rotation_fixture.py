#!/usr/bin/env python3
"""journal_rotation_fixture.py — the SYNTHETIC bounded-history fixture.

WHAT THIS IS
------------
The plan's §3.4.2 derivation block (the pinned arithmetic for the FIRST
write after the fix) is expressed over the REAL incident document.  G6
forbids real journal content in the repo, so the numbers are reproduced
over a SYNTHETIC document with the SAME STRUCTURAL SHAPE:

  * the same candidate basis  — 626 rows (the 625 existing rows PLUS the
    row the ceremony appends first, then trims);
  * the same byte distribution — the 384 rotated rows sum to 108 677 B
    (the plan's measurement) and the 242 kept rows to 56 274 B, so the
    keep arithmetic lands on the plan's numbers;
  * the same overhead — the document's non-history bytes;
  * the same instant span — the rotated range and the oldest kept row.

The fixture's ts values are SYNTHETIC (the same instants the plan quotes,
so the arithmetic is comparable) and every detail string is synthetic
noise — no real journal content ever enters the repo.

WHAT IT IS NOT — AND THE ENGINEERED BOUNDARY (review D8, disclosure)
---------------------------------------------------------------------
It is NOT a copy of the incident file: the row bodies differ, the per-row
sizes differ, and the byte totals are re-derived by the generator (the
last row of each band absorbs the rounding so the band sums are EXACT).

THE ONE ENGINEERED NUMBER: ``OVERHEAD_BYTES = 8_768`` is **10 B above the
plan's incident figure (8_758)** — the plan's "overhead" excludes the
``"history":`` key members while this fixture's overhead is "the whole
document minus the history value" (the +10 = the key ``"history":``),
absorbed by the ``fixture_padding`` field so the pinned 65 502/65 503 B
document sizes reproduce.  Say it plainly: the fixture's BOUNDARY is
engineered; the kept/rotated outcomes are NOT — they are DERIVED through
the real rotation code under test (nothing about kept=242 / rotated=384 is
hard-coded; the assertions compare the code's output against the plan's
pinned derivation).

USAGE
-----
    from journal_rotation_fixture import build_candidate, EXPECTED
    candidate, expected = build_candidate()
"""
from __future__ import annotations

import json
from typing import Any

# ── the shape the plan's derivation is expressed over ────────────────────────
CANDIDATE_ROWS = 626          # 625 existing + 1 appended (PIN-A)
ROTATED_ROWS = 384            # the plan's v4.7 rotation count
KEPT_ROWS = 242               # the plan's v4.7 kept-history count
ROTATED_SUM_BYTES = 108_677   # the rows' compact bytes (plan §3.4.2)
KEPT_SUM_BYTES = 56_274       # ⇒ the final document is 65 502 B
OVERHEAD_BYTES = 8_768        # the document's bytes EXCLUDING the history
BYTE_CEILING = 65_536
ENTRY_CEILING = 400
# The audit row's SIZE BUDGET.  It is the probe's real size: the audit
# row's detail names the archive it wrote, and the archive name carries
# the 6-digit sequence (review FIX 1) ⇒ the name is 7 bytes longer than
# the old `<ts>.json` ⇒ the probe is 223 B, not 216 B.  The reserve is
# what the ceiling accounting subtracts, so it MUST track the probe.
AUDIT_RESERVE = 223

# the plan's instants (the span the fixture reproduces)
TS_FIRST = "2026-11-18T04:08:22Z"
TS_LAST_ROTATED = "2026-11-26T00:59:14Z"
TS_OLDEST_KEPT = "2026-11-26T00:59:55Z"
TS_APPENDED = "2026-12-01T03:16:17Z"

# the synthetic event names (the house's own vocabulary, no real content)
EVENTS = (
    "sweep",
    "executor_exit",
    "mcp_server_state",
    "watchdog_probe",
    "intent_flip",
    "capture_divergence",
    "cooldown_armed",
    "quarantine_cleared_serving_green",
)
DETAIL_FILLER = "synthetic-fixture-detail"


def _compact(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _entry_bytes(row: dict[str, Any]) -> int:
    return len(_compact(row).encode("utf-8"))


def _ts_for(index: int, total: int) -> str:
    """A monotonic synthetic instant for row `index` of `total`.

    The span runs from TS_FIRST to TS_APPENDED; the two boundary instants
    the plan pins (the newest ROTATED row and the oldest KEPT row) are
    placed exactly, so the rotated RANGE the audit row records is the
    plan's range.
    """
    if index == ROTATED_ROWS - 1:
        return TS_LAST_ROTATED
    if index == ROTATED_ROWS:
        return TS_OLDEST_KEPT
    if index == total - 1:
        return TS_APPENDED
    # linear interpolation across the first day of the span (seconds)
    from datetime import datetime, timedelta, timezone

    start = datetime(2026, 11, 18, 4, 8, 22, tzinfo=timezone.utc)
    end = datetime(2026, 11, 26, 0, 59, 14, tzinfo=timezone.utc)
    span = int((end - start).total_seconds())
    offset = int(span * index / max(1, ROTATED_ROWS - 1))
    stamp = start + timedelta(seconds=offset)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_row(index: int, total: int, event: str, detail_len: int) -> dict[str, Any]:
    """One synthetic history row whose compact size is EXACTLY
    ``52 + len(event) + len(detail_len)`` bytes (the house compact form:
    ``{"ts":"…","event":"…","detail":"…"}``)."""
    detail = (DETAIL_FILLER * ((detail_len // len(DETAIL_FILLER)) + 1))[:detail_len]
    return {"ts": _ts_for(index, total), "event": event, "detail": detail}


def _band(
    start_index: int,
    count: int,
    total: int,
    sum_bytes: int,
    seed: int,
) -> list[dict[str, Any]]:
    """`count` synthetic rows whose compact sizes sum to EXACTLY
    `sum_bytes`.

    The sizes are drawn from a deterministic pseudo-random walk (no RNG
    seed drift between runs) and the residual is absorbed row by row (from
    the newest backwards, each row down to its floor), so the band's sum is
    exact and reproducible.
    """
    state = seed
    sizes: list[int] = []
    events: list[str] = []
    for _ in range(count):
        state = (state * 1103515245 + 12345) % 2147483648
        detail_len = 120 + (state % 220)
        event = EVENTS[(state >> 7) % len(EVENTS)]
        events.append(event)
        sizes.append(52 + len(event) + detail_len)
    delta = sum_bytes - sum(sizes)
    idx = count - 1
    while delta != 0 and idx >= 0:
        floor = 52 + len(events[idx])
        room = sizes[idx] - floor
        if delta > 0:
            take = min(delta, room)
            sizes[idx] += take
            delta -= take
        else:
            give = min(-delta, room)
            sizes[idx] -= give
            delta += give
        idx -= 1
    if delta != 0:  # pragma: no cover — the bands are far from the floor
        raise AssertionError(f"band sum not reachable: {delta} bytes left")
    rows: list[dict[str, Any]] = []
    for i, size in enumerate(sizes):
        event = events[i]
        detail_len = size - 52 - len(event)
        rows.append(_make_row(start_index + i, total, event, detail_len))
    return rows


def build_candidate() -> tuple[dict[str, Any], dict[str, Any]]:
    """The synthetic candidate document + the expected outcome.

    The candidate carries 626 rows (the 625 existing rows PLUS the row the
    ceremony appends first — PIN-A) and the non-history fields that make
    the document's overhead EXACTLY ``OVERHEAD_BYTES``.
    """
    total = CANDIDATE_ROWS
    rotated = _band(0, ROTATED_ROWS, total, ROTATED_SUM_BYTES, seed=20261201)
    kept = _band(ROTATED_ROWS, KEPT_ROWS, total, KEPT_SUM_BYTES, seed=776611)
    rows = rotated + kept
    assert len(rows) == total, len(rows)
    # the overhead: the document's bytes EXCLUDING the history value
    filler = "x" * OVERHEAD_BYTES
    document: dict[str, Any] = {
        "current": None,
        "previous": None,
        "in_flight": None,
        "rollback_window_count": {"24h": 0, "window_start": None},
        "cooldown_until": None,
        "quarantined": [],
        "history": rows,
    }
    overhead = _entry_bytes(document) - _entry_bytes(rows)
    # absorb the difference into the filler field so the overhead is exact
    delta = OVERHEAD_BYTES - overhead
    filler = "x" * max(0, len(filler) + delta)
    document["fixture_padding"] = filler
    overhead = _entry_bytes(document) - _entry_bytes(rows)
    # the padding field's own key+value overhead is part of the document's
    # non-history bytes, so solve for the filler length exactly
    probe = dict(document)
    probe["fixture_padding"] = ""
    base = _entry_bytes(probe) - _entry_bytes(rows)
    document["fixture_padding"] = "x" * max(0, OVERHEAD_BYTES - base)
    actual_overhead = _entry_bytes(document) - _entry_bytes(rows)
    expected = {
        "candidate_rows": total,
        "rotated": ROTATED_ROWS,
        "kept": KEPT_ROWS,
        "rotated_bytes": ROTATED_SUM_BYTES,
        "kept_bytes": KEPT_SUM_BYTES,
        "overhead_bytes": actual_overhead,
        "final_document_bytes": actual_overhead
        + 2
        + (KEPT_SUM_BYTES + AUDIT_RESERVE)
        + KEPT_ROWS,  # brackets + rows + separators + the audit row
        #   (the kept set + the audit row = KEPT_ROWS+1 entries ⇒ N−1
        #    separators = KEPT_ROWS — the ±1 the plan's block exists to kill)
        "archive_bytes": ROTATED_SUM_BYTES + (ROTATED_ROWS - 1) + 2,
        "byte_ceiling": BYTE_CEILING,
        "entry_ceiling": ENTRY_CEILING,
        "audit_reserve": AUDIT_RESERVE,
        "oldest_rotated_ts": rows[0]["ts"],
        "newest_rotated_ts": rows[ROTATED_ROWS - 1]["ts"],
        "oldest_kept_ts": rows[ROTATED_ROWS]["ts"],
    }
    return document, expected


EXPECTED = {
    "candidate_rows": CANDIDATE_ROWS,
    "rotated": ROTATED_ROWS,
    "kept": KEPT_ROWS,
    "rotated_bytes": ROTATED_SUM_BYTES,
    "kept_bytes": KEPT_SUM_BYTES,
    "overhead_bytes": OVERHEAD_BYTES,
    "final_document_bytes": 65_509,
    "archive_bytes": 109_062,
    "byte_ceiling": BYTE_CEILING,
    "entry_ceiling": ENTRY_CEILING,
    "audit_reserve": AUDIT_RESERVE,
    "oldest_rotated_ts": TS_FIRST,
    "newest_rotated_ts": TS_LAST_ROTATED,
    "oldest_kept_ts": TS_OLDEST_KEPT,
}

if __name__ == "__main__":  # pragma: no cover — the fixture's own report
    doc, exp = build_candidate()
    print(json.dumps(exp, indent=2, sort_keys=True))
