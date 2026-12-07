"""Pure edit engine behind ``filesystem.edit_file``.

This module holds the OPERATION core of the edit-file flexibility lane
(task edit-file-flex-20261129): the three-level ``replace`` cascade
(exact -> normalized -> fuzzy), the ``apply_patch`` unified-diff parser /
validator / assembler, and the three line-addressed operations
(``replace_lines``, ``insert``, ``delete``), plus the line model, the
strict per-operation parameter matrix, and the JSON result envelope
(stable key order).

It is PURE on purpose: no filesystem I/O, no locks, no imports from
``daemon.tools.filesystem`` (which imports this module). Orchestration —
path resolution, the prompt-artifact guard, the per-canonical-path lock,
byte reads, the atomic bytes writer, CAS re-check, verification and
restore — lives in ``filesystem.py`` next to the legacy machinery it
mirrors. Keeping the split one-directional means a fault-injection test
can monkeypatch the I/O seams (``os.replace``, ``os.fsync``) without
touching this module, and this module can be unit-tested without a
single file on disk.

The module is kept cohesive in a single file because it is a pure
transformation engine with zero I/O: splitting it would only scatter
tightly coupled helpers (line model, cascade, patch assembly) across
modules without reducing any real dependency.
"""

from __future__ import annotations

import bisect
import difflib
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Error codes (D8 — the closed vocabulary of the JSON error envelope)
# ---------------------------------------------------------------------------

INVALID_PARAMS = "INVALID_PARAMS"
INVALID_PATH = "INVALID_PATH"
FILE_NOT_FOUND = "FILE_NOT_FOUND"
NOT_A_FILE = "NOT_A_FILE"
INVALID_ENCODING = "INVALID_ENCODING"
OLD_STRING_NOT_FOUND = "OLD_STRING_NOT_FOUND"
AMBIGUOUS_MATCH = "AMBIGUOUS_MATCH"
INVALID_LINE_RANGE = "INVALID_LINE_RANGE"
PATCH_CONFLICT = "PATCH_CONFLICT"
INVALID_PATCH_FORMAT = "INVALID_PATCH_FORMAT"
STALE_CONTENT = "STALE_CONTENT"
FUZZY_SCAN_LIMIT = "FUZZY_SCAN_LIMIT"
REFUSED = "REFUSED"
VERIFICATION_FAILED = "VERIFICATION_FAILED"
IO_ERROR = "IO_ERROR"

# Operations. Phase A implements replace + apply_patch; the rest are
# declared for the schema / matrix so Phase B only swaps the availability
# gate for an implementation.
OPERATION_REPLACE = "replace"
OPERATION_REPLACE_LINES = "replace_lines"
OPERATION_INSERT = "insert"
OPERATION_DELETE = "delete"
OPERATION_APPLY_PATCH = "apply_patch"

DECLARED_OPERATIONS = frozenset(
    {
        OPERATION_REPLACE,
        OPERATION_REPLACE_LINES,
        OPERATION_INSERT,
        OPERATION_DELETE,
        OPERATION_APPLY_PATCH,
    }
)

MATCH_MODE_EXACT = "exact"
MATCH_MODE_NORMALIZED = "normalized"
MATCH_MODE_FUZZY = "fuzzy"
MATCH_MODES = (MATCH_MODE_EXACT, MATCH_MODE_NORMALIZED, MATCH_MODE_FUZZY)

DEFAULT_MIN_SIMILARITY = 0.90
DEFAULT_SIMILARITY_MARGIN = 0.05
MIN_SIMILARITY_FLOOR = 0.5
MIN_SIMILARITY_CEILING = 1.0
SIMILARITY_MARGIN_FLOOR = 0.0
SIMILARITY_MARGIN_CEILING = 0.5

# Hard cap on the number of fuzzy candidate windows actually scored. Above
# this the op refuses with FUZZY_SCAN_LIMIT instead of quietly burning CPU
# on an unbounded file (D3).
FUZZY_SCAN_LIMIT_WINDOWS = 5000

# apply_patch: how far (in lines, both directions) from the hunk header's
# declared start a hunk's context/delete sequence may be searched for a
# UNIQUE match when the hint position mismatches (D6).
PATCH_OFFSET_SEARCH_RADIUS = 100

# Maximum candidates listed in AMBIGUOUS_MATCH errors (D8: "max 5").
MAX_REPORTED_CANDIDATES = 5

_NEW_PARAMS = (
    "operation",
    "match_mode",
    "min_similarity",
    "similarity_margin",
    "expected_hash",
    "start_line",
    "end_line",
    "expected_content",
    "content",
    "position",
    "line",
    "anchor",
    "patch",
)

# D2 — strict parameter matrix: op -> (required, allowed). ``workdir`` is
# transport (always allowed, never listed). ``path`` likewise.
_PARAM_MATRIX: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    OPERATION_REPLACE: (
        frozenset({"old_string", "new_string"}),
        frozenset(
            {
                "old_string",
                "new_string",
                "match_mode",
                "min_similarity",
                "similarity_margin",
                "replace_all",
                "expected_hash",
            }
        ),
    ),
    OPERATION_REPLACE_LINES: (
        frozenset({"start_line", "end_line", "new_string"}),
        frozenset(
            {"start_line", "end_line", "new_string", "expected_content", "expected_hash"}
        ),
    ),
    OPERATION_INSERT: (
        frozenset({"position", "content"}),
        frozenset({"line", "anchor", "position", "content", "expected_hash"}),
    ),
    OPERATION_DELETE: (
        frozenset({"start_line", "end_line"}),
        frozenset({"start_line", "end_line", "expected_hash"}),
    ),
    OPERATION_APPLY_PATCH: (
        frozenset({"patch"}),
        frozenset({"patch", "expected_hash"}),
    ),
}


class EditEngineError(Exception):
    """A typed, user-facing edit failure.

    Carries the D8 error ``code`` plus the optional envelope extras
    (``match_count``, ``candidates``, ``best_similarity``, ``best_range``,
    ``strategies_tried``, ``suggested_actions``, ``file_hash``). The tool
    body catches this and renders the JSON error envelope; ANY other
    exception becomes ``IO_ERROR`` with ``str(e)`` only.
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        match_count: int | None = None,
        candidates: list[dict] | None = None,
        best_similarity: float | None = None,
        best_range: dict | None = None,
        strategies_tried: list[str] | None = None,
        suggested_actions: list[str] | None = None,
        file_hash: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.match_count = match_count
        self.candidates = candidates
        self.best_similarity = best_similarity
        self.best_range = best_range
        self.strategies_tried = strategies_tried
        self.suggested_actions = suggested_actions
        self.file_hash = file_hash


# ---------------------------------------------------------------------------
# Line model (D5)
# ---------------------------------------------------------------------------


def normalize_newlines(text: str) -> str:
    """Fold \\r\\n and lone \\r to \\n (the needle/content normalisation)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_lines_keepends(text: str) -> list[str]:
    """Split ``text`` into lines KEEPING their terminators.

    Splits on \\r\\n, \\n and \\r ONLY — deliberately NOT on the exotic
    Unicode boundaries ``str.splitlines`` also honours (\\v, \\x1c,
    \\u2028, ...): this engine reasons about file bytes, where those
    characters are ordinary content.

    "" -> []; "abc" -> ["abc"]; "abc\\n" -> ["abc\\n"]; "a\\rb" -> ["a\\r", "b"].
    """
    lines: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\r":
            end = i + 2 if (i + 1 < n and text[i + 1] == "\n") else i + 1
            lines.append(text[start:end])
            i = end
            start = end
        elif ch == "\n":
            end = i + 1
            lines.append(text[start:end])
            i = end
            start = end
        else:
            i += 1
    if start < n:
        lines.append(text[start:])
    return lines


def detect_eol(lines: list[str]) -> str:
    """Return the file's EOL style: the terminator of the FIRST line that
    has one; ``"\\n"`` when no line carries a terminator (or the file is
    empty). New content is rendered with this style (D5)."""
    for line in lines:
        if line.endswith("\r\n"):
            return "\r\n"
        if line.endswith("\n") or line.endswith("\r"):
            return line[-1]
    return "\n"


def strip_line_terminator(line: str) -> str:
    """Remove a trailing \\r\\n / \\n / \\r from one kept-end line."""
    if line.endswith("\r\n"):
        return line[:-2]
    if line.endswith("\n") or line.endswith("\r"):
        return line[:-1]
    return line


_WS_RUN_RE = re.compile(r"\s+")


def canonical_line(line: str) -> str:
    """D3 canonical form: strip leading/trailing whitespace, collapse
    internal whitespace runs to one space. EOL-insensitive by construction
    (the terminator is whitespace at the end)."""
    return _WS_RUN_RE.sub(" ", line.strip())


def line_starts(lines: list[str]) -> list[int]:
    """Char offset at which each line begins (for offset -> line mapping)."""
    starts: list[int] = []
    pos = 0
    for line in lines:
        starts.append(pos)
        pos += len(line)
    return starts


