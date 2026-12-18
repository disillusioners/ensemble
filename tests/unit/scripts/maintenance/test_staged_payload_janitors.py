"""Every janitor imports and STARTS from the STAGED payload — no repo sibling on sys.path.

ACCEPTANCE (commission ``disk-cleanup-v2``, DEBUG+FIX lane).  The shipped
payload was NOT dependency-closed: ``disk_class_ephemeral`` loads
``scripts/pytest_scratch.py`` unconditionally at import, but that file was not
a declared member — so importing any janitor from the staged payload crashed
with ``SiblingUnavailable`` (and tmp_unattended's optional-sibling guard could
not catch it, because every janitor file declared its OWN unrelated class of
that name).  Fixed: ``scripts/pytest_scratch.py`` is a declared member of the
shipped set, ONE canonical ``SiblingUnavailable`` is declared by the root
sibling ``disk_class_budget``, and the ephemeral janitor's DEGRADE is a
fail-closed, recorded guard for a layout that lacks the precedent (e.g. an
incomplete / pre-closure payload).

The staged layout here is derived from the packaging's OWN list
(``scripts/upgrade/executor_family.sh --paths``) — see ``_staged_payload.py``;
there is no second, hand-maintained list.  Every import runs in a SUBPROCESS
under ``python -I -S`` (no cwd, no site-packages, no ``PYTHON*`` env), so the
only non-stdlib entry on ``sys.path`` is the staged maintenance dir.

HOST INDEPENDENCE: the janitors' installed-layout fallback root is overridable
via ``ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR``; every subprocess launched from
``_staged_payload`` gets that var pointed at a path that DOES NOT EXIST (or,
in the one sentinel test, at an explicit scratch dir), so NO probe can resolve
a sibling from the live install — in any promote state, on any host.
:func:`_staged_payload.assert_probe_isolated` asserts that on EVERY isolation
probe.

NOTHING here arms a delete path: ``--confirm-tmp-sweep`` (tmp_unattended's
delete arm) is refused inside ``run_script`` itself, the tmp pass is the
default dry-run, and the one ``--apply`` is the ephemeral janitor's DEGRADED
refusal (rc 2 before any removal) whose test asserts the unit still exists.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _staged_payload as sp  # noqa: E402

REPO_ROOT = sp.REPO_ROOT
MAINTENANCE = "scripts/maintenance"
PYTEST_SCRATCH_REL = "scripts/pytest_scratch.py"

#: The janitors' default installed-layout fallback root (unset env var).
DEFAULT_SCRIPTS_DIR = "/home/nea/agents-ensemble/current/scripts"
DEFAULT_MAINTENANCE_DIR = "/home/nea/agents-ensemble/current/scripts/maintenance"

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

_DECLARES_CLASS = re.compile(r"^\s*class SiblingUnavailable\b", re.M)
_REEXPORTS_CLASS = re.compile(r"^SiblingUnavailable = _budget\.SiblingUnavailable\b", re.M)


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
    payload = sp.assert_probe_isolated(proc, staged, f"import {name}")
    assert payload["file"].startswith(str(staged)), payload["file"]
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
# F1.1. The installed-layout fallback override: unset = today's bytes;
#       set = consumed by BOTH janitors (one root, maintenance derived).
# ---------------------------------------------------------------------------
_FALLBACK_CONSTANTS_EXTRA = (
    "print('IDENTITY=' + json.dumps({\n"
    "  'scripts_dir': mod.INSTALLED_SCRIPTS_DIR,\n"
    "  'maint_dir': mod.INSTALLED_MAINTENANCE_DIR,\n"
    "}))\n"
)


def test_fallback_defaults_are_unchanged_when_env_unset(staged):
    """Unset env var = the exact bytes of the pre-override behaviour."""
    for name in ("disk_class_ephemeral", "disk_class_tmp_unattended"):
        proc = sp.run_probe(
            staged / MAINTENANCE, name, extra=_FALLBACK_CONSTANTS_EXTRA, unset_fallback=True
        )
        sp.assert_probe_isolated(proc, staged, f"{name} default fallback constants")
        assert _identity_line(proc) == {
            "scripts_dir": DEFAULT_SCRIPTS_DIR,
            "maint_dir": DEFAULT_MAINTENANCE_DIR,
        }


def test_fallback_override_is_consumed_by_both_janitors(staged, tmp_path):
    """ONE var names the installed scripts root; maintenance derives from it,
    and the override is ACTUALLY CONSUMED (a sentinel resolves from it)."""
    sim = tmp_path / "sim-fallback" / "scripts"
    sim.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / PYTEST_SCRATCH_REL, sim / "pytest_scratch.py")

    for name in ("disk_class_ephemeral", "disk_class_tmp_unattended"):
        proc = sp.run_probe(
            staged / MAINTENANCE, name, extra=_FALLBACK_CONSTANTS_EXTRA, fallback_dir=sim
        )
        # The full layout resolves every sibling from the staged tree FIRST, so
        # the override is never consulted for a load here — isolation holds.
        sp.assert_probe_isolated(proc, staged, f"{name} with the fallback override set")
        assert _identity_line(proc) == {
            "scripts_dir": str(sim),
            "maint_dir": str(sim / "maintenance"),
        }, "one var must drive BOTH the scripts root and the derived maintenance dir"


# ---------------------------------------------------------------------------
# B(i). ONE SiblingUnavailable across the family — the duplication cannot return
# ---------------------------------------------------------------------------
def test_only_the_root_sibling_declares_the_class():
    sources = {
        name: (REPO_ROOT / MAINTENANCE / f"{name}.py").read_text(encoding="utf-8")
        for name in sp.JANITORS
    }
    declarers = sorted(n for n, src in sources.items() if _DECLARES_CLASS.search(src))
    assert declarers == ["disk_class_budget"], (
        f"SiblingUnavailable must be declared by the root sibling ONLY, found: {declarers}"
    )
    for name in ("disk_class_ephemeral", "disk_class_tmp_unattended"):
        assert _REEXPORTS_CLASS.search(sources[name]), (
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
    sp.assert_probe_isolated(proc, staged, "tmp import (identity)")
    assert _identity_line(proc) == {
        "tmp_is_root": True,
        "eph_is_tmp": True,
        "eph_root_is_tmp": True,
        "root_is_one_instance": True,
    }

    extra = "print('IDENTITY=' + json.dumps({'eph_is_root': mod.SiblingUnavailable is mod._budget.SiblingUnavailable}))\n"
    proc = sp.run_probe(staged / MAINTENANCE, "disk_class_ephemeral", extra=extra)
    sp.assert_probe_isolated(proc, staged, "ephemeral import (identity)")
    assert _identity_line(proc) == {"eph_is_root": True}


# ---------------------------------------------------------------------------
# B(i). The guard that was dead code now CATCHES a refusal raised INSIDE the
#       ephemeral import.  The refusal must CROSS modules, so it has to be
#       raised by the REAL ephemeral file from the REAL loader: the staged
#       ephemeral is the shipped file with ONE mutation — its detector sibling
#       load names a module that exists in NEITHER the staged layout nor the
#       fallback (which every probe neutralizes).  Pre-fix, this scenario
#       crashed tmp_unattended at import with the ephemeral module's own
#       unrelated SiblingUnavailable class.
# ---------------------------------------------------------------------------
def _unloadable_ephemeral(tmp_path_factory, tag: str) -> Path:
    """The shipped ephemeral file with ONE mutation: its detector load names a
    module absent from the staged layout AND from any fallback, so the family's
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
    sp.assert_probe_isolated(proc, staged, "tmp import with an unloadable ephemeral sibling")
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
#        through the explicit per-file ``drop`` — its probes override the
#        installed-layout fallback to a nonexistent path, so it is
#        deterministic on any host, in any promote state.
# ---------------------------------------------------------------------------
def test_ephemeral_degrades_fail_closed_without_pytest_scratch(tmp_path_factory, tmp_path):
    # Deterministic on ANY host: the drop is an explicit per-file delta
    # against the REAL declared list; the fallback is neutralized by the probe.
    assert PYTEST_SCRATCH_REL in sp.family_paths(), (
        "the precedent is a declared member now; the degrade variant is the "
        "explicit drop of it"
    )
    staged = sp.stage_payload(tmp_path_factory.mktemp("staged-no-scratch"), drop=(PYTEST_SCRATCH_REL,))
    assert not (staged / PYTEST_SCRATCH_REL).exists()
    script = staged / MAINTENANCE / "disk_class_ephemeral.py"
    root, unit = _ephemeral_fixture(tmp_path)

    # IMPORT: degraded, isolated — nothing resolved from outside the staged tree.
    proc = sp.run_probe(staged / MAINTENANCE, "disk_class_ephemeral")
    payload = sp.assert_probe_isolated(proc, staged, "degraded ephemeral import (drop variant)")
    assert "DEGRADED" in proc.stderr and "pytest_scratch" in proc.stderr
    assert not any(p.endswith("pytest_scratch.py") for p in payload["loaded"]), payload["loaded"]

    # MEASURE (--json): proceeds (never a no-op), reason RECORDED in the report.
    proc = sp.run_script(script, str(root), "--json")
    sp.assert_clean_start(proc, "degraded measure pass")
    report = json.loads(proc.stdout)
    reason = report["scratch_precedent_unavailable"]
    assert reason and "pytest_scratch.py not found" in reason, report
    assert "refusal" not in report, "a measure pass never refuses"
    assert "DEGRADED" in proc.stderr and "pytest_scratch" in proc.stderr
    assert report["allocation"]["scratch_keep"] is None, "a re-declared keep count is forbidden"
    assert report["candidates"], "the fixture must produce at least one candidate"
    for cand in report["candidates"]:
        # The vocabulary is unknown, so even a MARKED unit reads UNMARKED:
        # liveness UNKNOWN ⇒ structurally never reclaimable.
        assert cand["liveness_legs"].get("creator_pid_marker") == "UNKNOWN", cand
        assert cand["decision"] != "reclaimable", cand

    # APPLY (--json): refused (rc 2) BEFORE any removal, with the refusal recorded
    # — the scratch gate fires, NOT the byte-budget-zero interlock.
    proc = sp.run_script(script, str(root), "--apply", "--json")
    assert proc.returncode == 2, f"expected the degraded refusal, got rc={proc.returncode}\n{proc.stderr[-2000:]}"
    assert "DEGRADED" in proc.stderr
    report = json.loads(proc.stdout)
    assert report["refusal"] == "scratch-precedent-unavailable:apply-refused-nothing-removed"
    assert "byte-budget-zero" not in report["refusal"]
    assert report["removed"] == [] and report["selected"] == []
    assert unit.is_dir() and (unit / "artifact.txt").is_file(), "NOTHING may be deleted on disk"


