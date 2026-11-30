"""Phase 1b — the pure-Python output compactor (domain-keyed command-output).

WHY THIS EXISTS (Phase 1b / token-cost-optimization)
----------------------------------------------------
Command output reaches the model either whole (a 150k-char bash capture is
~37.5k tokens) or through a BLIND positional cut. This module provides the
middle ground: keep every structurally meaningful marker VERBATIM, remove only
classified noise, and say so with an explicit marker line.

It is post-processing on an already-captured in-memory string. No shell
wrapper, no host binary, no LLM call, no DB access, no schema change, no new
dependency, no network. Deterministic and linear-ish: it runs on EVERY bash
call, so it must never do quadratic scanning or backtrack.

THE ORDER (R4, BINDING) — capture → DOMAIN COMPACTOR → ``_tail_truncate`` →
ToolMessage
-----------------------------------------------------------------------------
The domain compactor runs BEFORE ``daemon/tools/_tail_truncate.py``'s head+tail
net, at BOTH seams:

    capture → DOMAIN COMPACTOR (keeps all structure, drops only classified noise)
            → _tail_truncate  (the UNCONDITIONAL final safety net)
            → ToolMessage

WHY, with the receipt:

1. ``_tail_truncate``'s head+tail net is a BLIND POSITIONAL cut — it keeps
   head 15k + tail 12k **chars** of a 150,000-char output ⇒ ~82 % of the output
   is dropped positionally. The pytest ``=== FAILURES ===`` block sits
   MID-output (after the banner/progress, before the summary) ⇒ for any large
   run the net swallows it entirely, violating plan-overview.md:175 ("the LLM
   must retain access to test summaries, failure counts, and exit status").
2. The order costs NO extra memory: the bash lane already holds the FULL
   output string in RAM at the capture point, and ``proc_logs`` holds the full
   body before truncation. The compactor works on the resident string.
3. ``_tail_truncate`` STAYS the unconditional final net (Phase 0's deliberate
   anti-front-slice rule) and is NEVER deleted or modified. After domain
   compaction the string is usually far under the 27k-char threshold, so the
   net rarely fires — no structural loss in the common case, a hard positional
   guarantee in the pathological case.

THE MUST-SURVIVE CONTRACT (plan §2)
-----------------------------------
A marker present in the INPUT is present in the OUTPUT, VERBATIM, at least
once. The invariant is enforced MECHANICALLY here: every line a family rule
wants to drop is first tested against that family's must-survive predicates
(``_keep_*``); a candidate that carries signal is never dropped. The
predicates are a SUPERSET of the acceptance instrument's marker extraction, so
the contract holds by construction rather than by inspection.

UNIVERSAL: the bash tool's own ``EXIT CODE: {returncode}`` line — a NON-ZERO
exit code ALWAYS survives, in every family, without exception.

THE MARKER (plan §3.1) — exactly ONE per compacted output, formatted exactly::

    compacted: N lines -> M

``N`` = the input line count, ``M`` = the output line count (the output
includes the marker line itself). The marker is APPENDED AT THE END of the
compacted body (plan §3.3: "the marker line is appended at the END … so the
head of the output still reads as the command's own output"). §3.2's
illustrative block shows the marker FIRST — the normative placement statement
(§3.3) beats the example, so marker-LAST is the ruling implemented here; the
leader may flip it in one line (see ``MARKER_AT_END``).

THE NEVER-WORSE POST-CONDITION (STRICT — leader ruling)
------------------------------------------------------
"compacted" means CHANGED, not merely ELIGIBLE. The compactor builds the
candidate (body + marker) and returns the input UNCHANGED — byte-identical,
no marker — unless the candidate is STRICTLY shorter than the input. No output
ever grows; the marker tax on a no-op call disappears. A no-op returns the
input unchanged — no marker. A genuinely shrinking input is returned with
exactly one marker and is strictly shorter.

THE SWITCHES (plan §4)
----------------------
* ``ENSEMBLE_OUTPUT_COMPACTOR`` — the GLOBAL boolean, read through the SHARED
  helper ``daemon/_env_flag.py`` (``env_flag_enabled``) with the DEFAULT
  policy (``0``/``false``/``no``/``off`` disable; absent/unknown ⇒ ON). No
  20th env-flag copy is added.
* ``ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES`` — the PER-FAMILY disable LIST,
  parsed by a SMALL DEDICATED PARSER (a boolean helper cannot express a
  list): comma-separated, whitespace-stripped, case-insensitive; unknown names
  are IGNORED with ONE warning (not one per call).

Both switches are read PER CALL, so a config cached at import is impossible;
``reset_config()`` exists as an explicit hook for callers that want to force
a re-read (it clears the warn-once bookkeeping).

The grep matches-per-file cap ships as a MECHANISM with the DEFAULT OFF
(unlimited) ⇒ in 1b NO grep match line is dropped. Any non-default cap value
requires measured evidence + leader ratification.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Callable, Sequence

# Phase 1a (tidier B2): policy-as-data helper in the neutral daemon leaf.
from .._env_flag import env_flag_enabled

logger = logging.getLogger(__name__)

__all__ = [
    "GLOBAL_SWITCH",
    "FAMILY_SWITCH",
    "FAMILY_PYTEST",
    "FAMILY_PYTEST_COLLECT",
    "FAMILY_GIT_DIFF",
    "FAMILY_GREP",
    "FAMILY_LS",
    "FAMILY_LS_FIND",
    "KNOWN_FAMILIES",
    "MARKER_FORMAT",
    "MARKER_AT_END",
    "compact",
    "compact_output",
    "compact_command_output",
    "reset_config",
    "resolve_family",
    "detect_family_from_command",
    "detect_family_from_content",
]

# ── the two switches (plan §4) ──────────────────────────────────────────────
GLOBAL_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR"
FAMILY_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES"

# ── the four families (plan §1.3) + the --collect-only sub-rule ────────────
FAMILY_PYTEST = "pytest"
FAMILY_PYTEST_COLLECT = "pytest_collect"
FAMILY_GIT_DIFF = "git_diff"
FAMILY_GREP = "grep"
FAMILY_LS = "ls"
FAMILY_LS_FIND = "ls_find"

KNOWN_FAMILIES: frozenset[str] = frozenset(
    {
        FAMILY_PYTEST,
        FAMILY_PYTEST_COLLECT,
        FAMILY_GIT_DIFF,
        FAMILY_GREP,
        FAMILY_LS,
        FAMILY_LS_FIND,
    }
)

# Named thresholds (avoid bare magic numbers in the hot path).
_GREP_MIN_MATCH_LINES: int = 3
_LS_FIND_MIN_ENTRIES: int = 3
_LS_FIND_MIN_RUN: int = 5
_COMMON_DIR_MIN_LEN: int = 3

#: The marker line format (plan §3.1) — exactly ``compacted: N lines -> M``.
MARKER_FORMAT = "compacted: {n} lines -> {m}"
#: Placement ruling: the marker is APPENDED AT THE END of the compacted body
#: (plan §3.3 normative placement). Flip to False for the §3.2 example form.
MARKER_AT_END = True

#: Context lines kept per git-diff hunk (plan §2 — the only large droppable
#: class in the git family). Context BEYOND this budget is dropped.
GIT_CONTEXT_BUDGET = 3

#: The grep matches-per-file cap — a MECHANISM with the DEFAULT OFF
#: (unlimited). ``None`` ⇒ NO match line is ever dropped. Any non-default
#: value requires measured evidence + leader ratification (plan §7.4.2).
GREP_MATCHES_PER_FILE_CAP: int | None = None


# ═══════════════════════════════════════════════════════════════════════════
# Switch reading
# ═══════════════════════════════════════════════════════════════════════════

#: Unknown family names warn ONCE per process (not once per call).
_WARNED_UNKNOWN_FAMILIES: set[str] = set()


def reset_config() -> None:
    """Clear the module's cached switch bookkeeping.

    The two switches are read PER CALL, so this hook is a safety valve rather
    than a requirement: it clears the warn-once bookkeeping so a re-read can
    warn again. Exposed because the measurement harness calls it before each
    switch state.
    """
    _WARNED_UNKNOWN_FAMILIES.clear()


def global_enabled() -> bool:
    """Return whether the global switch leaves the compactor ON (default ON)."""
    return env_flag_enabled(GLOBAL_SWITCH)


def disabled_families() -> frozenset[str]:
    """Parse the per-family disable list (plan §4).

    Comma-separated, whitespace-stripped, case-insensitive. Unknown names are
    IGNORED with ONE warning (per name, per process — never one per call).
    Empty / absent ⇒ no family disabled.
    """
    raw = os.environ.get(FAMILY_SWITCH)
    if not raw or not raw.strip():
        return frozenset()
    known: set[str] = set()
    unknown: set[str] = set()
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        if token in KNOWN_FAMILIES:
            known.add(token)
        else:
            unknown.add(token)
    if unknown:
        fresh = sorted(unknown - _WARNED_UNKNOWN_FAMILIES)
        if fresh:
            _WARNED_UNKNOWN_FAMILIES.update(fresh)
            logger.warning(
                "output-compactor: ignoring unknown family name(s) in %s: %s "
                "(known: %s)",
                FAMILY_SWITCH,
                ", ".join(fresh),
                ", ".join(sorted(KNOWN_FAMILIES)),
            )
    return frozenset(known)


# ═══════════════════════════════════════════════════════════════════════════
# Family detection — command first, conservative content fallback
# ═══════════════════════════════════════════════════════════════════════════

#: The programs a family rule exists for. Detection scans a segment for the
#: FIRST token that names one of them, so wrappers (``sudo -u x``, ``timeout
#: 300``, ``env FOO=bar``, ``cd /x &&``) never hide the real command.
_KNOWN_PROGRAMS = frozenset(
    {
        "pytest",
        "py.test",
        "git",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "ag",
        "ls",
        "find",
    }
)

#: Shell separators — a command may be a pipeline (``a && b | c``).
_SEGMENT_SPLIT_RE = re.compile(r"&&|\|\||;|\||\n")


def _segment_program(segment: str) -> tuple[str, list[str]]:
    """Return ``(program_basename, tokens_from_the_program_on)``.

    The program is the FIRST token naming a known program; the returned token
    list starts AT it so the sub-command lookup (e.g. ``git diff``) and the
    ``--collect-only`` probe never see a wrapper's arguments.
    """
    tokens = segment.split()
    for index, token in enumerate(tokens):
        base = token.rsplit("/", 1)[-1]
        if base in _KNOWN_PROGRAMS:
            return base, tokens[index:]
    return "", tokens


def _classify_program(program: str, tokens: Sequence[str]) -> str | None:
    """Map a program name + its tokens onto a family (or ``None``)."""
    if program in ("pytest", "py.test"):
        if any(
            token in ("--collect-only", "--co", "--collectonly")
            for token in tokens
        ):
            return FAMILY_PYTEST_COLLECT
        return FAMILY_PYTEST
    if program == "git":
        for token in tokens[1:]:
            if token.startswith("-"):
                continue
            # Only ``git diff`` is in scope (plan §1.3) — ``git status`` /
            # ``git log`` have NO measured corpus and NO rule.
            return FAMILY_GIT_DIFF if token == "diff" else None
        return None
    if program in ("grep", "egrep", "fgrep", "rg", "ag"):
        return FAMILY_GREP
    if program == "ls":
        return FAMILY_LS
    if program == "find":
        return FAMILY_LS_FIND
    return None


#: The high-volume families win over the listing families when a command
#: chains several known programs (``pytest … && ls`` ⇒ pytest is the payload).
_PRIMARY_FAMILIES = frozenset(
    {FAMILY_PYTEST, FAMILY_PYTEST_COLLECT, FAMILY_GIT_DIFF, FAMILY_GREP}
)


def detect_family_from_command(command: str | None) -> str | None:
    """Detect the family from a shell command string.

    Returns ``None`` when the command is unknown, empty, or names a program
    that has NO rule (e.g. ``git status`` / ``git log`` — plan §1.3).
    """
    if not command or not isinstance(command, str):
        return None
    primary: str | None = None
    secondary: str | None = None
    for segment in _SEGMENT_SPLIT_RE.split(command):
        segment = segment.strip()
        if not segment:
            continue
        program, tokens = _segment_program(segment)
        if not program:
            continue
        family = _classify_program(program, tokens)
        if family is None:
            continue
        if family in _PRIMARY_FAMILIES:
            if primary is None:
                primary = family
        elif secondary is None:
            secondary = family
    return primary or secondary


def detect_family_from_content(text: str) -> str | None:
    """Conservative CONTENT detection — the fallback for ``proc_logs``.

    ``proc_logs`` has no command: only the captured body. Detection is
    deliberately conservative: when nothing is recognised the caller returns
    the text UNCHANGED (no marker, no compaction) — never guess destructively.
    """
    if not text:
        return None
    lines = text.splitlines()
    if not lines:
        return None
    for line in lines:
        if _GIT_DIFF_HEADER_RE.match(line):
            return FAMILY_GIT_DIFF
    has_failure = any(
        ("=== FAILURES ===" in line)
        or ("=== ERRORS ===" in line)
        or ("short test summary info" in line)
        for line in lines
    )
    has_session = any(_COLLECT_HEADER_RE.search(line) for line in lines)
    has_collect_count = any(_COLLECT_COUNT_RE.search(line) for line in lines)
    if has_session or has_collect_count:
        return FAMILY_PYTEST if has_failure else FAMILY_PYTEST_COLLECT
    if has_failure:
        return FAMILY_PYTEST
    if any(_PYTEST_COUNTS_LINE_RE.match(line) for line in lines):
        return FAMILY_PYTEST
    match_lines = sum(1 for line in lines if _GREP_MATCH_RE.match(line))
    if match_lines >= _GREP_MIN_MATCH_LINES and match_lines * 2 >= len(lines):
        return FAMILY_GREP
    if any(_LS_TOTAL_RE.match(line) for line in lines):
        return FAMILY_LS
    if sum(1 for line in lines if line.startswith("./")) >= _LS_FIND_MIN_ENTRIES:
        return FAMILY_LS_FIND
    return None


def resolve_family(
    *,
    family: str | None = None,
    command: str | None = None,
    text: str | None = None,
) -> str | None:
    """Resolve the family: explicit ``family`` → command → content.

    An explicit but UNKNOWN family name resolves to ``None`` (no rule ships
    for it — e.g. ``git status``): the caller then leaves the text untouched.
    """
    if family:
        token = str(family).strip().lower()
        return token if token in KNOWN_FAMILIES else None
    if command:
        detected = detect_family_from_command(command)
        if detected:
            return detected
    if text:
        return detect_family_from_content(text)
    return None


# ═══════════════════════════════════════════════════════════════════════════
# MUST-SURVIVE predicates (plan §2) — a superset of the acceptance instrument
# ═══════════════════════════════════════════════════════════════════════════

_EXIT_CODE_RE = re.compile(r"\bEXIT CODE:\s*-?\d+\b")

# Shared error strings (single source — never duplicate).
_PERMISSION_DENIED = "Permission denied"
_NO_SUCH_FILE_OR_DIR = "No such file or directory"

# pytest
_PYTEST_FAILURES_HEADER = "=== FAILURES ==="
_PYTEST_FAILURE_NAME_RE = re.compile(r"^_{2,}\s+\S.*\S\s+_{2,}\s*$")
_PYTEST_LOCATION_RE = re.compile(r"^\S+\.py:\d+:\s+in\s+\S+")
_PYTEST_ASSERT_RE = re.compile(r"^\s*assert\b")
_PYTEST_E_ASSERT_RE = re.compile(r"^E\s+AssertionError:")
_PYTEST_FAILED_RE = re.compile(r"^FAILED\s+\S+")
_PYTEST_ERROR_RE = re.compile(r"^ERROR\s+\S+")
_PYTEST_COUNTS_RE = re.compile(r"\d+\s+failed\b|\d+\s+passed\b.*\bin\b")
_PYTEST_COUNTS_LINE_RE = re.compile(r"^\d+\s+(?:passed|failed|error|errors)\b")
_PYTEST_SUMMARY_BANNER = "short test summary info"
_PYTEST_WARNINGS_BANNER = "warnings summary"
_PYTEST_WARNING_ENTRY_RE = re.compile(r"^\s+\S+\.py:\d+:.*Warning")
_PYTEST_TRACEBACK_HEADER = "Traceback (most recent call last):"
#: The exception line — kept EVERYWHERE it appears (the acceptance instrument
#: only extracts it within 40 lines of a traceback header; keeping it always
#: is the safe superset).
_EXCEPTION_LINE_RE = re.compile(
    r"^(?:E\s+)?[A-Za-z_]\w*(?:Error|Exception|Failure|Warning|Timeout)\b"
)

# pytest --collect-only
_COLLECT_HEADER_RE = re.compile(r"=+\s*test session starts\s*=+")
_COLLECT_COUNT_RE = re.compile(r"\bcollected\s+\d+\s+item|\d+\s+tests?\s+collected")
_COLLECT_ERROR_RE = re.compile(r"ERROR collecting|=== ERRORS ===|^ERROR\s+\S+")
_COLLECT_E_LINE_RE = re.compile(r"^E\s+")

# git diff
_GIT_DIFF_HEADER_RE = re.compile(r"^diff --git ")
_GIT_INDEX_RE = re.compile(r"^index [0-9a-f]{7,}\.\.[0-9a-f]{7,}")
_GIT_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")
_GIT_FILE_HEADER_RE = re.compile(r"^(?:---|\+\+\+) [ab]/")
_GIT_MODE_RE = re.compile(r"^(?:new file mode|deleted file mode|rename from|rename to)\b")
_GIT_ERROR_RE = re.compile(r"^(?:fatal|error|warning):", re.IGNORECASE)

# grep
_GREP_BINARY_RE = re.compile(r"^Binary file .* matches$")
_GREP_MISSING_RE = re.compile(r"^grep: .*No such file or directory")
_GREP_PERMISSION = _PERMISSION_DENIED
_GREP_MATCH_RE = re.compile(r"^[^:\s][^:]*:\d+:")
_GREP_COUNT_RE = re.compile(r"\b\d+\s+matches?\b")

# ls / find
_LS_NO_SUCH_FILE = _NO_SUCH_FILE_OR_DIR
_LS_PERMISSION = _PERMISSION_DENIED
_LS_ERROR_RE = re.compile(r"^(?:ls|find):\s")
_LS_TOTAL_RE = re.compile(r"^total \d+\s*$")


def _keep_pytest(line: str) -> bool:
    """True when the line carries pytest failure signal (plan §2)."""
    return bool(
        _EXIT_CODE_RE.search(line)
        or _PYTEST_FAILURES_HEADER in line
        or _PYTEST_FAILURE_NAME_RE.match(line)
        or _PYTEST_LOCATION_RE.match(line)
        or _PYTEST_ASSERT_RE.match(line)
        or _PYTEST_E_ASSERT_RE.match(line)
        or _PYTEST_FAILED_RE.match(line)
        or _PYTEST_ERROR_RE.match(line)
        or _PYTEST_COUNTS_RE.search(line)
        or _PYTEST_SUMMARY_BANNER in line
        or _PYTEST_WARNINGS_BANNER in line
        or _PYTEST_WARNING_ENTRY_RE.match(line)
        or _PYTEST_TRACEBACK_HEADER in line
        or _EXCEPTION_LINE_RE.match(line)
    )


def _keep_pytest_collect(line: str) -> bool:
    """True when the line carries collection-failure signal (plan §2)."""
    return bool(
        _EXIT_CODE_RE.search(line)
        or _COLLECT_HEADER_RE.search(line)
        or _COLLECT_COUNT_RE.search(line)
        or _COLLECT_ERROR_RE.search(line)
        or _COLLECT_E_LINE_RE.match(line)
        or _PYTEST_SUMMARY_BANNER in line
        or _PYTEST_TRACEBACK_HEADER in line
        or _EXCEPTION_LINE_RE.match(line)
    )


def _keep_git_diff(line: str) -> bool:
    """True when the line carries diff structure / error signal (plan §2)."""
    return bool(
        _EXIT_CODE_RE.search(line)
        or _GIT_DIFF_HEADER_RE.match(line)
        or _GIT_INDEX_RE.match(line)
        or _GIT_HUNK_RE.match(line)
        or _GIT_FILE_HEADER_RE.match(line)
        or _GIT_MODE_RE.match(line)
        or _GIT_ERROR_RE.match(line)
    )


def _keep_grep(line: str) -> bool:
    """True when the line carries grep match / error / count signal (plan §2)."""
    return bool(
        _EXIT_CODE_RE.search(line)
        or _GREP_BINARY_RE.match(line)
        or _GREP_MISSING_RE.search(line)
        or _GREP_PERMISSION in line
        or _GREP_MATCH_RE.match(line)
        or _GREP_COUNT_RE.search(line)
    )


def _keep_ls_find(line: str) -> bool:
    """True when the line carries listing error / count signal (plan §2)."""
    return bool(
        _EXIT_CODE_RE.search(line)
        or _LS_NO_SUCH_FILE in line
        or _LS_PERMISSION in line
        or _LS_ERROR_RE.match(line)
        or _LS_TOTAL_RE.match(line)
    )


# ═══════════════════════════════════════════════════════════════════════════
# The per-family rules
# ═══════════════════════════════════════════════════════════════════════════

# ── pytest ─────────────────────────────────────────────────────────────────
#: The droppable pytest classes, as ONE alternation (this rule runs on EVERY
#: bash call — the hot path stays a single regex match per line):
#: the ``platform``/``plugins``/``rootdir``/``configfile``/``asyncio``/
#: ``timeout`` banner, the progress-dot line, and the per-test ``PASSED`` line.
_PYTEST_DROPPABLE_RE = re.compile(
    r"^(?:"
    r"platform \S+ -- Python .*"
    r"|plugins: .*"
    r"|rootdir: .*"
    r"|configfile: .*"
    r"|asyncio: mode=.*"
    r"|timeout: .*"
    r"|[.sFExX]+\s*\[\s*\d+%\]\s*$"
    r"|(?:\S+\.py::\S+\s+)?PASSED\b"
    r")"
)
#: pytest's captured-output section header.
_CAPTURED_HEADER_RE = re.compile(
    r"^-{3,}\s*Captured (?:stdout|stderr|log) call\s*-{3,}\s*$"
)
#: A decorated section header — terminates a captured block.
_SECTION_HEADER_RE = re.compile(r"^[=-]{3,}\s*\S.*\S\s*[=-]{3,}\s*$")
#: Any failure signal inside a captured block ⇒ the block is KEPT.
_CAPTURED_SIGNAL_RE = re.compile(
    r"\bassert\b|\b(?:Error|Exception|Traceback)\b|^(?:FAILED|ERROR)\b"
)


def _rule_pytest(lines: list[str]) -> list[str]:
    """pytest — drop the banner / progress dots / per-test PASSED lines.

    Droppable (plan §2): the ``platform``/``plugins``/``rootdir``/``configfile``
    /``asyncio``/``timeout`` banner, per-test ``PASSED`` lines, captured-log
    blocks containing no assertion, and the progress dots. The failure block,
    the warnings summary, the short-test-summary and the final counts line are
    NEVER dropped (they carry the must-survive markers).
    """
    out: list[str] = []
    index = 0
    total = len(lines)
    while index < total:
        line = lines[index]
        if _CAPTURED_HEADER_RE.match(line):
            end = index + 1
            while end < total and not _SECTION_HEADER_RE.match(lines[end]):
                end += 1
            block = lines[index:end]
            # Drop ONLY header-terminated blocks carrying no failure signal.
            # An unterminated block (runs to EOF -- a killed run, a custom
            # reporter, a capped window) is NEVER dropped: it may contain the
            # bash tool's own EXIT CODE line, which must always survive.
            if end < total and not any(_CAPTURED_SIGNAL_RE.search(entry) for entry in block[1:]):
                # Captured log with no assertion ⇒ droppable noise.
                index = end
                continue
            out.extend(block)
            index = end
            continue
        if _PYTEST_DROPPABLE_RE.match(line) and not _keep_pytest(line):
            index += 1
            continue
        out.append(line)
        index += 1
    return out


# ── pytest --collect-only ─────────────────────────────────────────────────
#: A BARE node id — ``path/to/test_x.py::test_name`` and NOTHING after it.
#: A node id carrying a payload (``… :: AssertionError: …``) is NOT bare: it
#: carries failure signal and is never replaced.
_BARE_NODE_ID_RE = re.compile(r"^[\w./\\+-]+\.py::\S+$")

_COLLECT_SUMMARY_TEMPLATE = (
    "collected: {count} node ids across {files} files "
    "(largest: {largest} — {largest_count} ids)"
)
_COLLECT_HINT_TEMPLATE = (
    "hint: re-run with a filter to get only the ids you need, e.g.\n"
    '      pytest --collect-only -q -k "<substring>" {path}'
)


def _collect_replacement(run: list[str]) -> list[str] | None:
    """Build the per-file count summary + actionable hint for a node-id run.

    Returns ``None`` when the replacement is not STRICTLY smaller than the
    block it replaces — the payload is then kept verbatim (never worse).
    """
    if len(run) < 2:
        return None
    per_file: dict[str, int] = {}
    for node_id in run:
        path = node_id.split("::", 1)[0]
        per_file[path] = per_file.get(path, 0) + 1
    largest = max(per_file.items(), key=lambda item: (item[1], item[0]))
    summary = _COLLECT_SUMMARY_TEMPLATE.format(
        count=len(run),
        files=len(per_file),
        largest=largest[0],
        largest_count=largest[1],
    )
    hint = _COLLECT_HINT_TEMPLATE.format(path=largest[0])
    replacement = summary.split("\n") + hint.split("\n")
    if sum(len(entry) for entry in replacement) >= sum(len(entry) for entry in run):
        return None
    return replacement


def _rule_pytest_collect(lines: list[str]) -> list[str]:
    """pytest --collect-only — replace the node-id list with a summary + hint.

    The header, the final collected-count line and any collection ERROR block
    survive verbatim (plan §3.2). The node-id list is replaced — never
    silently dropped: the summary states what was replaced and the hint names
    the cheap filtered query.
    """
    out: list[str] = []
    index = 0
    total = len(lines)
    while index < total:
        if _BARE_NODE_ID_RE.match(lines[index]) and not _keep_pytest_collect(
            lines[index]
        ):
            end = index
            while end < total and _BARE_NODE_ID_RE.match(lines[end]):
                end += 1
            run = lines[index:end]
            replacement = _collect_replacement(run)
            if replacement is not None:
                out.extend(replacement)
            else:
                out.extend(run)
            index = end
            continue
        out.append(lines[index])
        index += 1
    return out


# ── git diff ───────────────────────────────────────────────────────────────
def _rule_git_diff(lines: list[str]) -> list[str]:
    """git diff — drop context lines BEYOND the per-hunk budget.

    The ``del``/``add`` payload IS the diff's content and is never dropped.
    The rule only applies to a real diff (a ``diff --git`` header must be
    present) so a report that merely contains indented lines is untouched.
    """
    if not any(_GIT_DIFF_HEADER_RE.match(line) for line in lines):
        return lines
    out: list[str] = []
    in_hunk = False
    context_left = GIT_CONTEXT_BUDGET
    for line in lines:
        if _GIT_HUNK_RE.match(line):
            in_hunk = True
            context_left = GIT_CONTEXT_BUDGET
            out.append(line)
            continue
        if (
            _GIT_DIFF_HEADER_RE.match(line)
            or _GIT_INDEX_RE.match(line)
            or _GIT_FILE_HEADER_RE.match(line)
            or _GIT_MODE_RE.match(line)
        ):
            in_hunk = False
            out.append(line)
            continue
        if in_hunk and line.startswith(" ") and not _keep_git_diff(line):
            if context_left > 0:
                context_left -= 1
                out.append(line)
            continue
        out.append(line)
    return out


# ── grep ───────────────────────────────────────────────────────────────────
def _rule_grep(lines: list[str]) -> list[str]:
    """grep — preserve every match line verbatim.

    The matches-per-file cap ships as a MECHANISM with the DEFAULT OFF
    (unlimited) ⇒ in 1b NO match line is dropped (plan §2/§7.4.2). The
    ``Binary file … matches`` / missing-file / permission / count lines are
    must-survive and always kept.
    """
    cap = GREP_MATCHES_PER_FILE_CAP
    if cap is None or cap <= 0:
        return lines
    out: list[str] = []
    counts: dict[str, int] = {}
    for line in lines:
        if not _GREP_MATCH_RE.match(line):
            out.append(line)
            continue
        path = line.split(":", 1)[0]
        seen = counts.get(path, 0)
        counts[path] = seen + 1
        if seen < cap:
            out.append(line)
            continue
        if seen == cap:
            # Announce the omission once per file — never drop silently.
            out.append(f"{path}: matches beyond the cap of {cap} omitted")
    return out


# ── ls / find ──────────────────────────────────────────────────────────────
_FIND_ENTRY_RE = re.compile(r"^\.{1,2}/")


def _common_directory(entries: Sequence[str]) -> str:
    """Return the common DIRECTORY prefix of ``entries`` (``""`` when none).

    Component-wise (not character-wise) so ``./a/b`` and ``./a/bc`` never
    share a partial component.
    """
    parts = [entry.rsplit("/", 1)[0].split("/") for entry in entries]
    if not parts:
        return ""
    common: list[str] = []
    for group in zip(*parts):
        if len(set(group)) != 1:
            break
        common.append(group[0])
    return "/".join(common)


def _rule_ls_find(lines: list[str]) -> list[str]:
    """ls / find — collapse a repeated directory prefix.

    The listing entries are NEVER dropped: in a run of ``find``-style entries
    that share a directory prefix, the FIRST entry keeps its full path (so the
    prefix stays visible) and the remaining entries are shown relative to that
    directory (``prefix + name`` reconstructs the path). The LINE count never
    grows and the rewrite is applied only when it is strictly smaller.
    """
    out: list[str] = []
    index = 0
    total = len(lines)
    while index < total:
        line = lines[index]
        if _FIND_ENTRY_RE.match(line) and not _keep_ls_find(line):
            end = index
            while end < total and _FIND_ENTRY_RE.match(lines[end]):
                end += 1
            run = lines[index:end]
            if len(run) >= _LS_FIND_MIN_RUN:
                head = _common_directory(run)
                if len(head) >= _COMMON_DIR_MIN_LEN:
                    head = head + "/"
                    rewritten = [run[0]] + [
                        "  " + entry[len(head) :] for entry in run[1:]
                    ]
                    if sum(len(e) for e in rewritten) < sum(len(e) for e in run):
                        out.extend(rewritten)
                        index = end
                        continue
            out.extend(run)
            index = end
            continue
        out.append(line)
        index += 1
    return out


_RULES: dict[str, Callable[[list[str]], list[str]]] = {
    FAMILY_PYTEST: _rule_pytest,
    FAMILY_PYTEST_COLLECT: _rule_pytest_collect,
    FAMILY_GIT_DIFF: _rule_git_diff,
    FAMILY_GREP: _rule_grep,
    FAMILY_LS: _rule_ls_find,
    FAMILY_LS_FIND: _rule_ls_find,
}


# ═══════════════════════════════════════════════════════════════════════════
# The public entry point
# ═══════════════════════════════════════════════════════════════════════════


def compact(text: str, *, family: str | None = None, command: str | None = None) -> str:
    """Compact one captured command output.

    Args:
        text: The captured output (stdout/stderr of ``bash``, the body of
            ``proc_logs``). Must be a ``str``; a non-str raises ``TypeError``.
        family: The explicit family, when the caller knows it. A known name
            wins; an UNKNOWN name means "no rule ships for this" and the text
            is returned unchanged.
        command: The command that produced the output. Used to DETECT the
            family when ``family`` is not given (the ``bash`` seam knows only
            the command). When neither is given, a conservative CONTENT
            detection runs (the ``proc_logs`` seam).

    Returns:
        The compacted text with exactly ONE ``compacted: N lines -> M`` marker
        line appended at the END, or the INPUT UNCHANGED (byte-identical, no
        marker) when the compactor is disabled, the family is unknown, the
        family is disabled by the per-family switch, or the candidate
        (body + marker) is not STRICTLY shorter than the input.
    """
    if not isinstance(text, str):
        raise TypeError(
            "compact() expects str, got " + type(text).__name__
        )
    if not text:
        return text
    if not global_enabled():
        return text
    resolved = resolve_family(family=family, command=command, text=text)
    if resolved is None:
        # Unknown family => untouched. Never guess destructively.
        return text
    if resolved in disabled_families():
        return text

    # Split on "\n" ONLY so a trailing "\r" stays inside the line text and
    # "\n".join(text.split("\n")) == text for EVERY input (CRLF, lone \r,
    # no trailing newline, empty). Body bytes of surviving lines are preserved
    # exactly; rules may match on line.rstrip("\r").
    lines = text.split("\n")
    trailing_empty = len(lines) > 1 and lines[-1] == ""
    body_input = lines[:-1] if trailing_empty else lines
    rule = _RULES.get(resolved)
    body = rule(body_input) if rule is not None else list(body_input)

    # The marker may adopt the input's line-ending convention.
    crlf = "\r\n" in text
    marker = MARKER_FORMAT.format(n=len(body_input), m=len(body) + 1)
    if crlf:
        marker = marker + "\r"

    # STRICT never_worse post-condition (leader ruling): "compacted" means
    # CHANGED, not merely ELIGIBLE. Build the candidate (body + marker) and
    # return the input UNCHANGED -- byte-identical, no marker -- unless the
    # candidate is STRICTLY shorter than the input. No output ever grows.
    if MARKER_AT_END:
        if trailing_empty:
            output_lines = body + [marker, ""]
        else:
            output_lines = body + [marker]
    else:
        if trailing_empty:
            output_lines = [marker] + body + [""]
        else:
            output_lines = [marker] + body
    candidate = "\n".join(output_lines)
    if len(candidate) >= len(text):
        return text
    return candidate



#: Aliases — the measurement harness accepts any of these names.
compact_output = compact
compact_command_output = compact