def line_index_at(starts: list[int], offset: int) -> int:
    """0-based index of the line containing char ``offset``.

    An offset exactly at EOF maps to the last line; an offset sitting on a
    terminator counts as part of the line that terminator ENDS (bisect
    right minus one), matching how the line is written on disk.
    """
    if not starts:
        return 0
    idx = bisect.bisect_right(starts, offset) - 1
    return max(0, min(idx, len(starts) - 1))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode_file_bytes(raw: bytes) -> tuple[bool, str]:
    """Decode raw file bytes for the new engine.

    Returns ``(bom, text)`` where ``bom`` records a UTF-8 BOM (stripped for
    decoding, re-emitted on write by the caller). Strict UTF-8; a decode
    failure raises ``EditEngineError(INVALID_ENCODING)`` — nothing is ever
    written on that path (D5).
    """
    bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if bom else raw
    try:
        return bom, body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise EditEngineError(
            INVALID_ENCODING,
            "File is not valid UTF-8 "
            f"(byte {e.start}-{e.end}, reason: {e.reason}). "
            "edit_file only edits UTF-8 text files.",
        ) from e


@dataclass
class FileRecord:
    """Everything the engine knows about the file being edited.

    Built by ``filesystem.py`` under the per-path lock from the raw bytes:
    strict-UTF-8 decoded, BOM stripped (``bom`` flags re-emission on
    write), split into kept-end lines, EOL style detected, original raw
    bytes and their sha256 retained for CAS / hash / restore.
    """

    raw: bytes
    bom: bool
    text: str
    lines: list[str]
    eol: str
    hash_before: str = field(init=False)

    def __post_init__(self) -> None:
        self.hash_before = sha256_hex(self.raw)

    @classmethod
    def from_raw(cls, raw: bytes) -> "FileRecord":
        bom, text = decode_file_bytes(raw)
        lines = split_lines_keepends(text)
        return cls(raw=raw, bom=bom, text=text, lines=lines, eol=detect_eol(lines))

    def render(self, text: str) -> str:
        """Normalise ``text`` (\\r\\n|\\r -> \\n) and render with THIS
        file's EOL style (D3 EOL-adaptation)."""
        return normalize_newlines(text).replace("\n", self.eol)

    def split_rendered_lines(self, text: str) -> list[str]:
        """``render`` then split into kept-end lines (new content lines)."""
        return split_lines_keepends(self.render(text))

    def encode(self, text: str) -> bytes:
        """Re-encode text with the BOM re-emitted when the original had one."""
        data = text.encode("utf-8")
        return (b"\xef\xbb\xbf" + data) if self.bom else data


# ---------------------------------------------------------------------------
# Envelope builders (D8 — stable key order)
# ---------------------------------------------------------------------------


def success_payload(
    *,
    operation: str,
    path: str,
    strategy_used: str,
    lines_added: int,
    lines_removed: int,
    affected_ranges: list[dict],
    matched_ranges: list[dict] | None = None,
    hash_before: str,
    hash_after: str,
    similarity: float | None = None,
    indentation_adjusted: bool | None = None,
    replacements: int | None = None,
    hunks_applied: int | None = None,
    patch_offsets: list[int] | None = None,
    bom: bool | None = None,
    trailing_newline_added: bool | None = None,
    message: str = "",
    redirect: dict | None = None,
) -> str:
    payload: dict = {
        "success": True,
        "operation": operation,
        "path": path,
        "strategy_used": strategy_used,
    }
    if similarity is not None:
        payload["similarity"] = round(similarity, 4)
    if indentation_adjusted is not None:
        payload["indentation_adjusted"] = indentation_adjusted
    if replacements is not None:
        payload["replacements"] = replacements
    if hunks_applied is not None:
        payload["hunks_applied"] = hunks_applied
    if patch_offsets is not None:
        payload["patch_offsets"] = patch_offsets
    payload["lines_added"] = lines_added
    payload["lines_removed"] = lines_removed
    payload["affected_ranges"] = affected_ranges
    if matched_ranges is not None:
        payload["matched_ranges"] = matched_ranges
    payload["hash_before"] = hash_before
    payload["hash_after"] = hash_after
    if bom:
        payload["bom"] = True
    if trailing_newline_added:
        payload["trailing_newline_added"] = True
    payload["message"] = message
    # Phase 2 T2.1c: the ephemeral-redirect provenance (design.md §2.4 —
    # edit_file's structured payload names the redirection).
    if redirect:
        payload["redirect"] = redirect
    return json.dumps(payload, ensure_ascii=False)


def error_payload(exc: EditEngineError, path: str, restored: bool | None = None) -> str:
    payload: dict = {
        "success": False,
        "error": exc.code,
        "message": exc.message,
        "path": path,
    }
    if exc.match_count is not None:
        payload["match_count"] = exc.match_count
    if exc.candidates is not None:
        payload["candidates"] = exc.candidates
    if exc.best_similarity is not None:
        payload["best_similarity"] = round(exc.best_similarity, 4)
    if exc.best_range is not None:
        payload["best_range"] = exc.best_range
    if exc.strategies_tried is not None:
        payload["strategies_tried"] = exc.strategies_tried
    if restored is not None:
        payload["restored"] = restored
    if exc.suggested_actions:
        payload["suggested_actions"] = exc.suggested_actions
    if exc.file_hash is not None:
        payload["file_hash"] = exc.file_hash
    return json.dumps(payload, ensure_ascii=False)


def _range(start_line: int, end_line: int) -> dict:
    return {"start_line": start_line, "end_line": end_line}


def _param_error(message: str, *, suggested_actions: list[str] | None = None) -> EditEngineError:
    return EditEngineError(
        INVALID_PARAMS, message, suggested_actions=suggested_actions
    )


# ---------------------------------------------------------------------------
# Strict parameter matrix (D2)
# ---------------------------------------------------------------------------

# Every parameter the NEW call shape knows about, mapped to the tool
# signature's keyword. ``replace_all`` is legacy-era but participates in the
# new matrix.
_ALL_OP_PARAMS = (
    "old_string",
    "new_string",
    "match_mode",
    "min_similarity",
    "similarity_margin",
    "replace_all",
    "expected_hash",
    "start_line",
    "end_line",
    "expected_content",
    "content",
    "position",
    "line",
    "anchor",
    "patch",
)


def validate_operation_params(op: str, params: dict) -> None:
    """Enforce the D2 matrix for ``op`` against the present ``params``.

    ``params`` carries ONLY the keys that were explicitly supplied by the
    caller (the tool body filters Nones out; ``replace_all=False`` default
    is treated as absent, an explicit True as present).
    """
    required, allowed = _PARAM_MATRIX[op]

    missing = sorted(required - set(params))
    if missing:
        raise _param_error(
            f"operation='{op}' requires parameter(s): {', '.join(missing)}."
        )

    forbidden = sorted(set(params) - allowed)
    if forbidden:
        raise _param_error(
            f"parameter(s) {', '.join(forbidden)} are not valid for "
            f"operation='{op}' (allowed: {', '.join(sorted(allowed))})."
        )

    if op != OPERATION_REPLACE:
        return

    mode = params.get("match_mode")
    if mode is not None:
        if not isinstance(mode, str):
            raise _param_error("match_mode must be a string.")
        if mode not in MATCH_MODES:
            raise _param_error(
                f"match_mode must be one of {', '.join(MATCH_MODES)}; got '{mode}'."
            )

    if mode != MATCH_MODE_FUZZY:
        for threshold_param in ("min_similarity", "similarity_margin"):
            if threshold_param in params:
                raise _param_error(
                    f"'{threshold_param}' applies only to "
                    f"match_mode='fuzzy' (got match_mode='{mode or MATCH_MODE_EXACT}')."
                )
        if params.get("replace_all") and mode == MATCH_MODE_NORMALIZED:
            pass  # allowed: replace_all is valid at exact and normalized
    else:
        if params.get("replace_all"):
            raise _param_error(
                "replace_all is not supported with match_mode='fuzzy' "
                "(fuzzy replaces the single best cluster only). Use "
                "match_mode='exact' or 'normalized' for replace_all."
            )

    min_sim = params.get("min_similarity")
    if min_sim is not None:
        if not isinstance(min_sim, (int, float)) or isinstance(min_sim, bool):
            raise _param_error("min_similarity must be a number.")
        if not (MIN_SIMILARITY_FLOOR <= min_sim <= MIN_SIMILARITY_CEILING):
            raise _param_error(
                f"min_similarity must be within [{MIN_SIMILARITY_FLOOR}, "
                f"{MIN_SIMILARITY_CEILING}]; got {min_sim}."
            )
    margin = params.get("similarity_margin")
    if margin is not None:
        if not isinstance(margin, (int, float)) or isinstance(margin, bool):
            raise _param_error("similarity_margin must be a number.")
        if not (SIMILARITY_MARGIN_FLOOR <= margin <= SIMILARITY_MARGIN_CEILING):
            raise _param_error(
                f"similarity_margin must be within [{SIMILARITY_MARGIN_FLOOR}, "
                f"{SIMILARITY_MARGIN_CEILING}]; got {margin}."
            )

    old_string = params.get("old_string")
    if old_string is not None and not isinstance(old_string, str):
        raise _param_error("old_string must be a string.")
    if old_string == "":
        raise _param_error("old_string must not be empty.")
    new_string = params.get("new_string")
    if new_string is not None and not isinstance(new_string, str):
        raise _param_error("new_string must be a string.")


