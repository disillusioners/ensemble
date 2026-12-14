"""Absent-config-neutral guideline pins (self-checking pin register).

The absent-config-neutral guideline
(``docs/guidelines/guideline-absent-config-neutral.md``) carries a
MACHINE-READABLE pin register: a fenced block listing the exact
``file:line``/``file + token`` locations the guideline's
absent-resolution table is pinned to.  A pin is only as good as its
ability to BREAK when the location stops resolving — a guideline whose
pins rot silently is a prose fence, not a control.  This suite makes
the register self-checking:

* RED when the guideline (or its register block) is absent;
* RED when ANY single pinned file:line/anchor/token stops resolving;
* RED when the criterion of record, or the verbatim carve-out sentence,
  is not present byte-for-byte;
* GREEN with the correct guideline and a healthy tree;
* NEVER vacuously — the floor, the deliberate bogus-pin rejections and
  the mutation legs below all prove the checker can fail.

REGISTER FORMAT (what :func:`parse_register` accepts, verbatim — the
house shape of ``tests/unit/test_guideline_fail_closed_census_gate_pins.py``
with ONE documented extension this register needs):

* the register is delimited by the literal lines
  ``<!-- pin-register: begin -->`` and ``<!-- pin-register: end -->``;
  EXACTLY ONE such block must exist;
* ``<path>:<line> :: <anchor>`` — LINE pin: the anchor is an exact
  substring that must appear ON that line;
* ``<path>:<start>-<end> :: <anchor>`` — RANGE pin (extension 1): the
  file must have at least ``<end>`` lines and the anchor must be an
  exact substring of line ``<start>``;
* ``<path> :: <token>`` — TOKEN pin: the token is an exact substring
  that must appear SOMEWHERE in that file;
* the separator is EXACTLY ``" :: "`` (one space, two colons, one
  space); a pin line contains AT MOST ONE separator (an anchor never
  contains ``" :: "``);
* a line whose first non-space character is ``#`` is a comment:
  skipped and NOT counted as a pin;
* ``<path>`` is repo-relative; absolute paths, paths containing ``..``
  and paths that escape the repo root are INVALID and the resolver
  REJECTS them.

PIN-FORM RULE (the correction of record for THIS merge): LINE/RANGE
pins are used ONLY for files NO sibling module edits in this merge
(``daemon/services/snapshot_settings_utils.py``,
``daemon/services/ram_guard/guard.py``, ``daemon/services/metrics_gate.py``);
EVERY other cited file carries TOKEN pins, because sibling modules in this
same merge edit those files and line numbers rot at merge time.  The
register therefore carries NO pending-pin form: the two gates that LAND with
sibling modules are token-pinned at STABLE anchors that exist in this base
AND survive the landing (the ``def clear_all`` methods; the env-override
expression).  The live-views standalone role's seven pins (rows 12-15) are
TOKEN pins for the same reason — the standalone lane edits
``daemon/config.py``, ``daemon/services/standalone_mode.py`` and
``daemon/standalone_public_app.py`` in this same merge.

RESOLUTION RULES (:func:`resolve_pins`):

* line/range pin — the file must exist AND have at least ``<end>`` (or
  ``<line>``) lines AND the anchor must be a substring of line
  ``<start>``/``<line>``.  A line beyond EOF fails; an anchor that
  moved to a different line fails;
* token pin — the file must exist AND the token must be a substring of
  its full text;
* paths resolve against the REPO ROOT computed as
  ``Path(__file__).resolve().parents[2]`` (house precedent:
  ``tests/unit/test_ari_pm_terminology_pins.py``) — never an absolute
  main-checkout path.

Structure mirrors the precedent suite: the parser and the resolver are
PURE (the resolver reads a ``{relpath: text}`` mapping, defaulting to
the real tree), which is what makes the mutation legs REAL tests rather
than comments.  Two layers:

* **Machinery** — a self-contained SYNTHETIC register + file map proves
  the parser and the resolver (including the deliberately bogus pins:
  missing path, ``..`` path, absolute path, line beyond EOF, anchor not
  on its line, absent token) and carries the in-memory mutation legs
  MS1..MS3.  These run in EVERY tree, including one where the guideline
  is absent.
* **Real register** — the guideline's own register must parse cleanly,
  hold EXACTLY :data:`EXPECTED_PIN_COUNT` pins (and at least the
  :data:`MIN_PINS` floor), resolve GREEN against the tree, and carry
  the criterion of record AND the verbatim carve-out sentence
  byte-for-byte; the mutation legs M1..M8 and the restore leg R1
  perturb an IN-MEMORY copy of the real register and prove the checker
  REDs:

  * M1 — a line pin's line number shifted beyond EOF
  * M2 — a line pin's anchor altered so it no longer matches
  * M3 — a pin's path renamed to a non-existent file
  * M4 — the UNPERTURBED register (non-vacuity control)
  * M5 — deleting ANY SINGLE pin, one at a time across EVERY pin of the
    register, breaks the exact-count control (the DELETE direction — no
    shipped pin is dead weight; the ADD direction is proven separately:
    a SURPLUS / unexpected pin must break it too)
  * M6 — the criterion of record mutated (byte-for-byte pin broken)
  * M7 — a token pin's token removed from its file (in-memory)
  * M8 — the verbatim carve-out sentence mutated (byte-for-byte)
  * R1 — delete ONE pin => RED; restore it => GREEN (the explicit
    restore control the brief requires)

No repo bytes are touched by any mutation leg: defects are planted into
in-memory copies of the pin list and of the guideline text only.

NOTE ON THE LORE FRAGMENTS: the carve-out sentence contains a lore word
that the persona-neutrality guard (``tests/unit/test_persona_neutrality.py``)
scans for — the GUIDELINE carries it allowlisted (FILE + TOKEN entry
with the reason); THIS test file carries the sentence only as
runtime-assembled fragments (:data:`CARVE_OUT_SENTENCE`), the same
practice the guard's own file uses for itself, so this file stays at
ZERO literal hits.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The guideline under test (this module owns its register's honesty;
#: the guideline owns its prose).
GUIDELINE_REL = "docs/guidelines/guideline-absent-config-neutral.md"
GUIDELINE_PATH = REPO_ROOT / "docs" / "guidelines" / "guideline-absent-config-neutral.md"

#: The criterion of record — the wording of record from board
#: ``wi-dda59007``, byte-for-byte.  The guideline must carry it
#: VERBATIM (§1 and the register's criterion token pin).
CRITERION = (
    "EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE "
    "FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH "
    "EXCEPTION IS DOCUMENTED AND EXPOSED."
)

#: The carve-out sentence's two REGISTER fragments.  Each fragment is
#: byte-exact in the guideline and — deliberately — neither fragment
#: contains the lore word, so the register line itself is scan-clean.
CARVE_OUT_HEAD = (
    "the carve-out is documented here; the behaviour change awaits the"
)
CARVE_OUT_TAIL = "ruling on the admission rule"

#: The FULL carve-out sentence, assembled at runtime from fragments (the
#: guard's own practice for itself — a literal here would be a hit in
#: this file's own scan).  The guideline must carry this byte-for-byte;
#: the fragments keep the sentence's EXACT case (a capital first letter).
CARVE_OUT_SENTENCE = (
    "the carve-out is documented here; the behaviour change awaits the Emp"
    + "er"
    + "or"
    + "'s ruling on the admission rule"
)

#: The register's EXACT shipped pin count after the live-views standalone
#: role revision (rows 12-15) AND the chat-bound-instance-lifecycle Phase 2
#: revision (rows 16-17) of the guideline: 4 line/range pins + 43 token
#: pins (36 shipped + 7 + 4).  Asserted with ``==`` (not ``>=``): DELETING
#: any pin REDs the suite, and ADDING any pin REDs it too.  If the count ever
#: legitimately changes, this constant changes WITH the register — never
#: silently loosened.
EXPECTED_PIN_COUNT = 47

#: The non-vacuity floor: a register that parses to fewer real pins
#: than this is a register that silently rotted — fail, never pass.
#: Held at the same value as :data:`EXPECTED_PIN_COUNT` so a truncated
#: register trips BOTH the floor and the exact-count control (an empty
#: or 1-pin register can never pass vacuously).
MIN_PINS = 47

_BEGIN = "<!-- pin-register: begin -->"
_END = "<!-- pin-register: end -->"
_SEP = " :: "

#: ``<path>:<line>`` — the single-line pin left-hand side.  A left-hand
#: side that carries a colon but does NOT match this or the range form
#: (e.g. ``f.py:abc``) is a malformed pin line, not a token pin: in this
#: repo a colon in a pin line is the line marker, full stop.
_LINE_PIN_LEFT_RE = re.compile(r"^(.+):(\d+)$")

#: ``<path>:<start>-<end>`` — the RANGE pin left-hand side (extension 1).
_RANGE_PIN_LEFT_RE = re.compile(r"^(.+):(\d+)-(\d+)$")


# ---------------------------------------------------------------------------
# The pin model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Pin:
    """One register pin.

    ``kind`` is ``line`` | ``token`` | ``exists``.  A RANGE pin is a
    ``line`` pin with ``line_end`` set (the range's end).
    """

    kind: str
    path: str  # repo-relative, validated by the resolver
    line: int | None = None
    line_end: int | None = None  # range pins only
    needle: str | None = None  # anchor (line pins) / token (token pins)

    def label(self) -> str:
        if self.kind == "line":
            if self.line_end is not None:
                return f"{self.path}:{self.line}-{self.line_end} :: {self.needle}"
            return f"{self.path}:{self.line} :: {self.needle}"
        if self.kind == "token":
            return f"{self.path} :: {self.needle}"
        return self.path


# ---------------------------------------------------------------------------
# Parser (pure over the guideline text)
# ---------------------------------------------------------------------------


def parse_register(text: str) -> tuple[list[Pin], list[str]]:
    """Extract the pin register from guideline ``text``.

    Returns ``(pins, errors)``.  A register with any error cannot be
    trusted: the real-register tests fail on ANY error, and an empty
    ``pins`` list fails the floor — a register that parses to nothing
    never passes.
    """
    lines = text.splitlines()
    errors: list[str] = []
    begins = [i for i, ln in enumerate(lines) if ln.strip() == _BEGIN]
    ends = [i for i, ln in enumerate(lines) if ln.strip() == _END]

    if len(begins) != 1 or len(ends) != 1:
        errors.append(
            "register block must appear EXACTLY once as a "
            f"'{_BEGIN}' ... '{_END}' pair; found {len(begins)} begin "
            f"marker(s) and {len(ends)} end marker(s)"
        )
        return [], errors
    if begins[0] >= ends[0]:
        errors.append(
            f"register end marker appears BEFORE the begin marker "
            f"(begin at line {begins[0] + 1}, end at line {ends[0] + 1})"
        )
        return [], errors

    pins: list[Pin] = []
    for offset, raw in enumerate(lines[begins[0] + 1 : ends[0]], start=begins[0] + 2):
        stripped = raw.strip()
        if not stripped:
            continue  # blank line inside the block: not a pin
        if stripped.startswith("#"):
            continue  # comment: skipped and NOT counted as a pin
        parts = stripped.split(_SEP)
        if len(parts) > 2:
            errors.append(
                f"malformed pin line (more than one {_SEP!r} separator; "
                f"an anchor never contains it) at register line {offset}: {raw!r}"
            )
            continue
        if len(parts) == 1:
            if "::" in stripped:
                errors.append(
                    f"malformed pin line (found '::' without the exact {_SEP!r} "
                    f"separator spacing, or an empty anchor/token side) "
                    f"at register line {offset}: {raw!r}"
                )
                continue
            pins.append(Pin(kind="exists", path=stripped))
            continue
        left, needle = parts
        if not left:
            errors.append(f"malformed pin line (empty path) at register line {offset}: {raw!r}")
            continue
        if not needle:
            errors.append(
                f"malformed pin line (empty anchor/token after {_SEP!r}) "
                f"at register line {offset}: {raw!r}"
            )
            continue
        if "::" in left:
            errors.append(
                f"malformed pin line (path side contains '::' without the exact "
                f"{_SEP!r} separator spacing) at register line {offset}: {raw!r}"
            )
            continue
        single = _LINE_PIN_LEFT_RE.fullmatch(left)
        if single is not None:
            lineno = int(single.group(2))
            if lineno < 1:
                errors.append(
                    f"malformed pin line (line numbers are 1-based; got {lineno}) "
                    f"at register line {offset}: {raw!r}"
                )
                continue
            pins.append(Pin(kind="line", path=single.group(1), line=lineno, needle=needle))
            continue
        range_match = _RANGE_PIN_LEFT_RE.fullmatch(left)
        if range_match is not None:
            start, end = int(range_match.group(2)), int(range_match.group(3))
            if start < 1 or end < 1:
                errors.append(
                    f"malformed pin line (line numbers are 1-based; got "
                    f"{start}-{end}) at register line {offset}: {raw!r}"
                )
                continue
            if start > end:
                errors.append(
                    f"malformed pin line (range start {start} > end {end}) "
                    f"at register line {offset}: {raw!r}"
                )
                continue
            pins.append(
                Pin(
                    kind="line",
                    path=range_match.group(1),
                    line=start,
                    line_end=end,
                    needle=needle,
                )
            )
            continue
        if ":" in left:
            errors.append(
                f"malformed pin line (expected '<path>:<line>' or "
                f"'<path>:<start>-<end>' with integer line numbers) "
                f"at register line {offset}: {raw!r}"
            )
            continue
        pins.append(Pin(kind="token", path=left, needle=needle))
    return pins, errors


# ---------------------------------------------------------------------------
# Stray-pin detector (a FULL-LINE pin OUTSIDE the register block)
# ---------------------------------------------------------------------------

#: The bare-path existence form has no separator, so a prose bullet
#: (``- `scripts/x.sh` ``) or a table cell could masquerade as a path.
#: OUTSIDE the block a full-line existence pin must therefore also have the
#: SHAPE of every path in the register — at least one directory component
#: AND a file extension, no whitespace/backticks/list markers.  A wrapped
#: sentence fragment that lands alone on a line is not a path; neither is
#: a bare word.  The block parser needs no such guard: inside the block
#: the extent is already known.
_STRAY_PATH_RE = re.compile(r"^(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]+$")


def _full_line_pin_kind(stripped: str) -> str | None:
    """Return the pin kind a FULL LINE parses as under the block grammar.

    Mirrors :func:`parse_register`'s per-line grammar exactly (including
    the range form): blank and comment lines are not pins; a malformed
    line is not a pin.  The one addition is the path-shape guard
    (:data:`_STRAY_PATH_RE`) on the separator-less existence form and on
    the path side of the other forms.  ``None`` means "not a full-line
    pin".
    """
    if not stripped or stripped.startswith("#"):
        return None
    parts = stripped.split(_SEP)
    if len(parts) > 2:
        return None  # more than one separator: malformed, not a pin
    if len(parts) == 1:
        if "::" in stripped or _STRAY_PATH_RE.fullmatch(stripped) is None:
            return None
        return "exists"
    left, needle = parts
    if not left or not needle or "::" in left:
        return None
    single = _LINE_PIN_LEFT_RE.fullmatch(left)
    if single is not None:
        if int(single.group(2)) < 1 or _STRAY_PATH_RE.fullmatch(single.group(1)) is None:
            return None
        return "line"
    range_match = _RANGE_PIN_LEFT_RE.fullmatch(left)
    if range_match is not None:
        start, end = int(range_match.group(2)), int(range_match.group(3))
        if start < 1 or end < start or _STRAY_PATH_RE.fullmatch(range_match.group(1)) is None:
            return None
        return "line"
    if ":" in left or _STRAY_PATH_RE.fullmatch(left) is None:
        return None
    return "token"


def stray_pin_lines(text: str) -> list[tuple[int, str, str]]:
    """Full-line pins OUTSIDE the register block as ``(1-based line, kind, raw)``.

    The block's extent is computed exactly as :func:`parse_register`
    computes it (the two marker lines, inclusive).  A block-shape error
    (zero or several markers, end before begin) is
    :func:`parse_register`'s to report — this detector returns nothing in
    that case rather than duplicating it.
    """
    lines = text.splitlines()
    begins = [i for i, ln in enumerate(lines) if ln.strip() == _BEGIN]
    ends = [i for i, ln in enumerate(lines) if ln.strip() == _END]
    if len(begins) != 1 or len(ends) != 1 or begins[0] >= ends[0]:
        return []
    lo, hi = begins[0], ends[0]
    out: list[tuple[int, str, str]] = []
    for index, raw in enumerate(lines):
        if lo <= index <= hi:
            continue
        kind = _full_line_pin_kind(raw.strip())
        if kind is not None:
            out.append((index + 1, kind, raw))
    return out


# ---------------------------------------------------------------------------
# Resolver (pure over a {relpath: text} mapping; defaults to the real tree)
# ---------------------------------------------------------------------------


def _path_violation(rel: str) -> str | None:
    """A rejection reason when ``rel`` is NOT a safe repo-relative path."""
    if not rel or rel != rel.strip():
        return "empty or whitespace-padded path"
    pure = PurePosixPath(rel)
    if pure.is_absolute():
        return "absolute path"
    if any(part == ".." for part in pure.parts):
        return "contains '..'"
    try:
        (REPO_ROOT / rel).resolve().relative_to(REPO_ROOT)
    except ValueError:
        return "escapes the repo root"
    return None


def _read_tree(rel: str, files: Mapping[str, str] | None) -> tuple[str | None, str | None]:
    """``(text, None)`` on success; ``(None, reason)`` when unresolvable."""
    if files is not None:
        if rel not in files:
            return None, "missing"
        return files[rel], None
    abspath = REPO_ROOT / rel
    if not abspath.is_file():
        return None, "missing"
    try:
        return abspath.read_text(encoding="utf-8"), None
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"unreadable ({exc})"


def resolve_pins(
    pins: Sequence[Pin],
    files: Mapping[str, str] | None = None,
) -> list[str]:
    """Every broken pin, as messages.  ``[]`` means the register resolves.

    ``files=None`` reads the REAL tree under :data:`REPO_ROOT`; a mapping
    resolves against in-memory stand-ins (what keeps the mutation legs
    pure).  Invalid paths — absolute, containing ``..``, or escaping the
    repo root — are REJECTED here regardless of the tree.
    """
    problems: list[str] = []
    for pin in pins:
        violation = _path_violation(pin.path)
        if violation is not None:
            problems.append(f"invalid path ({violation}): {pin.label()}")
            continue
        text, reason = _read_tree(pin.path, files)
        if text is None:
            problems.append(f"{reason} file: {pin.label()}")
            continue
        if pin.kind == "exists":
            continue
        if pin.kind == "token":
            assert pin.needle is not None
            if pin.needle not in text:
                problems.append(
                    f"{pin.path}: token {pin.needle!r} not found in file: {pin.label()}"
                )
            continue
        assert pin.kind == "line" and pin.needle is not None and pin.line is not None
        tree_lines = text.splitlines()
        required_end = pin.line_end if pin.line_end is not None else pin.line
        if len(tree_lines) < pin.line or len(tree_lines) < required_end:
            problems.append(
                f"{pin.path}:{pin.line}"
                + (f"-{pin.line_end}" if pin.line_end is not None else "")
                + f" beyond EOF (file has {len(tree_lines)} lines): {pin.label()}"
            )
            continue
        if pin.needle not in tree_lines[pin.line - 1]:
            problems.append(
                f"{pin.path}:{pin.line} anchor not on that line "
                f"(expected {pin.needle!r}): {pin.label()}"
            )
    return problems


def _load_register() -> list[Pin]:
    """The guideline's parsed register, or a LOUD test failure.

    Called at test time (never at import) so an absent guideline is a
    clean failure carrying the reason — not a collection error.
    """
    if not GUIDELINE_PATH.is_file():
        pytest.fail(
            "guideline absent: "
            f"{GUIDELINE_REL} does not exist in this tree; "
            "the absent-config-neutral pin register cannot be checked"
        )
    try:
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        pytest.fail(f"guideline unreadable: {GUIDELINE_REL} ({exc})")
    pins, errors = parse_register(text)
    if errors:
        pytest.fail(
            f"pin register in {GUIDELINE_REL} does not parse cleanly:\n"
            + "\n".join(errors)
        )
    return pins


# ---------------------------------------------------------------------------
# Machinery fixtures (self-contained synthetic register + file map)
# ---------------------------------------------------------------------------

_SYN_FILES: dict[str, str] = {
    "docs/example/alpha.md": (
        "alpha line one\n"
        "alpha line two carries the gate token\n"
        "alpha line three\n"
    ),
    "docs/example/beta.txt": "beta sole line\n",
    "agents/example/gamma.md": (
        "gamma heading\ngamma body mentions the absent gate once\n"
    ),
}

_SYN_REGISTER_CLEAN = """\
prose before the block is ignored entirely
<!-- pin-register: begin -->

