#!/usr/bin/env python3
"""Derive a df summary from a raw evidence file's BEFORE/AFTER df blocks.

The script is MECHANICAL: it parses the raw evidence file and emits the
summary numbers.  It never retypes (or trusts) a hand-copied figure.

Usage::

    scripts/maintenance/evidence_df_summary.py <evidence-file>

Exit codes: 0 on success, 2 on any refusal (missing/unparseable block).
"""

from __future__ import annotations

import sys
from pathlib import Path

__all__ = [
    "EXIT_REFUSED",
    "parse_evidence",
    "format_summary",
    "main",
]

EXIT_REFUSED = 2


class EvidenceDfError(Exception):
    """Raised when a BEFORE/AFTER df block is missing or unparseable."""


def _is_header(line: str) -> bool:
    s = line.strip()
    return s.startswith("===") or s.startswith("---") or s.startswith("```")


def _block_lines(lines: list[str], start_idx: int) -> list[str]:
    out: list[str] = []
    i = start_idx + 1
    n = len(lines)
    while i < n:
        if _is_header(lines[i]):
            break
        out.append(lines[i])
        i += 1
    return out


def _find_headers(lines: list[str], token: str) -> list[int]:
    token_l = token.lower()
    result: list[int] = []
    for idx, line in enumerate(lines):
        low = line.lower()
        if "df" in low and token_l in low:
            result.append(idx)
    return result


def _parse_df_row(block: list[str]) -> tuple[int, int, int, int] | None:
    """Return (used, available, total, use_pct) for the '/' row, or None."""
    for line in block:
        parts = line.split()
        if len(parts) < 6:
            continue
        if parts[0].lower() == "filesystem":
            continue
        if parts[-1] != "/":
            continue
        try:
            total = int(parts[1])
            used = int(parts[2])
            available = int(parts[3])
        except ValueError:
            continue
        use_pct_raw = parts[4].rstrip("%")
        try:
            use_pct = int(use_pct_raw)
        except ValueError:
            continue
        return used, available, total, use_pct
    return None


def parse_evidence(path: str | Path) -> dict:
    """Parse an evidence file and return the derived summary fields.

    Raises :class:`EvidenceDfError` when a BEFORE or AFTER block is missing
    or unparseable.  Never returns partial numbers.
    """
    text = Path(path).read_text(encoding="utf-8")
    lines = text.splitlines()

    before_headers = _find_headers(lines, "before")
    after_headers = _find_headers(lines, "after")

    if not before_headers:
        raise EvidenceDfError("missing BEFORE df block")
    if not after_headers:
        raise EvidenceDfError("missing AFTER df block")

    # Parse BEFORE: first matching block that yields a '/' row.
    before_result = None
    for h in before_headers:
        block = _block_lines(lines, h)
        before_result = _parse_df_row(block)
        if before_result is not None:
            break
    if before_result is None:
        raise EvidenceDfError("unparseable BEFORE df block: no '/' row found")

    # Parse AFTER: first matching block that yields a '/' row.
    after_result = None
    for h in after_headers:
        block = _block_lines(lines, h)
        after_result = _parse_df_row(block)
        if after_result is not None:
            break
    if after_result is None:
        raise EvidenceDfError("unparseable AFTER df block: no '/' row found")

    before_used, before_available, before_total, before_use_pct = before_result
    after_used, after_available, after_total, after_use_pct = after_result

    used_delta = before_used - after_used
    available_delta = after_available - before_available
    deltas_agree = used_delta == available_delta
    before_used_ratio = before_used / before_total

    return {
        "source": str(path),
        "before": {
            "used": before_used,
            "available": before_available,
            "total": before_total,
            "use_pct_reported": before_use_pct,
        },
        "after": {
            "used": after_used,
            "available": after_available,
            "total": after_total,
            "use_pct_reported": after_use_pct,
        },
        "used_delta_bytes": used_delta,
        "available_delta_bytes": available_delta,
        "deltas_agree": deltas_agree,
        "before_used_ratio": before_used_ratio,
    }


def format_summary(data: dict) -> str:
    b = data["before"]
    a = data["after"]
    lines = [
        "SUMMARY",
        "DF SUMMARY (derived from raw evidence — never retyped)",
        f"source: {data['source']}",
        f"before: used={b['used']} available={b['available']} total={b['total']} use_pct_reported={b['use_pct_reported']}",
        f"after:  used={a['used']} available={a['available']} total={a['total']} use_pct_reported={a['use_pct_reported']}",
        f"used_delta_bytes={data['used_delta_bytes']}",
        f"available_delta_bytes={data['available_delta_bytes']}",
        f"deltas_agree={'true' if data['deltas_agree'] else 'false'}",
        f"before_used_ratio={data['before_used_ratio']:.6f}",
        "note: df Use% is a CEILING (rounds up); the action selects on BYTES, never on the percentage.",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stderr.write("error: missing evidence file argument\n")
        return EXIT_REFUSED
    path = argv[0]
    try:
        data = parse_evidence(path)
    except (EvidenceDfError, OSError, UnicodeError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_REFUSED
    sys.stdout.write(format_summary(data))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
