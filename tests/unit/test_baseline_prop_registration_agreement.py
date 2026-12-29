"""AGREEMENT between the CANONICAL registration rationale and its consumers.

WHY THIS FILE EXISTS
--------------------
The shared helper ``tests/unit/_prompt_artifact_baseline_prop.py`` is loaded
BY FILE PATH from SEVEN consumer files.  Most of those consumers carried a
FALSE rationale for the ``sys.modules`` registration: they claimed the
registration was load-bearing for THIS HELPER (it declares ``@dataclass``
classes under ``from __future__ import annotations``, so without the
registration ``exec_module`` raises ``AttributeError``).  Both halves of that
claim are FALSE for this helper — it declares no
``from __future__ import annotations``, and MEASURED (2026-12-29) it loads and
behaves identically WITHOUT the registration.  A copy of a false claim is a
copy of a false claim: it spread, and every copy made the next copy look
sourced.

THE AGREEMENT PINNED HERE
--------------------------
1. STATED ONCE — the rationale lives in ONE place: the delimited block in the
   helper's module docstring whose FIRST line is the canonical marker.  A copy
   pasted anywhere else fails this file.
2. EVERY CONSUMER POINTS — every site that loads the helper by file path
   carries the EXACT pointer text (whitespace-normalised, so a consumer may
   re-wrap it) and restates nothing.
3. NO SITE CONTRADICTS — no consumer's claim text may contain ``AttributeError``
   or ``from __future__``; for THIS helper both are false.

FENCES
------
* STDLIB + pytest only.  No ``import daemon...`` (no langchain), no DB, no
  network.  The helper is READ FROM DISK as TEXT — never imported, never
  executed — so this file cannot be the thing it audits.
* The scanner takes a ROOT parameter, so the non-tautology proofs MUTATE A
  TEMP COPY of the tree and scan the copy.  The real tree is never mutated and
  no mutation is ever committed.
* MERGE ORDER 4 — this file checks modules 1-3 (canonical, consumers, pack).
  Until the canonical block lands, the tree-level legs FAIL LOUDLY, naming the
  merge gap.  They are never weakened into a silent skip: a skip is how a
  missing contract hides.

HOW THE MARKER IS COUNTED (read this before "fixing" the census)
-----------------------------------------------------------------
The canonical marker identifies a BLOCK: a line whose content is exactly the
marker, opening a delimited block.  It is NOT a bare substring — every
consumer's pointer text necessarily NAMES the marker inline, so a substring
census would count the pointer text as a second statement of the rationale and
could never be satisfied.  A marker line that sits inside a POINTER statement
is a MENTION of the canonical block, not a second statement of it; the census
classifies it that way (the paragraph around the marker line carries the
pointer marker).

The census walks the SOURCE tree: everything except ``.git/`` (VCS internals)
and ``.agents/`` (agent scratch, planning and evidence — a block quoted in a
planning note is documentation, not a competing source of truth) and the
usual build/virtualenv/cache noise.  ``.pytest-scratch/`` is skipped too:
the repo's root conftest pins the pytest basetemp INSIDE the worktree, so a
previous run's temp copies of the consumers would otherwise be scanned as if
they were the tree.

TWO INTERPRETATIONS, STATED (read them before "fixing" the scanner)
--------------------------------------------------------------------
1. A COMMENT BLOCK IS ATOMIC.  The brief defines the claim text as "every
   COMMENT token in that file whose text mentions the helper".  Taken literally
   per TOKEN, a pointer written as a re-wrapped ``#`` comment block could never
   be CONTAINED in the claim text: only the single line that happens to name
   the helper would be in scope, so the other lines of the pointer — and the
   false tokens beside them — would fall outside it.  This scanner therefore
   treats a CONTIGUOUS run of comment lines as ONE unit: the block is in scope
   when any of its lines mentions the helper.  (MEASURED 2026-12-29: with the
   per-token reading, the pack's own fence comment — four lines, one of them
   naming the helper — was reported as "pointer-missing" while carrying the
   pointer in full.)
2. THE SITE IS "THE FUNCTION THAT LOADS THE HELPER".  The brief describes the
   discovery as "a call to ``spec_from_file_location`` whose first argument is
   a string constant ending in ``_prompt_artifact_baseline_prop.py``".  No
   site in the tree matches that literally — the first argument of that call
   is the MODULE NAME ("_prompt_artifact_baseline_prop"), never a path.  The
   scanner therefore resolves what the rule MEANS: a function that calls
   ``spec_from_file_location`` AND whose code points at the helper file (the
   path literal in the function, or a module-level constant the function
   uses).  The daemon-module loaders — ``_prompt_artifacts_module()`` and
   ``_scanner_module()`` in the aegis family — load a DIFFERENT module and
   are NOT sites; they are never flagged.
"""

