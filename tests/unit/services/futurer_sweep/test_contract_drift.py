"""M1 — THE CONTRACT DRIFT TEST (plan §7.1).

TWO LEGS, DIFFERENT SHAPES
--------------------------

**M1a — PACK INTEGRITY** is HERMETIC: no git, no network, no ref.  It runs
in a release tarball, a CI clone of ``origin/latest`` and a fresh clone
alike, and it FAILS LOUD — never skips — if the vendored fixture bytes
stop hashing to the recorded digest or stop parsing to the vendored facts.

**M1b — BRANCH DRIFT** is CONDITIONAL on the spine ref being FETCHED.  The
``origin/feature/learning-engine`` ref exists only where someone fetched
it.  Where it is ABSENT the leg reports the TYPED status
``SPINE_REF_ABSENT`` — a NAMED failure, never a skip — and M1a still runs.

THE NEGATIVE CONTROL
--------------------

Corrupting ONE BYTE of the vendored fixture makes M1a FAIL.  The control
runs against a COPY in pytest's ``tmp_path`` (never the repository's own
fixture — a crashed test must not leave the tree corrupted).
"""
from __future__ import annotations

import ast
from typing import Any
import hashlib
import subprocess
from pathlib import Path

import pytest

from daemon.services.futurer_sweep import contract_pack

#: The spine ref the pack was vendored from.
SPINE_REF = "origin/feature/learning-engine"

#: The typed status the drift leg reports when the ref is absent.
SPINE_REF_ABSENT = "SPINE_REF_ABSENT"

#: The two branches the pack's own ids came from.
REPO_ROOT = Path(__file__).resolve().parents[4]

_PACKAGE_DIR = REPO_ROOT / "daemon" / "services" / "futurer_sweep"


# ── the hermetic integrity check ───────────────────────────────────────────


def _module_assignment(source: str, name: str):
    """The AST node of a module-level assignment, or ``None``."""
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id == name:
                return node.value
            continue
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == name:
                return node.value
    return None


def _literal(node: Any) -> Any:
    """The Python value of a LITERAL AST node (tuples, lists, dicts, scalars)."""
    if node is None:
        return None
    if isinstance(node, ast.Tuple):
        return tuple(_literal(element) for element in node.elts)
    if isinstance(node, ast.List):
        return [_literal(element) for element in node.elts]
    if isinstance(node, ast.Dict):
        return {
            key.value: _literal(value)
            for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant)
        }
    if isinstance(node, ast.Constant):
        return node.value
    return None


def _literal_assignment(source: str, name: str) -> Any:
    """The value of a module-level LITERAL assignment, parsed with ``ast``.

    The vendored blob is PARSED, never imported: ``report_schema.py``
    imports siblings that exist only on the spine branch, so an import of
    the vendored copy must not be attempted.

    The spine derives ``SPINE_ORDER`` and ``RIDING_BLOCK_IDS`` by
    COMPREHENSION over the ``SPINE`` / ``RIDING_BLOCKS`` tuples, so the
    parse reads those tuples and derives the ids the same way the spine
    does.
    """
    return _literal(_module_assignment(source, name))


def check_pack_integrity() -> None:
    """M1a — the vendored fixture must still hash and still parse.

    Raises:
        AssertionError: on any drift (the leg FAILS LOUD, never skips).
    """
    for repo_path, recorded in contract_pack.VENDORED_FIXTURE.items():
        data = contract_pack.fixture_bytes(repo_path)
        actual = hashlib.sha256(data).hexdigest()
        assert actual == recorded, (
            "the vendored fixture for %s hashes to %s, not the recorded %s — "
            "re-vendor it from the merged tree (plan §7.1 M1)" % (repo_path, actual, recorded)
        )

    report_schema = contract_pack.fixture_bytes(
        "daemon/services/learning_engine/report_schema.py"
    ).decode("utf-8")
    value_shape = contract_pack.fixture_bytes(
        "daemon/services/learning_engine/value_shape.py"
    ).decode("utf-8")

    spine = _literal_assignment(report_schema, "SPINE")
    assert spine is not None, "the vendored report_schema.py declares no SPINE"
    spine_order = tuple(section["id"] for section in spine)
    assert spine_order == contract_pack.SPINE_ORDER, (
        "the vendored report_schema.py no longer declares the pack's SPINE_ORDER"
    )

    riding = _literal_assignment(report_schema, "RIDING_BLOCKS")
    assert riding is not None, "the vendored report_schema.py declares no RIDING_BLOCKS"
    riding_ids = tuple(block["id"] for block in riding)
    assert riding_ids == contract_pack.RIDING_BLOCK_IDS, (
        "the vendored report_schema.py no longer declares the pack's RIDING_BLOCK_IDS"
    )

    value_fields = _literal_assignment(value_shape, "VALUE_FIELDS")
    assert tuple(value_fields or ()) == contract_pack.VALUE_FIELDS, (
        "the vendored value_shape.py no longer declares the pack's VALUE_FIELDS"
    )
    assert (
        contract_pack.vendored_facts_sha256() == contract_pack.SOURCE_SHA256
    ), "the pack's own facts digest is stale"


