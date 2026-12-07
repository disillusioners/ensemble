"""Phase 2b T2.8 — comment_edit DENIES `.ephemeral/` (ephemeral-split A2).

comment_edit's allowlist admits ANY source-extension file outside the
denylist — so WITHOUT the `.ephemeral/` deny arm a
``.ephemeral/.../*.py`` path would PASS the extension check and
comment_edit would gain write access to the ephemeral tree.  This arm is
LOAD-BEARING (not merely defense in depth).

RED mutation (M-COMMENT-1): remove ``".ephemeral/"`` from
``comment_edit._DENYLIST_PREFIXES`` ⇒ the deny legs RED.
"""
from __future__ import annotations

from pathlib import Path

from daemon.tools.comment_edit import (
    _DENYLIST_EXACT,
    _DENYLIST_PREFIXES,
    _validate_source_path,
)


class TestCommentEditEphemeralDeny:
    def test_root_level_ephemeral_python_path_denied(self, tmp_path: Path):
        """THE load-bearing shape: a `.ephemeral/.../*.py` path passes the
        source-extension allowlist — only the denylist rejects it."""
        _, err = _validate_source_path(
            ".ephemeral/shared/planning/x/run.py", tmp_path
        )
        assert err is not None and ".ephemeral/" in err and "denylist" in err, (
            "M-COMMENT-1 RED signature: a .ephemeral/.../*.py path was "
            f"not denylist-rejected (err={err!r})"
        )

    def test_interior_ephemeral_segment_denied(self, tmp_path: Path):
        _, err = _validate_source_path("scripts/.ephemeral/util.py", tmp_path)
        assert err is not None and ".ephemeral/" in err, (
            "M-COMMENT-1 RED signature: the interior .ephemeral/ segment "
            f"was not denylist-rejected (err={err!r})"
        )

    def test_denylist_carries_the_arm(self):
        assert ".ephemeral/" in _DENYLIST_PREFIXES

    def test_legitimate_source_paths_still_validate(self, tmp_path: Path):
        """NEGATIVE CONTROL: the deny arm did not over-reach — a real
        project source file still passes (tmp workdir; the resolved path
        need not exist for the VALIDATOR, which checks shape only)."""
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "util.py").write_text("x = 1\n")
        resolved, err = _validate_source_path("scripts/util.py", tmp_path)
        assert err is None, f"a real source path unexpectedly rejected: {err!r}"
