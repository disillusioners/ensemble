"""Fail-closed census-gate guideline pins (self-checking pin register).

The fail-closed census-gate guideline
(``docs/guidelines/guideline-fail-closed-census-gate.md``) carries a
MACHINE-READABLE pin register: a fenced block listing the exact
``file:line``/``file``/``file + token`` locations the guideline's rules
are pinned to.  A pin is only as good as its ability to BREAK when the
location stops resolving — a guideline whose pins rot silently is a
prose fence, not a control.  This suite makes the register self-checking:

* RED when the guideline (or its register block) is absent;
* RED when ANY single pinned file:line/anchor/token stops resolving;
* GREEN with the correct guideline and a healthy tree;
* NEVER vacuously — the floor, the deliberate bogus-pin rejections and
  the mutation legs below all prove the checker can fail.

REGISTER FORMAT (what :func:`parse_register` accepts, verbatim):

* the register is delimited by the literal lines
  ``<!-- pin-register: begin -->`` and ``<!-- pin-register: end -->``;
  EXACTLY ONE such block must exist;
* ``<path>:<line> :: <anchor>`` — line pin: the anchor is an exact
  substring that must appear ON that line;
* ``<path> :: <token>`` — token pin: the token is an exact substring
  that must appear SOMEWHERE in that file;
* ``<path>`` — existence pin: the file must exist;
* the separator is EXACTLY ``" :: "`` (one space, two colons, one
  space); a pin line contains AT MOST ONE separator (an anchor never
  contains ``" :: "``);
* a line whose first non-space character is ``#`` is a comment:
  skipped and NOT counted as a pin;
* ``<path>`` is repo-relative; absolute paths, paths containing ``..``
  and paths that escape the repo root are INVALID and the resolver
  REJECTS them.

RESOLUTION RULES (:func:`resolve_pins`):

* line pin — the file must exist AND have at least ``<line>`` lines AND
  the anchor must be a substring of THAT line.  A line beyond EOF fails;
  an anchor that moved to a different line fails;
* token pin — the file must exist AND the token must be a substring of
  its full text;
* existence pin — the file must exist;
* paths resolve against the REPO ROOT computed as
  ``Path(__file__).resolve().parents[2]`` (house precedent:
  ``tests/unit/test_ari_pm_terminology_pins.py``) — never an absolute
  main-checkout path.

Structure mirrors the precedent suite: the parser and the resolver are
PURE (the resolver reads a ``{relpath: text}`` mapping, defaulting to
the real tree), which is what makes the mutation legs REAL tests rather
than comments.  Two layers:

* **Machinery** — a self-contained SYNTHETIC register + file map proves
  the parser and resolver (including the five deliberately bogus pins:
  missing path, ``..`` path, line beyond EOF, anchor not on its line,
  malformed pin line) and carries the in-memory mutation legs MS1..MS4.
  These run in EVERY tree, including one where the guideline is absent.
* **Real register** — the guideline's own register must parse cleanly,
  hold EXACTLY :data:`EXPECTED_PIN_COUNT` pins (and at least the
  :data:`MIN_PINS` floor), and resolve GREEN against the tree; the
  mutation legs M1..M6 perturb an IN-MEMORY copy of the real register
  and prove the checker REDs:

  * M1 — a line pin's line number shifted beyond EOF (brief leg a)
  * M2 — a line pin's anchor altered so it no longer matches (leg b)
  * M3 — a pin's path renamed to a non-existent file (leg c)
  * M4 — the UNPERTURBED register (non-vacuity control)
  * M5 — deleting ANY SINGLE pin, one at a time across EVERY pin of
    the register, breaks the exact-count control (reviewer item E:
    the DELETE direction — no shipped pin is dead weight; the loop
    also proves the ADD direction of the same control — a SURPLUS /
    unexpected pin must break it too)
  * M6 — a FULL-LINE pin placed OUTSIDE the register block is an
    ERROR (the stray-pin assertion).  BEFORE it existed such a line
    was silently IGNORED — not counted, not resolved, the suite
    GREEN — because :func:`parse_register` reads only the lines
    between the two markers.  Only a line whose ENTIRE stripped
    content parses under the block grammar trips it; an embedded
    ``file:line`` cite inside a sentence (the prose carries ~86)
    never does.

No repo bytes are touched by any mutation leg: defects are planted into
in-memory copies of the pin list only.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The guideline under test (module A owns its prose; this suite owns
#: its pin register's honesty).
GUIDELINE_REL = "docs/guidelines/guideline-fail-closed-census-gate.md"
GUIDELINE_PATH = REPO_ROOT / "docs" / "guidelines" / "guideline-fail-closed-census-gate.md"

#: The register's EXACT shipped pin count at the r3 revision of the
#: guideline: 58 line pins + 6 existence pins + 2 token/pack-name pins.
#: Asserted with ``==`` (not ``>=``): DELETING any pin REDs the suite,
#: and ADDING any pin REDs it too.  If the count ever legitimately
#: changes, this constant changes WITH the register — never silently
#: loosened.
EXPECTED_PIN_COUNT = 66

#: The non-vacuity floor: a register that parses to fewer real pins
#: than this is a register that silently rotted — fail, never pass.
#: Held at the same value as :data:`EXPECTED_PIN_COUNT` so a truncated
#: register trips BOTH the floor and the exact-count control (an empty
#: or 1-pin register can never pass vacuously).
MIN_PINS = 66

_BEGIN = "<!-- pin-register: begin -->"
_END = "<!-- pin-register: end -->"
_SEP = " :: "

#: ``<path>:<line>`` — the line-pin left-hand side.  A left-hand side
#: that carries a colon but does NOT match this (e.g. ``f.py:abc``) is a
#: malformed pin line, not a token pin: in this repo a colon in a pin
#: line is the line marker, full stop.
_LINE_PIN_LEFT_RE = re.compile(r"^(.+):(\d+)$")


# ---------------------------------------------------------------------------
# The pin model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Pin:
    """One register pin.  ``kind`` is ``line`` | ``token`` | ``exists``."""

    kind: str
    path: str  # repo-relative, validated by the resolver
    line: int | None = None
    needle: str | None = None  # anchor (line pins) / token (token pins)

    def label(self) -> str:
        if self.kind == "line":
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
        match = _LINE_PIN_LEFT_RE.fullmatch(left)
        if "::" in left:
            errors.append(
                f"malformed pin line (path side contains '::' without the exact "
                f"{_SEP!r} separator spacing) at register line {offset}: {raw!r}"
            )
            continue
        if match is not None:
            lineno = int(match.group(2))
            if lineno < 1:
                errors.append(
                    f"malformed pin line (line numbers are 1-based; got {lineno}) "
                    f"at register line {offset}: {raw!r}"
                )
                continue
            pins.append(Pin(kind="line", path=match.group(1), line=lineno, needle=needle))
        elif ":" in left:
            errors.append(
                f"malformed pin line (expected '<path>:<line>' with an integer "
                f"line number) at register line {offset}: {raw!r}"
            )
            continue
        else:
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
#: sentence fragment that lands alone on a line (``reordered.``) is not a
#: path; neither is a bare word.  The block parser needs no such guard:
#: inside the block the extent is already known.
_STRAY_PATH_RE = re.compile(r"^(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]+$")


def _full_line_pin_kind(stripped: str) -> str | None:
    """Return the pin kind a FULL LINE parses as under the block grammar.

    Mirrors :func:`parse_register`'s per-line grammar exactly: blank and
    comment lines are not pins; a malformed line is not a pin.  The one
    addition is the path-shape guard (:data:`_STRAY_PATH_RE`) on the
    separator-less existence form and on the path side of the other two
    forms.  ``None`` means "not a full-line pin".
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
    match = _LINE_PIN_LEFT_RE.fullmatch(left)
    if match is not None:
        if int(match.group(2)) < 1 or _STRAY_PATH_RE.fullmatch(match.group(1)) is None:
            return None
        return "line"
    if ":" in left or _STRAY_PATH_RE.fullmatch(left) is None:
        return None
    return "token"


