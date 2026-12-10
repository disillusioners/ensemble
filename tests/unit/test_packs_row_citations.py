"""Guards for the PACKS.md fence row's citations and the ari skill token cap.

Two regressions motivated this file:

1. The PACKS row cited a node id for a proof that node does not carry, and a
   later re-stamp from an older revision dropped a previous correction. The
   guard here re-derives the row's cited node names and asserts EVERY one of
   them exists in the ``--collect-only`` census of the file(s) the row names.
   The extraction is scoped to THE FENCE ROW ONLY - an unscoped grep over the
   whole ~1300-row table produces a false "missing" list hundreds long.

2. The ari skill's auto-load token budget existed only in prose (never as a
   constant in the tree) and had already drifted +3. A budget that exists only
   in prose cannot be breached loudly, so the cap is pinned here as a NAMED
   CONSTANT and the measured count is asserted against it.

The token count is measured with the HOUSE harness
(``tests/benchmarks/measure_tokens.py::count_text_tokens_o200k``) - not a
hand-rolled encoder. Importing that harness needs an explicit path shim
(``tests/benchmarks`` on ``sys.path``) because it is not an installed package;
the shim is applied and removed inside ``_load_token_harness()``.

Test 3 proves ONE of the row's claimed-RED citations actually goes RED under
its named mutation. It uses a SCRATCH COPY of the fence script (never the real
file) and drives the row's own test node with that copy - see
``test_packs_row_claimed_red_citation_goes_red_under_its_named_mutation``.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKS_MD = REPO_ROOT / ".agents" / "tester" / "PACKS.md"

#: The test files the fence row is allowed to cite node names from.
FENCE_TEST_FILE = REPO_ROOT / "tests" / "unit" / "test_disk_sweep_fence.py"
GRAMMAR_TEST_FILE = REPO_ROOT / "tests" / "unit" / "test_skill_dispatch_grammar.py"

#: THIS guard's own test file. Its registration row cites node names (this
#: file's three nodes), and a row whose citations are never checked is a row
#: nobody can trust - so the guard covers its own row too.
CITATIONS_TEST_FILE = REPO_ROOT / "tests" / "unit" / "test_packs_row_citations.py"

#: The auto-load budget for agents/ari/skills-template/resource-threshold-response.md
#: (o200k tokens, full file INCLUDING front-matter - the house harness basis).
#: The cap was prose-only until this constant: it was defined NOWHERE in the
#: tree, and the file had already drifted +3 (1170 -> 1173) against it.
#: A DELIBERATE SERIES OF MEASURED RAISES — never drift:
#:   1,200 calibrated on the v1.1.0 body (1,187 measured); STALE from
#:   2026-12-04 when v1.2.0 landed (the v1.2.2 head alone measures 3,830,
#:   so no body carrying the head can fit under 1,200);
#:   6,750 raised for the commissioned superset (6,648 measured);
#:   8,600 raised again after the Emperor's 2026-12-05 class rulings took
#:   the body to 8,482 (ten classes, janitor semantics, growth-rate budgets);
#:   9,300 raised for the ELEVENTH class (tmp-first-level-unattended, the
#:   Emperor's 2026-12-10 /tmp override). 8,600 could not stand: the base
#:   body already measured 8,596 (4 tokens of headroom) and the MANDATED
#:   table row alone is 180 tokens, so the cap raise is arithmetic, not a
#:   choice — 9,120 measured, ~2% headroom kept.
#: Each raise is deliberate and measured; the body was never shrunk to fit
#: the cap. The tight-headroom character is kept on purpose (~1-2%), so the
#: cap stays a tripwire rather than a rubber stamp.
ARI_SKILL_TOKEN_CAP = 9300
ARI_SKILL_FILE = (
    REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
)

_TEST_NAME_RE = re.compile(r"`(test_[A-Za-z0-9_]+)`")
_PY_PATH_RE = re.compile(r"`([A-Za-z0-9_./-]+\.py)`")


# ── helpers ──────────────────────────────────────────────────────────────────


def _registered_rows() -> list[str]:
    """The PACKS.md TABLE ROW(S) that register a CITATION-GUARDED pack.

    Scoped by CONTENT, not by line number: a table row (a line starting with
    ``|``) that names one of the guarded test files. The prose preamble above
    the table also names the file but cites no node names, so it is excluded on
    purpose.

    TWO files are guarded: the fence pack's own file and THIS guard's file.
    The guard's own registration row cites node names, and a row whose
    citations are never checked is a row nobody can trust - so the guard
    covers its own row too (self-coverage is the point: the guard must not
    depend on PACKS.md being right).
    """
    text = PACKS_MD.read_text()
    guarded = (FENCE_TEST_FILE, CITATIONS_TEST_FILE)
    rows = [
        line
        for line in text.splitlines()
        if line.startswith("|") and any(f.name in line for f in guarded)
    ]
    for f in guarded:
        assert any(f.name in r for r in rows), (
            "no PACKS.md table row names %s - its registration row is missing "
            "or renamed" % f.name
        )
    return rows


def _named_files(row: str) -> list[Path]:
    """The repo-relative test files a row names (backticked ``*.py`` paths)."""
    out: list[Path] = []
    for rel in _PY_PATH_RE.findall(row):
        p = REPO_ROOT / rel
        if p not in out:
            out.append(p)
    return out


def _clauses(row: str) -> list[str]:
    """Split a row into clauses on ``;`` and bold markers.

    Used for ATTRIBUTION: a clause that names a non-primary test file owns the
    node names cited inside it.
    """
    return [c for c in re.split(r"[;]|\*\*", row) if c.strip()]


def _cited_names(text: str) -> list[str]:
    """Every backtick-quoted ``test_*`` name cited in ``text`` (order kept)."""
    out: list[str] = []
    for name in _TEST_NAME_RE.findall(text):
        if name not in out:
            out.append(name)
    return out


def _census(files) -> dict[Path, set[str]]:
    """The ``--collect-only`` census of the given files: their node names.

    ONE pytest subprocess for ALL files (each startup costs ~5 s under the
    house conftest, so two calls would double the item time). Parses the node
    ids pytest prints, grouped by file. The parametrized suffix (``[param]``)
    is stripped so a cited function name matches its parametrized node ids.
    """
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            *[str(f) for f in files],
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    by_name: dict[str, set[str]] = {f.name: set() for f in files}
    out: dict[Path, set[str]] = {f: set() for f in files}
    for line in proc.stdout.splitlines():
        if "::" not in line:
            continue
        head, _, node = line.strip().rpartition("::")
        key = Path(head).name
        if key in by_name:
            by_name[key].add(node)
            by_name[key].add(node.split("[", 1)[0])
    for f in out:
        out[f] = by_name[f.name]
    missing = [str(f) for f, s in out.items() if not s]
    assert not missing, (
        "no node ids collected from %s (pytest rc=%s)\nstdout:\n%s\nstderr:\n%s"
        % (", ".join(missing), proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    )
    return out


def _load_token_harness():
    """Import the house token harness with an explicit path shim.

    ``tests/benchmarks/measure_tokens.py`` is not an installed package: it
    imports its sibling ``_harness_common`` by bare name, so its own
    directory must be on ``sys.path``. The shim is added for the import and
    removed again immediately afterwards.
    """
    harness_dir = REPO_ROOT / "tests" / "benchmarks"
    assert (harness_dir / "measure_tokens.py").is_file(), harness_dir
    spec = importlib.util.spec_from_file_location(
        "_packs_citations_measure_tokens", harness_dir / "measure_tokens.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(harness_dir))
    try:
        spec.loader.exec_module(module)
    finally:
        try:
            sys.path.remove(str(harness_dir))
        except ValueError:
            pass
    return module


# ── Test 1 ───────────────────────────────────────────────────────────────────


def test_packs_fence_row_cites_only_existing_nodes():
    """Every node name a CITATION-GUARDED PACKS row cites must EXIST in the census.

    Scoped to the guarded rows only. Reports the extracted count and asserts
    ``missing == 0`` with a message naming every missing node.
    """
    rows = _registered_rows()
    row = "\n".join(rows)

    named = _named_files(row)
    assert FENCE_TEST_FILE in named, (
        "the fence row does not name %s (named: %s)"
        % (FENCE_TEST_FILE, [str(p) for p in named])
    )
    for extra in named:
        assert extra.is_file(), "the fence row names a file that does not exist: %s" % extra

    censuses = _census(named)
    union: set[str] = set()
    for names in censuses.values():
        union |= names

    # per-file attribution: a clause that names a non-primary file owns the
    # node names cited inside it; every other clause belongs to the primary.
    primary = FENCE_TEST_FILE
    attributed: dict[str, Path] = {}
    for clause in _clauses(row):
        clause_files = [p for p in named if p.name in clause and p != primary]
        owner = clause_files[0] if clause_files else primary
        for name in _cited_names(clause):
            attributed.setdefault(name, owner)

    cited = _cited_names(row)
    assert cited, (
        "the fence row cites NO node names - the extraction is broken "
        "(scoping regression), so this guard would be vacuous"
    )

    missing = sorted(n for n in cited if n not in union)
    assert not missing, (
        "the PACKS fence row cites %d node names; %d of them do not exist in "
        "the collect-only census of %s: %s"
        % (
            len(cited),
            len(missing),
            ", ".join(sorted(p.name for p in named)),
            ", ".join(missing),
        )
    )

    # per-attribution: a name attributed to a file must exist in THAT file's
    # census (not merely somewhere in the union).
    wrong_file = sorted(
        "%s (attributed to %s, found in %s)"
        % (
            name,
            attributed[name].name,
            ", ".join(sorted(p.name for p in censuses if name in censuses[p])),
        )
        for name in cited
        if attributed.get(name) is not None
        and name not in censuses[attributed[name]]
    )
    assert not wrong_file, (
        "the PACKS fence row attributes these node names to a file whose census "
        "does not contain them: %s" % "; ".join(wrong_file)
    )


# ── Test 2 ───────────────────────────────────────────────────────────────────


def test_ari_skill_token_count_within_named_cap():
    """The ari skill's measured o200k token count must be within the CAP.

    The cap is a NAMED CONSTANT (ARI_SKILL_TOKEN_CAP) because the budget used
    to exist only in prose - a prose-only budget cannot be breached loudly.
    """
    harness = _load_token_harness()
    text = ARI_SKILL_FILE.read_text()
    measured = harness.count_text_tokens_o200k(text)
    assert measured <= ARI_SKILL_TOKEN_CAP, (
        "the ari skill %s measures %d o200k tokens, over the named cap %d "
        "(headroom %d). Shrink the skill or raise ARI_SKILL_TOKEN_CAP "
        "deliberately - a cap that exists only in prose cannot be breached "
        "loudly." % (ARI_SKILL_FILE.name, measured, ARI_SKILL_TOKEN_CAP,
                     ARI_SKILL_TOKEN_CAP - measured)
    )


# ── Test 3 ───────────────────────────────────────────────────────────────────


def test_packs_row_claimed_red_citation_goes_red_under_its_named_mutation(tmp_path):
    """The row's claimed-RED citation actually goes RED under its mutation.

    The PACKS fence row claims: "``test_read_only_by_construction`` - RED
    when a real ``rm`` is planted in the fence code". This drives THAT node
    against a SCRATCH COPY of the fence script with the mutation applied. The
    real script is never modified and never executed.
    """
    fence_test_mod_path = FENCE_TEST_FILE
    spec = importlib.util.spec_from_file_location(
        "_packs_citations_fence_test", fence_test_mod_path
    )
    assert spec is not None and spec.loader is not None
    fence_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fence_mod)

    original = fence_mod.FENCE
    original_text = original.read_text()

    # GREEN direction first: the unmutated script passes the cited node.
    fence_mod.FENCE = original
    fence_mod.test_read_only_by_construction()

    # MUTATION: plant a real `rm` invocation in the fence CODE (not a
    # comment - the guard scans code only).
    anchor = "set -u\n"
    assert anchor in original_text, "the mutation anchor did not resolve to CODE"
    mutated_text = original_text.replace(
        anchor, anchor + 'rm -rf "$MUTATION_PLANTED_PATH"\n', 1
    )
    assert mutated_text != original_text, "the mutation did NOT apply"
    assert 'rm -rf "$MUTATION_PLANTED_PATH"' in mutated_text

    scratch = tmp_path / "disk_sweep_fence_mutated.sh"
    scratch.write_text(mutated_text)

    fence_mod.FENCE = scratch
    try:
        with pytest.raises(AssertionError) as exc:
            fence_mod.test_read_only_by_construction()
        assert "rm" in str(exc.value), (
            "the cited node failed for the wrong reason: %s" % exc.value
        )
    finally:
        fence_mod.FENCE = original

    # the real fence file is untouched by this test (the copy lived only in
    # pytest's tmp dir and was never executed)
    assert original.read_text() == original_text