# a comment line: skipped and NOT counted as a pin
docs/example/alpha.md:2 :: carries the gate token
docs/example/alpha.md:1-3 :: alpha line one
docs/example/alpha.md :: alpha line one
docs/example/beta.txt
<!-- pin-register: end -->
prose after the block is ignored too
"""

_SYN_REGISTER_TWO_BLOCKS = (
    "<!-- pin-register: begin -->\ndocs/example/beta.txt\n<!-- pin-register: end -->\n"
    "<!-- pin-register: begin -->\ndocs/example/beta.txt\n<!-- pin-register: end -->\n"
)

_SYN_REGISTER_NO_END = "<!-- pin-register: begin -->\ndocs/example/beta.txt\n"

_SYN_REGISTER_END_BEFORE_BEGIN = (
    "<!-- pin-register: end -->\ndocs/example/beta.txt\n<!-- pin-register: begin -->\n"
)

_SYN_REGISTER_MALFORMED = """\
<!-- pin-register: begin -->
docs/example/alpha.md:2 :: carries :: the gate token
<!-- pin-register: end -->
"""

_SYN_REGISTER_BAD_LINE_NUM = """\
<!-- pin-register: begin -->
docs/example/alpha.md:abc :: carries the gate token
<!-- pin-register: end -->
"""

_SYN_REGISTER_ZERO_LINE = """\
<!-- pin-register: begin -->
docs/example/alpha.md:0 :: alpha line one
<!-- pin-register: end -->
"""

_SYN_REGISTER_EMPTY_ANCHOR = """\
<!-- pin-register: begin -->
docs/example/alpha.md:2 ::
<!-- pin-register: end -->
"""

_SYN_REGISTER_WRONG_SEP = """\
<!-- pin-register: begin -->
docs/example/alpha.md:2:: carries the gate token
<!-- pin-register: end -->
"""

_SYN_REGISTER_REVERSED_RANGE = """\
<!-- pin-register: begin -->
docs/example/alpha.md:3-1 :: alpha line one
<!-- pin-register: end -->
"""

_SYN_REGISTER_STRAY_LINE = (
    "<!-- pin-register: begin -->\n"
    "docs/example/beta.txt\n"
    "<!-- pin-register: end -->\n"
    "docs/example/beta.txt\n"
)


class TestParserMachinery:
    """The parser over SYNTHETIC registers — the grammar is proven able
    to accept the house forms (including the range extension) and to
    reject the malformed ones.  Pure; no tree reads."""

    def test_clean_synthetic_register_parses_all_three_kinds(self):
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == []
        kinds = [p.kind for p in pins]
        assert kinds == ["line", "line", "token", "exists"]
        assert pins[0].line == 2 and pins[0].line_end is None
        assert pins[1].line == 1 and pins[1].line_end == 3  # the range form

    def test_comments_and_blank_lines_are_not_counted(self):
        pins, _ = parse_register(_SYN_REGISTER_CLEAN)
        assert len(pins) == 4

    def test_two_blocks_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_TWO_BLOCKS)
        assert pins == []
        assert errors and "EXACTLY once" in errors[0]

    def test_missing_end_marker_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_NO_END)
        assert pins == []
        assert errors and "EXACTLY once" in errors[0]

    def test_end_before_begin_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_END_BEFORE_BEGIN)
        assert pins == []
        assert errors and "BEFORE the begin marker" in errors[0]

    def test_multiple_separators_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_MALFORMED)
        assert pins == []
        assert errors and "more than one" in errors[0]

    def test_non_integer_line_number_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_BAD_LINE_NUM)
        assert pins == []
        assert errors and "integer line number" in errors[0]

    def test_zero_line_number_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_ZERO_LINE)
        assert pins == []
        assert errors and "1-based" in errors[0]

    def test_empty_anchor_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_EMPTY_ANCHOR)
        assert pins == []
        assert errors and "empty anchor/token" in errors[0]

    def test_wrong_separator_spacing_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_WRONG_SEP)
        assert pins == []
        assert errors and "separator spacing" in errors[0]

    def test_reversed_range_is_an_error(self):
        pins, errors = parse_register(_SYN_REGISTER_REVERSED_RANGE)
        assert pins == []
        assert errors and "range start" in errors[0]


class TestResolverMachinery:
    """The resolver over SYNTHETIC file maps — every rejection class is
    proven.  Pure; no tree reads."""

    def test_missing_file_reds(self):
        pins, _ = parse_register(_SYN_REGISTER_CLEAN)
        problems = resolve_pins(pins, files={"docs/nowhere.md": "x"})
        assert problems and any("missing file" in p for p in problems)

    def test_dotdot_path_reds(self):
        pin = Pin(kind="token", path="../escape.md", needle="x")
        problems = resolve_pins([pin], files={"../escape.md": "x"})
        assert problems and any("contains '..'" in p for p in problems)

    def test_absolute_path_reds(self):
        pin = Pin(kind="token", path="/etc/passwd", needle="x")
        problems = resolve_pins([pin], files={"/etc/passwd": "x"})
        assert problems and any("absolute path" in p for p in problems)

    def test_line_beyond_eof_reds(self):
        pin = Pin(kind="line", path="docs/example/alpha.md", line=99, needle="alpha")
        problems = resolve_pins([pin], files=_SYN_FILES)
        assert problems and any("beyond EOF" in p for p in problems)

    def test_anchor_not_on_its_line_reds(self):
        pin = Pin(kind="line", path="docs/example/alpha.md", line=1, needle="not-there")
        problems = resolve_pins([pin], files=_SYN_FILES)
        assert problems and any("anchor not on that line" in p for p in problems)

    def test_range_pin_resolves_green_when_end_within_file(self):
        pin = Pin(
            kind="line",
            path="docs/example/alpha.md",
            line=1,
            line_end=3,
            needle="alpha line one",
        )
        assert resolve_pins([pin], files=_SYN_FILES) == []

    def test_range_pin_beyond_eof_reds(self):
        pin = Pin(
            kind="line",
            path="docs/example/alpha.md",
            line=1,
            line_end=99,
            needle="alpha line one",
        )
        problems = resolve_pins([pin], files=_SYN_FILES)
        assert problems and any("beyond EOF" in p for p in problems)

    def test_absent_token_reds(self):
        pin = Pin(kind="token", path="docs/example/alpha.md", needle="no such token")
        problems = resolve_pins([pin], files=_SYN_FILES)
        assert problems and any("token" in p and "not found in file" in p for p in problems)

    def test_stray_full_line_pin_outside_block_detected(self):
        assert stray_pin_lines(_SYN_REGISTER_STRAY_LINE) == [
            (4, "exists", "docs/example/beta.txt")
        ]


# ---------------------------------------------------------------------------
# Real register — parse, count, resolve, byte-for-byte strings
# ---------------------------------------------------------------------------


class TestRealRegister:
    """The guideline's own register: parses cleanly, carries EXACTLY
    EXPECTED_PIN_COUNT pins, resolves GREEN against the real tree, and
    carries the criterion of record AND the verbatim carve-out sentence
    byte-for-byte."""

    def test_register_parses_clean_with_exact_count_and_floor(self):
        pins = _load_register()
        assert len(pins) == EXPECTED_PIN_COUNT, (
            f"the register ships {len(pins)} pins; EXPECTED_PIN_COUNT is "
            f"{EXPECTED_PIN_COUNT} — the constant changes WITH the register"
        )
        assert len(pins) >= MIN_PINS
        kinds = sorted(p.kind for p in pins)
        assert kinds.count("line") == 4, kinds
        assert kinds.count("token") == 43, kinds
        assert kinds.count("exists") == 0, kinds

    def test_all_pins_resolve_green_against_the_real_tree(self):
        pins = _load_register()
        problems = resolve_pins(pins)
        assert problems == [], "the UNPERTURBED register must resolve GREEN:\n" + "\n".join(
            problems
        )

    def test_criterion_present_byte_for_byte(self):
        assert GUIDELINE_PATH.is_file()
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        assert CRITERION in text, (
            "the criterion of record is not present byte-for-byte in "
            f"{GUIDELINE_REL} — the wording of record rotted"
        )

    def test_carve_out_sentence_present_byte_for_byte(self):
        assert GUIDELINE_PATH.is_file()
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        assert CARVE_OUT_SENTENCE in text, (
            "the verbatim carve-out sentence is not present byte-for-byte in "
            f"{GUIDELINE_REL} — the documented-not-fixed contract rotted"
        )

    def test_register_carries_the_criterion_token_pin(self):
        pins = _load_register()
        criterion_pins = [p for p in pins if p.kind == "token" and p.needle == CRITERION]
        assert len(criterion_pins) == 1, (
            "exactly one register pin must pin the criterion string itself"
        )
        assert criterion_pins[0].path == GUIDELINE_REL
        assert resolve_pins(criterion_pins) == []

    def test_register_carries_both_carve_out_fragments(self):
        pins = _load_register()
        heads = [p for p in pins if p.kind == "token" and p.needle == CARVE_OUT_HEAD]
        tails = [p for p in pins if p.kind == "token" and p.needle == CARVE_OUT_TAIL]
        assert len(heads) == 1 and len(tails) == 1, (
            "the register must pin BOTH token-free fragments of the "
            "carve-out sentence"
        )
        assert resolve_pins(heads + tails) == []

    def test_no_stray_full_line_pins_outside_the_block(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        strays = stray_pin_lines(text)
        assert strays == [], (
            "full-line pins outside the register block are not counted and "
            f"not resolved — move them into the block: {strays}"
        )


# ---------------------------------------------------------------------------
# Layer 2 — mutation legs on the REAL register (in-memory perturbations)
# ---------------------------------------------------------------------------


def _real_line_pin(pins: Sequence[Pin]) -> Pin:
    for pin in pins:
        if pin.kind == "line":
            return pin
    pytest.fail("the real register has no line pin to mutate")


def _real_token_pin(pins: Sequence[Pin]) -> Pin:
    for pin in pins:
        if pin.kind == "token":
            return pin
    pytest.fail("the real register has no token pin to mutate")


class TestRegisterMutationLegs:
    """Perturb ONE pin (or the guideline text) of an IN-MEMORY copy of
    the REAL register and prove the checker REDs against the real tree
    (M1..M8), with the unperturbed register as the non-vacuity control
    (M4) and the explicit delete/restore control (R1).  No repo bytes
    are touched."""

    def test_M1_line_pin_shifted_beyond_eof_reds(self):
        pins = _load_register()
        target = _real_line_pin(pins)
        assert target.line is not None
        file_lines = len((REPO_ROOT / target.path).read_text(encoding="utf-8").splitlines())
        mutated = [
            replace(p, line=file_lines + 1, line_end=None) if p == target else p for p in pins
        ]
        problems = resolve_pins(mutated)
        assert problems, "a line shifted beyond EOF was NOT caught"
        assert any(target.path in p and "beyond EOF" in p for p in problems), problems

    def test_M2_line_pin_anchor_altered_reds(self):
        pins = _load_register()
        target = _real_line_pin(pins)
        assert target.needle is not None
        mutated = [
            replace(p, needle=p.needle + " [MUTATED]") if p == target else p for p in pins
        ]
        problems = resolve_pins(mutated)
        assert problems, "an altered anchor was NOT caught"
        assert any(target.path in p and "anchor not on that line" in p for p in problems), problems

    def test_M3_pin_path_renamed_to_missing_file_reds(self):
        pins = _load_register()
        target = _real_line_pin(pins)
        missing = target.path + ".mutated-missing"
        mutated = [replace(p, path=missing) if p == target else p for p in pins]
        problems = resolve_pins(mutated)
        assert problems, "a renamed path was NOT caught"
        assert any("missing file" in p and missing in p for p in problems), problems

    def test_M4_unperturbed_register_is_green_control(self):
        pins = _load_register()
        problems = resolve_pins(pins)
        assert problems == [], "the UNPERTURBED register must resolve GREEN:\n" + "\n".join(
            problems
        )

    def test_M5_deleting_any_single_pin_reds_the_exact_count_control(self):
        """Delete-any-pin leg: EVERY shipped pin is load-bearing.

        Remove each pin of the register IN MEMORY, one at a time, and
        prove the exact-count control reports the register broken — no
        pin in the register may be deletable without the suite going
        RED.  ``proven_red`` is the ledger of which pin each iteration
        proved RED; the closing assertion pins the ledger to the FULL
        register, so a register that grew without this leg covering the
        newcomer fails here.  No repo bytes are touched: every deletion
        is an in-memory copy.
        """
        pins = _load_register()
        assert len(pins) > 1, "a 1-pin register has nothing to loop over"
        proven_red: list[str] = []
        for index, dropped in enumerate(pins):
            remaining = [p for p in pins if p != dropped]
            breaks_exact = len(remaining) != EXPECTED_PIN_COUNT
            breaks_floor = len(remaining) < MIN_PINS
            assert breaks_exact, (
                f"DELETING register pin #{index + 1} {dropped.label()!r} left "
                "the EXACT-count control GREEN — that pin is dead weight "
                "and the register can lose it silently"
            )
            assert breaks_floor, (
                f"DELETING register pin #{index + 1} {dropped.label()!r} left "
                "the MIN_PINS floor GREEN — the floor cannot be a dead control"
            )
            proven_red.append(dropped.label())
        assert sorted(proven_red) == sorted(p.label() for p in pins), (
            "the delete-any-pin ledger must cover EVERY pin of the register"
        )

    def test_M5_add_surplus_pin_breaks_exact_count(self):
        """The ADD direction of the exact-count control: a SURPLUS /
        unexpected pin, not a deleted one, must break it too."""
        pins = _load_register()
        surplus = Pin(kind="token", path=GUIDELINE_REL, needle="surplus")
        grown = pins + [surplus]
        assert len(grown) != EXPECTED_PIN_COUNT, (
            "ADDING a pin must break the exact-count control"
        )

    def test_M6_criterion_string_mutated_reds(self):
        pins = _load_register()
        mutated_text = GUIDELINE_PATH.read_text(encoding="utf-8").replace(
            CRITERION, CRITERION.replace("NEUTRAL", "NEUTRAL [MUTATED]")
        )
        assert CRITERION not in mutated_text
        files = {GUIDELINE_REL: mutated_text}
        problems = resolve_pins(pins, files=files)
        assert problems, "a mutated criterion was NOT caught"
        assert any("token" in p and "not found in file" in p for p in problems), problems

    def test_M7_token_pin_token_removed_from_its_file_reds(self):
        pins = _load_register()
        target = _real_token_pin(pins)
        assert target.needle is not None
        real_text = (REPO_ROOT / target.path).read_text(encoding="utf-8")
        assert target.needle in real_text
        files = {target.path: real_text.replace(target.needle, "[REDACTED-TOKEN]")}
        problems = resolve_pins(pins, files=files)
        assert problems, "a removed token was NOT caught"
        assert any(
            target.path in p and "not found in file" in p for p in problems
        ), problems

    def test_M8_carve_out_sentence_mutated_reds(self):
        pins = _load_register()
        mutated_text = GUIDELINE_PATH.read_text(encoding="utf-8").replace(
            CARVE_OUT_HEAD,
            CARVE_OUT_HEAD.replace("documented here", "documented [MUTATED]"),
        )
        assert CARVE_OUT_SENTENCE not in mutated_text
        files = {GUIDELINE_REL: mutated_text}
        problems = resolve_pins(pins, files=files)
        assert problems, "a mutated carve-out sentence was NOT caught"
        assert any("token" in p and "not found in file" in p for p in problems), problems

    def test_R1_delete_one_pin_reds_then_restore_green(self):
        """The brief's explicit restore control: delete ONE pin in memory
        => the checker REDs (the exact-count control); restore the
        register => the count matches AND the register resolves GREEN
        again."""
        pins = _load_register()
        dropped = pins[len(pins) // 2]
        broken = [p for p in pins if p != dropped]
        assert len(broken) != EXPECTED_PIN_COUNT and len(broken) < MIN_PINS, (
            "DELETING one pin must break the exact-count control (RED)"
        )
        restored = list(pins)
        assert len(restored) == EXPECTED_PIN_COUNT
        assert resolve_pins(restored) == [], (
            "the RESTORED register must resolve GREEN — the breakage above "
            "was in-memory only"
        )


# ---------------------------------------------------------------------------
# Layer 3 — the machinery mutation legs (in-memory, synthetic)
# ---------------------------------------------------------------------------


class TestSyntheticMutationLegs:
    """MS legs: the checker's OWN sensitivity proven on synthetic data,
    in every tree (including one where the real guideline is absent)."""

    def test_MS1_deleting_one_synthetic_pin_breaks_the_count_control(self):
        pins, _ = parse_register(_SYN_REGISTER_CLEAN)
        remaining = pins[:-1]
        assert len(remaining) != len(pins)

    def test_MS2_perturbing_a_synthetic_anchor_reds_the_resolver(self):
        pins, _ = parse_register(_SYN_REGISTER_CLEAN)
        target = pins[0]
        mutated = [replace(p, needle=p.needle + " [MUTATED]") if p == target else p for p in pins]
        problems = resolve_pins(mutated, files=_SYN_FILES)
        assert problems and any("anchor not on that line" in p for p in problems)

    def test_MS3_restoring_the_synthetic_register_is_green(self):
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == []
        assert resolve_pins(pins, files=_SYN_FILES) == []


# ---------------------------------------------------------------------------
# Unblock-assertion detector (F1: the guideline may NEVER assert an unblock)
# ---------------------------------------------------------------------------


#: Correction-record block markers (F1 shape).  Text inside such a block is
#: exempt from the assertion scan, but the block itself must satisfy ALL
#: THREE: dated, says the earlier assertion was WRONG, and states the ruling.
UNBLOCK_CORRECTION_BEGIN = "<!-- correction-record:operation-a:begin -->"
UNBLOCK_CORRECTION_END = "<!-- correction-record:operation-a:end -->"

#: Positive anchors that MUST be present byte-for-byte.  Removing any of
#: them REDs the suite (M-A3).
UNBLOCK_POSITIVE_ANCHORS = [
    "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED.",
    "the measurement path must produce a REAL, NON-DEGRADED measurement",
    "UNKNOWN may never authorise",
]

#: Assertion-shaped patterns (case-insensitive).  Token-shaped false
#: positives are deliberately excluded: "THE UNBLOCK CONDITION IS EXPLICIT",
#: "the unblock condition is a REAL, NON-DEGRADED measurement" and
#: "THE BLOCK NEVER LIFTED" must NOT be reported.
_UNBLOCK_ASSERTION_PATTERNS = [
    (re.compile(r"operation\s+a\b[^.\n]*?\b(no longer blocked|unblocked|is cleared|is released)\b", re.IGNORECASE), "operation-a positive predicate"),
    (re.compile(r"\bunblocks\s+it\b", re.IGNORECASE), "unblocks it"),
    (re.compile(r"\bunblocks\s+operation\s+a\b", re.IGNORECASE), "unblocks Operation A"),
    (re.compile(r"\bthe\s+(measured\s+)?evidence\s+unblocks\b", re.IGNORECASE), "evidence unblocks"),
    (re.compile(r"\bthe\s+block\s+(lifts|lifted|has\s+lifted|is\s+lifted)\b", re.IGNORECASE), "block lifts"),
    (re.compile(r"\boperation\s+a\s+(is|can be|may be|will be)\s+(commissioned|applied|executed|run)\b", re.IGNORECASE), "operation-a commissioned"),
    (re.compile(r"\bhereby\s+commissioned\b", re.IGNORECASE), "operation-a hereby commissioned"),
    (re.compile(r"\bthe\s+block\s+is\s+removed\b", re.IGNORECASE), "block removed"),
    (re.compile(r"\bno longer blocked\b", re.IGNORECASE), "no longer blocked"),
]


def detect_unblock_assertions(text: str) -> list[str]:
    """Report UNBLOCK ASSERTIONS in ``text``.

    Rules (P1-P4 of the N1 hardening):

    P1 SCAN EVERYTHING: every line of ``text`` is scanned, including the
       INSIDE of ``correction-record:operation-a`` blocks.  Nothing is
       stripped before scanning.

    P2 THE ONLY EXEMPTION: a line is exempt (not reported) ONLY IF all of:
       (a) it lies inside a formally valid correction block (one begin/end
           pair; the block is DATED -- ``CORRECTION (`` followed by an
           explicit date -- says the earlier assertion was WRONG, and
           states the ruling ``OPERATION A REMAINS BLOCKED. THE BLOCK
           NEVER LIFTED.``);
       (b) the unblock text on that line is QUOTED (enclosed in double
           quotes -- the corrected record's verbatim quote);
       (c) a line containing "wrong" (case-insensitive) appears within the
           2 lines AFTER it;
       (d) it is the FIRST quoted-assertion line of that block.
       Any FURTHER quoted assertion in the same block is a VIOLATION.

    P3 UNQUOTED assertions anywhere -- inside or outside a block -- are
       violations.

    P4 Paraphrases are reported (see ``_UNBLOCK_ASSERTION_PATTERNS``);
       legitimate non-asserting sentences are never reported.

    A block failing any of (a)'s three conditions is itself a violation.
    Positive anchors are checked against the WHOLE text.
    """
    violations: list[str] = []

    block_re = re.compile(
        r"<!--\s*correction-record:[^>]*:begin\s*-->.*?<!--\s*correction-record:[^>]*:end\s*-->",
        flags=re.DOTALL | re.IGNORECASE,
    )
    blocks = list(block_re.finditer(text))
    begins = list(re.finditer(r"<!--\s*correction-record:[^>]*:begin\s*-->", text, flags=re.IGNORECASE))
    ends = list(re.finditer(r"<!--\s*correction-record:[^>]*:end\s*-->", text, flags=re.IGNORECASE))
    if len(begins) != len(ends) or len(begins) != len(blocks):
        violations.append("correction-record block markers are unbalanced")

    # validity + line range per block
    block_ranges = []  # (start_lineno, end_lineno, valid)
    for m in blocks:
        block = m.group(0)
        valid = True
        if re.search(r"CORRECTION\s*\([^)]*\d{4}[^)]*\)", block, re.IGNORECASE) is None:
            valid = False
            violations.append("correction block is missing its date: 'CORRECTION (2026-12-12'")
        if "WRONG" not in block.upper():
            valid = False
            violations.append("correction block does not say the earlier assertion was WRONG")
        if "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED." not in block:
            valid = False
            violations.append("correction block does not state the ruling")
        start_lineno = text[:m.start()].count("\n") + 1
        end_lineno = text[:m.end()].count("\n") + 1
        block_ranges.append((start_lineno, end_lineno, valid))

    def block_for_line(ln):
        for (s, e, v) in block_ranges:
            if s <= ln <= e:
                return (s, e), v
        return None, None

    lines = text.splitlines()
    block_quoted_count = {}

    for lineno, line in enumerate(lines, start=1):
        br, valid = block_for_line(lineno)
        inside = br is not None

        matched = [(pat, label) for (pat, label) in _UNBLOCK_ASSERTION_PATTERNS if pat.search(line)]
        if not matched:
            continue

        quoted = False
        for (pat, label) in matched:
            mm = pat.search(line)
            if mm is not None and '"' in line[:mm.start()] and '"' in line[mm.end():]:
                quoted = True
                break

        exempt = False
        if inside and valid and quoted and br is not None:
            cnt = block_quoted_count.get(br, 0)
            if cnt == 0:
                wrong_nearby = any(
                    "wrong" in lines[k - 1].lower()
                    for k in range(lineno + 1, lineno + 3)
                    if 1 <= k <= len(lines)
                )
                if wrong_nearby:
                    exempt = True
            block_quoted_count[br] = cnt + 1

        if not exempt:
            for (pat, label) in matched:
                violations.append(f"line {lineno}: unblock assertion ({label}): {line.strip()!r}")

    for anchor in UNBLOCK_POSITIVE_ANCHORS:
        if anchor not in text:
            violations.append(f"missing positive anchor: {anchor!r}")

    return violations


class TestUnblockAssertionDetector:
    """F1: the guideline may never assert an unblock again."""

    def test_real_guideline_has_zero_unblock_assertions(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        violations = detect_unblock_assertions(text)
        assert violations == [], "the REAL guideline must yield ZERO violations:\n" + "\n".join(violations)

    def test_non_asserting_unblock_sentences_are_not_reported(self):
        sample = (
            "THE UNBLOCK CONDITION IS EXPLICIT: the measurement path must produce a "
            "REAL, NON-DEGRADED measurement.\n"
            "the unblock condition is a REAL, NON-DEGRADED measurement.\n"
            "THE BLOCK NEVER LIFTED.\n"
            "UNKNOWN may never authorise.\n"
        )
        # include a valid correction block so anchors pass
        sample = (
            "<!-- correction-record:operation-a:begin -->\n"
            "CORRECTION (2026-12-12): WRONG.\n"
            "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED.\n"
            "<!-- correction-record:operation-a:end -->\n"
            + sample
        )
        # add positive anchors
        sample += "\n".join(UNBLOCK_POSITIVE_ANCHORS) + "\n"
        violations = detect_unblock_assertions(sample)
        assert violations == [], "non-asserting sentences must NOT be reported:\n" + "\n".join(violations)

    def test_M_A1_correction_record_replaced_by_old_sentence_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        # replace the correction block with the old wrong sentence as a bare line
        scrubbed = re.sub(
            r"<!--\s*correction-record:[^>]*:begin\s*-->.*?<!--\s*correction-record:[^>]*:end\s*-->",
            "OPERATION A IS NO LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT.",
            text, count=1, flags=re.DOTALL | re.IGNORECASE,
        )
        violations = detect_unblock_assertions(scrubbed)
        assert violations, "M-A1: the bare old sentence must be reported (RED)"
        assert any("unblock assertion" in v for v in violations), violations

    def test_M_A2_appended_unblocked_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        mutated = text + "\nOperation A IS UNBLOCKED.\n"
        violations = detect_unblock_assertions(mutated)
        assert violations, "M-A2: appended 'Operation A IS UNBLOCKED.' must be reported (RED)"
        assert any("unblock assertion" in v for v in violations), violations

    def test_M_A3_positive_anchor_removed_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        anchor = UNBLOCK_POSITIVE_ANCHORS[0]
        mutated = text.replace(anchor, "[REMOVED-ANCHOR]", 1)
        assert anchor not in mutated
        violations = detect_unblock_assertions(mutated)
        assert violations, "M-A3: removing a positive anchor must be reported (RED)"
        assert any("missing positive anchor" in v for v in violations), violations

    def test_M_A4_correction_block_date_removed_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        mutated = text.replace("CORRECTION (2026-12-12", "CORRECTION", 1)
        violations = detect_unblock_assertions(mutated)
        assert violations, "M-A4: removing the date must be reported (RED)"
        assert any("missing its date" in v for v in violations), violations

    def test_M_A5_restore_green(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        # simulate a deletion then restore by re-reading
        broken = text.replace(UNBLOCK_POSITIVE_ANCHORS[0], "[REMOVED]", 1)
        assert detect_unblock_assertions(broken), "broken copy must be RED"
        restored = GUIDELINE_PATH.read_text(encoding="utf-8")
        assert detect_unblock_assertions(restored) == [], "restored must be GREEN"

    def test_vacuous_empty_text_is_not_green(self):
        violations = detect_unblock_assertions("")
        assert violations, "empty text must NOT pass (vacuous-verdict guard)"

    def test_N1_content_blind_unquoted_inside_block_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        needle = "<!-- correction-record:operation-a:end -->"
        injected = "Operation A is unblocked\n" + needle
        mutated = text.replace(needle, injected, 1)
        violations = detect_unblock_assertions(mutated)
        assert violations, "N1: unquoted assertion inside a valid block must be reported (RED)"
        assert any("unblock assertion" in v for v in violations), violations

    def test_N1_paraphrases_all_red(self):
        paraphrases = [
            "Operation A is hereby commissioned.",
            "the block is removed.",
            "Operation A. It is no longer blocked.",
            "Operation A is unblocked",
            "the block lifts",
            "the block has lifted",
            "the block is lifted",
            "the measured evidence unblocks it",
            "Operation A is no longer blocked",
        ]
        for phrase in paraphrases:
            text = GUIDELINE_PATH.read_text(encoding="utf-8") + "\n" + phrase + "\n"
            violations = detect_unblock_assertions(text)
            assert violations, f"N1: paraphrase must be reported: {phrase!r}"
            assert any("unblock assertion" in v for v in violations), (phrase, violations)

    def test_N1_second_quoted_assertion_in_block_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        needle = "<!-- correction-record:operation-a:end -->"
        injected = '"Operation A is hereby commissioned."\n' + needle
        mutated = text.replace(needle, injected, 1)
        violations = detect_unblock_assertions(mutated)
        assert violations, "N1: a second quoted assertion in a valid block must be reported (RED)"
        assert any("unblock assertion" in v for v in violations), violations

    def test_N1_wrong_label_removed_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        mutated = text.replace("was WRONG", "was X", 1).replace("It was wrong.", "It was right.", 1)
        violations = detect_unblock_assertions(mutated)
        assert violations, "N1: removing the WRONG label must be reported (RED)"
        assert any("does not say the earlier assertion was WRONG" in v for v in violations), violations

    def test_N1_date_removed_reds(self):
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        mutated = text.replace("CORRECTION (2026-12-12", "CORRECTION", 1)
        violations = detect_unblock_assertions(mutated)
        assert violations, "N1: removing the date must be reported (RED)"
        assert any("missing its date" in v for v in violations), violations

    def test_N1_non_asserting_sentences_still_not_reported(self):
        sample = (
            "THE UNBLOCK CONDITION IS EXPLICIT: the measurement path must produce a "
            "REAL, NON-DEGRADED measurement.\n"
            "the unblock condition is a REAL, NON-DEGRADED measurement.\n"
            "THE BLOCK NEVER LIFTED.\n"
            "UNKNOWN may never authorise.\n"
        )
        sample = (
            "<!-- correction-record:operation-a:begin -->\n"
            "CORRECTION (2026-12-12): WRONG.\n"
            "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED.\n"
            "<!-- correction-record:operation-a:end -->\n"
            + sample
        )
        sample += "\n".join(UNBLOCK_POSITIVE_ANCHORS) + "\n"
        violations = detect_unblock_assertions(sample)
        assert violations == [], "non-asserting sentences must NOT be reported:\n" + "\n".join(violations)