def stray_pin_lines(text: str) -> list[tuple[int, str, str]]:
    """Full-line pins OUTSIDE the register block as ``(1-based line, kind, raw)``.

    The block's extent is computed exactly as :func:`parse_register` computes
    it (the two marker lines, inclusive).  A block-shape error (zero or
    several markers, end before begin) is ``parse_register``'s to report —
    this detector returns nothing in that case rather than duplicating it.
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
    pins: Sequence[Pin], files: Mapping[str, str] | None = None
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
        if pin.kind == "line":
            tree_lines = text.splitlines()
            assert pin.line is not None and pin.needle is not None
            if len(tree_lines) < pin.line:
                problems.append(
                    f"{pin.path}:{pin.line} beyond EOF "
                    f"(file has {len(tree_lines)} lines): {pin.label()}"
                )
                continue
            if pin.needle not in tree_lines[pin.line - 1]:
                problems.append(
                    f"{pin.path}:{pin.line} anchor not on that line "
                    f"(expected {pin.needle!r}): {pin.label()}"
                )
            continue
        assert pin.needle is not None
        if pin.needle not in text:
            problems.append(f"{pin.path}: token {pin.needle!r} not found in file: {pin.label()}")
    return problems


def _load_register() -> list[Pin]:
    """The guideline's parsed register, or a LOUD test failure.

    Called at test time (never at import) so an absent guideline is a
    clean failure carrying the reason — not a collection error.
    """
    if not GUIDELINE_PATH.is_file():
        pytest.fail(
            "guideline absent: " + f"{GUIDELINE_REL} does not exist in this tree; "
            "the fail-closed census-gate pin register cannot be checked"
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
# Machinery fixture (self-contained synthetic register + file map)
# ---------------------------------------------------------------------------

_SYN_FILES: dict[str, str] = {
    "docs/example/alpha.md": (
        "alpha line one\n"
        "alpha line two carries the gate token\n"
        "alpha line three\n"
    ),
    "docs/example/beta.txt": "beta sole line\n",
    "agents/example/gamma.md": (
        "gamma heading\ngamma body mentions the census gate once\n"
    ),
}

_SYN_REGISTER_CLEAN = """\
prose before the block is ignored entirely
<!-- pin-register: begin -->

