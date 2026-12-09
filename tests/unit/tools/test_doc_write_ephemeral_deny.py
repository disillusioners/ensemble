"""Phase 2b T2.8 — doc_write DENIES `.ephemeral/` (ephemeral-split A2).

doc_write is the doc-maintainer's ONLY write surface (write_file/edit_file
are deliberately absent from its allow list) — it carries its own path
validation, so WITHOUT the deny arm the denylist gap would let the mirror
be written through this lane.  Root-level `.ephemeral/...` is also caught
by the allowlist; the deny arm is defense in depth AND the interior-shape
arm (``docs/…/.ephemeral/…``) is load-bearing.

RED mutation (M-DOC-1): remove ``".ephemeral/"`` from
``doc_write._DENYLIST_PREFIXES`` ⇒ both deny legs RED.
"""
from __future__ import annotations

from pathlib import Path

from daemon.tools.doc_write import _DENYLIST_PREFIXES, _validate_doc_path


class TestDocWriteEphemeralDeny:
    def test_root_level_ephemeral_path_denied(self, tmp_path: Path):
        _, err = _validate_doc_path(".ephemeral/tester/RESULTS/2026-12-05-a.md", tmp_path)
        assert err is not None and ".ephemeral/" in err and "denylist" in err, (
            "M-DOC-1 RED signature: a root-level .ephemeral/ path was not "
            f"denylist-rejected (err={err!r})"
        )

    def test_interior_ephemeral_segment_denied(self, tmp_path: Path):
        """The LOAD-BEARING arm: the allowlist prefix `docs/` matches, so
        only the denylist catches the interior `.ephemeral/` segment."""
        _, err = _validate_doc_path("docs/guide/.ephemeral/x.md", tmp_path)
        assert err is not None and ".ephemeral/" in err, (
            "M-DOC-1 RED signature: the interior .ephemeral/ segment was "
            f"not denylist-rejected (err={err!r})"
        )

    def test_denylist_carries_the_arm(self):
        assert ".ephemeral/" in _DENYLIST_PREFIXES

    def test_legitimate_doc_paths_still_validate(self, tmp_path: Path):
        """NEGATIVE CONTROL: the deny arm did not over-reach — a real
        docs path and a top-level *.md still pass."""
        for rel in ("docs/guide/setup.md", "README.md"):
            resolved, err = _validate_doc_path(rel, tmp_path)
            assert err is None, f"{rel} unexpectedly rejected: {err!r}"


class TestDocCommitServiceArm:
    """doc_commit_service carries the `.ephemeral/` deny ALREADY (Phase 1
    A2 fold) — pinned here so the three-writer deny surface stays whole."""

    def test_doc_commit_denylist_includes_ephemeral(self):
        from daemon.services.doc_commit_service import (
            DOC_PATH_DENYLIST,
            _is_doc_path_allowed,
        )

        assert ".ephemeral/" in DOC_PATH_DENYLIST
        assert _is_doc_path_allowed(".ephemeral/tester/RESULTS/x.md") is False, (
            "RED signature: doc_commit_service accepted an .ephemeral/ path"
        )
        assert _is_doc_path_allowed("docs/real.md") is True, (
            "NEGATIVE CONTROL: a real doc path must stay allowed"
        )
