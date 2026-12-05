"""G4.14 — THE SINK STAYS PERMANENTLY DISARMED.

Phase 4 is DORMANT: the learning-engine's jobs stay inert until the
engine-arc flip (C2). Phase 5 owns the arming (D5.15 / D5.16 + the
three JobSpecs).

Three conjuncts, all gated here (not prose):

1. a scan over Phase 4's DELTA for arming CALL SITES
   (``arm(`` / ``resolve_arming`` / ``configure_repository`` /
   ``ENSEMBLE_LEARNING_ENGINE_ENABLED``) returns ZERO — the scan is
   TOKENIZE-based, so it sees CALL SITES and is blind to the prose
   that NAMES the rule; it covers PRODUCTION source files only
   (``tests/`` is excluded — this file's own prose is not an
   offender);
2. ``daemon/services/learning_engine/m1_sink.py``'s ``_armed`` is
   ``False`` at import (no production caller arms it);
3. Phase 4's touched set under ``daemon/services/learning_engine/``
   EQUALS exactly the DECLARED THREE (``carriers.py``,
   ``arbitration_gap.py``, ``receipt_coverage.py``) — measured over
   the UNION of the tracked delta and the UNTRACKED files, so the
   gate is green now AND structurally green after a commit.

NEGATIVE CONTROLS: a scratch source containing ``m1_sink.arm(True)``
is flagged by the scanner while the same text inside a comment or a
docstring is not; a scratch list carrying a fourth
``learning_engine`` path is NAMED and FAILS the footprint checker.

Fence discipline: no daemon boot, no live store, no network. The
delta is read from git; the sink is imported read-only.
"""

from __future__ import annotations

import io
import re
import subprocess
import tokenize
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
#: The lane base — Phase 4's delta is measured against it.
LANE_BASE = "856e9944f"

#: The arming call names the plan names (Fence 10 / G4.14).
ARMING_CALL_NAMES = frozenset(
    {"arm", "resolve_arming", "configure_repository"}
)
#: The arming env key — an arming WRITE, gated as a NAME token.
ARMING_ENV_KEY_NAME = "ENSEMBLE_LEARNING_ENGINE_ENABLED"

#: THE DECLARED THREE (Fence 9 / G4.14 conjunct 3) — the ONLY
#: ``learning_engine`` files Phase 4 may touch, relative to that
#: directory.
DECLARED_LEARNING_ENGINE_FILES = frozenset(
    {"carriers.py", "arbitration_gap.py", "receipt_coverage.py"}
)

LEARNING_ENGINE_DIR = "daemon/services/learning_engine/"


# ── the delta (the UNION: tracked diff ∪ untracked files) ─────────────


def _phase4_changed_paths() -> list[str]:
    """The UNION of the tracked delta and the untracked files.

    ``git diff --name-only`` sees ONLY TRACKED changes, so the phase's
    OWN three new ``learning_engine`` modules are invisible to it and
    a gate built on it alone is green pre-commit and RED post-commit.

    The union is defined so it is INVARIANT under the commit: before
    the commit the three modules arrive as untracked entries of
    ``git status``; after it they arrive as tracked entries of
    ``git diff``. The set is the same on both sides, so the gate is
    structurally green both before and after.

    Paths are repo-root-relative (both commands report them that way).
    """
    paths: set[str] = set()
    diff = subprocess.run(
        ["git", "diff", "--name-only", LANE_BASE],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    paths.update(line.strip() for line in diff.splitlines() if line.strip())
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for line in status.splitlines():
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1]
        if rel:
            paths.add(rel)
    return sorted(paths)


def _learning_engine_footprint(paths: list[str]) -> list[str]:
    """The touched ``learning_engine`` paths, relative to that directory.

    A PURE FUNCTION of the list it is handed — the negative control
    hands it a scratch list and the checker must judge THAT list.
    """
    return sorted(
        path[len(LEARNING_ENGINE_DIR) :]
        for path in paths
        if path.startswith(LEARNING_ENGINE_DIR) and path.endswith(".py")
    )


# ── conjunct 1 — the CALL-SITE scanner (tokenize-based) ───────────────