# a comment line: skipped and NOT counted as a pin
docs/example/alpha.md:2 :: carries the gate token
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


# ---------------------------------------------------------------------------
# Layer 1 — machinery: the parser and the resolver, on the synthetic fixture
# ---------------------------------------------------------------------------


class TestPinRegisterMachinery:
    """The checker's own machinery, proven on a synthetic fixture.

    These run in EVERY tree — including one where the guideline itself
    is absent — so a missing guideline cannot silence the proof that
    the checker can fail.
    """

    def test_clean_fixture_parses_to_all_three_pin_kinds(self):
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == [], errors
        assert [p.kind for p in pins] == ["line", "token", "exists"]
        assert pins[0].path == "docs/example/alpha.md"
        assert pins[0].line == 2
        assert pins[0].needle == "carries the gate token"
        assert pins[1].path == "docs/example/alpha.md"
        assert pins[1].needle == "alpha line one"
        assert pins[2].path == "docs/example/beta.txt"

    def test_comments_and_blank_lines_are_skipped_and_not_counted(self):
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == []
        # exactly the three real pins — the '# ...' line and the blank
        # line inside the block contributed NOTHING to the count
        assert len(pins) == 3

    def test_multiple_register_blocks_are_rejected(self):
        pins, errors = parse_register(_SYN_REGISTER_TWO_BLOCKS)
        assert pins == []
        assert errors, "two register blocks were NOT rejected"
        assert any("EXACTLY once" in e for e in errors)

    def test_begin_without_end_is_rejected(self):
        pins, errors = parse_register(_SYN_REGISTER_NO_END)
        assert pins == []
        assert errors, "an unterminated register block was NOT rejected"

    def test_malformed_pin_line_two_separators_is_rejected(self):
        pins, errors = parse_register(_SYN_REGISTER_MALFORMED)
        assert pins == [], pins
        assert any("malformed pin line" in e and "more than one" in e for e in errors), errors

    def test_malformed_pin_line_non_integer_line_number_is_rejected(self):
        pins, errors = parse_register(_SYN_REGISTER_BAD_LINE_NUM)
        assert pins == [], pins
        assert any("integer" in e for e in errors), errors

    def test_malformed_pin_line_zero_line_number_is_rejected(self):
        pins, errors = parse_register(_SYN_REGISTER_ZERO_LINE)
        assert pins == [], pins
        assert any("1-based" in e for e in errors), errors

    def test_malformed_pin_line_empty_anchor_is_rejected(self):
        # 'path:2 ::' carries a separator missing its trailing space —
        # never silently reinterpreted as an existence pin
        pins, errors = parse_register(_SYN_REGISTER_EMPTY_ANCHOR)
        assert pins == [], pins
        assert any("malformed pin line" in e for e in errors), errors

    def test_malformed_pin_line_wrong_separator_spacing_is_rejected(self):
        # 'path:2:: anchor' carries a separator missing its leading space
        pins, errors = parse_register(_SYN_REGISTER_WRONG_SEP)
        assert pins == [], pins
        assert any("malformed pin line" in e for e in errors), errors

    # -- the five deliberately bogus pins the resolver must REJECT ------

    def test_bogus_nonexistent_path_is_rejected(self):
        bogus = Pin(kind="exists", path="docs/example/never-existed.md")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "a non-existent path was NOT rejected"
        assert any("missing file" in p and bogus.path in p for p in problems), problems

    def test_bogus_dotdot_path_is_rejected(self):
        bogus = Pin(kind="exists", path="docs/example/../../../etc/passwd")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "a '..' path was NOT rejected"
        assert any("invalid path" in p and "contains '..'" in p for p in problems), problems

    def test_bogus_absolute_path_is_rejected(self):
        bogus = Pin(kind="exists", path="/etc/passwd")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "an absolute path was NOT rejected"
        assert any("invalid path" in p and "absolute path" in p for p in problems), problems

    def test_bogus_line_beyond_eof_is_rejected(self):
        bogus = Pin(kind="line", path="docs/example/beta.txt", line=99, needle="beta sole line")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "a line beyond EOF was NOT rejected"
        assert any("beyond EOF" in p and bogus.path in p for p in problems), problems

    def test_bogus_anchor_not_on_that_line_is_rejected(self):
        bogus = Pin(kind="line", path="docs/example/beta.txt", line=1, needle="absent anchor")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "an anchor that is not on the pinned line was NOT rejected"
        assert any("anchor not on that line" in p for p in problems), problems

    def test_bogus_token_not_in_file_is_rejected(self):
        bogus = Pin(kind="token", path="docs/example/beta.txt", needle="no such token anywhere")
        problems = resolve_pins([bogus], files=_SYN_FILES)
        assert problems, "an absent token was NOT rejected"
        assert any("not found in file" in p for p in problems), problems

    def test_clean_synthetic_fixture_resolves_green(self):
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == []
        assert resolve_pins(pins, files=_SYN_FILES) == []


