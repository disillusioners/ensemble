"""Every janitor imports and STARTS from the STAGED payload — no repo sibling on sys.path.

ACCEPTANCE (commission ``disk-cleanup-v2``, DEBUG+FIX lane).  The live payload
carries a curated ``scripts/`` subset (the executor-family shipped set), and
the shipped set is NOT dependency-closed: ``disk_class_ephemeral`` loads
``scripts/pytest_scratch.py`` unconditionally at import, but that file is not
a declared member — so importing any janitor from the staged payload crashed
with ``SiblingUnavailable`` (and tmp_unattended's optional-sibling guard could
not catch it, because every janitor file declared its OWN unrelated class of
that name).

The staged layout here is derived from the packaging's OWN list
(``scripts/upgrade/executor_family.sh --paths``) — see ``_staged_payload.py``;
there is no second, hand-maintained list.  Every import runs in a SUBPROCESS
under ``python -I -S`` (no cwd, no site-packages, no ``PYTHON*`` env), so the
only non-stdlib entry on ``sys.path`` is the staged maintenance dir, and
:func:`_staged_payload.foreign_modules` proves nothing leaked in from the repo
checkout or from the live install's fallback search dirs.

NOTHING here arms a delete path: ``--confirm-tmp-sweep`` (tmp_unattended's
delete arm) is refused inside ``run_script`` itself, the tmp pass is the
default dry-run, and the one ``--apply`` is the ephemeral janitor's DEGRADED
refusal (rc 2 before any removal) whose test asserts the unit still exists.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _staged_payload as sp  # noqa: E402

REPO_ROOT = sp.REPO_ROOT
MAINTENANCE = "scripts/maintenance"
PYTEST_SCRATCH_REL = "scripts/pytest_scratch.py"

#: The siblings each janitor loads UNCONDITIONALLY (hard refusals).  All of
#: them must be shipped members AND must resolve from the staged tree.  With
#: the manifest closure, ``scripts/pytest_scratch.py`` is a DECLARED member, so
#: the full layout must carry it (the ephemeral janitor's degrade branch is
#: unreachable in the real layout — the ``drop`` variant below is the only
#: thing that reaches it).
REQUIRED_SIBLINGS = {
    "disk_class_budget": (),
    "disk_class_ephemeral": (
        "disk_class_budget.py",
        "disk_reclaim_eligibility.py",
        "disk_velocity.py",
        "disk_inflight_detector.py",
        "pytest_scratch.py",
    ),
    "disk_class_tmp_unattended": (
        "disk_class_budget.py",
        "disk_reclaim_eligibility.py",
        "worktree_retire.py",
        "disk_class_ephemeral.py",
    ),
}


def _identity_line(proc) -> dict:
    for line in proc.stdout.splitlines():
        if line.startswith("IDENTITY="):
            return json.loads(line[len("IDENTITY="):])
    raise AssertionError(f"no IDENTITY line:\n{proc.stdout}\nstderr:\n{proc.stderr}")


def _ephemeral_fixture(root_parent: Path) -> tuple[Path, Path]:
    """A minimal ``.ephemeral/<agent>/<unit>/`` tree with a creator-PID marker."""
    root = root_parent / ".ephemeral"
    unit = root / "agent" / "unit"
    unit.mkdir(parents=True)
    (unit / "artifact.txt").write_text("x", encoding="utf-8")
    # A marker a FULL-vocabulary pass would recognise as a LIVE creator PID.
    (unit / ".session-pid").write_text(str(1), encoding="utf-8")
    return root, unit


@pytest.fixture(scope="module")
def staged(tmp_path_factory):
    """The shipped layout, built once from the packaging's own list."""
    return sp.stage_payload(tmp_path_factory.mktemp("staged-payload"))


# ---------------------------------------------------------------------------
# The layout IS the declared shipped set (no hand-maintained second list)
# ---------------------------------------------------------------------------
def test_staged_tree_is_exactly_the_declared_scripts_set(staged):
    declared = {p for p in sp.family_paths() if p.startswith("scripts/")}
    on_disk = {p.relative_to(staged).as_posix() for p in (staged / "scripts").rglob("*") if p.is_file()}
    assert on_disk == declared, f"staged scripts tree != declared shipped set: {sorted(on_disk ^ declared)}"
    for name in sp.JANITORS:
        assert f"{MAINTENANCE}/{name}.py" in declared
    # The non-scripts slice (the plugin-staleness predicate) ships too.
    for rel in sp.family_paths():
        if not rel.startswith("scripts/"):
            assert (staged / rel).is_file(), rel


