"""Acceptance pin: same-filesystem archive-as-reclaim is retired.

The disk-watchdog reclaim lanes MOVE files into the protected archive
directory, which lives on the SAME filesystem as everything else, so a move
frees ZERO bytes. This pin asserts that neither the disk-cleanup fence text
nor the disk-cleanup lane skill texts carry a same-filesystem archive
instruction any more, while the protected path is still named (so the pin
cannot be satisfied by deleting the protected-list entry) and the class
script no longer performs a same-fs move into the archive dir.

FIX ROUND 2 - the FENCE-TEXT node is now HOST-INDEPENDENT: it applies the
GENERIC_SHAPES (anchored on the archive DIRECTORY NAME) in addition to the
exact shapes (anchored on the RESOLVED path), so a retired archive line
restored with a HARDCODED path is caught too. The exact shapes alone left
this node blind to exactly that restore - the resolved path never appears in
a hardcoded restore, so the node stayed GREEN.

HERMETICITY (FIX ROUND 1b - F-11): the protected path under test comes
from a SYNTHETIC host-facts record built in the fixture - NEVER from a Mac
or nea literal and NEVER from an ambient ``DISK_SWEEP_FENCE_HOST``. The env
is monkeypatch-scoped (nothing leaks out of the test) and the fences module
is restored on teardown (the session's module state is unchanged). An EMPTY
protected set FAILS the pin, so a vacuous pass is impossible.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture(scope="module", autouse=True)
def _repo_root_on_path():
    mp = pytest.MonkeyPatch()
    mp.syspath_prepend(str(REPO_ROOT))
    try:
        yield
    finally:
        mp.undo()

FENCE_MODULE = REPO_ROOT / "daemon" / "services" / "disk_watchdog" / "fences.py"
ARI_SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
LANE_SKILL = REPO_ROOT / "agents" / "maintenancer" / "skills-template" / "lane-disk-sweep.md"
CLASS_SCRIPT = REPO_ROOT / "scripts" / "maintenance" / "disk_class_tmp_unattended.py"

#: The archive DIRECTORY NAME. The host-independent shapes are anchored on
#: it, so they can match the archive instruction on ANY host (the skill
#: texts name the nea archive path; the fence text names the
#: host-resolved one).
ARCHIVE_DIR_NAME = "reclaim-archive"


def _exact_shapes(archive: str):
    """The instruction shapes anchored on the EXACT protected path.

    Matched as (verb-phrase) + (archive path) in either order on the same
    line.
    """
    return [
        re.compile(r"archived\s+(?:to|into)\b.*" + re.escape(archive)),
        re.compile(re.escape(archive) + r".*archived\s+(?:to|into)\b"),
        re.compile(r"moved\s+into\b.*" + re.escape(archive)),
        re.compile(re.escape(archive) + r".*moved\s+into\b"),
        re.compile(r"archive-first\b.*" + re.escape(archive)),
        re.compile(re.escape(archive) + r".*archive-first\b"),
    ]


#: The HOST-INDEPENDENT twin of the shapes above - anchored on the archive
#: DIRECTORY NAME, so they match whichever archive path a text names.
GENERIC_SHAPES = [
    re.compile(r"archived\s+(?:to|into)\b.*" + ARCHIVE_DIR_NAME),
    re.compile(ARCHIVE_DIR_NAME + r".*archived\s+(?:to|into)\b"),
    re.compile(r"moved\s+into\b.*" + ARCHIVE_DIR_NAME),
    re.compile(ARCHIVE_DIR_NAME + r".*moved\s+into\b"),
    re.compile(r"archive-first\b.*" + ARCHIVE_DIR_NAME),
    re.compile(ARCHIVE_DIR_NAME + r".*archive-first\b"),
]


def _retired_line(archive: str) -> str:
    """The retired line itself (the mutant restores this)."""
    return (
        "- Archive-first: anything not obviously garbage is archived to "
        + archive
        + " (never deleted in the same pass)."
    )


@pytest.fixture()
def synthetic_host(tmp_path, monkeypatch):
    """A SYNTHETIC host-facts record + the fences module resolved against it.

    The protected set is resolved at IMPORT time, so the module is loaded
    under the synthetic env and RESTORED afterwards: the env is
    monkeypatch-scoped (nothing leaks) and the module is reloaded with the
    ambient env on teardown (the session's module state is unchanged).
    """
    facts = tmp_path / "synthetic.facts"
    archive = tmp_path / ARCHIVE_DIR_NAME
    archive.mkdir()
    facts.write_text(
        "host testhost\n"
        "protected testhost %s\n"
        "root testhost %s\n" % (archive, tmp_path)
    )
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "testhost")
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    import daemon.services.disk_watchdog.fences as fences_mod

    try:
        importlib.reload(fences_mod)
        yield fences_mod
    finally:
        monkeypatch.undo()
        importlib.reload(fences_mod)


def _protected_archive(fences_mod, host: str = "testhost") -> str:
    """The protected path under test, resolved FRESH.

    The public resolver decides whether the host facts resolve at all; the
    protected list comes from the SAME parser it calls. The import-time
    snapshot (``NEVER_RECLAIMABLE``) is NEVER used - it is stale by
    construction.
    """
    unresolved, status = fences_mod.resolve_host_facts(host)
    assert not unresolved, "the synthetic host facts must resolve (status=%r)" % status
    protected, parse_status = fences_mod._parse_host_facts(host)
    assert parse_status == "ok", parse_status
    assert protected, (
        "the synthetic record must yield a NON-EMPTY protected set - an empty "
        "set would make every archive-shape assertion vacuous"
    )
    return protected[0]


def test_fence_text_has_no_same_fs_archive_instruction(synthetic_host):
    fences_mod = synthetic_host
    archive = _protected_archive(fences_mod)
    text = fences_mod.FENCE_TEXT
    # NON-VACUITY: the protected path under test really occurs in the text
    # (the shapes below are looking at a path the fence really names).
    assert archive in text, (
        "the resolved protected path %r must be named in FENCE_TEXT" % archive
    )
    # NON-VACUITY control (FIX ROUND 2): the HOST-INDEPENDENT shapes really
    # match a retired archive line, so the "no match" below is a real
    # negative and not a vacuous pass.
    assert any(s.search(_retired_line(archive)) for s in GENERIC_SHAPES)
    for shape in _exact_shapes(archive):
        assert not shape.search(text), (
            "FENCE_TEXT still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )
    # HOST-INDEPENDENT net (FIX ROUND 2): the fence text must carry the
    # instruction on NO host - a HARDCODED archive path (e.g. the retired
    # /home/nea/reclaim-archive line) is caught here, not only the
    # host-resolved one. Without this net the pin was BLIND to a retired
    # line restored with a hardcoded path: the exact shapes are anchored on
    # the RESOLVED path, so such a restore left the pin GREEN.
    for shape in GENERIC_SHAPES:
        assert not shape.search(text), (
            "FENCE_TEXT still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )
    # mutant guard: the retired line must not be present verbatim either
    assert _retired_line(archive) not in text


def test_fence_text_still_names_protected_path(synthetic_host):
    fences_mod = synthetic_host
    archive = _protected_archive(fences_mod)
    assert archive in fences_mod.FENCE_TEXT, (
        "protected path %r must still be named in FENCE_TEXT" % archive
    )


def test_ari_skill_has_no_same_fs_archive_instruction(synthetic_host):
    archive = _protected_archive(synthetic_host)
    text = ARI_SKILL.read_text()
    # NON-VACUITY control: the host-independent shapes really match the
    # retired line, so a green "no match" below is a real negative.
    assert any(s.search(_retired_line(archive)) for s in GENERIC_SHAPES)
    for shape in GENERIC_SHAPES:
        assert not shape.search(text), (
            "ari skill still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )


def test_lane_skill_has_no_same_fs_archive_instruction(synthetic_host):
    archive = _protected_archive(synthetic_host)
    text = LANE_SKILL.read_text()
    # NON-VACUITY control: the host-independent shapes really match the
    # retired line, so a green "no match" below is a real negative.
    assert any(s.search(_retired_line(archive)) for s in GENERIC_SHAPES)
    for shape in GENERIC_SHAPES:
        assert not shape.search(text), (
            "lane skill still carries a same-filesystem archive instruction: %r"
            % shape.pattern
        )


def test_lane_skill_marks_archive_first_void(synthetic_host):
    text = LANE_SKILL.read_text()
    assert "hereby marked VOID" in text
    assert "archive-first" in text.lower()


def test_class_script_has_no_same_fs_move_into_archive(synthetic_host):
    src = CLASS_SCRIPT.read_text()
    # no shutil.move into the archive dir
    assert "shutil.move" not in src, (
        "disk_class_tmp_unattended.py still contains shutil.move"
    )
    # named refusal present
    assert "RETIRED" in src
    assert "archive-dir" in src or "archive_dir" in src


def test_mutant_restoring_retired_line_goes_red(synthetic_host):
    """Sanity: if the retired line is restored into FENCE_TEXT, the pin breaks."""
    fences_mod = synthetic_host
    archive = _protected_archive(fences_mod)
    base = fences_mod.FENCE_TEXT
    retired = _retired_line(archive)
    # the pin holds on the real fence text ...
    assert retired not in base
    # ... and the mutation IS caught (it would go RED).
    mutant = base + retired
    assert retired in mutant
    restored_shape = re.compile(
        r"archived\s+to\b.*" + re.escape(archive)
    )
    assert not restored_shape.search(base), (
        "the un-mutated fence text must NOT match the archive-move shape"
    )
    assert restored_shape.search(mutant), (
        "the restored retired line must match the archive-move shape"
    )
    # the host-independent shapes catch it too
    assert any(s.search(mutant) for s in GENERIC_SHAPES)