# ---------------------------------------------------------------------------
# Layer 1 — in-memory mutation legs on the synthetic fixture (always run)
# ---------------------------------------------------------------------------


class TestResolverMutationLegs:
    """Perturb ONE pin of an IN-MEMORY copy of the synthetic register and
    prove the checker REDs (legs MS1..MS3), with the unperturbed fixture
    as the non-vacuity control (MS4).  No bytes are written anywhere."""

    @staticmethod
    def _syn_pins() -> list[Pin]:
        pins, errors = parse_register(_SYN_REGISTER_CLEAN)
        assert errors == []
        return pins

    @staticmethod
    def _line_pin(pins: Sequence[Pin]) -> Pin:
        for pin in pins:
            if pin.kind == "line":
                return pin
        pytest.fail("synthetic fixture has no line pin to mutate")

    def test_MS1_line_shifted_beyond_eof_reds(self):
        pins = self._syn_pins()
        target = self._line_pin(pins)
        file_lines = len(_SYN_FILES[target.path].splitlines())
        mutated = [replace(p, line=file_lines + 1) if p == target else p for p in pins]
        problems = resolve_pins(mutated, files=_SYN_FILES)
        assert problems, "a line shifted beyond EOF was NOT caught"
        assert any(target.path in p and "beyond EOF" in p for p in problems), problems

    def test_MS2_anchor_altered_reds(self):
        pins = self._syn_pins()
        target = self._line_pin(pins)
        assert target.needle is not None
        mutated = [
            replace(p, needle=p.needle + " [MUTATED]") if p == target else p for p in pins
        ]
        problems = resolve_pins(mutated, files=_SYN_FILES)
        assert problems, "an altered anchor was NOT caught"
        assert any(target.path in p and "anchor not on that line" in p for p in problems), problems

    def test_MS3_path_renamed_to_missing_file_reds(self):
        pins = self._syn_pins()
        target = self._line_pin(pins)
        missing = target.path + ".mutated-missing"
        mutated = [replace(p, path=missing) if p == target else p for p in pins]
        problems = resolve_pins(mutated, files=_SYN_FILES)
        assert problems, "a renamed path was NOT caught"
        assert any("missing file" in p and missing in p for p in problems), problems

    def test_MS4_unperturbed_fixture_is_green_control(self):
        assert resolve_pins(self._syn_pins(), files=_SYN_FILES) == []