import ast
import io
import os
import re
import shutil
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import pytest

# ---------------------------------------------------------------------------
# CONSTANTS
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The helper this file audits: the ONE canonical home of the rationale.
HELPER_RELPATH = "tests/unit/_prompt_artifact_baseline_prop.py"
HELPER_BASENAME = "_prompt_artifact_baseline_prop.py"

#: The canonical marker: the FIRST LINE of the delimited block that carries the
#: ONE canonical statement of the registration rationale.
#:
#: It is assembled from two halves ON PURPOSE.  This file is itself part of
#: the tree the census walks; a file that carried the marker as a standalone
#: line would make rule 1 ("stated exactly once") unfalsifiable by
#: construction — the auditor would always be a second statement.
MARKER = "REGISTRATION-RATIONALE" + "-CANONICAL"

#: The first words of the pointer every consumer carries.
POINTER_MARKER = "REGISTRATION-RATIONALE" + "-POINTER"

#: The EXACT pointer text every consumer must carry.  The comparison is done
#: on whitespace-normalised text, so a consumer may re-wrap it freely.
POINTER_TEXT = (
    "REGISTRATION-RATIONALE-POINTER: the true reason for registering THIS helper "
    "in sys.modules is stated ONCE, in tests/unit/_prompt_artifact_baseline_prop.py "
    "(the REGISTRATION-RATIONALE-CANONICAL block in that file's module docstring). "
    "Do not restate it here: a copy is how the false version spread."
)

#: The two FALSE claims about the HELPER, and the reason each one is rejected.
#: Both are false: this helper declares no ``from __future__ import
#: annotations`` (so its dataclass field annotations are runtime objects,
#: never PEP-563 strings) and MEASURED (2026-12-29) it loads and behaves
#: identically WITHOUT the registration.
FALSE_CLAIMS = (
    ("AttributeError", "false-claim-attributeerror"),
    ("from __future__", "false-claim-future-annotations"),
)

#: The consumers that MUST be discovered by the scanner.  This is a COVERAGE
#: set, not a count: a new consumer does not break it, but a consumer that
#: stops being discovered does.
KNOWN_CONSUMER_FILES = (
    "test/packs/sonic_agent_defs_checks.py",
    "tests/unit/agents/test_aegis_security_family.py",
    "tests/unit/agents/test_ba_agent.py",
    "tests/unit/agents/test_futurer_agent.py",
    "tests/unit/test_anomaly_report_duty_prompts.py",
    "tests/unit/test_ari_tools_note_budget.py",
    "tests/unit/test_stage_tree_lifecycle_docs.py",
)

#: The two consumers that used to be SILENT (no rationale at all, not even a
#: false one).  They must now carry the pointer like every other consumer.
PREVIOUSLY_SILENT_CONSUMERS = (
    "tests/unit/test_ari_tools_note_budget.py",
    "tests/unit/test_stage_tree_lifecycle_docs.py",
)

#: Directories that are NOT part of the source tree the census walks.
#:
#: ``.pytest-scratch`` matters: the repo's root conftest pins the pytest
#: basetemp INSIDE the worktree, so a previous run's temp copies of the
#: consumer files would otherwise be scanned as if they were the tree.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".agents",
        ".pytest-scratch",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".cache",
        "dist",
        "build",
        "backup",
        "test-results",
        ".smoke",
        ".slim",
        ".kilo",
    }
)

#: Files larger than this are not read (build artefacts, binaries).
MAX_FILE_BYTES = 4 * 1024 * 1024

#: A line whose content is EXACTLY the marker opens a canonical block.
_MARKER_LINE_RE = re.compile(
    r"^[ \t]*" + re.escape(MARKER) + r"[ \t]*$", re.MULTILINE
)

#: The marker as bytes — the census searches bytes and decodes only on a hit.
_MARKER_BYTES = MARKER.encode("utf-8")


# ---------------------------------------------------------------------------
# PURE HELPERS
# ---------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Collapse every whitespace run to a single space (the comparison form)."""
    return re.sub(r"\s+", " ", text).strip()


