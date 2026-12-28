"""Named declarations of the disk-auto-mgmt maintenance artifacts (m7).

A COUNT IS NOT PROOF — NAMES ARE. Under "list-is-the-transport" a script ships ONLY if it is
DECLARED, by name, in all three declaration places:

  1. executor_family_paths()        — the shell shipped set      (scripts/upgrade/executor_family.sh)
  2. EXECUTOR_FAMILY_PATHS          — the daemon mirror         (daemon/tools/upgrade_journal.py)
  3. executor_family_exec_paths()   — the exec-bit list         (scripts/upgrade/executor_family.sh)

The NEW maintenance artifacts of this commission must each be declared by name:
  scripts/maintenance/disk_class_budget.py       (100644 — non-executable)
  scripts/maintenance/disk_reclaim_eligibility.py (100644 — non-executable)
  scripts/maintenance/disk_velocity.py            (100644 — non-executable)
  scripts/maintenance/disk_class_ephemeral.py     (100644 — non-executable)
  scripts/maintenance/promote_outcome.py          (100644 — non-executable)
  scripts/maintenance/retire_stage_trees.sh       (100755 — executable, in the exec list)
  scripts/maintenance/create_stage_tree.sh        (100755 — executable, in the exec list)

This test reads the MERGED tree it is run from; it carries no expected counts of any list.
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

NEW_MEMBERS = (
    "scripts/maintenance/disk_class_budget.py",
    "scripts/maintenance/disk_reclaim_eligibility.py",
    "scripts/maintenance/disk_velocity.py",
    "scripts/maintenance/disk_class_ephemeral.py",
    "scripts/maintenance/disk_class_tmp_unattended.py",
    "scripts/maintenance/promote_outcome.py",
    "scripts/maintenance/one_time_tasks.py",
    "scripts/maintenance/evidence_receipt_lint.py",
    "scripts/maintenance/evidence_df_summary.py",
    "scripts/maintenance/retire_stage_trees.sh",
    "scripts/maintenance/create_stage_tree.sh",
)
EXEC_NEW = (
    "scripts/maintenance/retire_stage_trees.sh",
    "scripts/maintenance/create_stage_tree.sh",
)
NON_EXEC_NEW = (
    "scripts/maintenance/disk_class_budget.py",
    "scripts/maintenance/disk_reclaim_eligibility.py",
    "scripts/maintenance/disk_velocity.py",
    "scripts/maintenance/disk_class_ephemeral.py",
    "scripts/maintenance/disk_class_tmp_unattended.py",
    "scripts/maintenance/promote_outcome.py",
    "scripts/maintenance/one_time_tasks.py",
    "scripts/maintenance/evidence_receipt_lint.py",
    "scripts/maintenance/evidence_df_summary.py",
)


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


@pytest.mark.parametrize("name", NEW_MEMBERS)
def test_new_member_in_shell_family_list(name, lists):
    fam, _, _ = lists
    assert fam.count(name) == 1, f"{name}: expected exactly 1 declaration in executor_family_paths, found {fam.count(name)}"


@pytest.mark.parametrize("name", NEW_MEMBERS)
def test_new_member_in_daemon_mirror(name, lists):
    _, _, mir = lists
    assert mir.count(name) == 1, f"{name}: expected exactly 1 declaration in EXECUTOR_FAMILY_PATHS, found {mir.count(name)}"


@pytest.mark.parametrize("name", EXEC_NEW)
def test_new_exec_member_in_exec_list(name, lists):
    _, ex, _ = lists
    assert ex.count(name) == 1, f"{name}: expected exactly 1 declaration in executor_family_exec_paths, found {ex.count(name)}"


@pytest.mark.parametrize("name", NON_EXEC_NEW)
def test_new_non_exec_not_in_exec_list(name, lists):
    _, ex, _ = lists
    assert ex.count(name) == 0, f"{name}: must NOT be in executor_family_exec_paths (non-executable member), found {ex.count(name)}"


def test_shell_family_list_equals_daemon_mirror(lists):
    fam, _, mir = lists
    assert fam == mir, "the shell shipped set and the daemon mirror disagree (order or membership)"


def test_every_maintenance_file_declared(lists):
    maint = ROOT / "scripts" / "maintenance"
    if not maint.is_dir():
        pytest.skip("no scripts/maintenance/ directory in this tree")
    files = []
    for p in maint.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            files.append(p.relative_to(ROOT).as_posix())
    fam, _, _ = lists
    missing = [f for f in files if f not in fam]
    assert not missing, f"undeclared maintenance files: {missing}"


def test_exec_list_has_no_py_member(lists):
    _, ex, _ = lists
    py_in_exec = [x for x in ex if x.startswith("scripts/maintenance/") and x.endswith(".py")]
    assert not py_in_exec, f"non-executable .py members in exec list: {py_in_exec}"


@pytest.mark.parametrize("name", EXEC_NEW)
def test_exec_member_executable_on_disk(name):
    p = ROOT / name
    if not p.is_file():
        pytest.skip(f"{name}: not present in this tree")
    assert os.access(p, os.X_OK), f"{name}: in exec list but not executable on disk"