def validate_insert_shape(params: dict) -> None:
    """Phase-B pre-validation of the ``insert`` xor-shape (D2 insert row).

    Called by Phase B only; kept here so the schema/matrix stays the single
    source of truth for the insert grammar.
    """
    has_line = params.get("line") is not None
    has_anchor = params.get("anchor") is not None
    if has_line and has_anchor:
        raise _param_error("provide exactly one of 'line' or 'anchor', not both.")
    if not has_line and not has_anchor:
        raise _param_error("operation='insert' requires 'line' (1-based) or 'anchor'.")
    if params.get("position") not in ("before", "after"):
        raise _param_error("position must be 'before' or 'after'.")
    if not params.get("content"):
        raise _param_error("content must be a non-empty string.")


# ---------------------------------------------------------------------------
# replace cascade (D3) — exact -> normalized -> fuzzy
# ---------------------------------------------------------------------------


@dataclass
class ReplaceOutcome:
    """A decided ``replace`` match, ready for the orchestrator to splice.

    ``new_lines`` is the COMPLETE new-file line list (all lines, untouched
    ones byte-identical); ``affected_ranges`` / ``lines_added`` /
    ``lines_removed`` are in NEW-file coordinates; ``match_ranges`` are the
    matched OLD-file ranges (candidates for ambiguity reporting).
    """

    strategy_used: str
    new_lines: list[str]
    affected_ranges: list[dict]
    match_ranges: list[dict]
    lines_added: int
    lines_removed: int
    replacements: int
    similarity: float | None = None
    indentation_adjusted: bool | None = None
    rendered_replacement: str = ""
    trailing_newline_added: bool = False


def _needle_lines(normalized_needle: str) -> list[str]:
    """Line decomposition of a normalized needle.

    A trailing newline means "this line ends here", not "there is an empty
    line after" — one trailing '' from the split is dropped, so "a\\n" is a
    ONE-line needle and "a\\n\\n" is two lines ("a", "").
    """
    parts = normalized_needle.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return parts


def _leading_indent(line: str) -> str:
    m = re.match(r"[ \t]*", line)
    return m.group(0) if m else ""


def _apply_indent_adjustment(
    needle_first_indent: str, file_first_indent: str, new_content_lines: list[str]
) -> tuple[list[str], bool]:
    """D4 re-indent: substitute the needle's first-line indent with the
    matched block's first-line indent on every new-content line that starts
    with the needle's indent — but ONLY when one indent is a prefix of the
    other (relative indentation preserved, absolute shifted by the
    prefix delta). Otherwise the content is left untouched.

    Returns (adjusted_lines, indentation_adjusted).
    """
    if needle_first_indent == file_first_indent:
        return new_content_lines, False
    n, f = needle_first_indent, file_first_indent
    if not (n.startswith(f) or f.startswith(n)):
        return new_content_lines, False
    # Edge case: needle has no indent (n == "") but the new content already
    # carries the file's indent (f). Re-prefixing would double-indent, so
    # leave it untouched.
    if n == "" and new_content_lines and new_content_lines[0].startswith(f):
        return new_content_lines, False
    adjusted: list[str] = []
    changed = False
    for line in new_content_lines:
        if line.startswith(n):
            adjusted.append(f + line[len(n):])
            changed = True
        else:
            adjusted.append(line)
    return adjusted, changed


def _render_replacement_block(
    record: FileRecord,
    new_string: str,
    matched_block: list[str],
    needle_first_indent: str,
) -> tuple[list[str], bool]:
    """Render new_string as kept-end lines in the file's EOL style with D4
    indent adjustment and line-structure preservation.

    D4 base: the needle's first-line leading whitespace is compared against
    the MATCHED FILE BLOCK's first-line leading whitespace (not the new
    content's own). When one is a prefix of the other, that prefix is
    substituted on every new-content line that starts with the needle's
    indent (relative indentation preserved).

    Line-structure rule (documented in _full_doc_): the matched block is a
    set of COMPLETE lines; the replacement is completed to whole lines too
    — if the block's last line ended with an EOL and the replacement does
    not, the file's EOL is appended; if the block's last line is the file's
    final line WITHOUT a trailing newline and the replacement ends with
    one, the trailing EOL is stripped (no-trailing-newline state preserved,
    D5).

    Returns (new_block_lines, indentation_adjusted).

    An empty new_string renders to ZERO lines (deletion) — no indent is
    synthesized, since there is no content to indent.
    """
    if new_string == "":
        return [], False
    content_lines = normalize_newlines(new_string).split("\n")
    matched_first_indent = (
        _leading_indent(strip_line_terminator(matched_block[0]))
        if matched_block
        else ""
    )
    content_lines, adjusted = _apply_indent_adjustment(
        needle_first_indent, matched_first_indent, content_lines
    )
    joined = "\n".join(content_lines)
    rendered = record.render(joined)

    last_matched = matched_block[-1] if matched_block else ""
    last_matched_has_eol = last_matched.endswith(("\n", "\r"))
    rendered_ends_with_eol = rendered.endswith(("\n", "\r"))
    if last_matched_has_eol and not rendered_ends_with_eol:
        rendered += record.eol
    elif not last_matched_has_eol and rendered_ends_with_eol:
        rendered = rendered[: -len(record.eol)]
    return split_lines_keepends(rendered), adjusted


def _exact_level(
    record: FileRecord, needle: str, new_string: str, replace_all: bool
) -> ReplaceOutcome | None | str:
    """Exact level. Returns None (no candidates), "ambiguous", or an
    outcome. The EOL-adapted needle is searched in the BOM-stripped decoded
    text; positions map to line ranges via the line-start index.

    Occurrences are processed left-to-right on the evolving text: each
    occurrence's position in the evolving text IS its final-file position
    (later occurrences sit strictly after the replaced region), so all
    ranges recorded here are already in NEW-file coordinates.
    """
    rendered_needle = record.render(needle)
    if rendered_needle == "":
        return None
    text = record.text
    count = text.count(rendered_needle)
    if count == 0:
        return None

    if count > 1 and not replace_all:
        return "ambiguous"

    rendered_new = record.render(new_string)
    orig_starts = line_starts(record.lines)
    working = text
    delta_chars = 0
    recorded: list[tuple[int, int, int, int]] = []  # (final_pos, final_len, old_start1, old_end1)
    search_from = 0
    while True:
        pos = working.find(rendered_needle, search_from)
        if pos < 0:
            break
        pos_in_orig = pos - delta_chars
        old_start1 = line_index_at(orig_starts, pos_in_orig) + 1
        old_end1 = (
            line_index_at(orig_starts, pos_in_orig + len(rendered_needle) - 1) + 1
        )
        working = working[:pos] + rendered_new + working[pos + len(rendered_needle) :]
        delta_chars += len(rendered_new) - len(rendered_needle)
        recorded.append((pos, len(rendered_new), old_start1, old_end1))
        replacements_done = len(recorded)
        if replacements_done >= count or not replace_all:
            break
        search_from = pos + len(rendered_new)

    new_lines = split_lines_keepends(working)
    final_starts = line_starts(new_lines)
    affected: list[dict] = []
    match_ranges: list[dict] = []
    lines_added_total = 0
    lines_removed_total = 0
    for final_pos, final_len, old_start1, old_end1 in recorded:
        match_ranges.append(_range(old_start1, old_end1))
        lines_removed_total += old_end1 - old_start1 + 1
        # affected_ranges are 1-based NEW-file coords (D8): the lines the
        # replacement now occupies. Empty replacement (deletion) brackets
        # the deletion point per the F2 convention.
        end_char = final_pos + max(final_len - 1, 0)
        start_line = line_index_at(final_starts, final_pos) + 1
        end_line = line_index_at(final_starts, end_char) + 1
        if final_len == 0:
            cap = max(1, len(new_lines))
            # Map the deletion char position to a 1-based line number.
            del_line = line_index_at(final_starts, final_pos) + 1
            raw_start = del_line - 1  # 0-based "before" count, per F2 convention
            raw_end = del_line  # 1-based line after (clamped below)
            cs = max(1, min(raw_start, cap))
            ce = max(1, min(raw_end, cap))
            if cs > ce:
                cs = ce
            affected.append(_range(cs, ce))
            # D8: lines_added is the number of lines the rendered
            # replacement occupies — 0 for an empty new_string.
            lines_added_total += 0
        else:
            affected.append(_range(start_line, end_line))
            lines_added_total += end_line - start_line + 1

    return ReplaceOutcome(
        strategy_used=MATCH_MODE_EXACT,
        new_lines=new_lines,
        affected_ranges=affected,
        match_ranges=match_ranges,
        lines_added=lines_added_total,
        lines_removed=lines_removed_total,
        replacements=len(recorded),
        similarity=None,
        indentation_adjusted=None,
        rendered_replacement=rendered_new,
    )


def _exact_ambiguous_error(
    record: FileRecord, needle: str, strategies_tried: list[str]
) -> EditEngineError:
    rendered_needle = record.render(needle)
    starts = line_starts(record.lines)
    positions: list[int] = []
    search_from = 0
    while len(positions) < MAX_REPORTED_CANDIDATES:
        idx = record.text.find(rendered_needle, search_from)
        if idx < 0:
            break
        positions.append(idx)
        search_from = idx + len(rendered_needle)
    candidates = [
        _range(
            line_index_at(starts, p) + 1,
            line_index_at(starts, p + len(rendered_needle) - 1) + 1,
        )
        for p in positions
    ]
    return EditEngineError(
        AMBIGUOUS_MATCH,
        f"old_string matches {record.text.count(rendered_needle)} times; "
        "provide more surrounding context to make it unique, or pass "
        "replace_all=true.",
        match_count=record.text.count(rendered_needle),
        candidates=candidates,
        strategies_tried=strategies_tried,
        suggested_actions=[
            "add surrounding lines to old_string so the match is unique",
            "re-call with replace_all=true if every match should be replaced",
            "re-call with match_mode='exact' and a longer old_string",
        ],
        file_hash=record.hash_before,
    )