def test_drop_variant_degrades_even_when_a_live_like_fallback_has_the_precedent(
    tmp_path_factory, tmp_path, monkeypatch
):
    """F1 host-independence + V1: simulate the POST-PROMOTE state in scratch
    (a fallback root that DOES contain scripts/pytest_scratch.py).  A DIRECT
    probe pointed at it does NOT degrade (the override IS consumed); a DEFAULT
    probe whose OUTER env names it still degrades — the helper neutralizes the
    fallback, so no probe can reach a live-like dir."""
    staged = sp.stage_payload(tmp_path_factory.mktemp("staged-drop-sim"), drop=(PYTEST_SCRATCH_REL,))
    assert not (staged / PYTEST_SCRATCH_REL).exists()
    maint = staged / MAINTENANCE

    sim = tmp_path / "sim-post-promote" / "scripts"
    sim.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / PYTEST_SCRATCH_REL, sim / "pytest_scratch.py")

    extra = (
        "print('IDENTITY=' + json.dumps({\n"
        "  'degraded': mod.SCRATCH_PRECEDENT_UNAVAILABLE,\n"
        "  'scratch_file': (mod._scratch.__file__ if mod._scratch is not None else None),\n"
        "}))\n"
    )
    # (i) DIRECT: the var is consumed → the sentinel resolves from the sim root.
    proc = sp.run_probe(maint, "disk_class_ephemeral", extra=extra, fallback_dir=sim)
    sp.assert_clean_start(proc, "ephemeral with the fallback override at a sim install")
    state = _identity_line(proc)
    assert state["degraded"] is None, "the override must make the precedent resolvable"
    assert state["scratch_file"] is not None
    assert Path(state["scratch_file"]).resolve().is_relative_to(sim.resolve()), state["scratch_file"]
    assert "DEGRADED" not in proc.stderr
    payload = sp.probe_json(proc)
    assert not sp.live_install_hits(payload["loaded"]), payload["loaded"]

    # (ii) V1: the OUTER env names the live-like dir (as a post-promote host
    # might), but the DEFAULT staged probe overrides it to a nonexistent path →
    # the drop layout STILL degrades and resolves nothing from the sim.
    monkeypatch.setenv(sp.FALLBACK_ENV_VAR, str(sim))
    proc = sp.run_probe(maint, "disk_class_ephemeral", extra=extra)
    payload = sp.assert_probe_isolated(proc, staged, "drop layout with a live-like outer fallback")
    state = _identity_line(proc)
    assert "DEGRADED" in proc.stderr
    assert state["degraded"] and "pytest_scratch.py not found" in state["degraded"]
    assert state["scratch_file"] is None
    assert not any(p.endswith("pytest_scratch.py") for p in payload["loaded"]), payload["loaded"]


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
        payload = sp.assert_probe_isolated(proc, staged, f"{name} import in the real layout")
        assert "DEGRADED" not in proc.stderr, (
            f"{name} took a degrade branch in the real layout:\n{proc.stderr}"
        )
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
