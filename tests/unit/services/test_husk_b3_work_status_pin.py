"""Seam B / AC-B7 + M-B15 — the work_status diff is CONTENT-SCOPED.

B3 split one terminal-reason token into two per-verdict tokens. The map
gets exactly two ADDITIVE lines; every pre-existing byte of the module is
unchanged. A third entry, a changed target, or an edit to any other
function REDs.
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path

_WORK_STATUS = (
    Path(__file__).resolve().parents[3] / "daemon/services/work_status.py"
)
# sha256 of the module with the two permitted lines removed.
_BASE_MINUS_TWO_SHA256 = (
    "57bc93fe6029aba846653cff3b43869263de1deed405b93644ae387cac87f1ae"
)
_EXPECTED = {
    "task_terminal_mismatch_failed": "failed",
    "task_terminal_mismatch_cancelled": "cancelled",
}


def _map_from_source() -> dict[str, str]:
    tree = ast.parse(_WORK_STATUS.read_text())
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "_STATUS_CANONICAL_MAP" and isinstance(
                node.value, ast.Dict
            ):
                return {
                    k.value: v.value
                    for k, v in zip(node.value.keys, node.value.values)
                    if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)
                }
    raise AssertionError("_STATUS_CANONICAL_MAP not found")


def test_per_verdict_entries_are_additive_and_exact():
    mapping = _map_from_source()
    for key, target in _EXPECTED.items():
        assert mapping.get(key) == target
    tokens = [k for k in mapping if k.startswith("task_terminal_mismatch")]
    assert sorted(tokens) == sorted(_EXPECTED)
    assert "task_terminal_mismatch" not in mapping  # single-token form retired


def test_every_other_byte_is_unchanged():
    lines = _WORK_STATUS.read_text().splitlines(keepends=True)
    permitted = [
        '    "task_terminal_mismatch_failed": "failed",\n',
        '    "task_terminal_mismatch_cancelled": "cancelled",\n',
    ]
    for line in permitted:
        assert lines.count(line) == 1
    minus_two = "".join(line for line in lines if line not in permitted)
    assert hashlib.sha256(minus_two.encode()).hexdigest() == _BASE_MINUS_TWO_SHA256