def _standalone_marker(text: str) -> bool:
    """Does this text carry the marker as a STANDALONE line?"""
    return bool(_MARKER_LINE_RE.search(text))


def _paragraph(lines: list[str], index: int) -> str:
    """The contiguous run of non-blank lines around ``lines[index]``."""
    start = index
    while start > 0 and lines[start - 1].strip():
        start -= 1
    end = index
    while end + 1 < len(lines) and lines[end + 1].strip():
        end += 1
    return "\n".join(lines[start:end + 1])


# ---------------------------------------------------------------------------
# SCANNER DATA
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Site:
    """One helper-registration site: a function that loads the helper."""

    relpath: str
    func: str
    lineno: int
    claim_text: str


@dataclass(frozen=True)
class CanonicalBlock:
    """One canonical statement of the rationale (a marker line + its block)."""

    relpath: str
    lineno: int
    end_lineno: int
    text: str
    body: str


@dataclass(frozen=True)
class TreeScan:
    """Everything the census learned about one tree."""

    root: str
    canonical_blocks: tuple[CanonicalBlock, ...]
    sites: tuple[Site, ...]


@dataclass(frozen=True)
class ClaimVerdict:
    """The decision on ONE claim text."""

    ok: bool
    reasons: tuple[str, ...]

    def describe(self) -> str:
        return "OK" if self.ok else ", ".join(self.reasons)


# ---------------------------------------------------------------------------
# THE DECISION (PURE — no I/O, no tree)
# ---------------------------------------------------------------------------


def evaluate_claim(claim_text: str, canonical_body: str) -> ClaimVerdict:
    """Decide whether ONE claim text satisfies the agreement.  PURE.

    ``claim_text``     the site's function docstring, plus the file's
                       helper-mentioning comments, plus the comments inside the
                       function's own line span.
    ``canonical_body`` the canonical block's body (the marker line EXCLUDED);
                       empty when no canonical block has landed yet.
    """
    reasons: list[str] = []
    normalized = normalize(claim_text)
    if normalize(POINTER_TEXT) not in normalized:
        reasons.append("pointer-missing")
    body = normalize(canonical_body)
    if body and body in normalized:
        reasons.append("duplicate-canonical-restatement")
    if _standalone_marker(claim_text):
        reasons.append("duplicate-canonical-block")
    for token, reason in FALSE_CLAIMS:
        if token in claim_text:
            reasons.append(reason)
    return ClaimVerdict(ok=not reasons, reasons=tuple(reasons))


def failing_sites(
    scan: TreeScan, canonical_body: str
) -> list[tuple[Site, ClaimVerdict]]:
    """Every discovered site whose claim text breaks the agreement."""
    out: list[tuple[Site, ClaimVerdict]] = []
    for site in scan.sites:
        verdict = evaluate_claim(site.claim_text, canonical_body)
        if not verdict.ok:
            out.append((site, verdict))
    return out


# ---------------------------------------------------------------------------
# SCANNER (I/O — reads a tree, never writes one)
# ---------------------------------------------------------------------------


def _read_bytes(path: Path) -> Optional[bytes]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _decode(data: bytes) -> Optional[str]:
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _read_text(path: Path) -> Optional[str]:
    data = _read_bytes(path)
    return None if data is None else _decode(data)


def _iter_tree_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def _docstring_ranges(tree: ast.AST) -> list[tuple[int, int]]:
    """The (start, end) line span of every docstring in the module."""
    ranges: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            continue
        body = getattr(node, "body", None)
        if not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            ranges.append((first.value.lineno, first.value.end_lineno or first.value.lineno))
    return ranges


