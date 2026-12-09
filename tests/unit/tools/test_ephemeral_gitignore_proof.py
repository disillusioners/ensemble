"""The `.gitignore` proof gate — L1–L8, each pinned so it CAN fail (I7).

The old legs could not fail for the properties they named:

* **L1** asserted ``".ephemeral/" in stdout`` — satisfied by the PATHNAME
  (the ``check-ignore -v`` output carries the path too), so an UNANCHORED
  rule passed;
* **L4** asserted ``returncode in (0, 1)`` — green either way;
* **L5/L6** asserted the rule TEXT was absent from the output — a broad
  ``/*`` that captures ``.agents/`` still passed;
* **L7** was a raw substring (a COMMENT satisfied it) and raised
  ``FileNotFoundError`` when ``.gitignore`` was absent;
* **L8** was a duplicate of L1 — it ran in the ADOPTING checkout, so the
  NON-ADOPTING shape was never exercised;
* **leg3** wrote its canary into the REAL repository root (I-B1) — no
  ``finally``, and a shared review tree was mutated.

Every leg now splits the ``check-ignore -v`` output on the TAB
(``source:line:pattern<TAB>path``) and reads the PATTERN column, asserts
NOT-ignored where that is the property, and works in a ``tmp_path``
fixture — NO test writes outside tmp.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from daemon.services.ephemeral_leak_gate import (
    _root_ignore_line_adopting,
    checkout_is_adopting,
    root_ignore_line_adopts,
)

ROOT = Path(__file__).resolve().parents[3]


def _run(repo, *args):
    return subprocess.run(list(args), cwd=str(repo), capture_output=True, text=True)


def _check_ignore(repo: Path, path: str):
    """``(source, pattern, path)`` from ``git check-ignore -v`` — or None.

    The output is ``source:line:pattern<TAB>path``: the PATTERN column is
    the third colon-separated field of the META part (before the TAB).
    """
    r = _run(repo, "git", "check-ignore", "-v", "--", path)
    if r.returncode != 0:
        return None
    line = r.stdout.rstrip("\n")
    meta = line.split("\t")[0]
    parts = meta.split(":")
    source = parts[0] if parts else ""
    pattern = parts[2] if len(parts) >= 3 else ""
    return source, pattern, line.split("\t")[1] if "\t" in line else ""


def _make_repo(tmp_path: Path, *, ignore_line: str | None = "/.ephemeral/", agents: bool = True) -> Path:
    """A scratch checkout with the given root ``.gitignore`` line."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _run(repo, "git", "init", "-q", "-b", "latest")
    if agents:
        (repo / ".agents").mkdir()
        (repo / ".agents" / "x.md").write_text("x\n", encoding="utf-8")
    if ignore_line is not None:
        (repo / ".gitignore").write_text(ignore_line, encoding="utf-8")
    return repo


# ── L1 — the rule is NAMED, anchored, and it is the ROOT .gitignore ────────
def test_leg1_the_rule_is_the_anchored_root_ephemeral_pattern():
    hit = _check_ignore(ROOT, ".ephemeral/foo")
    assert hit is not None, "the root .ephemeral/ rule does not ignore the mirror"
    source, pattern, _path = hit
    assert pattern == "/.ephemeral/", (
        f"L1 RED signature: the ignore PATTERN is {pattern!r} — it must be "
        "exactly '/.ephemeral/' (anchored, so it captures only the mirror)"
    )
    assert source.endswith(".gitignore"), (
        f"L1 RED signature: the rule comes from {source!r}, not the root .gitignore"
    )


# ── L2 — the STANDING leg (every run) ──────────────────────────────────────
def test_leg2_ls_files_ephemeral_empty():
    r = _run(ROOT, "git", "ls-files", "--", ".ephemeral")
    assert r.stdout.strip() == "", "a .ephemeral/ path is TRACKED (the L2 trap)"