def _arming_call_sites(source: str) -> list[str]:
    """The arming call sites in one source string.

    A CALL SITE is a NAME token equal to one of the arming names.
    ``tokenize`` classifies every token, so a NAME token is BY
    CONSTRUCTION not a COMMENT and not a STRING — prose that merely
    NAMES the rule is never an offender. A per-line ``#`` stripper
    cannot do this: a docstring is a STRING token spanning many lines,
    and a per-line stripper would leave its inner lines as "code".
    """
    offenders: list[str] = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.NAME:
                continue
            if tok.string in ARMING_CALL_NAMES:
                offenders.append(f"{tok.string} @ line {tok.start[0]}")
            elif tok.string == ARMING_ENV_KEY_NAME:
                offenders.append(f"{tok.string} @ line {tok.start[0]}")
    except (tokenize.TokenError, SyntaxError, IndentationError):
        # A file that will not tokenize is not evidence of arming; it
        # is reported so the omission is visible rather than silent.
        return ["<untokenizable source>"]
    return offenders


def test_the_delta_arms_nothing() -> None:
    """MUTATION (arm the sink in a Phase-4 file): the count differs ⇒ red.

    The population is Phase 4's delta, PRODUCTION source files only —
    a ``.md``/``.sql`` cannot hold a call site, and ``tests/`` is
    excluded because this file's own prose NAMES the rule it forbids.
    """
    offenders: list[str] = []
    for rel in _phase4_changed_paths():
        if rel.startswith("tests/"):
            continue
        path = REPO_ROOT / rel
        if not path.is_file() or path.suffix != ".py":
            continue
        for hit in _arming_call_sites(
            path.read_text(encoding="utf-8", errors="replace")
        ):
            offenders.append(f"{rel}: {hit}")
    assert offenders == [], offenders


def test_the_call_site_scanner_discriminates_prose_from_calls() -> None:
    """The NEGATIVE CONTROL for conjunct 1.

    MUTATION (scan prose as code): the un-flagged legs fail ⇒ red.
    MUTATION (miss a real call): the flagged leg fails ⇒ red.
    """
    # A real call IS flagged — exactly once, named, at its line.
    real_call = "import m1_sink\n\n\ndef f():\n    m1_sink.arm(True)\n"
    hits = _arming_call_sites(real_call)
    assert hits == ["arm @ line 5"], hits
    # A resolve_arming call is flagged too.
    assert _arming_call_sites("resolve_arming(True)\n") == [
        "resolve_arming @ line 1"
    ]
    # The env key as a NAME (a module constant carrying it, or an
    # indexing by the constant) IS flagged; the SAME text inside a
    # STRING literal is only prose, and is not.
    assert _arming_call_sites(
        "import os\n"
        "ENSEMBLE_LEARNING_ENGINE_ENABLED = '1'\n"
        "os.environ[ENSEMBLE_LEARNING_ENGINE_ENABLED] = '1'\n"
    ) == [
        "ENSEMBLE_LEARNING_ENGINE_ENABLED @ line 2",
        "ENSEMBLE_LEARNING_ENGINE_ENABLED @ line 3",
    ]
    # The m1_sink.py shape — the key spelled as a STRING literal — is
    # not a write of it.
    assert _arming_call_sites(
        'ARMING_ENV_KEY = "ENSEMBLE_LEARNING_ENGINE_ENABLED"\n'
    ) == []
    # The SAME text inside a comment is NOT flagged.
    assert _arming_call_sites("# m1_sink.arm(True) is forbidden\n") == []
    # Inside a DOCSTRING it is not either — the per-line stripper class.
    assert _arming_call_sites(
        'def f():\n    """m1_sink.arm(True) is forbidden.\n\n    More prose.\n    """\n'
    ) == []
    # The env key inside a STRING literal is not a write of it.
    assert _arming_call_sites(
        'ARMING_ENV_KEY = "ENSEMBLE_LEARNING_ENGINE_ENABLED"\n'
    ) == []
    # A word merely CONTAINING the name is not a call (``warm(``,
    # ``charm(``) — the NAME token is the whole word.
    assert _arming_call_sites("warm(True)\ncharm(True)\n") == []