# ---------------------------------------------------------------------------
# Layer 2 — the guideline's REAL register
# ---------------------------------------------------------------------------


class TestGuidelinePinRegister:
    """The real register: present, clean, non-empty, and resolving."""

    def test_guideline_is_present_with_a_parseable_register(self):
        # _load_register fails with "guideline absent: ..." when module
        # A's guideline is not in this tree, and with the parse errors
        # when the register block itself is malformed.
        assert len(_load_register()) > 0

    def test_register_holds_at_least_the_pin_floor(self):
        pins = _load_register()
        assert len(pins) >= MIN_PINS, (
            f"{GUIDELINE_REL} ships only {len(pins)} real pins "
            f"(floor {MIN_PINS}); an empty/truncated register must FAIL, "
            "never pass vacuously"
        )

    def test_register_holds_exactly_the_expected_pin_count(self):
        # The floor alone cannot see a deletion above it: at a 30-pin
        # floor, 29 of 59 shipped pins could be deleted and the suite
        # stays GREEN (reviewer item E).  The EXACT-count control closes
        # that hole — DELETING any pin REDs and ADDING any pin REDs.
        pins = _load_register()
        assert len(pins) == EXPECTED_PIN_COUNT, (
            f"{GUIDELINE_REL} ships {len(pins)} pins; the register's "
            f"shipped count is EXACTLY {EXPECTED_PIN_COUNT}.  A deleted pin "
            "rots the fence silently; an added pin is an unpinned claim. "
            "If the count legitimately changed, change EXPECTED_PIN_COUNT "
            "WITH the register in the same change — never loosen it "
            "silently."
        )

    def test_every_register_pin_resolves_against_the_tree(self):
        pins = _load_register()
        problems = resolve_pins(pins)
        assert problems == [], (
            f"{len(problems)} of {len(pins)} pinned locations stopped "
            f"resolving:\n" + "\n".join(problems)
        )


# ---------------------------------------------------------------------------
# Layer 2 — mutation legs on the REAL register (in-memory perturbations)
# ---------------------------------------------------------------------------


def _real_line_pin(pins: Sequence[Pin]) -> Pin:
    for pin in pins:
        if pin.kind == "line":
            return pin
    pytest.fail("the real register has no line pin to mutate")


