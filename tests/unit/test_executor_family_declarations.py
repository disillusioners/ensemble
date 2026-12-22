"""Named declarations of the disk-safety maintenance artifacts.

A COUNT IS NOT PROOF — NAMES ARE. Under "list-is-the-transport" a script ships ONLY if it is
DECLARED, by name, in all three declaration places:

  1. executor_family_paths()        — the shell shipped set      (scripts/upgrade/executor_family.sh)
  2. EXECUTOR_FAMILY_PATHS          — the daemon mirror         (daemon/tools/upgrade_journal.py)
  3. executor_family_exec_paths()   — the exec-bit list         (scripts/upgrade/executor_family.sh)

The four maintenance artifacts of this commission must each be declared by name:
  scripts/maintenance/disk_inflight_detector.py       (Lane 1) — in the family list + the mirror;
                                                     NOT in the exec list (non-executable: an
                                                     executable-list member that is not executable
                                                     fails the install post-condition)
  scripts/maintenance/run_disk_inflight_detector.sh   (Lane 1) — in all three
  scripts/maintenance/disk_sweep_fence.sh             (Lane 2) — in all three
  scripts/maintenance/stage_tree_retention.py         (stage-tree-retention) — in the family
                                                     list + the mirror; NOT in the exec list
                                                     (a .py runner is invoked as
                                                     `<python> <script>`, never as an executable)

This test is the gate's seventh default target: an unlisted guard guards nothing.
It reads the MERGED tree it is run from; it carries no expected counts of any list.
"""
from __future__ import annotations

import os
import pathlib
import re

import pytest

ROOT = pathlib.Path(os.environ.get(
    "DECLARATIONS_ROOT", pathlib.Path(__file__).resolve().parents[2]
))
FAMILY_SH = ROOT / "scripts" / "upgrade" / "executor_family.sh"
MIRROR_PY = ROOT / "daemon" / "tools" / "upgrade_journal.py"

DETECTOR_PY = "scripts/maintenance/disk_inflight_detector.py"
DETECTOR_SH = "scripts/maintenance/run_disk_inflight_detector.sh"
FENCE_SH = "scripts/maintenance/disk_sweep_fence.sh"
RETENTION_PY = "scripts/maintenance/stage_tree_retention.py"
MAINTENANCE = (DETECTOR_PY, DETECTOR_SH, FENCE_SH, RETENTION_PY)
# executable members of the maintenance set (the .py is deliberately excluded)
EXEC_MEMBERS = (DETECTOR_SH, FENCE_SH)
NON_EXEC_MEMBERS = (DETECTOR_PY, RETENTION_PY)


def _heredoc(text: str, fn: str) -> list[str]:
    m = re.search(rf"^{re.escape(fn)}\(\)\s*\{{\s*\n\s*cat <<'EOF'\n(.*?)\nEOF", text, re.S | re.M)
    assert m, f"could not extract {fn}() from the shipped-set file"
    return [ln.strip() for ln in m.group(1).split("\n") if ln.strip()]


def _mirror(text: str) -> list[str]:
    m = re.search(r"EXECUTOR_FAMILY_PATHS[^=]*=\s*\((.*?)\n\)", text, re.S)
    assert m, "could not extract EXECUTOR_FAMILY_PATHS from the daemon mirror"
    out = []
    for ln in m.group(1).split("\n"):
        ln = ln.strip().rstrip(",").strip('"').strip("'")
        if ln:
            out.append(ln)
    return out


@pytest.fixture(scope="module")
def lists() -> tuple[list[str], list[str], list[str]]:
    fam = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_paths")
    ex = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_exec_paths")
    mir = _mirror(MIRROR_PY.read_text(encoding="utf-8"))
    return fam, ex, mir


@pytest.mark.parametrize("name", MAINTENANCE)
def test_declared_in_the_shell_family_list(name, lists):
    fam, _, _ = lists
    assert fam.count(name) == 1, f"{name}: expected exactly 1 declaration in executor_family_paths, found {fam.count(name)}"


@pytest.mark.parametrize("name", MAINTENANCE)
def test_declared_in_the_daemon_mirror(name, lists):
    _, _, mir = lists
    assert mir.count(name) == 1, f"{name}: expected exactly 1 declaration in EXECUTOR_FAMILY_PATHS, found {mir.count(name)}"


@pytest.mark.parametrize("name", EXEC_MEMBERS)
def test_declared_in_the_exec_bit_list(name, lists):
    _, ex, _ = lists
    assert ex.count(name) == 1, f"{name}: expected exactly 1 declaration in executor_family_exec_paths, found {ex.count(name)}"


@pytest.mark.parametrize("name", NON_EXEC_MEMBERS)
def test_non_executable_member_is_not_in_the_exec_bit_list(name, lists):
    """A non-executable member in the exec list fails the install post-condition (Lane 1's deliberate choice)."""
    _, ex, _ = lists
    assert ex.count(name) == 0, f"{name}: must NOT be in executor_family_exec_paths (non-executable member), found {ex.count(name)}"


def test_the_two_declaration_lists_agree(families_and_mirror=None):
    fam, _, mir = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_paths"), None, _mirror(MIRROR_PY.read_text(encoding="utf-8"))
    assert fam == mir, "the shell shipped set and the daemon mirror disagree (order or membership)"


@pytest.mark.parametrize("name", MAINTENANCE)
def test_declared_artifact_exists_in_the_tree(name):
    p = ROOT / name
    assert p.is_file(), f"{name}: declared but ABSENT from the tree"


@pytest.mark.parametrize("name", EXEC_MEMBERS)
def test_exec_list_member_is_executable_on_disk(name):
    p = ROOT / name
    assert p.is_file() and os.access(p, os.X_OK), f"{name}: in the exec-bit list but not executable on disk"