# ---------------------------------------------------------------------------
# C. Acceptance: import + start from the staged payload
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", sp.JANITORS)
def test_janitor_imports_from_staged_payload(staged, name):
    maint = staged / MAINTENANCE
    proc = sp.run_probe(maint, name)
    sp.assert_clean_start(proc, f"import {name}")
    payload = sp.probe_json(proc)
    assert payload["file"].startswith(str(staged)), payload["file"]
    foreign = sp.foreign_modules(payload["loaded"], staged)
    assert not foreign, f"{name} resolved modules from OUTSIDE the staged layout: {foreign}"
    loaded_names = {Path(p).name for p in payload["loaded"]}
    for sib in REQUIRED_SIBLINGS[name]:
        assert sib in loaded_names, f"{name}: required sibling {sib} was not loaded ({sorted(loaded_names)})"


@pytest.mark.parametrize("name", sp.JANITORS)
def test_janitor_starts_from_staged_payload(staged, name, tmp_path):
    script = staged / MAINTENANCE / f"{name}.py"
    if name == "disk_class_budget":
        # A library module: "starting" it is a clean no-op exit.
        sp.assert_clean_start(sp.run_script(script), "disk_class_budget run")
        return
    sp.assert_clean_start(sp.run_script(script, "--help"), f"{name} --help")

    if name == "disk_class_tmp_unattended":
        root = tmp_path / "tmp-root"
        (root / "ancient").mkdir(parents=True)
        # DEFAULT DRY-RUN — no --apply, no --confirm-tmp-sweep.
        proc = sp.run_script(script, "--root", str(root))
        sp.assert_clean_start(proc, "tmp_unattended dry-run")
        assert "dry-run" in proc.stdout
        assert (root / "ancient").is_dir(), "a dry-run pass must not remove anything"
    else:
        root, unit = _ephemeral_fixture(tmp_path)
        proc = sp.run_script(script, str(root), "--json")
        sp.assert_clean_start(proc, "ephemeral measure pass")
        report = json.loads(proc.stdout)
        assert report["removed"] == []
        assert unit.is_dir(), "a measure pass must not remove anything"


# ---------------------------------------------------------------------------
# B(i). ONE SiblingUnavailable across the family — the duplication cannot return
# ---------------------------------------------------------------------------
def test_only_the_root_sibling_declares_the_class():
    sources = {
        name: (REPO_ROOT / MAINTENANCE / f"{name}.py").read_text(encoding="utf-8")
        for name in sp.JANITORS
    }
    declarers = sorted(n for n, src in sources.items() if "class SiblingUnavailable" in src)
    assert declarers == ["disk_class_budget"], (
        f"SiblingUnavailable must be declared by the root sibling ONLY, found: {declarers}"
    )
    for name in ("disk_class_ephemeral", "disk_class_tmp_unattended"):
        assert "SiblingUnavailable = _budget.SiblingUnavailable" in sources[name], (
            f"{name} must re-export the root sibling's class object"
        )


def test_sibling_unavailable_identity_across_the_family(staged):
    """tmp loads ephemeral as a sibling: the class the ephemeral import raises
    IS the class tmp's guard catches — with a REAL cross-module import path."""
    extra = (
        "print('IDENTITY=' + json.dumps({\n"
        "  'tmp_is_root': mod.SiblingUnavailable is mod._budget.SiblingUnavailable,\n"
        "  'eph_is_tmp': mod._ephemeral.SiblingUnavailable is mod.SiblingUnavailable,\n"
        "  'eph_root_is_tmp': mod._ephemeral._budget.SiblingUnavailable is mod.SiblingUnavailable,\n"
        "  'root_is_one_instance': mod._budget is mod._ephemeral._budget,\n"
        "}))\n"
    )
    proc = sp.run_probe(staged / MAINTENANCE, "disk_class_tmp_unattended", extra=extra)
    sp.assert_clean_start(proc, "tmp import (identity)")
    assert _identity_line(proc) == {
        "tmp_is_root": True,
        "eph_is_tmp": True,
        "eph_root_is_tmp": True,
        "root_is_one_instance": True,
    }

    extra = "print('IDENTITY=' + json.dumps({'eph_is_root': mod.SiblingUnavailable is mod._budget.SiblingUnavailable}))\n"
    proc = sp.run_probe(staged / MAINTENANCE, "disk_class_ephemeral", extra=extra)
    sp.assert_clean_start(proc, "ephemeral import (identity)")
    assert _identity_line(proc) == {"eph_is_root": True}


