"""Acceptance pin: same-filesystem archive-as-reclaim is retired.

The disk-watchdog reclaim lanes MOVE files into /home/nea/reclaim-archive, which
lives on the SAME filesystem as everything else, so a move frees ZERO bytes.
This pin asserts that neither the disk-cleanup fence text nor the disk-cleanup
lane skill texts carry a same-filesystem archive instruction any more, while
the protected path is still named (so the pin cannot be satisfied by deleting
the protected-list entry) and the class script no longer performs a same-fs
move into the archive dir.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]

FENCE_MODULE = REPO_ROOT / "daemon" / "services" / "disk_watchdog" / "fences.py"
ARI_SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
LANE_SKILL = REPO_ROOT / "agents" / "maintenancer" / "skills-template" / "lane-disk-sweep.md"
CLASS_SCRIPT = REPO_ROOT / "scripts" / "maintenance" / "disk_class_tmp_unattended.py"

import os as _os
_os.environ.setdefault("DISK_SWEEP_FENCE_HOST", "mac")
import sys as _sys
_sys.path.insert(0, str(REPO_ROOT))
import importlib as _il
import daemon.services.disk_watchdog.fences as _fences_mod
_il.reload(_fences_mod)
ARCHIVE_PATH = (_fences_mod.NEVER_RECLAIMABLE[0]
                if getattr(_fences_mod, "NEVER_RECLAIMABLE", ())
                else "/home/nea/reclaim-archive")

# Instruction shapes that describe a same-filesystem archive-as-reclaim action.
# Matched as (verb-phrase) + (archive path) in either order on the same line.
ARCHIVE_MOVE_SHAPES = [
    re.compile(r"archived\s+(?:to|into)\b.*" + re.escape(ARCHIVE_PATH)),
    re.compile(re.escape(ARCHIVE_PATH) + r".*archived\s+(?:to|into)\b"),
    re.compile(r"moved\s+into\b.*" + re.escape(ARCHIVE_PATH)),
    re.compile(re.escape(ARCHIVE_PATH) + r".*moved\s+into\b"),
    re.compile(r"archive-first\b.*" + re.escape(ARCHIVE_PATH)),
    re.compile(re.escape(ARCHIVE_PATH) + r".*archive-first\b"),
]

# The retired line itself (the mutant restores this).
RETIRED_LINE = (
    "- Archive-first: anything not obviously garbage is archived to "
    + ARCHIVE_PATH + " (never deleted in the same pass)."
)


def _fence_text() -> str:
    import os, sys
    os.environ.setdefault("DISK_SWEEP_FENCE_HOST", "mac")
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    import importlib
    import daemon.services.disk_watchdog.fences as fences_mod
    importlib.reload(fences_mod)
    return fences_mod.FENCE_TEXT


def test_fence_text_has_no_same_fs_archive_instruction():
    text = _fence_text()
    for shape in ARCHIVE_MOVE_SHAPES:
        assert not shape.search(text), (
            "FENCE_TEXT still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )
    # mutant guard: the retired line must not be present verbatim either
    assert RETIRED_LINE not in text


def test_fence_text_still_names_protected_path():
    text = _fence_text()
    assert ARCHIVE_PATH in text, (
        "protected path %r must still be named in FENCE_TEXT" % ARCHIVE_PATH
    )


def test_ari_skill_has_no_same_fs_archive_instruction():
    text = ARI_SKILL.read_text()
    for shape in ARCHIVE_MOVE_SHAPES:
        assert not shape.search(text), (
            "ari skill still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )


def test_lane_skill_has_no_same_fs_archive_instruction():
    text = LANE_SKILL.read_text()
    for shape in ARCHIVE_MOVE_SHAPES:
        assert not shape.search(text), (
            "lane skill still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )


def test_lane_skill_marks_archive_first_void():
    text = LANE_SKILL.read_text()
    assert "hereby marked VOID" in text
    assert "archive-first" in text.lower()


def test_class_script_has_no_same_fs_move_into_archive():
    src = CLASS_SCRIPT.read_text()
    # no shutil.move into the archive dir
    assert "shutil.move" not in src, (
        "disk_class_tmp_unattended.py still contains shutil.move"
    )
    # named refusal present
    assert "RETIRED" in src
    assert "archive-dir" in src or "archive_dir" in src


def test_mutant_restoring_retired_line_goes_red():
    """Sanity: if the retired line is restored into FENCE_TEXT, the pin breaks."""
    text = _fence_text() + RETIRED_LINE
    assert RETIRED_LINE in text
    # the shape matcher must catch the restored line
    restored_shape = re.compile(
        r"archived\s+to\b.*" + re.escape(ARCHIVE_PATH)
    )
    assert restored_shape.search(RETIRED_LINE) or restored_shape.search(text)