def _normalized_windows(
    record: FileRecord, needle_canon: list[str]
) -> list[int]:
    """Start indices (0-based) of ALL whole-line windows whose canonical
    lines equal the needle's canonical lines, left-to-right."""
    n = len(needle_canon)
    if n == 0:
        return []
    file_canon = [canonical_line(l) for l in record.lines]
    windows: list[int] = []
    for i in range(len(file_canon) - n + 1):
        if file_canon[i : i + n] == needle_canon:
            windows.append(i)
    return windows


def _normalized_replace_one(
    record: FileRecord,
    window_start: int,
    window_size: int,
    new_string: str,
    needle_first_indent: str,
) -> tuple[list[str], list[str], int, bool]:
    """Splice one normalized/fuzzy window: returns (new_lines_for_splice,
    replaced_block, new_block_count, indentation_adjusted). Pure — the
    caller composes the final line list."""
    block = record.lines[window_start : window_start + window_size]
    new_block, adjusted = _render_replacement_block(
        record, new_string, block, needle_first_indent
    )
    return new_block, block, len(new_block), adjusted


def _splice(
    lines: list[str], index: int, remove_count: int, insert_lines: list[str]
) -> list[str]:
    return lines[:index] + insert_lines + lines[index + remove_count :]


def _normalized_level(
    record: FileRecord,
    needle: str,
    new_string: str,
    replace_all: bool,
    strategies_tried: list[str],
) -> ReplaceOutcome | None | EditEngineError:
    """Normalized level (whole-line windows, D3). Returns None when no
    window matches; raises EditEngineError(AMBIGUOUS_MATCH) when multiple
    windows match without replace_all (ambiguity NEVER falls through to
    fuzzy); otherwise returns the outcome."""
    needle_canon = [canonical_line(l) for l in _needle_lines(normalize_newlines(needle))]
    windows = _normalized_windows(record, needle_canon)
    if not windows:
        return None
    if len(windows) > 1 and not replace_all:
        n = len(needle_canon)
        candidates = [_range(i + 1, i + n) for i in windows[:MAX_REPORTED_CANDIDATES]]
        return EditEngineError(
            AMBIGUOUS_MATCH,
            f"old_string matches {len(windows)} block(s) at the normalized "
            "(whitespace-insensitive) level; provide more surrounding lines "
            "to make it unique, or pass replace_all=true.",
            match_count=len(windows),
            candidates=candidates,
            strategies_tried=strategies_tried,
            suggested_actions=[
                "add surrounding lines to old_string so the match is unique",
                "re-call with replace_all=true if every match should be replaced",
                "re-call with match_mode='exact' if whitespace must match literally",
            ],
            file_hash=record.hash_before,
        )

    n = len(needle_canon)
    needle_first_indent = _leading_indent(
        _needle_lines(normalize_newlines(needle))[0]
    )
    lines = record.lines
    new_lines = lines
    affected: list[dict] = []
    lines_added_total = 0
    lines_removed_total = 0
    replacements = 0
    delta = 0  # cumulative line-count delta of applied replacements
    adjusted_any = False
    applied_starts: list[int] = []
    prev_end = 0  # in ORIGINAL line space, for non-overlap filtering
    for i in windows:
        if replace_all and i < prev_end:
            continue
        idx = i + delta
        new_block, _block, new_count, adjusted = _normalized_replace_one(
            record, idx, n, new_string, needle_first_indent
        )
        new_lines = _splice(new_lines, idx, n, new_block)
        # affected_ranges are 1-based NEW-file coords (D8).
        if new_count == 0:
            cap = max(1, len(new_lines))
            raw_start = idx
            raw_end = idx + 1
            cs = max(1, min(raw_start, cap))
            ce = max(1, min(raw_end, cap))
            if cs > ce:
                cs = ce
            affected.append(_range(cs, ce))
        else:
            affected.append(_range(idx + 1, idx + new_count))
        lines_removed_total += n
        lines_added_total += new_count
        delta += new_count - n
        replacements += 1
        adjusted_any = adjusted_any or adjusted
        applied_starts.append(i)
        prev_end = i + n
        if not replace_all:
            break
    rendered_replacement = ""
    if applied_starts:
        # Re-render the first applied block to capture the as-written
        # (EOL-adapted, indent-adjusted) replacement text.
        first_block = record.lines[applied_starts[0] : applied_starts[0] + n]
        rb, _ = _render_replacement_block(
            record, new_string, first_block, needle_first_indent
        )
        rendered_replacement = "".join(rb)
    return ReplaceOutcome(
        strategy_used=MATCH_MODE_NORMALIZED,
        new_lines=new_lines,
        affected_ranges=affected,
        match_ranges=[_range(i + 1, i + n) for i in applied_starts],
        lines_added=lines_added_total,
        lines_removed=lines_removed_total,
        replacements=replacements,
        similarity=None,
        indentation_adjusted=adjusted_any,
        rendered_replacement=rendered_replacement,
    )


def _fuzzy_candidates(
    record: FileRecord, needle_canon: list[str]
) -> list[tuple[int, int]]:
    """Candidate windows for the fuzzy level: line windows of size
    n-1/n/n+1 (clamped >= 1) that touch at least one needle line (via the
    canonical-line index). Returns (start, size) pairs, ascending."""
    n = len(needle_canon)
    sizes = {max(1, n - 1), n, n + 1}
    needle_canon_set = set(needle_canon)
    file_canon = [canonical_line(l) for l in record.lines]
    touching = [i for i, c in enumerate(file_canon) if c in needle_canon_set]
    if not touching:
        return []
    candidate_starts: set[int] = set()
    total = len(record.lines)
    for j in touching:
        for w in sizes:
            for start in range(j - w + 1, j + 1):
                if 0 <= start <= total - w:
                    candidate_starts.add(start)
    candidates: list[tuple[int, int]] = []
    # Pair every candidate start with every window size that keeps it in
    # bounds (a start may host several sizes).
    for start in sorted(candidate_starts):
        for w in sorted(sizes):
            if 0 <= start <= total - w:
                candidates.append((start, w))
    return candidates


def _cluster_windows(
    candidates: list[tuple[int, int]],
    file_canon: list[str],
    needle_canon: list[str],
) -> list[list[tuple[int, int]]]:
    """Group candidate windows into BLOCKS anchored on occurrences of the
    FIRST needle canonical line.

    Windows sliding over the SAME real match share the same anchor
    occurrence of ``needle_canon[0]`` and land in one block (so a single
    match does not self-ambiguate across sizes n-1/n/n+1). Windows
    anchored on a different occurrence of the first needle line form a
    separate block, so two genuinely distinct matches stay distinct even
    when a sliding window happens to bridge the gap between them (D3).

    A window that does not itself contain ``needle_canon[0]`` (e.g. a
    size n-1 window starting late) inherits the nearest preceding
    occurrence so it still clusters with its match.
    """
    first_needle = needle_canon[0] if needle_canon else None
    occurrences = [
        i for i, c in enumerate(file_canon) if c == first_needle
    ] if first_needle is not None else []

    def anchor(start: int, size: int) -> int:
        # Occurrences of the first needle line inside (or just before) the
        # window.
        in_window = [o for o in occurrences if start - 1 <= o <= start + size - 1]
        if in_window:
            return in_window[0]
        # Fall back to the nearest preceding occurrence.
        preceding = [o for o in occurrences if o < start]
        if preceding:
            return preceding[-1]
        return start

    groups: dict[int, list[tuple[int, int]]] = {}
    for start, size in candidates:
        a = anchor(start, size)
        groups.setdefault(a, []).append((start, size))
    return [groups[a] for a in sorted(groups)]


def _score_window(
    needle_canon_text: str, window_canon: list[str]
) -> float:
    window_text = "\n".join(window_canon)
    return difflib.SequenceMatcher(None, needle_canon_text, window_text).ratio()