# ---------------------------------------------------------------------------
# B(i). The guard that was dead code now CATCHES a refusal raised INSIDE the
#       ephemeral import.  The refusal must CROSS modules, so it has to be
#       raised by the REAL ephemeral file from the REAL loader: the staged
#       ephemeral is the shipped file with ONE mutation — its detector sibling
#       load names a module that exists in NEITHER the staged layout nor the
#       live install (the janitors' fallback search dir names the live
#       install, so merely dropping a declared sibling would be masked by it
#       on this host).  Pre-fix, this scenario crashed tmp_unattended at import
#       with the ephemeral module's own unrelated SiblingUnavailable class.
# ---------------------------------------------------------------------------
def _unloadable_ephemeral(tmp_path_factory, tag: str) -> Path:
    """The shipped ephemeral file with ONE mutation: its detector load names a
    module absent from the staged layout AND the live install, so the family's
    typed refusal is raised INSIDE the ephemeral import."""
    src = (REPO_ROOT / MAINTENANCE / "disk_class_ephemeral.py").read_text(encoding="utf-8")
    needle = '_load_sibling("disk_inflight_detector"'
    assert src.count(needle) == 1, "the mutant anchor must be unique"
    mutant = tmp_path_factory.mktemp(tag) / "disk_class_ephemeral.py"
    mutant.write_text(src.replace(needle, '_load_sibling("disk_inflight_detector__absent"'), encoding="utf-8")
    return mutant


def test_tmp_unattended_guard_catches_refusal_raised_inside_ephemeral(tmp_path_factory):
    mutant = _unloadable_ephemeral(tmp_path_factory, "mutant-ephemeral")

    staged = sp.stage_payload(
        tmp_path_factory.mktemp("staged-unloadable-ephemeral"),
        add={f"{MAINTENANCE}/disk_class_ephemeral.py": mutant},
    )
    maint = staged / MAINTENANCE
    extra = (
        "print('IDENTITY=' + json.dumps({\n"
        "  'ephemeral_is_none': mod._ephemeral is None,\n"
        "  'reason': mod._ephemeral_unavailable_reason,\n"
        "}))\n"
    )
    proc = sp.run_probe(maint, "disk_class_tmp_unattended", extra=extra)
    sp.assert_clean_start(proc, "tmp import with an unloadable ephemeral sibling")
    state = _identity_line(proc)
    assert state["ephemeral_is_none"] is True, "the optional-sibling guard did not catch the refusal"
    assert "disk_inflight_detector__absent.py not found" in (state["reason"] or "")
    assert "disk_class_ephemeral unavailable" in proc.stderr
    assert "disk_inflight_detector__absent.py not found" in proc.stderr
    # ... and the janitor still STARTS (its documented fallback census).
    sp.assert_clean_start(
        sp.run_script(maint / "disk_class_tmp_unattended.py", "--help"),
        "tmp --help with a degraded optional sibling",
    )