# ── L3 — the canary stays invisible (in a tmp repo — never the real root) ──
def test_leg3_the_canary_stays_invisible(tmp_path):
    repo = _make_repo(tmp_path)
    canary = repo / ".ephemeral" / "canary.txt"
    canary.parent.mkdir(parents=True, exist_ok=True)
    try:
        canary.write_text("canary", encoding="utf-8")
        r = _run(repo, "git", "status", "--porcelain")
        assert ".ephemeral" not in r.stdout, (
            "the canary showed up in the status — the mirror is not ignored"
        )
    finally:
        if canary.exists():
            canary.unlink()


# ── L4 — a path normalizing INTO the dir stays ignored (DEFINITE) ──────────
def test_leg4_a_path_normalizing_into_the_mirror_stays_ignored(tmp_path):
    repo = _make_repo(tmp_path)
    hit = _check_ignore(repo, ".ephemeral/../.ephemeral/x")
    assert hit is not None, (
        "L4 RED signature: a path normalizing into the mirror is NOT ignored — "
        "the rule does not hold against a normalizing path"
    )


# ── L5/L6 — durable .agents/ paths are NOT ignored (NOT-ignored asserted) ──
def test_leg5_a_durable_agents_path_is_not_ignored(tmp_path):
    repo = _make_repo(tmp_path)
    (repo / ".agents" / "shared").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "shared" / "context.md").write_text("x\n", encoding="utf-8")
    assert _check_ignore(repo, ".agents/shared/context.md") is None, (
        "L5 RED signature: a durable .agents/ path is IGNORED — the rule "
        "captures the committed tree"
    )


def test_leg6_another_durable_agents_path_is_not_ignored(tmp_path):
    repo = _make_repo(tmp_path)
    (repo / ".agents" / "shared" / "planning").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "shared" / "planning" / "x.md").write_text("x\n", encoding="utf-8")
    assert _check_ignore(repo, ".agents/shared/planning/x.md") is None, (
        "L6 RED signature: a durable .agents/ planning path is IGNORED"
    )


# ── L7 — DERIVED from the predicate (and no crash when .gitignore is absent) ─
def test_leg7_the_ignore_line_is_derived_from_the_predicate(tmp_path):
    # derived: the predicate decides, the file is not read blindly
    with_ignore = _make_repo(tmp_path / "with", ignore_line="/.ephemeral/")
    without = _make_repo(tmp_path / "without", ignore_line=None)
    assert root_ignore_line_adopts(["/.ephemeral/"]) is True
    assert root_ignore_line_adopts([".ephemeral/"]) is False
    # the per-root reader agrees (and does NOT raise on a missing .gitignore)
    assert _root_ignore_line_adopting(str(with_ignore)) is True
    assert _root_ignore_line_adopting(str(without)) is False
    assert _root_ignore_line_adopting(str(tmp_path / "absent-entirely")) is False


# ── L8 — a REAL non-adopting fixture (root .agents/ + NO ignore line) ──────
def test_leg8_a_non_adopting_checkout_is_inert(tmp_path):
    repo = _make_repo(tmp_path, ignore_line="*.pyc\n")
    assert (repo / ".agents").is_dir(), "the fixture must carry the root anchor"
    assert checkout_is_adopting(str(repo)) is False, (
        "L8 RED signature: a checkout WITHOUT the /.ephemeral/ line adopted "
        "the split — the gate would refuse there"
    )
    assert _check_ignore(repo, ".ephemeral/foo") is None, (
        "L8 RED signature: the mirror is ignored in a NON-ADOPTING checkout"
    )


# ── the gate CAN fail: a broad rule captures .agents/ and the legs RED ─────
def test_the_gate_can_fail_a_broad_rule_captures_the_committed_tree(tmp_path):
    """The self-proof: with a broad ``/*`` rule the .agents/ paths ARE
    ignored — so L5/L6's NOT-ignored assertion is a real assertion."""
    repo = _make_repo(tmp_path, ignore_line="/*\n")
    (repo / ".agents" / "shared").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "shared" / "context.md").write_text("x\n", encoding="utf-8")
    assert _check_ignore(repo, ".agents/shared/context.md") is not None, (
        "the broad rule did NOT capture .agents/ — the L5/L6 legs would be "
        "vacuous"
    )
    # and such a checkout does NOT adopt the split (the pattern is not the
    # root-anchored rule)
    assert checkout_is_adopting(str(repo)) is False