def _fuzzy_level(
    record: FileRecord,
    needle: str,
    new_string: str,
    min_similarity: float,
    similarity_margin: float,
    strategies_tried: list[str],
) -> ReplaceOutcome | EditEngineError:
    """Fuzzy level (D3): score candidate windows, cluster by block, keep the
    best per cluster, apply the threshold + margin acceptance rule.
    Thresholds are NEVER adjusted by the tool."""
    needle_canon = [canonical_line(l) for l in _needle_lines(normalize_newlines(needle))]
    needle_canon_text = "\n".join(needle_canon)
    file_canon = [canonical_line(l) for l in record.lines]

    candidates = _fuzzy_candidates(record, needle_canon)
    if len(candidates) > FUZZY_SCAN_LIMIT_WINDOWS:
        raise EditEngineError(
            FUZZY_SCAN_LIMIT,
            f"fuzzy scan hit the scored-window cap ({FUZZY_SCAN_LIMIT_WINDOWS} "
            f"windows; {len(candidates)} candidates for this needle). Nothing "
            "was written. Narrow the block or use line-addressed operations.",
            strategies_tried=strategies_tried,
            suggested_actions=[
                "narrow old_string to a smaller, more distinctive block",
                "use operation='replace_lines' with start_line/end_line",
                "re-call with match_mode='normalized' if only whitespace differs",
            ],
            file_hash=record.hash_before,
        )

    if not candidates:
        raise EditEngineError(
            OLD_STRING_NOT_FOUND,
            "old_string not found (no fuzzy candidate windows: none of the "
            "needle's lines appear in the file). Nothing was written.",
            match_count=0,
            strategies_tried=strategies_tried,
            suggested_actions=[
                "re-read the file and re-check old_string",
                "use operation='replace_lines' with start_line/end_line",
            ],
            file_hash=record.hash_before,
        )

    clusters = _cluster_windows(candidates, file_canon, needle_canon)
    scored: list[tuple[float, tuple[int, int]]] = [
        (_score_window(needle_canon_text, file_canon[s : s + w]), (s, w))
        for s, w in candidates
    ]

    best_per_cluster: list[tuple[float, tuple[int, int]]] = []
    for cluster in clusters:
        cluster_scores = [(sc, win) for sc, win in scored if win in set(cluster)]
        # Highest score wins; ties break to the EARLIER start, then the
        # smaller window (deterministic, prefers the tightest match).
        best = min(
            cluster_scores,
            key=lambda t: (-t[0], t[1][0], t[1][1]),
        )
        best_per_cluster.append(best)
    best_per_cluster.sort(key=lambda t: (-t[0], t[1][0], t[1][1]))

    best_score, best_win = best_per_cluster[0]
    best_range_d = _range(best_win[0] + 1, best_win[0] + best_win[1])

    if best_score < min_similarity:
        raise EditEngineError(
            OLD_STRING_NOT_FOUND,
            f"old_string not found (best fuzzy similarity {best_score:.4f} "
            f"below min_similarity {min_similarity}; lines "
            f"{best_range_d['start_line']}-{best_range_d['end_line']}). Nothing "
            "was written. Thresholds are never adjusted automatically.",
            best_similarity=best_score,
            best_range=best_range_d,
            strategies_tried=strategies_tried,
            suggested_actions=[
                "lower min_similarity explicitly "
                f"(currently {min_similarity}) if a looser match is acceptable",
                "provide complete lines instead of a partial-line needle",
                "use operation='replace_lines' with start_line/end_line",
                "re-read the file and re-check old_string",
            ],
            file_hash=record.hash_before,
        )

    if len(best_per_cluster) > 1:
        runner_score, runner_win = best_per_cluster[1]
        if best_score - runner_score < similarity_margin:
            runner_range_d = _range(runner_win[0] + 1, runner_win[0] + runner_win[1])
            raise EditEngineError(
                AMBIGUOUS_MATCH,
                "fuzzy match is ambiguous: best similarity "
                f"{best_score:.4f} vs runner-up {runner_score:.4f} — within "
                f"similarity_margin {similarity_margin}. Nothing was written.",
                match_count=len(best_per_cluster),
                candidates=[best_range_d, runner_range_d],
                best_similarity=best_score,
                best_range=best_range_d,
                strategies_tried=strategies_tried,
                suggested_actions=[
                    "add surrounding lines to old_string to separate the blocks",
                    "raise similarity_margin explicitly "
                    f"(currently {similarity_margin}) if the runner-up gap is "
                    "acceptable",
                ],
                file_hash=record.hash_before,
            )

    start, size = best_win
    needle_first_indent = _leading_indent(
        _needle_lines(normalize_newlines(needle))[0]
    )
    new_block, _block, new_count, adjusted = _normalized_replace_one(
        record, start, size, new_string, needle_first_indent
    )
    new_lines = _splice(record.lines, start, size, new_block)
    return ReplaceOutcome(
        strategy_used=MATCH_MODE_FUZZY,
        new_lines=new_lines,
        affected_ranges=[_range(start + 1, start + new_count)],
        match_ranges=[best_range_d],
        lines_added=new_count,
        lines_removed=size,
        replacements=1,
        similarity=best_score,
        indentation_adjusted=adjusted,
        rendered_replacement="".join(new_block),
    )


def run_replace(
    record: FileRecord,
    old_string: str,
    new_string: str,
    match_mode: str,
    replace_all: bool,
    min_similarity: float | None,
    similarity_margin: float | None,
) -> ReplaceOutcome:
    """Run the replace cascade for the decided match_mode ceiling (R1).

    exact: never leaves the exact level. normalized: exact -> normalized.
    fuzzy: exact -> normalized -> fuzzy. A level that yields candidates
    (a unique match OR an ambiguity) DECIDES — ambiguity never falls
    through; only a clean zero-candidate level advances the cascade.
    """
    min_sim = (
        DEFAULT_MIN_SIMILARITY if min_similarity is None else min_similarity
    )
    margin = (
        DEFAULT_SIMILARITY_MARGIN if similarity_margin is None else similarity_margin
    )

    if match_mode == MATCH_MODE_EXACT:
        strategies = [MATCH_MODE_EXACT]
        outcome = _exact_level(record, old_string, new_string, replace_all)
        if outcome == "ambiguous":
            raise _exact_ambiguous_error(record, old_string, strategies)
        if outcome is None:
            raise EditEngineError(
                OLD_STRING_NOT_FOUND,
                "old_string not found in file (match_mode='exact': the "
                "needle is matched literally, EOL-adapted). Nothing was "
                "written.",
                match_count=0,
                strategies_tried=strategies,
                suggested_actions=[
                    "re-call with match_mode='normalized' if only whitespace "
                    "differs",
                    "re-call with match_mode='fuzzy' for approximate matching",
                    "provide complete lines instead of a partial-line needle",
                    "use operation='replace_lines' with start_line/end_line",
                    "re-read the file and re-check old_string",
                ],
                file_hash=record.hash_before,
            )
        return outcome

    strategies = [MATCH_MODE_EXACT, MATCH_MODE_NORMALIZED]
    outcome = _exact_level(record, old_string, new_string, replace_all)
    if outcome == "ambiguous":
        raise _exact_ambiguous_error(record, old_string, list(strategies))
    if outcome is not None:
        return outcome

    norm = _normalized_level(
        record, old_string, new_string, replace_all, list(strategies)
    )
    if isinstance(norm, EditEngineError):
        raise norm
    if norm is not None:
        return norm

    if match_mode == MATCH_MODE_NORMALIZED:
        raise EditEngineError(
            OLD_STRING_NOT_FOUND,
            "old_string not found at the normalized level (whole-line, "
            "whitespace-insensitive window match). A needle that covers "
            "only PART of a line cannot match at this level. Nothing was "
            "written.",
            match_count=0,
            strategies_tried=list(strategies),
            suggested_actions=[
                "provide complete lines instead of a partial-line needle",
                "re-call with match_mode='fuzzy' for approximate matching",
                "use operation='replace_lines' with start_line/end_line",
            ],
            file_hash=record.hash_before,
        )

    strategies = [MATCH_MODE_EXACT, MATCH_MODE_NORMALIZED, MATCH_MODE_FUZZY]
    return _fuzzy_level(
        record, old_string, new_string, min_sim, margin, list(strategies)
    )


# ---------------------------------------------------------------------------
# apply_patch (D6) — unified-diff parse / validate / assemble
# ---------------------------------------------------------------------------

_HUNK_HEADER_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
)


@dataclass
class PatchBodyLine:
    kind: str  # ' ' (context), '-' (delete), '+' (add)
    content: str  # WITHOUT terminator
    no_newline: bool = False  # preceded-by "\ No newline at end of file"


@dataclass
class PatchHunk:
    old_start: int  # 1-based EFFECTIVE start (l, or l+1 when s == 0)
    old_count: int
    new_start: int
    new_count: int
    body: list[PatchBodyLine] = field(default_factory=list)
    applied_offset: int | None = None  # filled during validation


@dataclass
class ParsedPatch:
    header_path_old: str
    header_path_new: str
    hunks: list[PatchHunk]


def _strip_header_path(line: str, prefix: str) -> str:
    """Extract the path from a '--- <prefix><path>' / '+++ <prefix><path>'
    line; a git-style tab timestamp suffix is dropped."""
    rest = line[len(prefix):].strip()
    path = rest.split("\t", 1)[0].strip()
    return path