# ---------------------------------------------------------------------------
# B(ii). POST-CLOSURE: ``scripts/pytest_scratch.py`` is a DECLARED member, so
#        the real layout carries the precedent and the degrade branch is
#        unreachable there (proved below).  The degrade itself is exercised
#        through the explicit per-file ``drop`` — deterministic on any host,
#        never a coupling to the live install.
# ---------------------------------------------------------------------------
def test_ephemeral_degrades_fail_closed_without_pytest_scratch(tmp_path_factory, tmp_path):
    # Deterministic on ANY host: the drop is an explicit per-file delta
    # against the REAL declared list (not a coupling to the live install).
    assert PYTEST_SCRATCH_REL in sp.family_paths(), (
        "the precedent is a declared member now; the degrade variant is the "
        "explicit drop of it"
    )
    staged = sp.stage_payload(tmp_path_factory.mktemp("staged-no-scratch"), drop=(PYTEST_SCRATCH_REL,))
    assert not (staged / PYTEST_SCRATCH_REL).exists()
    script = staged / MAINTENANCE / "disk_class_ephemeral.py"
    root, unit = _ephemeral_fixture(tmp_path)

    # MEASURE: proceeds (never a no-op), reason RECORDED in the report + stderr.
    proc = sp.run_script(script, str(root), "--json")
    sp.assert_clean_start(proc, "degraded measure pass")
    report = json.loads(proc.stdout)
    reason = report["scratch_precedent_unavailable"]
    assert reason and "pytest_scratch.py not found" in reason, report
    assert "DEGRADED" in proc.stderr and "pytest_scratch" in proc.stderr
    assert report["allocation"]["scratch_keep"] is None, "a re-declared keep count is forbidden"
    assert report["candidates"], "the fixture must produce at least one candidate"
    for cand in report["candidates"]:
        # The vocabulary is unknown, so even a MARKED unit reads UNMARKED:
        # liveness UNKNOWN ⇒ structurally never reclaimable.
        assert cand["liveness_legs"].get("creator_pid_marker") == "UNKNOWN", cand
        assert cand["decision"] != "reclaimable", cand

    # APPLY: refused (rc 2) BEFORE any removal, with the refusal recorded.
    proc = sp.run_script(script, str(root), "--apply", "--json")
    assert proc.returncode == 2, f"expected the degraded refusal, got rc={proc.returncode}\n{proc.stderr[-2000:]}"
    report = json.loads(proc.stdout)
    assert report["refusal"] == "scratch-precedent-unavailable:apply-refused-nothing-removed"
    assert report["removed"] == [] and report["selected"] == []
    assert unit.is_dir() and (unit / "artifact.txt").is_file(), "NOTHING may be deleted on disk"


def test_real_layout_ships_the_precedent_and_takes_the_full_vocabulary(staged, tmp_path):
    """POST-CLOSURE positive: the REAL staged layout carries the precedent."""
    assert (staged / PYTEST_SCRATCH_REL).is_file(), "the full layout must ship scripts/pytest_scratch.py"
    script = staged / MAINTENANCE / "disk_class_ephemeral.py"
    root, _unit = _ephemeral_fixture(tmp_path)
    proc = sp.run_script(script, str(root), "--json")
    sp.assert_clean_start(proc, "full-vocabulary measure pass")
    report = json.loads(proc.stdout)
    assert report["scratch_precedent_unavailable"] is None
    assert report["allocation"]["scratch_keep"] == 3, "the keep count comes from the precedent, never a copy"
    assert "DEGRADED" not in proc.stderr, proc.stderr


def test_real_layout_takes_no_degrade_branch(staged):
    """The degrade branch is UNREACHABLE in the real layout (closure in)."""
    for name in ("disk_class_ephemeral", "disk_class_tmp_unattended"):
        proc = sp.run_probe(staged / MAINTENANCE, name)
        sp.assert_clean_start(proc, f"{name} import in the real layout")
        assert "DEGRADED" not in proc.stderr, (
            f"{name} took a degrade branch in the real layout:\n{proc.stderr}"
        )
        payload = sp.probe_json(proc)
        assert not sp.foreign_modules(payload["loaded"], staged), payload["loaded"]
        scratch = [p for p in payload["loaded"] if p.endswith("pytest_scratch.py")]
        assert scratch, f"{name} did not load the shipped precedent: {payload['loaded']}"
        assert scratch[0].startswith(str(staged)), scratch


def test_tmp_reports_the_degrade_reason_in_its_json_result(tmp_path_factory, tmp_path):
    """N1: a degraded pass says so in its RESULT, not only on stderr."""
    mutant = _unloadable_ephemeral(tmp_path_factory, "mutant-ephemeral-json")
    staged = sp.stage_payload(
        tmp_path_factory.mktemp("staged-unloadable-ephemeral-json"),
        add={f"{MAINTENANCE}/disk_class_ephemeral.py": mutant},
    )
    root = tmp_path / "tmp-root"
    root.mkdir()
    # DEFAULT DRY-RUN (no --apply, no --confirm-tmp-sweep).
    proc = sp.run_script(
        staged / MAINTENANCE / "disk_class_tmp_unattended.py", "--root", str(root), "--json"
    )
    sp.assert_clean_start(proc, "tmp dry-run --json with a degraded optional sibling")
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    reason = data["ephemeral_unavailable_reason"]
    assert reason and "disk_inflight_detector__absent.py not found" in reason, data
    assert "disk_class_ephemeral unavailable" in proc.stderr