class TestRegisterMutationLegs:
    """Perturb ONE pin of an IN-MEMORY copy of the REAL register and prove
    the checker REDs against the real tree (M1..M3), with the unperturbed
    register as the non-vacuity control (M4).  No repo bytes are touched."""

    def test_M1_line_pin_shifted_beyond_eof_reds(self):
        pins = _load_register()
        target = _real_line_pin(pins)
        assert target.line is not None
        file_lines = len((REPO_ROOT / target.path).read_text(encoding="utf-8").splitlines())
        mutated = [replace(p, line=file_lines + 1) if p == target else p for p in pins]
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
        """Reviewer item E, delete-any-pin leg: EVERY shipped pin is
        load-bearing.

        Remove each pin of the register IN MEMORY, one at a time, and
        prove the exact-count control reports the register broken —
        no pin in the register may be deletable without the suite going
        RED.  ``proven_red`` is the ledger of which pin each iteration
        proved RED; the closing assertion pins the ledger to the FULL
        register, so a register that grew without this leg covering the
        newcomer fails here.  The ADD direction of the same control —
        a SURPLUS / unexpected pin, not a deleted one — is proven once
        at the end.  No repo bytes are touched: every deletion is an
        in-memory copy.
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
                f"the floor control GREEN (floor {MIN_PINS}) — floor and "
                "exact-count constants have drifted apart"
            )
            proven_red.append(dropped.label())
        assert len(proven_red) == len(pins), (
            f"the delete-any-pin leg proved only {len(proven_red)} of "
            f"{len(pins)} register pins RED:\n" + "\n".join(proven_red)
        )
        # ADD direction of the exact-count control (reviewer item E):
        # appending ONE synthetic SURPLUS pin must break the same
        # predicate — the control counts, it does not merely floor.
        appended = list(pins) + [
            replace(pins[0], path=pins[0].path + ".in-memory-appended-only")
        ]
        assert len(appended) != EXPECTED_PIN_COUNT, (
            "appending a SURPLUS / unexpected pin did NOT break the "
            "exact-count control — an added pin is a surplus claim the "
            "register does not ship, and it must break the control "
            "exactly as a deleted pin does "
            f"(register {len(pins)} pins, appended {len(appended)})"
        )


    def test_M6_a_full_line_pin_outside_the_register_block_is_an_error(self):
        """The stray-pin assertion (Ari: "carried as an open risk is not
        carried — it is lost").

        BEFORE this assertion existed, a pin line placed OUTSIDE the
        register block was silently IGNORED: :func:`parse_register` reads
        only the lines between the two markers, so a stray pin was neither
        counted (the 66-pin exact-count and floor controls never saw it)
        nor resolved (the resolver never saw it), and the suite stayed
        GREEN.  The delimiters are load-bearing — a pin outside them is a
        pin the control does not carry.

        A line outside the block is a STRAY PIN only when its ENTIRE
        stripped content parses cleanly under the SAME grammar the block
        parser uses.  The guideline's prose carries ~86 ``file:line`` cites
        embedded in sentences; an embedded cite is NOT a full-line match
        and MUST NOT trip this.  Proves both ways in-suite: the real
        guideline yields no stray pin; a planted full-line stray pin (in
        memory, one of each form) is detected and named; an embedded prose
        cite is not.
        """
        text = GUIDELINE_PATH.read_text(encoding="utf-8")
        strays = stray_pin_lines(text)
        assert strays == [], (
            "FULL-LINE pin(s) OUTSIDE the register block — a stray pin is "
            "neither counted nor resolved, so the suite was GREEN while the "
            "control did not carry it; move the line inside the block or "
            "delete it:\n"
            + "\n".join(f"  line {n} ({kind}): {raw!r}" for n, kind, raw in strays)
        )

        # BOTH ways, in memory (no repo bytes touched):
        planted = (
            "scripts/maintenance/disk_sweep_fence.sh:1616 :: exit 3",  # line-pin form
            ".agents/tester/PACKS.md :: `disk_sweep_fence_unit_test`",  # token form
            "tests/unit/test_disk_sweep_fence.py",  # bare-path existence form
        )
        assert text.count(_END) == 1
        after_block = text.replace(_END, _END + "\n" + "\n".join(planted), 1)
        detected = stray_pin_lines(after_block)
        found = {raw.strip() for _, _, raw in detected}
        assert set(planted) <= found, (
            "a planted FULL-LINE stray pin outside the block was NOT detected "
            f"— the assertion is decorative; found={sorted(found)}"
        )
        end_line = text[: text.index(_END)].count("\n") + 1
        assert {end_line + 1, end_line + 2, end_line + 3} <= {n for n, _, _ in detected}, (
            "the planted stray pins were not NAMED with their line numbers: "
            f"{[n for n, _, _ in detected]}"
        )

        # an EMBEDDED prose cite is NOT a full-line pin and must not trip it
        prose = (
            "See `scripts/maintenance/disk_sweep_fence.sh:1616` for the exit map; "
            "the wrapper's run_disk_inflight_detector.sh:196 prints the token, and "
            "the receipt counter (disk_sweep_fence.sh:1423) counts per candidate."
        )
        # ...nor a wrapped sentence fragment that lands alone on a line
        for fragment in ("reordered.", "  suite.", "  probe.", "lane-disk-sweep.md`", "(pointer only)"):
            assert stray_pin_lines(text.replace(_END, _END + "\n" + fragment, 1)) == [], (
                f"a wrapped prose fragment {fragment!r} tripped the stray-pin assertion"
            )
        assert stray_pin_lines(text.replace(_END, _END + "\n" + prose, 1)) == [], (
            "an embedded prose cite tripped the stray-pin assertion — the "
            "full-line boundary is wrong"
        )