def parse_unified_patch(patch_text: str) -> ParsedPatch:
    """Parse the STANDARD unified diff grammar (D6).

    Accepted: optional ``diff --git a/x b/x`` and ``index ...`` header
    lines (ignored, blank lines too); exactly ONE ``--- a/<path>`` and ONE
    ``+++ b/<path>`` (``/dev/null`` rejected — no create/delete semantics);
    ``@@ -l,s +l,s @@ [section]`` hunks; body lines ' ' / '-' / '+' and
    ``\\ No newline at end of file`` markers. ``*** Begin Patch`` and any
    V4A/Codex-style text is rejected with INVALID_PATCH_FORMAT naming the
    expected format. Two file pairs are rejected ("single target file
    only").
    """
    lines = normalize_newlines(patch_text).split("\n")
    if lines and lines[-1] == "":
        lines.pop()

    if any(
        l.lstrip().startswith("*** Begin Patch") or l.lstrip().startswith("*** Update File")
        for l in lines
    ):
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            "This looks like a V4A/Codex 'Begin Patch' block. edit_file's "
            "apply_patch expects a STANDARD unified diff (--- a/<path>, "
            "+++ b/<path>, @@ hunks with ' ' / '-' / '+' lines).",
        )

    i = 0
    header_path_old: str | None = None
    header_path_new: str | None = None
    # Optional, ignorable leading header lines.
    while i < len(lines):
        line = lines[i]
        if line == "" or line.startswith("diff --git ") or line.startswith("index "):
            i += 1
            continue
        if line.startswith("--- "):
            path = _strip_header_path(line, "--- ")
            if path == "/dev/null":
                raise EditEngineError(
                    INVALID_PATCH_FORMAT,
                    "apply_patch does not support file creation/deletion "
                    "(/dev/null in the --- header); supply a single-target "
                    "unified diff that modifies an existing file.",
                )
            if not path.startswith("a/"):
                raise EditEngineError(
                    INVALID_PATCH_FORMAT,
                    f"--- header must carry an 'a/<path>' path; got '{line}'. "
                    "Expected the standard unified-diff format.",
                )
            header_path_old = path[2:]
            i += 1
            break
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            f"Unexpected line before the --- header: '{line[:80]}'. Expected "
            "the standard unified-diff format (--- a/<path>, +++ b/<path>, "
            "@@ hunks).",
        )

    if header_path_old is None:
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            "Patch carries no '--- a/<path>' header. Expected the standard "
            "unified-diff format.",
        )

    if i < len(lines) and lines[i].startswith("+++ "):
        path = _strip_header_path(lines[i], "+++ ")
        if path == "/dev/null":
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                "apply_patch does not support file deletion (/dev/null in "
                "the +++ header); supply a single-target unified diff that "
                "modifies an existing file.",
            )
        if not path.startswith("b/"):
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                f"+++ header must carry a 'b/<path>' path; got '{lines[i]}'.",
            )
        header_path_new = path[2:]
        i += 1
    else:
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            "Patch carries no '+++ b/<path>' header after the --- header.",
        )

    hunks: list[PatchHunk] = []
    current: PatchHunk | None = None
    while i < len(lines):
        line = lines[i]
        m = _HUNK_HEADER_RE.match(line)
        if m:
            old_l = int(m.group(1))
            old_s = int(m.group(2)) if m.group(2) is not None else 1
            new_l = int(m.group(3))
            new_s = int(m.group(4)) if m.group(4) is not None else 1
            current = PatchHunk(
                old_start=old_l + 1 if old_s == 0 else old_l,
                old_count=old_s,
                new_start=new_l + 1 if new_s == 0 else new_l,
                new_count=new_s,
            )
            hunks.append(current)
            i += 1
            continue
        if line.startswith("diff --git ") or line.startswith("--- ") or (
            line.startswith("+++ ")
        ):
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                "apply_patch applies a patch to a SINGLE target file only; "
                "this patch text contains a second file pair "
                f"('{line[:60]}').",
            )
        if current is None:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                f"Expected a '@@' hunk header, got '{line[:80]}'. Expected "
                "the standard unified-diff format.",
            )
        if line.startswith("\\ No newline at end of file"):
            if not current.body:
                raise EditEngineError(
                    INVALID_PATCH_FORMAT,
                    "'\\ No newline at end of file' marker must follow a "
                    "patch body line.",
                )
            current.body[-1].no_newline = True
            i += 1
            continue
        if line.startswith(" "):
            current.body.append(PatchBodyLine(" ", line[1:]))
        elif line.startswith("-"):
            current.body.append(PatchBodyLine("-", line[1:]))
        elif line.startswith("+"):
            current.body.append(PatchBodyLine("+", line[1:]))
        elif line == "":
            # A blank line inside a hunk body is an empty CONTEXT line
            # (trailing-whitespace-stripped by many diff writers).
            current.body.append(PatchBodyLine(" ", ""))
        else:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                f"Unexpected line inside hunk body: '{line[:80]}'. Hunk body "
                "lines must start with ' ' (context), '-' (delete) or '+' "
                "(add).",
            )
        i += 1

    if not hunks:
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            "Patch carries no '@@' hunks — nothing to apply.",
        )
    return ParsedPatch(
        header_path_old=header_path_old,
        header_path_new=header_path_new,
        hunks=hunks,
    )


def validate_header_path(parsed: ParsedPatch, target_path: str) -> None:
    """Header paths (after stripping a/ and b/) must equal the target path
    or be a SUFFIX of it (path-boundary aware) — else INVALID_PATCH_FORMAT
    naming both (D6)."""
    for role, header_path in (
        ("---", parsed.header_path_old),
        ("+++", parsed.header_path_new),
    ):
        if header_path == target_path:
            continue
        if target_path.endswith("/" + header_path):
            continue
        raise EditEngineError(
            INVALID_PATCH_FORMAT,
            f"Patch {role} header path '{header_path}' does not match the "
            f"target file '{target_path}' (it must equal the target or be a "
            "path-suffix of it).",
        )


def _validate_hunk_counts(parsed: ParsedPatch) -> None:
    for idx, hunk in enumerate(parsed.hunks, start=1):
        pre = [b for b in hunk.body if b.kind in (" ", "-")]
        post = [b for b in hunk.body if b.kind in (" ", "+")]
        if len(pre) != hunk.old_count or len(post) != hunk.new_count:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                f"Hunk #{idx} header declares -{hunk.old_count} "
                f"+{hunk.new_count} but its body carries {len(pre)} "
                f"context/delete and {len(post)} context/add lines.",
            )


def _pre_image(hunk: PatchHunk) -> list[str]:
    return [b.content for b in hunk.body if b.kind in (" ", "-")]


def _validate_hunk_position(
    record: FileRecord,
    idx: int,
    hunk: PatchHunk,
) -> int:
    """Validate the hunk's pre-image against the ORIGINAL lines.

    The declared start is the hint; on a mismatch the pre-image sequence is
    searched for a UNIQUE match within +/- PATCH_OFFSET_SEARCH_RADIUS lines
    of the hint (offsets allowed, content fuzz NOT). Returns the applied
    offset (0 when the hint matched).

    A count-0 hunk (pure insertion, no context/delete anchor) accepts its
    declared position without a content check.
    """
    pre = _pre_image(hunk)
    if not pre:
        if not (0 <= hunk.old_start - 1 <= len(record.lines)):
            raise EditEngineError(
                PATCH_CONFLICT,
                f"Hunk #{idx} insertion position (line {hunk.old_start}) is "
                f"outside the file ({len(record.lines)} lines).",
            )
        hunk.applied_offset = 0
        return 0

    def matches_at(offset: int) -> bool:
        start0 = hunk.old_start - 1 + offset
        if start0 < 0 or start0 + len(pre) > len(record.lines):
            return False
        for k, want in enumerate(pre):
            have = strip_line_terminator(record.lines[start0 + k])
            if have != want:  # EOL-insensitive; NO whitespace fuzz (D6)
                return False
        return True

    if matches_at(0):
        hunk.applied_offset = 0
        return 0

    hits: list[int] = []
    for radius in range(1, PATCH_OFFSET_SEARCH_RADIUS + 1):
        for offset in (radius, -radius):
            if matches_at(offset):
                hits.append(offset)
    if len(hits) != 1:
        detail = (
            f"{len(hits)} positions within +/-{PATCH_OFFSET_SEARCH_RADIUS} "
            "lines match the hunk's context — the position is ambiguous"
            if len(hits) > 1
            else "no position within +/-"
            f"{PATCH_OFFSET_SEARCH_RADIUS} lines matches the hunk's "
            "context/delete lines"
        )
        raise EditEngineError(
            PATCH_CONFLICT,
            f"Hunk #{idx} does not apply: expected context starting "
            f"{pre[0][:80]!r} at line {hunk.old_start}, but {detail}. "
            "The file was NOT modified.",
        )
    hunk.applied_offset = hits[0]
    return hits[0]


def _validate_ascending_and_nonoverlap(parsed: ParsedPatch, record: FileRecord) -> None:
    """Declared hunk starts must be ascending and non-overlapping
    (malformed otherwise -> INVALID_PATCH_FORMAT); offset-adjusted applied
    ranges must still be non-overlapping (else PATCH_CONFLICT)."""
    prev_declared_end = 0
    for idx, hunk in enumerate(parsed.hunks, start=1):
        if hunk.old_start <= prev_declared_end:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                f"Hunk #{idx} starts at line {hunk.old_start}, which is not "
                "after the previous hunk's declared range — hunks must be "
                "ascending and non-overlapping.",
            )
        prev_declared_end = hunk.old_start + hunk.old_count - 1

    prev_applied_end = -1
    for idx, hunk in enumerate(parsed.hunks, start=1):
        if hunk.applied_offset is None:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                "A hunk has no applied offset (internal error).",
            )
        start0 = hunk.old_start - 1 + hunk.applied_offset
        if start0 <= prev_applied_end:
            raise EditEngineError(
                PATCH_CONFLICT,
                f"Hunk #{idx} (offset {hunk.applied_offset:+d}) overlaps the "
                "previous hunk's applied range after offset adjustment. The "
                "file was NOT modified.",
            )
        prev_applied_end = start0 + hunk.old_count - 1


