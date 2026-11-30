"""Tail-preserving output truncation shared by the bash and proc lanes.

WHY THIS EXISTS (Phase 0 QW2 / token-cost-optimization)
-------------------------------------------------------
The bash lane used to slice output with ``content[:150000]``. That is a
CORRECTNESS BUG: pytest failure summaries, ``FAILED`` lines, exit codes and
build errors live at the BOTTOM of command output, so the model was blind to
exactly the signal it needed. This module replaces front-slicing with a
head+tail split that ALWAYS preserves the tail.

Contract (architecture-recommendation.md §3.4 / Phase 0 QW2):

* head = first ``HEAD_CHARS`` (15,000) code points, tail = last ``TAIL_CHARS``
  (12,000) code points, joined by an explicit ``[... N chars truncated ...]``
  marker. The marker makes the loss visible instead of silent.
* Boundary snapping: head snaps to the last newline in its final 300 chars;
  tail snaps to the first newline in its initial 300 chars. No mid-line cuts.
* ANSI escape stripping (CSI / OSC / 2-byte) — cosmetic, behind the
  ``ENSEMBLE_BASH_COMPACT`` kill switch together with the line cap.
* UTF-8 safety: operates on Python ``str`` (code points), never on bytes, so a
  multibyte character can never be split.

KILL-SWITCH SEMANTICS (load-bearing)
------------------------------------
``ENSEMBLE_BASH_COMPACT=0`` disables ONLY ANSI stripping and the line cap.
Head+tail truncation is UNCONDITIONAL — there is deliberately NO switch that
restores the legacy front-slice, because the front-slice IS the bug.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = [
    "HEAD_CHARS",
    "TAIL_CHARS",
    "SNAP_WINDOW_CHARS",
    "MAX_OUTPUT_LINES",
    "TRUNCATION_MARKER",
    "LINE_TRUNCATION_MARKER",
    "strip_ansi",
    "cap_lines",
    "tail_truncate",
    "bash_compact_enabled",
    "compact_bash_output",
]

#: Head / tail budgets for the character split (architecture §3.4).
HEAD_CHARS: int = 15_000
TAIL_CHARS: int = 12_000
#: Window inside which a head/tail cut snaps to a line boundary.
SNAP_WINDOW_CHARS: int = 300
#: Cosmetic line cap (disabled by ``ENSEMBLE_BASH_COMPACT=0``).
MAX_OUTPUT_LINES: int = 2_000

TRUNCATION_MARKER: str = "\n[... {omitted} chars truncated ...]\n"
LINE_TRUNCATION_MARKER: str = "\n[... {omitted} lines truncated ...]\n"

# ANSI escape sequences — stripped BEFORE any other processing (arch §3.6).
_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_TWO_BYTE_RE = re.compile(r"\x1b[@-Z\\-_]")

_BASH_COMPACT_ENV = "ENSEMBLE_BASH_COMPACT"


def bash_compact_enabled() -> bool:
    """Return whether the cosmetic ANSI strip + line cap are active (default ON)."""
    # Phase 1a T3 — the shared helper owns the polarity rule. The import is
    # LAZY on purpose: a module-level ``daemon.services`` import would drag
    # the services package __init__ (and its daemon.tools imports) into this
    # module's import graph.
    from daemon.services._env_flag import env_flag_enabled  # noqa: PLC0415

    return env_flag_enabled(_BASH_COMPACT_ENV)


def strip_ansi(text: str) -> str:
    """Remove CSI / OSC / 2-byte ANSI escape sequences from ``text``.

    Textual diagnostics are preserved byte-for-byte; only terminal control
    sequences (which cost tokens and carry no signal) are removed.
    """
    text = "" if text is None else str(text)
    if not text or "\x1b" not in text:
        return text
    cleaned = _OSC_RE.sub("", text)
    cleaned = _CSI_RE.sub("", cleaned)
    return _TWO_BYTE_RE.sub("", cleaned)


def cap_lines(text: str, max_lines: int = MAX_OUTPUT_LINES) -> str:
    """Cap ``text`` to ``max_lines`` with a head+tail split and an explicit marker.

    Keeps the first half and the last half of the budget so a failure summary
    at the bottom survives. No-op when the text already fits.
    """
    if text is None:
        return ""
    if max_lines is None or max_lines <= 0:
        return text
    lines = text.splitlines(keepends=True)
    if len(lines) <= max_lines:
        return text
    head_n = max_lines // 2
    tail_n = max_lines - head_n
    head = "".join(lines[:head_n])
    tail = "".join(lines[-tail_n:])
    omitted = len(lines) - head_n - tail_n
    return head + LINE_TRUNCATION_MARKER.format(omitted=omitted) + tail


def tail_truncate(
    text: str,
    *,
    head_chars: int = HEAD_CHARS,
    tail_chars: int = TAIL_CHARS,
    strip_ansi_enabled: bool = True,
    max_lines: int | None = MAX_OUTPUT_LINES,
) -> str:
    """Truncate ``text`` preserving BOTH the head and the tail.

    Args:
        text: Raw output string.
        head_chars: Characters kept from the start.
        tail_chars: Characters kept from the end.
        strip_ansi_enabled: Whether to strip ANSI escapes first (cosmetic).
        max_lines: Optional cosmetic line cap; ``None`` disables it.

    Returns:
        The original text when it fits; otherwise ``head + marker + tail``.
        Head+tail truncation is ALWAYS active regardless of the cosmetic flags.
    """
    if not isinstance(text, str):
        text = str(text)
    if strip_ansi_enabled:
        text = strip_ansi(text)
    if max_lines is not None and max_lines > 0:
        text = cap_lines(text, max_lines)

    head_chars = max(0, head_chars or 0)
    tail_chars = max(0, tail_chars or 0)
    if len(text) <= head_chars + tail_chars:
        return text

    head = text[:head_chars]
    tail = text[-tail_chars:] if tail_chars else ""

    # Boundary snapping — never cut mid-line when a newline is nearby.
    snap_at = head.rfind("\n", max(0, head_chars - SNAP_WINDOW_CHARS))
    if snap_at != -1:
        head = head[: snap_at + 1]
    if tail:
        snap_at = tail.find("\n", 0, min(SNAP_WINDOW_CHARS, len(tail)))
        if snap_at != -1:
            tail = tail[snap_at + 1 :]

    omitted = len(text) - len(head) - len(tail)
    return head + TRUNCATION_MARKER.format(omitted=max(omitted, 0)) + tail


def compact_bash_output(text: str, **overrides: Any) -> str:
    """The bash lane's entry point — honours ``ENSEMBLE_BASH_COMPACT``.

    The kill switch flips ONLY the cosmetic legs (ANSI strip + line cap);
    head+tail truncation is unconditional.
    """
    enabled = bash_compact_enabled()
    kwargs: dict[str, Any] = {
        "strip_ansi_enabled": enabled,
        "max_lines": MAX_OUTPUT_LINES if enabled else None,
    }
    kwargs.update(overrides)
    return tail_truncate(text, **kwargs)
