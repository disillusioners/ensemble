"""Source-scan pin: ``SkillRepository.write_pair_unchecked`` must have
exactly ONE production caller in ``daemon/`` — the sanctioned reversal
door ``daemon/services/skill_deactivation.py::restore_skill_pair``.

R-5(i) (skill-store-consolidation lane): the bypass of the
one-active-head guard is the single sanctioned reversal door of the E4
mechanism. Any second production caller (a stray
``skill_repo.write_pair_unchecked(...)`` or
``<obj>.write_pair_unchecked(...)``) would silently re-open the bypass
surface. This pin catches it.

Plain Python ``ast`` only — no DB, no fixture.
"""

from __future__ import annotations

import ast
from pathlib import Path

DAEMON_ROOT: Path = Path(__file__).resolve().parents[2] / "daemon"

# The single sanctioned caller module.
SANCTIONED_CALLER: str = "daemon/services/skill_deactivation.py"


def _walk_daemon_py_files() -> list[Path]:
    files: list[Path] = []
    for path in DAEMON_ROOT.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        files.append(path)
    return sorted(files)


def _is_call_to_write_pair_unchecked(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name) and func.id == "write_pair_unchecked":
        return True
    if isinstance(func, ast.Attribute) and func.attr == "write_pair_unchecked":
        return True
    return False


def test_write_pair_unchecked_single_production_caller() -> None:
    offending: list[str] = []
    for py_file in _walk_daemon_py_files():
        try:
            source = py_file.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _is_call_to_write_pair_unchecked(node):
                rel = py_file.relative_to(DAEMON_ROOT.parent).as_posix()
                offending.append(f"{rel}:{node.lineno}")

    # Exactly one production caller, and it must be the sanctioned door.
    assert len(offending) == 1, (
        "expected exactly ONE production caller of write_pair_unchecked "
        f"in daemon/, got {len(offending)}: {offending}"
    )
    assert offending[0].startswith(SANCTIONED_CALLER + ":"), (
        f"the single caller must live in {SANCTIONED_CALLER}, "
        f"got {offending[0]}"
    )