@dataclass
class PatchOutcome:
    new_lines: list[str]
    hunks_applied: int
    patch_offsets: list[int]
    lines_added: int
    lines_removed: int
    affected_ranges: list[dict]
    matched_ranges: list[dict] = field(default_factory=list)


def assemble_patch(record: FileRecord, parsed: ParsedPatch) -> PatchOutcome:
    """Assemble the new line list from the ORIGINAL lines (validated hunks,
    ascending, non-overlapping) and report per-hunk affected ranges in
    NEW-file coordinates (D6).

    EOL handling: context lines keep their ORIGINAL bytes; added lines are
    rendered with the file's EOL style; a ``\\ No newline at end of file``
    marker on the LAST emitted line strips that line's terminator (the
    no-trailing-newline state is honoured, not invented).
    """
    out: list[str] = []
    old_idx = 0  # 0-based cursor into record.lines
    patch_offsets: list[int] = []
    affected_raw: list[tuple[int, int]] = []  # (hunk_out_start, output_count)
    matched_raw: list[dict] = []
    lines_added = 0
    lines_removed = 0

    hunks_list = parsed.hunks
    for hi, hunk in enumerate(hunks_list):
        if hunk.applied_offset is None:
            raise EditEngineError(
                INVALID_PATCH_FORMAT,
                "A hunk has no applied offset (internal error).",
            )
        start0 = hunk.old_start - 1 + hunk.applied_offset
        # Untouched lines before the hunk, byte-for-byte.
        out.extend(record.lines[old_idx:start0])
        hunk_out_start = len(out)
        cursor = start0
        output_count = 0
        is_last_hunk = hi == len(hunks_list) - 1
        later_output_exists = (not is_last_hunk) or (start0 + hunk.old_count < len(record.lines))
        # Pre-compute suffix output flags for this hunk's body.
        suffix_output = [False] * (len(hunk.body) + 1)
        for k in range(len(hunk.body) - 1, -1, -1):
            produces = hunk.body[k].kind in (" ", "+")
            suffix_output[k] = produces or suffix_output[k + 1]

        for ki, body in enumerate(hunk.body):
            if body.kind == " ":
                line = record.lines[cursor]
                # If an unterminated context line has output following it,
                # it must receive an EOL so the following output is not
                # concatenated onto it (covers both the marked case and the
                # missing-marker case).
                output_follows = suffix_output[ki + 1] or later_output_exists
                if output_follows and not line.endswith(("\n", "\r")):
                    line = line + record.eol
                out.append(line)
                cursor += 1
                output_count += 1
            elif body.kind == "-":
                cursor += 1
                lines_removed += 1
            else:  # '+'
                if body.no_newline:
                    out.append(record.render(body.content))
                else:
                    out.append(record.render(body.content) + record.eol)
                lines_added += 1
                output_count += 1
        old_idx = cursor
        patch_offsets.append(hunk.applied_offset)
        affected_raw.append((hunk_out_start, output_count))
        # matched range in OLD coords
        L0 = hunk.old_start - 1 + (hunk.applied_offset or 0)  # 0-based insertion point
        if hunk.old_count > 0:
            L1 = hunk.old_start + (hunk.applied_offset or 0)  # 1-based start
            matched_raw.append(_range(L1, L1 + hunk.old_count - 1))
        else:
            n = len(record.lines)
            cs = max(1, L0)
            ce = min(n, L0 + 1) if n > 0 else 1
            if ce < cs:
                ce = cs
            if n == 0:
                cs, ce = 1, 1
            matched_raw.append(_range(cs, ce))

    # Tail after the last hunk, byte-for-byte.
    out.extend(record.lines[old_idx:])

    final_n = len(out)
    cap = max(1, final_n)
    affected: list[dict] = []
    for hunk_out_start, output_count in affected_raw:
        if output_count == 0:
            # Pure deletion: bracket the deletion point in NEW coords,
            # clamped into [1, max(1, new_line_count)].
            # spec: {start_line: hunk_out_start, end_line: hunk_out_start+1} clamped
            raw_start = hunk_out_start
            raw_end = hunk_out_start + 1
            clamped_start = max(1, min(raw_start, cap))
            clamped_end = max(1, min(raw_end, cap))
            if clamped_start > clamped_end:
                clamped_start = clamped_end
            affected.append(_range(clamped_start, clamped_end))
        else:
            affected.append(
                _range(hunk_out_start + 1, hunk_out_start + output_count)
            )

    return PatchOutcome(
        new_lines=out,
        hunks_applied=len(parsed.hunks),
        patch_offsets=patch_offsets,
        lines_added=lines_added,
        lines_removed=lines_removed,
        affected_ranges=affected,
        matched_ranges=matched_raw,
    )


def _validate_no_newline_markers(record: FileRecord, parsed: ParsedPatch) -> None:
    """Enforce the D6 semantics of ``\\ No newline at end of file`` markers.

    - A marker after a context or '-' line asserts the PRE-image's last line
      is that line and that it has NO EOL: validate against the ORIGINAL
      file (last line + no EOL) else PATCH_CONFLICT. If the marked line is
      not the last line of its image (within the hunk) ⇒ INVALID_PATCH_FORMAT.
    - A marker after a '+' line asserts the POST-image's last line is that
      line and has no EOL: no file validation. If it is not the last line
      of its image ⇒ INVALID_PATCH_FORMAT.
    - A marker anywhere else ⇒ INVALID_PATCH_FORMAT.
    """
    for hi, hunk in enumerate(parsed.hunks, start=1):
        body = hunk.body
        pre_indices = [k for k, b in enumerate(body) if b.kind in (" ", "-")]
        post_indices = [k for k, b in enumerate(body) if b.kind in (" ", "+")]
        for k, b in enumerate(body):
            if not b.no_newline:
                continue
            if b.kind in (" ", "-"):
                if not pre_indices or k != pre_indices[-1]:
                    raise EditEngineError(
                        INVALID_PATCH_FORMAT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"follows a line that is not the last line of the "
                        f"pre-image (line '{b.content[:60]}').",
                    )
                # validate against original file
                pre_pos = sum(1 for x in body[:k] if x.kind in (" ", "-"))
                file_idx = (hunk.old_start - 1 + (hunk.applied_offset or 0)) + pre_pos
                if file_idx < 0 or file_idx >= len(record.lines):
                    raise EditEngineError(
                        PATCH_CONFLICT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"names line '{b.content[:60]}' but that line is not "
                        f"the file's last line (file has {len(record.lines)} "
                        f"lines).",
                    )
                if record.lines[file_idx].endswith(("\n", "\r")):
                    raise EditEngineError(
                        PATCH_CONFLICT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"asserts line '{b.content[:60]}' has no EOL, but the "
                        f"original file's line ends with a newline "
                        f"(expected no EOL, found EOL).",
                    )
            elif b.kind == "+":
                if not post_indices or k != post_indices[-1]:
                    raise EditEngineError(
                        INVALID_PATCH_FORMAT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"follows a '+' line that is not the last line of the "
                        f"post-image (line '{b.content[:60]}').",
                    )
                # The marker is only legal when NO further output follows in
                # the entire file (last hunk, no trailing tail) — otherwise the
                # unterminated line would be concatenated with later output.
                if hi < len(parsed.hunks):
                    raise EditEngineError(
                        INVALID_PATCH_FORMAT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"on a '+' line is only allowed on the last hunk.",
                    )
                if (hunk.old_start - 1 + (hunk.applied_offset or 0) + hunk.old_count) < len(record.lines):
                    raise EditEngineError(
                        INVALID_PATCH_FORMAT,
                        f"Hunk #{hi}: '\\ No newline at end of file' marker "
                        f"on a '+' line requires the hunk to reach EOF (no "
                        f"trailing context lines).",
                    )
            else:
                raise EditEngineError(
                    INVALID_PATCH_FORMAT,
                    f"Hunk #{hi}: '\\ No newline at end of file' marker in "
                    f"an unexpected position.",
                )


def _first_diff_line(actual_joined: str, expected_joined: str) -> int | None:
    """Return the 1-based index (within the range) of the first differing
    line, or None if the two (EOL-normalised, single-trailing-newline-stripped)
    contents are equal. The line index is relative to the compared content
    (1 = first line of the range)."""
    a = actual_joined
    e = expected_joined
    if a.endswith("\n"):
        a = a[:-1]
    if e.endswith("\n"):
        e = e[:-1]
    if a == e:
        return None
    a_lines = a.split("\n") if a != "" else []
    e_lines = e.split("\n") if e != "" else []
    n = max(len(a_lines), len(e_lines))
    for k in range(n):
        av = a_lines[k] if k < len(a_lines) else "<missing>"
        ev = e_lines[k] if k < len(e_lines) else "<missing>"
        if av != ev:
            return k + 1
    return n + 1 if n == 0 else n