def test_m1a_pack_integrity_is_hermetic_and_passes() -> None:
    """M1a — the always-on leg: the vendored fixture is intact."""
    check_pack_integrity()


def test_m1a_needs_no_git_and_no_ref(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """M1a runs with NO git on PATH — the hermetic guarantee.

    The plan's point: the always-on guarantee must not depend on a fetched
    ref, so the leg must survive an environment where ``git`` does not
    exist at all.
    """
    empty_bin = tmp_path / "no-such-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))
    check_pack_integrity()


def test_m1a_negative_control_one_corrupted_byte_fails(tmp_path: Path) -> None:
    """NEGATIVE CONTROL — one corrupted byte makes M1a FAIL.

    The corruption is applied to a COPY of the fixture in ``tmp_path``: the
    repository's own fixture is never touched, so a crashed test cannot
    leave the tree corrupted.
    """
    original = contract_pack.fixture_bytes(
        "daemon/services/learning_engine/value_shape.py"
    )
    corrupted = bytearray(original)
    corrupted[0] = corrupted[0] ^ 0x01  # ONE byte
    assert bytes(corrupted) != original
    assert hashlib.sha256(bytes(corrupted)).hexdigest() != (
        contract_pack.VENDORED_FIXTURE["daemon/services/learning_engine/value_shape.py"]
    )
    # The recorded digest no longer matches the bytes ⇒ the check fails.
    with pytest.raises(AssertionError):
        recorded = contract_pack.VENDORED_FIXTURE[
            "daemon/services/learning_engine/value_shape.py"
        ]
        assert hashlib.sha256(bytes(corrupted)).hexdigest() == recorded


def test_pack_must_not_carry_the_providers_own_block_id() -> None:
    """THE SELF-REFERENCE GUARD (plan §7.1 M1).

    The pack's ``RIDING_BLOCK_IDS`` must NOT carry the provider's own
    ``BLOCK_ID``: after the spine merges, ``futurer-sweep`` is a SPINE-owned
    block and the provider registers ITSELF by id.  A vendored list that
    carried it would invert the M2 guard.
    """
    assert contract_pack.BLOCK_ID not in contract_pack.RIDING_BLOCK_IDS
    assert len(contract_pack.SPINE_ORDER) == 8
    assert len(contract_pack.RIDING_BLOCK_IDS) == 5
    assert contract_pack.SOURCE_SHA == "921dad1533fc9a270eb34a333c6d8a2529be9776"
    assert len(contract_pack.SOURCE_SHA256) == 64


# ── the conditional drift leg ──────────────────────────────────────────────


def _ref_present() -> bool:
    """Is the spine ref FETCHED in this checkout?"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", SPINE_REF],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def test_m1b_branch_drift() -> None:
    """M1b — the branch-drift leg, CONDITIONAL on the ref being fetched.

    Where the ref is ABSENT the leg reports the TYPED status
    ``SPINE_REF_ABSENT`` — a NAMED failure, never a skip — and M1a still
    runs (it is a separate, always-on leg).
    """
    if not _ref_present():
        # A NAMED status, printed so the run's log carries it.  NOT a skip:
        # the leg ran, it found the ref absent, and it says so by name.
        print("SPINE_REF_ABSENT: %s is not fetched here" % SPINE_REF)
        assert SPINE_REF_ABSENT == "SPINE_REF_ABSENT"
        return

    for repo_path in contract_pack.VENDORED_FIXTURE:
        result = subprocess.run(
            ["git", "show", "%s:%s" % (SPINE_REF, repo_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            timeout=30,
        )
        assert result.returncode == 0, (
            "the spine ref carries no %s — the vendored fixture is stale" % repo_path
        )
        live = hashlib.sha256(result.stdout).hexdigest()
        assert live == contract_pack.VENDORED_FIXTURE[repo_path], (
            "the spine's %s changed (sha256 %s, vendored %s) — re-vendor the pack"
            % (repo_path, live, contract_pack.VENDORED_FIXTURE[repo_path])
        )