def _docstring_constant_ids(tree: ast.AST) -> set[int]:
    """The ids of the Constant nodes that are docstrings (prose, not code)."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            continue
        body = getattr(node, "body", None)
        if not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            ids.add(id(first.value))
    return ids


def _module_const_strings(tree: ast.Module) -> dict[str, frozenset[str]]:
    """Module-level NAME -> the string constants its value expression holds."""
    out: dict[str, frozenset[str]] = {}
    for node in tree.body:
        target: Optional[ast.expr] = None
        value: Optional[ast.expr] = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign):
            target, value = node.target, node.value
        if target is None or value is None or not isinstance(target, ast.Name):
            continue
        strings = frozenset(
            n.value
            for n in ast.walk(value)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        )
        if strings:
            out[target.id] = strings
    return out


def _comment_tokens(text: str) -> list[tuple[int, str]]:
    """Every COMMENT token in the file, as (lineno, text)."""
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        return [
            (tok.start[0], tok.string) for tok in tokens if tok.type == tokenize.COMMENT
        ]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []


def _is_spec_from_file_location(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "spec_from_file_location"


def _references_helper_path(
    node: ast.AST, const_strings: dict[str, frozenset[str]], prose_ids: set[int]
) -> bool:
    """Does this function's CODE point at the helper file?

    Prose (a docstring that merely NAMES the helper) is NOT a path reference:
    the path has to appear in the code that loads it — either as a literal in
    the function, or through a module-level constant the function uses.
    """
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if id(child) in prose_ids:
                continue
            if child.value.endswith(HELPER_BASENAME):
                return True
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            for value in const_strings.get(child.id, frozenset()):
                if value.endswith(HELPER_BASENAME):
                    return True
    return False


def _comment_blocks(comments: list[tuple[int, str]]) -> list[list[tuple[int, str]]]:
    """Group comment tokens into CONTIGUOUS blocks.

    A multi-line ``#`` comment is ONE statement, but tokenize hands it back as
    one COMMENT token per line.  The claim text therefore treats a contiguous
    run of comment lines as one unit: a block is included when ANY of its
    lines mentions the helper.  Without this, a pointer written as a re-wrapped
    comment block could never be CONTAINED in the claim text (only the single
    line that happens to name the helper would be), and rule 2 would be
    unsatisfiable for every consumer that points from a comment.
    """
    blocks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    previous_line: Optional[int] = None
    for lineno, text in comments:
        if previous_line is not None and lineno == previous_line + 1:
            current.append((lineno, text))
        else:
            if current:
                blocks.append(current)
            current = [(lineno, text)]
        previous_line = lineno
    if current:
        blocks.append(current)
    return blocks


def _comment_prose(text: str) -> str:
    """A comment token as prose: the ``#`` markers are not part of the claim.

    Without this the claim text would read "… THIS helper # in sys.modules …"
    and a pointer written as a comment block could never be CONTAINED in it.
    """
    return re.sub(r"^#+\s*", "", text)


def _claim_text(func: ast.AST, comments: list[tuple[int, str]]) -> str:
    """The claim text of one site (the brief's definition, comment blocks atomic)."""
    parts: list[str] = []
    doc = ast.get_docstring(func, clean=False)  # type: ignore[arg-type]
    if doc:
        parts.append(doc)
    for block in _comment_blocks(comments):
        if any(HELPER_BASENAME in text for _lineno, text in block):
            parts.extend(_comment_prose(text) for _lineno, text in block)
    end_lineno = getattr(func, "end_lineno", None) or 0
    for lineno, text in comments:
        if func.lineno <= lineno <= end_lineno:
            parts.append(_comment_prose(text))
    return "\n".join(parts)


def _canonical_blocks_in_text(
    relpath: str, text: str, doc_ranges: list[tuple[int, int]]
) -> list[CanonicalBlock]:
    """Every canonical block in one file."""
    lines = text.splitlines()
    out: list[CanonicalBlock] = []
    for index, line in enumerate(lines):
        if line.strip() != MARKER:
            continue
        # A marker line inside a POINTER statement MENTIONS the canonical
        # block; it does not state the rationale a second time.
        if POINTER_MARKER in _paragraph(lines, index):
            continue
        end = len(lines)
        for start, stop in doc_ranges:
            if start <= index + 1 <= stop:
                end = stop
                break
        out.append(
            CanonicalBlock(
                relpath=relpath,
                lineno=index + 1,
                end_lineno=end,
                text="\n".join(lines[index:end]),
                body="\n".join(lines[index + 1:end]),
            )
        )
    return out


def _sites_in_text(relpath: str, text: str) -> list[Site]:
    """Every helper-registration site in one Python file."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    const_strings = _module_const_strings(tree)
    prose_ids = _docstring_constant_ids(tree)
    comments = _comment_tokens(text)
    sites: list[Site] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = [
            call
            for call in ast.walk(node)
            if isinstance(call, ast.Call) and _is_spec_from_file_location(call.func)
        ]
        if not calls:
            continue
        if not _references_helper_path(node, const_strings, prose_ids):
            continue
        sites.append(
            Site(
                relpath=relpath,
                func=node.name,
                lineno=node.lineno,
                claim_text=_claim_text(node, comments),
            )
        )
    return sites


def scan_tree(root: Path) -> TreeScan:
    """Scan one tree for canonical blocks and helper-registration sites.

    The census reads every text file in the tree but DECODES only the files
    that can carry the marker (a byte-level search first): the tree is ~170 MB
    of text and the repo enforces a 30 s per-test timeout.
    """
    blocks: list[CanonicalBlock] = []
    sites: list[Site] = []
    for path in _iter_tree_files(root):
        data = _read_bytes(path)
        if data is None:
            continue
        rel = path.relative_to(root).as_posix()
        if _MARKER_BYTES in data:
            text = _decode(data)
            if text is None:
                continue
            doc_ranges: list[tuple[int, int]] = []
            if path.suffix == ".py":
                try:
                    doc_ranges = _docstring_ranges(ast.parse(text))
                except SyntaxError:
                    doc_ranges = []
            blocks.extend(_canonical_blocks_in_text(rel, text, doc_ranges))
        if path.suffix == ".py" and b"spec_from_file_location" in data:
            text = _decode(data)
            if text is None:
                continue
            sites.extend(_sites_in_text(rel, text))
    return TreeScan(
        root=str(root),
        canonical_blocks=tuple(blocks),
        sites=tuple(sites),
    )


# The repository scan is the expensive one (~10 s): cache it per root.  Temp
# copies are scanned directly — never cached — so a mutated copy is never
# served from a stale entry.
_SCAN_CACHE: dict[str, TreeScan] = {}


def scan_repo() -> TreeScan:
    """The scan of THIS tree (cached)."""
    key = str(REPO_ROOT)
    if key not in _SCAN_CACHE:
        _SCAN_CACHE[key] = scan_tree(REPO_ROOT)
    return _SCAN_CACHE[key]


def canonical_block_of(scan: TreeScan) -> CanonicalBlock:
    """The canonical block in the helper — or a LOUD merge-order failure."""
    blocks = [b for b in scan.canonical_blocks if b.relpath == HELPER_RELPATH]
    if not blocks:
        pytest.fail(
            "NO canonical registration-rationale block in "
            f"{HELPER_RELPATH} (marker line: {MARKER}).\n"
            "This file is merge order 4: module bpp-canonical (merge order 1) "
            "owns the canonical block and module bpp-consumers (merge order 3) "
            "owns the pointer in every consumer. Until they land, the "
            "agreement cannot be checked — and this failure is NOT weakened "
            "into a skip on purpose."
        )
    return blocks[0]


# ---------------------------------------------------------------------------
# THE MUTATION FIXTURES (the decision's RED evidence)
# ---------------------------------------------------------------------------

#: A SYNTHETIC canonical body, so the decision's mutation proof is runnable
#: (and falsifiable) in a tree where the real canonical block has not landed
#: yet.  It is deliberately NOT the real text: the real body is read from the
#: helper at test time and passed into the same decision.
SYNTHETIC_CANONICAL_BODY = (
    "The ONE canonical statement of the TRUE reason a consumer loads THIS\n"
    "helper by file path and registers it in ``sys.modules``.\n"
)

#: The OLD FALSE rationale — the text that spread across the consumers.
OLD_FALSE_CLAIM = (
    "Load the shared helper BY FILE PATH, REGISTERED in sys.modules. The helper "
    "declares @dataclass classes, and dataclass string-annotation resolution "
    "looks up sys.modules[cls.__module__]; without the registration exec_module "
    "raises AttributeError."
)


# ---------------------------------------------------------------------------
# RULE 1 — the rationale is stated ONCE
# ---------------------------------------------------------------------------


def test_canonical_rationale_is_stated_exactly_once() -> None:
    """EXACTLY ONE file in the tree states the rationale: the helper."""
    scan = scan_repo()
    blocks = scan.canonical_blocks
    assert len(blocks) == 1, (
        "the registration rationale must be stated EXACTLY ONCE in the tree; "
        f"found {len(blocks)} canonical block(s): "
        + ", ".join(f"{b.relpath}:{b.lineno}" for b in blocks)
        + " — a copy pasted elsewhere is how the false version spread"
    )
    assert blocks[0].relpath == HELPER_RELPATH, (
        f"the canonical block must live in {HELPER_RELPATH}, found it in "
        f"{blocks[0].relpath}:{blocks[0].lineno}"
    )


def test_canonical_block_lives_in_the_helper_module_docstring() -> None:
    """The canonical block is in the helper's MODULE DOCSTRING (the fence)."""
    helper = REPO_ROOT / HELPER_RELPATH
    text = _read_text(helper)
    assert text is not None, f"{HELPER_RELPATH} is not readable"
    tree = ast.parse(text)
    ranges = _docstring_ranges(tree)
    assert ranges, f"{HELPER_RELPATH} has no module docstring"
    module_doc = ranges[0]
    scan = scan_repo()
    block = canonical_block_of(scan)
    assert module_doc[0] <= block.lineno <= module_doc[1], (
        f"the canonical block ({HELPER_RELPATH}:{block.lineno}) must sit "
        f"INSIDE the module docstring (lines {module_doc[0]}-{module_doc[1]})"
    )


# ---------------------------------------------------------------------------
# RULE 2 — every consumer POINTS at the canonical block
# ---------------------------------------------------------------------------


def test_every_helper_registration_site_points_at_the_canonical() -> None:
    """Every site that loads the helper by file path carries the pointer."""
    scan = scan_repo()
    block = canonical_block_of(scan)
    failures = failing_sites(scan, block.body)
    assert not failures, (
        "every helper-registration site must POINT at the canonical block "
        "(exact pointer text, whitespace-normalised) and must not contradict "
        "the helper; offenders:\n"
        + "\n".join(
            f"  - {site.relpath}:{site.lineno} {site.func} -> {verdict.describe()}"
            for site, verdict in failures
        )
    )


def test_scanner_discovers_every_known_consumer() -> None:
    """The scanner must not lose a consumer (coverage, not a count pin)."""
    scan = scan_repo()
    found = {site.relpath for site in scan.sites}
    missing = [rel for rel in KNOWN_CONSUMER_FILES if rel not in found]
    assert not missing, (
        "the scanner no longer discovers these helper-registration "
        f"consumers: {missing} — a consumer that escapes the scan escapes "
        "the agreement"
    )


def test_previously_silent_consumers_now_carry_the_pointer() -> None:
    """The two SILENT consumers now carry the pointer like every other one."""
    scan = scan_repo()
    by_file: dict[str, list[Site]] = {}
    for site in scan.sites:
        by_file.setdefault(site.relpath, []).append(site)
    for rel in PREVIOUSLY_SILENT_CONSUMERS:
        assert rel in by_file, (
            f"{rel} is no longer discovered as a helper-registration site — "
            "the scanner lost it"
        )
        for site in by_file[rel]:
            assert normalize(POINTER_TEXT) in normalize(site.claim_text), (
                f"{rel}:{site.lineno} {site.func} carries no pointer to the "
                "canonical block (it used to be SILENT: no rationale at all)"
            )


# ---------------------------------------------------------------------------
# RULE 3 — no site contradicts the helper
# ---------------------------------------------------------------------------


def test_no_helper_registration_site_contradicts_the_helper() -> None:
    """No consumer may claim the two FALSE things about THIS helper."""
    scan = scan_repo()
    assert scan.sites, "the scanner found no helper-registration site at all"
    offenders: list[str] = []
    for site in scan.sites:
        for token, _reason in FALSE_CLAIMS:
            if token in site.claim_text:
                offenders.append(
                    f"  - {site.relpath}:{site.lineno} {site.func} claims "
                    f"{token!r} about the helper (FALSE: the helper declares no "
                    "`from __future__ import annotations`, and MEASURED "
                    "2026-12-29 it loads fine without the registration)"
                )
    assert not offenders, (
        "these sites contradict the helper:\n" + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# MUTATION PROOF — the decision can go RED
# ---------------------------------------------------------------------------


def test_claim_decision_accepts_the_real_pointer_block() -> None:
    """The real pointer block is ACCEPTED (the decision is not a blanket RED)."""
    claim = (
        "Load the shared helper BY FILE PATH, REGISTERED in sys.modules.\n"
        + POINTER_TEXT
    )
    verdict = evaluate_claim(claim, SYNTHETIC_CANONICAL_BODY)
    assert verdict.ok, f"the real pointer block must be accepted: {verdict.describe()}"


def test_claim_decision_rejects_the_old_false_claim() -> None:
    """RED (a): the OLD false claim, with no pointer, is REJECTED."""
    verdict = evaluate_claim(OLD_FALSE_CLAIM, SYNTHETIC_CANONICAL_BODY)
    assert not verdict.ok, "the old false claim must be rejected"
    assert "pointer-missing" in verdict.reasons, verdict.describe()
    assert "false-claim-attributeerror" in verdict.reasons, verdict.describe()


def test_claim_decision_rejects_a_canonical_copy() -> None:
    """RED (b): a block that RESTATES the canonical text is rejected as a copy."""
    copy = MARKER + "\n" + SYNTHETIC_CANONICAL_BODY
    verdict = evaluate_claim(copy, SYNTHETIC_CANONICAL_BODY)
    assert not verdict.ok, "a verbatim copy of the canonical text must be rejected"
    assert "duplicate-canonical-restatement" in verdict.reasons, verdict.describe()


def test_claim_decision_rejects_a_pointer_that_also_claims_attributeerror() -> None:
    """RED (c): a pointer PLUS the false ``AttributeError`` claim is rejected."""
    claim = POINTER_TEXT + (
        " Without the registration exec_module raises AttributeError."
    )
    verdict = evaluate_claim(claim, SYNTHETIC_CANONICAL_BODY)
    assert not verdict.ok, "a pointer carrying a false claim must be rejected"
    assert "false-claim-attributeerror" in verdict.reasons, verdict.describe()


def test_claim_decision_rejects_a_pointer_that_mentions_future_annotations() -> None:
    """RED (c'): a pointer PLUS the false ``from __future__`` claim is rejected."""
    claim = POINTER_TEXT + (
        " The helper declares @dataclass classes under `from __future__ import "
        "annotations`."
    )
    verdict = evaluate_claim(claim, SYNTHETIC_CANONICAL_BODY)
    assert not verdict.ok, "a pointer carrying a false claim must be rejected"
    assert "false-claim-future-annotations" in verdict.reasons, verdict.describe()


# ---------------------------------------------------------------------------
# NON-TAUTOLOGY — mutate a TEMP COPY of the tree, never the real one
# ---------------------------------------------------------------------------


def _copy_tree(tmp_path: Path) -> Path:
    """Copy the helper + every discovered consumer into a temp tree."""
    scan = scan_repo()
    relpaths = {HELPER_RELPATH}
    relpaths.update(site.relpath for site in scan.sites)
    dest = tmp_path / "tree"
    for rel in sorted(relpaths):
        src = REPO_ROOT / rel
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return dest


def _canonical_block_in_text(relpath: str, text: str) -> Optional[CanonicalBlock]:
    """The canonical block inside one file's text (or None)."""
    doc_ranges: list[tuple[int, int]] = []
    try:
        doc_ranges = _docstring_ranges(ast.parse(text))
    except SyntaxError:
        doc_ranges = []
    blocks = _canonical_blocks_in_text(relpath, text, doc_ranges)
    return blocks[0] if blocks else None


def _ensure_pointer(text: str) -> str:
    """Guarantee the text carries the pointer.

    In a merged tree the consumers already carry it and this is a no-op.  Where
    module bpp-consumers has not landed yet the pointer is added to the COPY,
    so the mutation proofs below are about the MUTATION and not about the
    merge order: the copy starts GREEN on the pointer, and the mutation is
    what turns it RED.
    """
    if normalize(POINTER_TEXT) in normalize(text):
        return text
    return text + "\n# " + POINTER_TEXT + "\n"


def _site_reasons(scan: TreeScan, canonical_body: str, relpath: str) -> set[str]:
    """Every reason any site in ``relpath`` fails with."""
    return {
        reason
        for site, verdict in failing_sites(scan, canonical_body)
        if site.relpath == relpath
        for reason in verdict.reasons
    }


def test_pointer_removal_in_a_temp_copy_is_detected(tmp_path: Path) -> None:
    """Remove a consumer's pointer in a COPY -> the copy goes RED."""
    dest = _copy_tree(tmp_path)
    target = dest / PREVIOUSLY_SILENT_CONSUMERS[0]
    text = _ensure_pointer(target.read_text(encoding="utf-8"))
    target.write_text(text, encoding="utf-8")

    helper_text = (dest / HELPER_RELPATH).read_text(encoding="utf-8")
    block = _canonical_block_in_text(HELPER_RELPATH, helper_text)
    body = block.body if block else ""
    before = _site_reasons(scan_tree(dest), body, PREVIOUSLY_SILENT_CONSUMERS[0])
    assert "pointer-missing" not in before, (
        "the copy must be GREEN on the pointer BEFORE the mutation, otherwise "
        f"the proof is vacuous: {sorted(before)}"
    )

    mutated = text.replace(POINTER_MARKER, "REGISTRATION-RATIONALE-NOT-A-POINTER")
    assert mutated != text, (
        "the mutation did not apply — the pointer text changed shape and the "
        "proof would be vacuous"
    )
    target.write_text(mutated, encoding="utf-8")

    after = _site_reasons(scan_tree(dest), body, PREVIOUSLY_SILENT_CONSUMERS[0])
    assert "pointer-missing" in after, (
        "removing the pointer from a consumer's copy must make that site FAIL "
        f"— the copy was not caught: {sorted(after)}"
    )


def test_false_claim_reinsertion_in_a_temp_copy_is_detected(tmp_path: Path) -> None:
    """Re-insert the OLD false claim in a COPY -> the copy goes RED."""
    dest = _copy_tree(tmp_path)
    target = dest / PREVIOUSLY_SILENT_CONSUMERS[1]
    text = _ensure_pointer(target.read_text(encoding="utf-8"))
    target.write_text(text, encoding="utf-8")

    helper_text = (dest / HELPER_RELPATH).read_text(encoding="utf-8")
    block = _canonical_block_in_text(HELPER_RELPATH, helper_text)
    body = block.body if block else ""
    before = _site_reasons(scan_tree(dest), body, PREVIOUSLY_SILENT_CONSUMERS[1])
    assert "false-claim-attributeerror" not in before, (
        "the copy must be GREEN on the false claims BEFORE the mutation, "
        f"otherwise the proof is vacuous: {sorted(before)}"
    )

    injected = (
        "\n# INJECTED OLD FALSE CLAIM: the helper "
        "tests/unit/_prompt_artifact_baseline_prop.py declares @dataclass "
        "classes under `from __future__ import annotations`, so without the "
        "registration exec_module raises AttributeError.\n"
    )
    target.write_text(text + injected, encoding="utf-8")

    after = _site_reasons(scan_tree(dest), body, PREVIOUSLY_SILENT_CONSUMERS[1])
    assert "false-claim-attributeerror" in after, (
        "re-inserting the old false claim must make that site FAIL — the copy "
        f"was not caught: {sorted(after)}"
    )
    assert "false-claim-future-annotations" in after, (
        "re-inserting the old false claim must make that site FAIL — the copy "
        f"was not caught: {sorted(after)}"
    )


def test_canonical_removal_in_a_temp_copy_is_detected(tmp_path: Path) -> None:
    """Remove the canonical block from the helper in a COPY -> the copy REDs."""
    dest = _copy_tree(tmp_path)
    helper = dest / HELPER_RELPATH
    text = helper.read_text(encoding="utf-8")
    block = _canonical_block_in_text(HELPER_RELPATH, text)
    assert block is not None, (
        "no canonical block to remove — module bpp-canonical (merge order 1) "
        "must land first"
    )
    lines = text.splitlines()
    start = block.lineno - 1
    end = block.end_lineno
    if end - 1 < len(lines) and lines[end - 1].strip() in {'"""', "'''"}:
        end -= 1  # keep the closing quote of the module docstring
    helper.write_text("\n".join(lines[:start] + lines[end:]) + "\n", encoding="utf-8")

    scan = scan_tree(dest)
    assert not scan.canonical_blocks, (
        "removing the canonical block must leave the census with NOTHING to "
        "check — rule 1 must go RED, not silently pass"
    )


def test_canonical_copy_elsewhere_in_a_temp_copy_is_detected(tmp_path: Path) -> None:
    """Paste the canonical block into a consumer in a COPY -> the census REDs."""
    dest = _copy_tree(tmp_path)
    helper_text = (dest / HELPER_RELPATH).read_text(encoding="utf-8")
    block = _canonical_block_in_text(HELPER_RELPATH, helper_text)
    assert block is not None, (
        "no canonical block to copy — module bpp-canonical (merge order 1) "
        "must land first"
    )
    pasted = block.text
    if pasted.rstrip().endswith('"""'):
        pasted = pasted.rstrip()[: -len('"""')].rstrip()  # the docstring closer
    target = dest / PREVIOUSLY_SILENT_CONSUMERS[0]
    target.write_text(
        target.read_text(encoding="utf-8") + "\n\n" + pasted + "\n",
        encoding="utf-8",
    )

    scan = scan_tree(dest)
    assert len(scan.canonical_blocks) == 2, (
        "a copy of the canonical block pasted into a consumer must make the "
        "census see TWO statements — rule 1 must go RED, not silently pass; "
        f"found {[b.relpath + ':' + str(b.lineno) for b in scan.canonical_blocks]}"
    )