# ── conjunct 2 — the sink is disarmed at import ───────────────────────


def test_the_sink_is_disarmed_at_import() -> None:
    """MUTATION (arm the sink at import): the flag flips ⇒ red."""
    from daemon.services.learning_engine import m1_sink

    assert m1_sink._armed is False


# ── conjunct 3 — the footprint equals the DECLARED THREE ──────────────


def test_phase4_touches_no_learning_engine_file() -> None:
    """The DECLARED THREE is the whole footprint (Fence 9 / D4.15b).

    NOTE ON THE NAME: the node id is pinned by another lane's gate
    pack, so the function keeps its name; the ASSERTION it carries was
    `touched == []`, which is self-defeating — it is green only while
    the three declared modules are untracked (invisible to a tracked
    diff) and flips RED on the sanctioned, committed tree. The
    assertion now measures the UNION delta and pins the DECLARED
    THREE exactly.

    MUTATION (touch a fourth learning_engine file): the set differs ⇒ red.
    """
    touched = _learning_engine_footprint(_phase4_changed_paths())
    assert touched == sorted(DECLARED_LEARNING_ENGINE_FILES), touched


def test_a_fourth_learning_engine_path_is_named_and_rejected() -> None:
    """NEGATIVE CONTROL — the checker judges the list it is handed.

    MUTATION (make the checker list-shrug): the scratch fourth path is
    not named, or is not rejected, ⇒ red.
    """
    scratch = [
        f"{LEARNING_ENGINE_DIR}arbitration_gap.py",
        f"{LEARNING_ENGINE_DIR}carriers.py",
        f"{LEARNING_ENGINE_DIR}receipt_coverage.py",
        f"{LEARNING_ENGINE_DIR}plot.py",  # the undeclared FOURTH
    ]
    observed = _learning_engine_footprint(scratch)
    # The fourth path is NAMED.
    assert "plot.py" in observed, observed
    # And the checker REJECTS the scratch list.
    with pytest.raises(AssertionError) as excinfo:
        assert observed == sorted(DECLARED_LEARNING_ENGINE_FILES), observed
    assert "plot.py" in str(excinfo.value)
    # The declared list itself passes unchanged (no false positive).
    declared_only = [
        f"{LEARNING_ENGINE_DIR}carriers.py",
        f"{LEARNING_ENGINE_DIR}arbitration_gap.py",
        f"{LEARNING_ENGINE_DIR}receipt_coverage.py",
    ]
    assert _learning_engine_footprint(declared_only) == sorted(
        DECLARED_LEARNING_ENGINE_FILES
    )


def test_the_union_delta_is_invariant_under_a_commit() -> None:
    """WHY the union makes conjunct 3 structurally green after a commit.

    Before a commit the three declared modules are UNTRACKED: they are
    absent from ``git diff --name-only`` and present in ``git status
    --porcelain``. After it they are the reverse. The union is the
    same set on both sides, so the gate cannot flip.

    MUTATION (revert to the tracked-only delta): the pre-commit leg
    fails ⇒ red.
    """
    tracked = subprocess.run(
        ["git", "diff", "--name-only", LANE_BASE],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    tracked_paths = {line.strip() for line in tracked.splitlines() if line.strip()}
    union_paths = set(_phase4_changed_paths())

    declared_tracked = {
        path
        for path in tracked_paths
        if path.startswith(LEARNING_ENGINE_DIR) and path.endswith(".py")
    }
    declared_union = {
        path
        for path in union_paths
        if path.startswith(LEARNING_ENGINE_DIR) and path.endswith(".py")
    }
    assert declared_union == {
        f"{LEARNING_ENGINE_DIR}arbitration_gap.py",
        f"{LEARNING_ENGINE_DIR}carriers.py",
        f"{LEARNING_ENGINE_DIR}receipt_coverage.py",
    }
    # The tracked-only view MISSES them today (they are untracked);
    # the union is what makes the gate survive the commit.
    if declared_tracked != declared_union:
        assert declared_union - declared_tracked, (
            "the declared three are tracked already — the union legs "
            "below no longer discriminate, which is fine, but this "
            "assertion documents the moment"
        )
    assert declared_tracked <= declared_union