def run_replace_lines(
    record: FileRecord,
    start_line: int,
    end_line: int,
    new_string: str,
    expected_content: str | None,
) -> "ReplaceOutcome":
    """Phase B: replace_lines. Validates range, optional expected_content,
    splices the rendered new block (empty new_string deletes the lines)."""
    if not isinstance(start_line, int) or not isinstance(end_line, int):
        raise EditEngineError(
            INVALID_LINE_RANGE,
            f"start_line and end_line must be integers (got "
            f"start_line={start_line!r}, end_line={end_line!r}).",
            suggested_actions=["provide integer line numbers"],
            file_hash=record.hash_before,
        )
    line_count = len(record.lines)
    if (
        start_line < 1
        or end_line < 1
        or start_line > end_line
        or end_line > line_count
    ):
        raise EditEngineError(
            INVALID_LINE_RANGE,
            f"Invalid line range [{start_line}, {end_line}] for a file with "
            f"{line_count} line(s).",
            suggested_actions=[
                "use 1-based inclusive lines within 1..line_count",
                "re-read the file to get the current line count",
            ],
            file_hash=record.hash_before,
        )

    # expected_content check (D: EOL-normalise both, strip one trailing \n)
    if expected_content is not None:
        actual_joined = "\n".join(
            strip_line_terminator(l) for l in record.lines[start_line - 1 : end_line]
        )
        expected_joined = normalize_newlines(expected_content)
        if actual_joined.endswith("\n"):
            actual_joined = actual_joined[:-1]
        if expected_joined.endswith("\n"):
            expected_joined = expected_joined[:-1]
        if actual_joined != expected_joined:
            diff = _first_diff_line(actual_joined, expected_joined)
            raise EditEngineError(
                STALE_CONTENT,
                f"expected_content mismatch at line {start_line + (diff or 1) - 1} "
                f"(within the range): the file's content differs from the "
                f"expected snapshot.",
                suggested_actions=[
                    "re-read the file; expected_content mismatch",
                ],
                file_hash=record.hash_before,
            )

    n_removed = end_line - start_line + 1
    # Render ONCE. replace_lines replaces whole lines, so no indent
    # adjustment is needed: pass the matched block's own indent as the
    # needle indent (the D4 shift is then a no-op). Empty new_string
    # renders to zero lines (deletion).
    if new_string == "":
        new_block: list[str] = []
        adjusted = False
    else:
        matched_block = record.lines[start_line - 1 : end_line]
        new_block, adjusted = _render_replacement_block(
            record,
            new_string,
            matched_block,
            _leading_indent(strip_line_terminator(matched_block[0])),
        )

    idx = start_line - 1
    new_lines = _splice(record.lines, idx, n_removed, new_block)
    new_count = len(new_block)
    # affected range in NEW coords
    if new_count == 0:
        cap = max(1, len(new_lines))
        raw_start = idx
        raw_end = idx + 1
        cs = max(1, min(raw_start, cap))
        ce = max(1, min(raw_end, cap))
        if cs > ce:
            cs = ce
        affected = [_range(cs, ce)]
    else:
        affected = [_range(idx + 1, idx + new_count)]
    return ReplaceOutcome(
        strategy_used="lines",
        new_lines=new_lines,
        affected_ranges=affected,
        match_ranges=[_range(start_line, end_line)],
        lines_added=new_count,
        lines_removed=n_removed,
        replacements=1,
        similarity=None,
        indentation_adjusted=adjusted if new_string != "" else None,
        rendered_replacement="".join(new_block),
        trailing_newline_added=False,
    )


def run_insert(
    record: FileRecord,
    line: int | None,
    anchor: str | None,
    position: str,
    content: str,
) -> "ReplaceOutcome":
    """Phase B: insert. Exactly one of line/anchor; position before|after."""
    if anchor is not None and "\n" in anchor:
        raise EditEngineError(
            INVALID_PARAMS,
            "anchor must be a single-line substring (no newline).",
            suggested_actions=["remove the newline from anchor"],
            file_hash=record.hash_before,
        )

    line_count = len(record.lines)

    # Resolve the anchor to a line index (0-based) if given.
    anchor_line_idx: int | None = None
    if anchor is not None:
        matches = [
            i for i, l in enumerate(record.lines)
            if anchor in strip_line_terminator(l)
        ]
        if len(matches) == 0:
            raise EditEngineError(
                OLD_STRING_NOT_FOUND,
                f"anchor '{anchor}' not found in any line.",
                suggested_actions=["re-read the file and re-check anchor"],
                file_hash=record.hash_before,
            )
        if len(matches) >= 2:
            raise EditEngineError(
                AMBIGUOUS_MATCH,
                f"anchor '{anchor}' occurs in {len(matches)} lines; it must "
                "occur in exactly one line.",
                candidates=[{"start_line": i + 1, "end_line": i + 1} for i in matches],
                match_count=len(matches),
                suggested_actions=["make anchor more specific"],
                file_hash=record.hash_before,
            )
        anchor_line_idx = matches[0]

    # Determine the 0-based insertion index in record.lines.
    if line is not None:
        if not isinstance(line, int):
            raise EditEngineError(
                INVALID_LINE_RANGE,
                f"line must be an integer (got {line!r}).",
                suggested_actions=["provide an integer line number"],
                file_hash=record.hash_before,
            )
        if position == "before":
            if line < 1 or line > line_count + 1:
                raise EditEngineError(
                    INVALID_LINE_RANGE,
                    f"Invalid line {line} for 'before' insert in a file with "
                    f"{line_count} line(s) (allowed 1..{line_count + 1}).",
                    suggested_actions=["use 1..line_count+1"],
                    file_hash=record.hash_before,
                )
            insert_index = line - 1
        else:  # after
            if line < 1 or line > line_count:
                raise EditEngineError(
                    INVALID_LINE_RANGE,
                    f"Invalid line {line} for 'after' insert in a file with "
                    f"{line_count} line(s) (allowed 1..{line_count}).",
                    suggested_actions=["use 1..line_count"],
                    file_hash=record.hash_before,
                )
            insert_index = line
    else:
        # anchor
        if anchor_line_idx is None:
            raise EditEngineError(
                INVALID_PARAMS,
                "anchor resolution failed (internal error).",
                file_hash=record.hash_before,
            )
        if position == "before":
            insert_index = anchor_line_idx
        else:
            insert_index = anchor_line_idx + 1

    # trailing newline on the last line if we're appending after it and it
    # lacks an EOL.
    trailing_added = False
    lines = list(record.lines)
    appending_at_eof = insert_index == len(lines)
    if appending_at_eof and lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] = lines[-1] + record.eol
        trailing_added = True

    # render content in file EOL style
    content_rendered = record.render(content)
    inserted_block = split_lines_keepends(content_rendered)

    new_lines = lines[:insert_index] + inserted_block + lines[insert_index:]
    new_count = len(inserted_block)
    # affected range in NEW coords
    if new_count == 0:
        affected = []
    else:
        affected = [_range(insert_index + 1, insert_index + new_count)]
    return ReplaceOutcome(
        strategy_used="insert",
        new_lines=new_lines,
        affected_ranges=affected,
        match_ranges=[],
        lines_added=new_count,
        lines_removed=0,
        replacements=1,
        similarity=None,
        indentation_adjusted=None,
        rendered_replacement="".join(inserted_block),
        trailing_newline_added=trailing_added,
    )


def run_delete(
    record: FileRecord,
    start_line: int,
    end_line: int,
) -> "ReplaceOutcome":
    """Phase B: delete — equivalent to replace_lines with empty new_string."""
    out = run_replace_lines(record, start_line, end_line, "", None)
    out.strategy_used = "delete" if False else "lines"
    # mark strategy as 'delete' via a sentinel stored in rendered_replacement? 
    # We keep strategy_used="lines" but the tool body overrides to "delete".
    return out


def run_apply_patch(
    record: FileRecord, patch_text: str, target_path: str
) -> PatchOutcome:
    """Validate FULLY, then assemble (D6). Raises before ANY mutation when
    the patch is malformed or conflicts with the file."""
    parsed = parse_unified_patch(patch_text)
    validate_header_path(parsed, target_path)
    _validate_hunk_counts(parsed)
    for idx, hunk in enumerate(parsed.hunks, start=1):
        _validate_hunk_position(record, idx, hunk)
    _validate_ascending_and_nonoverlap(parsed, record)
    _validate_no_newline_markers(record, parsed)
    return assemble_patch(record, parsed)


def verify_plus_lines(new_lines: list[str], patch_text: str) -> bool:
    """D7 verification for apply_patch: every '+' line (EOL-insensitive)
    must be present in the new content."""
    added = [
        normalize_newlines(b.content)
        for b in _iter_body_lines(patch_text)
        if b.kind == "+"
    ]
    present = {strip_line_terminator(l) for l in new_lines}
    return all(content in present for content in added)


def _iter_body_lines(patch_text: str):
    """Re-walk the parsed '+' lines for the verification pass (cheap; the
    parse already succeeded once).

    The `+++` header exclusion applies ONLY to the patch header region
    (before the first `@@` hunk header); an added line whose content
    begins with `++` (rendered in the diff as `+++...`) must still be
    verified. Restricting the exclusion to the header region fixes the
    `+++counter;` skip bug.
    """
    lines = normalize_newlines(patch_text).split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    in_header = True
    for line in lines:
        if line.startswith("@@"):
            in_header = False
        if in_header:
            # header region: skip +++ (and ---, index, diff --git) lines
            if line.startswith("+++"):
                continue
            # don't yield anything in the header region
            continue
        if line.startswith("+"):
            yield PatchBodyLine("+", line[1:])
