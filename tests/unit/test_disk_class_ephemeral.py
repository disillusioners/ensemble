"""Unit tests for the ``.ephemeral/`` janitor class (measure-only v1).

``scripts/maintenance/disk_class_ephemeral.py`` — the class lives in its OWN
module and CONSUMES the sibling surface (``disk_class_budget``,
``disk_reclaim_eligibility``, ``disk_velocity``, ``disk_inflight_detector``,
``pytest_scratch``); it re-implements NOTHING.  These tests pin:

  * the derived allocation (``floor(B/n)``, remainder = class headroom) and
    the derived age (``max_descendant_mtime`` / ``st_btime`` with the mtime
    fallback RECORDED);
  * the FIVE sibling legs (ownership / liveness / unpushed-for-real /
    trackedness cleanliness / registration + the ONE six-condition local
    override);
  * the tap/pump policy and the pump's NEVER list;
  * the MEASURE-ONLY interlock (``--apply`` refuses rc=2 while
    ``byte_budget == 0``) and OI-11 (measure proceeds with ownership
    UNKNOWN; exit 3 is the APPLY path only);
  * the ONE event kind (``run-residue``), the five ``DiskEvent.as_dict()``
    keys, ``bytes_total`` EXPLICIT = the delta, and the read-modify-write
    under ``fcntl.flock`` transport;
  * the census edits (a)+(c) — the in-place row edit and the executor-family
    declaration — ATOMIC with the module (BL-3: declaration-only; the
    stamp/floor re-pin is the Phase-7 floor-bump, NOT this lane).

HARD RULES honoured by every fixture here:
  * No test touches /home/nea, the real repos, or the install tree.
  * Every filesystem fixture is built under ``tmp_path``; every git probe
    is injected (or runs in a throwaway ``git init`` repo under tmp_path).
  * Every time-dependent assertion uses an INJECTED clock value.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_class_ephemeral.py"
MAINTENANCE_DIR = REPO_ROOT / "scripts" / "maintenance"
POLICY_PATH = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
FAMILY_SH = REPO_ROOT / "scripts" / "upgrade" / "executor_family.sh"
MIRROR_PY = REPO_ROOT / "daemon" / "tools" / "upgrade_journal.py"
DECLARATION_TEST = REPO_ROOT / "tests" / "unit" / "test_disk_executor_family_declaration.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load("disk_class_ephemeral_under_test", SCRIPT_PATH)
budget = _load("disk_class_budget_under_test_janitor", MAINTENANCE_DIR / "disk_class_budget.py")
elig = _load("disk_reclaim_eligibility_under_test_janitor", MAINTENANCE_DIR / "disk_reclaim_eligibility.py")
velocity = _load("disk_velocity_under_test_janitor", MAINTENANCE_DIR / "disk_velocity.py")

FULL_TABLE = elig.ProcessTable(rows=(), visibility="full")

EXIT_OK = 0
EXIT_USAGE_REFUSED = 2
EXIT_CENSUS_INCOMPLETE = 3
EXIT_BECAME_UNSAFE = 4
EXIT_REMOVAL_FAILED = 5


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
class StubEntry:
    """A budget row with a TEST byte budget (the real row stays budget=0)."""

    def __init__(self, byte_budget: int):
        self.class_key = mod.CLASS_KEY
        self.measured_bytes = None
        self.byte_budget = byte_budget
        self.measured_label = "UNMEASURED"
        self.guard = "test"
        self.needs = "test"
        self.provenance = "test"
        self.measured = False
        self.executability = "not-executable"


@pytest.fixture
def armed_budget(monkeypatch):
    """Give the pass a NON-ZERO test budget (the interlock tests use the real 0).

    5 bytes: the standard 2×10-byte fixture tree is OVER this budget, so the
    apply flow reaches selection.  Tests needing a different number mutate
    the returned stub (run_pass reads the entry at runtime)."""
    stub = StubEntry(5)
    monkeypatch.setattr(mod, "ephemeral_entry", lambda: stub)
    return stub


def no_btime(monkeypatch):
    """Hide ``st_birthtime`` from ``os.lstat`` so the mtime fallback is
    deterministic on hosts whose filesystem (or Python statx) supplies a
    birth time.  The wrapper delegates EVERYTHING else unchanged."""
    real_lstat = os.lstat

    class NoBtimeStat:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, name):
            if name == "st_birthtime":
                raise AttributeError(name)
            return getattr(self._st, name)

    def fake_lstat(path, *a, **kw):
        return NoBtimeStat(real_lstat(path, *a, **kw))

    monkeypatch.setattr(os, "lstat", fake_lstat)


def make_runner(
    *,
    tracked=False,
    ignored=True,
    unpushed=0,
    worktrees=None,
    ls_rc=None,
    ignore_rc=None,
    calls=None,
):
    """An injectable git runner answering the read-only probes.

    ``calls`` (when given a list) records every ``args`` tuple so the tests
    can pin that the janitor never issues a mutating git command.
    """
    seen_worktrees = list(worktrees or [])

    def run(args, cwd):
        if calls is not None:
            calls.append(tuple(args))
        verb = args[0]
        if verb == "ls-files":
            if ls_rc is not None:
                return (ls_rc, "")
            return ((0, "") if tracked else (1, ""))
        if verb == "check-ignore":
            if ignore_rc is not None:
                return (ignore_rc, "")
            return ((0, "") if ignored else (1, ""))
        if verb == "rev-list":
            return (0, f"{unpushed}\n")
        if verb == "worktree":
            out = "".join(f"worktree {w}\n\n" for w in seen_worktrees)
            return (0, out)
        raise AssertionError(f"unexpected git verb {verb!r} — the janitor must stay read-only")

    return run


def census_rows(repo, state: str, **extra):
    row = {"path": str(repo), "state": state, "slug": "demo"}
    row.update(extra)
    return {"wt.claim.demo": row}


def write_census(tmp_path: Path, rows: dict) -> str:
    census_file = tmp_path / "census.json"
    census_file.write_text(json.dumps(rows), encoding="utf-8")
    return str(census_file)


def make_tree(repo: Path, agent: str = "coder", layout=("a.txt", "sub/b.txt")) -> Path:
    """``<repo>/.ephemeral/`` with ``<repo>/.ephemeral/<agent>/`` content.

    Returns the ``.ephemeral/`` ROOT — the only thing the janitor accepts.
    """
    root = repo / ".ephemeral"
    subtree = root / agent
    for rel in layout:
        target = subtree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x" * 10, encoding="utf-8")
    return root


def make_probes(repo: Path, runner) -> mod.Probes:
    return mod.Probes(repo_root=str(repo), runner=runner, process_table=FULL_TABLE)


def unit_candidate(path, subtree, size: int = 10, age: float = 100.0) -> mod.UnitCandidate:
    return mod.UnitCandidate(path=str(path), subtree=str(subtree), bytes=size, age_s=age, age_basis="mtime-fallback:file-mtime")


# ---------------------------------------------------------------------------
# TestSingleClassKey
# ---------------------------------------------------------------------------
class TestSingleClassKey:
    def test_class_key_set_has_exactly_one_ephemeral_key(self):
        ephemeral_keys = [k for k in budget.CLASS_KEYS if "ephemeral" in k]
        assert ephemeral_keys == ["ephemeral-dir"]
        # the second-class idea is REJECTED — never a second key
        assert "ephemeral-agent-artifacts" not in budget.CLASS_KEYS
        assert mod.CLASS_KEY == "ephemeral-dir"

    def test_reserved_row_is_edited_in_place(self):
        entry = budget.entry_for("ephemeral-dir")
        # EDITED, not a new row: the guard/provenance speak in the janitor's
        # own words and name the janitor module.
        assert "never reclaim a live lane's subtree" in entry.guard
        assert "disk_class_ephemeral.py" in entry.provenance
        assert "EDITED IN PLACE" in entry.provenance
        # needs must NOT cite the row's own guard line
        assert "never reclaim a live lane's subtree" not in entry.needs

    def test_registration_patch_retargets_policy_doc_class_9(self):
        text = POLICY_PATH.read_text(encoding="utf-8")
        # Class 9 — NOT Class 8 or Class 11 (the sibling renumbered at v1.3.3:
        # the new /tmp first-level class took Class 3, pushing `.ephemeral/`
        # from Class 8 to Class 9 and leak detection from Class 10 to 11).
        assert "### Class 9 — the `.ephemeral/` class name — not-executable" in text
        assert "### Class 11 — leak detection" in text

    def test_registration_patch_preserves_the_commission_substring(self):
        text = POLICY_PATH.read_text(encoding="utf-8")
        assert ".ephemeral/ commission (5f863964)" in text
        # the phrase the sibling's own guard rejects must never appear
        assert ("Emperor " "class ruling") not in text  # parts-assembled: the pin stays non-contiguous


# ---------------------------------------------------------------------------
# TestMeasureOnlyInterlock
# ---------------------------------------------------------------------------
class TestMeasureOnlyInterlock:
    def test_apply_refuses_while_byte_budget_is_zero(self, tmp_path):
        root = make_tree(tmp_path)
        rc, report = mod.run_pass(str(root), census_path=None, apply=True)
        assert rc == EXIT_USAGE_REFUSED
        assert report["refusal"] == "byte-budget-zero:measure-only-until-the-class-ruling"
        assert report["removed"] == []
        # the default run is dry-run/measure-only: no flag, no refusal
        rc_measure, report_measure = mod.run_pass(str(root), census_path=None, apply=False)
        assert rc_measure == EXIT_OK
        assert "refusal" not in report_measure

    def test_dry_run_reports_measurement_without_removing(self, tmp_path):
        root = make_tree(tmp_path)
        census = write_census(tmp_path, census_rows(tmp_path, "active"))
        rc, report = mod.run_pass(str(root), census_path=census, apply=False)
        assert rc == EXIT_OK
        assert report["allocation"]["measured_total"] > 0
        assert report["allocation"]["share_per_subtree"] >= 0
        assert report["candidates"], "the measure pass reports its candidates"
        assert all(os.path.exists(c["path"]) for c in report["candidates"])
        assert report["removed"] == []
        assert report["events_emitted"] == 0

    def test_measure_only_state_cannot_silently_become_armed(self):
        # the tripwire: while the ruling authority has not ruled, the row stays budget=0
        entry = budget.entry_for("ephemeral-dir")
        assert entry.byte_budget == 0
        assert entry.measured_bytes is None
        assert entry.measured_label == "UNMEASURED"
        assert entry.executability == "not-executable"
        assert budget.EXPECTED_POLICY_VERSION == "1.3.3"


# ---------------------------------------------------------------------------
# TestAllocationAndAge
# ---------------------------------------------------------------------------
class TestAllocationAndAge:
    def test_equal_share_floor_division_with_remainder_as_headroom(self):
        assert mod.compute_subtree_shares(10, 3) == (3, 1)
        assert mod.compute_subtree_shares(9, 3) == (3, 0)
        assert mod.compute_subtree_shares(0, 4) == (0, 0)
        assert mod.compute_subtree_shares(1000, 0) == (0, 1000)
        share, headroom = mod.compute_subtree_shares(1001, 2)
        assert share * 2 + headroom == 1001
        assert headroom == 1  # remainder is headroom, never allocated

    def test_allocation_reported_derived_from_the_runtime_budget(self, tmp_path, armed_budget):
        armed_budget.byte_budget = 1001
        root = make_tree(tmp_path)
        rc, report = mod.run_pass(str(root), census_path=None, apply=False)
        alloc = report["allocation"]
        assert alloc["subtree_count"] == 1
        assert alloc["share_per_subtree"] == 1001  # floor(1001/1)
        assert alloc["class_headroom"] == 0
        assert alloc["measured_total"] == sum(
            mod.measured_subtree_bytes(str(root)).values()
        )

    def test_age_uses_max_descendant_mtime_or_btime(self, tmp_path, monkeypatch):
        now = 1_000_000.0
        agent = tmp_path / ".ephemeral" / "coder"
        deep = agent / "deep"
        deep.mkdir(parents=True)
        old = deep / "old.txt"
        old.write_text("x", encoding="utf-8")
        os.utime(old, (now - 5000, now - 5000))
        # the agent dir's OWN mtime is clobbered-fresh: the age must NOT read it
        os.utime(agent, (now, now))

        real_lstat = os.lstat

        class WrapStat:
            def __init__(self, st, btime="__absent__"):
                self._st = st
                self._btime = btime

            def __getattr__(self, name):
                if name == "st_birthtime":
                    if self._btime == "__absent__":
                        raise AttributeError(name)
                    return self._btime
                return getattr(self._st, name)

        def fake_lstat(path, *a, **kw):
            return WrapStat(real_lstat(path, *a, **kw))

        # (1) no birth time available ⇒ the mtime fallback, RECORDED
        monkeypatch.setattr(os, "lstat", fake_lstat)
        age, basis = mod.unit_age_seconds(str(agent), now)
        assert age == pytest.approx(5000.0, abs=1.0)
        assert basis == "mtime-fallback:max-descendant-mtime"
        file_age, file_basis = mod.unit_age_seconds(str(old), now)
        assert file_age == pytest.approx(5000.0, abs=1.0)
        assert file_basis == "mtime-fallback:file-mtime"

        # (2) when the filesystem supplies st_birthtime, it WINS
        def fake_lstat_btime(path, *a, **kw):
            return WrapStat(real_lstat(path, *a, **kw), btime=now - 777.0)

        monkeypatch.setattr(os, "lstat", fake_lstat_btime)
        bage, bbasis = mod.unit_age_seconds(str(old), now)
        assert bage == pytest.approx(777.0, abs=1.0)
        assert bbasis == "st_btime"

    def test_floors_are_aliases_of_sibling_constants(self):
        # 6 h universal floor == disk_reclaim_eligibility.DEFAULT_STALE_AFTER_S
        assert mod.UNIVERSAL_FLOOR_S == mod._elig.DEFAULT_STALE_AFTER_S == 21600.0
        # 24 h class threshold == disk_inflight_detector.RECENT_LANE_WINDOW_HOURS
        assert mod.CLASS_AGE_THRESHOLD_S == mod._detector.RECENT_LANE_WINDOW_HOURS * 3600 == 86400
        # scratch keep-3 == pytest_scratch.DEFAULT_KEEP
        assert mod.SCRATCH_KEEP == mod._scratch.DEFAULT_KEEP == 3
        # the liveness leg speaks in the detector's OWN vocabulary
        assert mod.OWNER_ENGAGED_STATES == frozenset(mod._detector.ENGAGED_INSTANCE_STATES)
        assert mod.OWNER_IDLE_GRACE_S == mod._detector.DEFAULT_IDLE_GRACE_S
        assert mod.OWNER_RECENT_WINDOW_HOURS == mod._detector.RECENT_LANE_WINDOW_HOURS


# ---------------------------------------------------------------------------
# TestFiveLegs
# ---------------------------------------------------------------------------
class TestFiveLegs:
    def test_ownership_unknown_refuses(self, tmp_path):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        # an unmappable census state ⇒ the lane's ownership is UNKNOWN ⇒ refusal
        census = write_census(tmp_path, census_rows(repo, "mysterious-state"))
        gate = mod.CensusGate.acquire(census)
        assert gate.complete
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert decision.reclaimable is False
        assert "ownership:unknown" in decision.unknowns
        assert receipt.ownership_verdict == elig.OWNERSHIP_UNKNOWN

    def test_ownership_live_is_a_blocker_and_not_owned_needs_a_complete_census(self, tmp_path):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        # LIVE ⇒ blocker
        gate_live = mod.CensusGate.acquire(write_census(tmp_path, census_rows(repo, "active")))
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate_live, probes, now=1_000.0)
        assert receipt.ownership_verdict == elig.OWNERSHIP_LIVE_LANE
        assert any(b.startswith("ownership:OWNED_BY_LIVE_LANE") for b in decision.blockers)
        # NOT_OWNED is permissive ONLY on a COMPLETE census — an empty census
        # file is an INCOMPLETE read ⇒ UNKNOWN ⇒ refusal
        empty_census = tmp_path / "empty.json"
        empty_census.write_text("{}", encoding="utf-8")
        gate_empty = mod.CensusGate.acquire(str(empty_census))
        assert gate_empty.complete is False
        decision_empty, _ = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate_empty, probes, now=1_000.0)
        assert decision_empty.reclaimable is False
        assert "ownership:unknown" in decision_empty.unknowns

    def test_incomplete_census_makes_the_pass_measure_with_ownership_unknown(self, tmp_path):
        # OI-11: no census source at all — the MEASURE pass proceeds with
        # ownership UNKNOWN and everything else computed.  Exit 0.
        root = make_tree(tmp_path)
        rc, report = mod.run_pass(str(root), census_path=None, apply=False)
        assert rc == EXIT_OK
        assert report["census_complete"] is False
        assert report["candidates"], "OI-11: the pass measures even with ownership UNKNOWN"
        assert all(c["ownership"] == elig.OWNERSHIP_UNKNOWN for c in report["candidates"])
        assert report["allocation"]["measured_total"] > 0

    def test_apply_exits_3_when_the_census_is_incomplete(self, tmp_path, armed_budget):
        root = make_tree(tmp_path)
        rc, report = mod.run_pass(str(root), census_path=None, apply=True)
        assert rc == EXIT_CENSUS_INCOMPLETE
        assert report["removed"] == []
        assert "census-incomplete" in report["refusal"]

    def test_liveness_uses_owner_engaged_states_and_creator_pid_marker(self, tmp_path, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)  # .ephemeral root
        subtree = root / "coder"
        marked = subtree / "a.txt"
        (subtree / ".session-pid").write_text("424242\n", encoding="utf-8")
        other = root / "other"
        (other / "sub").mkdir(parents=True)
        unmarked = other / "sub" / "b.txt"
        unmarked.write_text("x" * 10, encoding="utf-8")
        census = write_census(tmp_path, census_rows(repo, "closed"))
        gate = mod.CensusGate.acquire(census)
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))

        # an ENGAGED owner (the detector's vocabulary) ⇒ ALIVE ⇒ never reclaim
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        gate_engaged = mod.CensusGate.acquire(
            write_census(tmp_path, census_rows(repo, "running"))
        )
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(marked, subtree), gate_engaged, probes, now=1_000.0)
        assert receipt.liveness_verdict == elig.LIVENESS_ALIVE
        assert receipt.liveness_legs["owner_state"] == elig.LIVENESS_ALIVE
        assert decision.reclaimable is False

        # a live creator PID ⇒ ALIVE (the marker sits on the agent subtree)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: True)
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(marked, subtree), gate, probes, now=1_000.0)
        assert receipt.liveness_legs["creator_pid_marker"] == elig.LIVENESS_ALIVE
        assert receipt.liveness_verdict == elig.LIVENESS_ALIVE
        assert decision.reclaimable is False

        # an UNMARKED unit is NEVER reclaimed (structurally UNKNOWN ⇒ no-op)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unmarked, other), gate, probes, now=1_000.0)
        assert receipt.liveness_verdict == elig.LIVENESS_UNKNOWN
        assert receipt.liveness_legs["creator_pid_marker"] == elig.LIVENESS_UNKNOWN
        assert decision.reclaimable is False

        # marker present + PID dead + owner closed + nothing recent ⇒ DEAD
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(marked, subtree), gate, probes, now=1_000.0)
        assert receipt.liveness_verdict == elig.LIVENESS_DEAD
        assert decision.reclaimable is True

    def test_unpushed_evaluated_for_real_on_the_containing_checkout(self, tmp_path, monkeypatch):
        # a REAL throwaway repo: the per-tree count is evaluated for real
        repo = tmp_path / "repo"
        repo.mkdir()

        def git(*args):
            proc = subprocess.run(
                ["git", *args], cwd=str(repo), capture_output=True, text=True,
                env={
                    **os.environ,
                    "GIT_CONFIG_GLOBAL": str(repo / "no-gitconfig"),
                    "GIT_CONFIG_SYSTEM": "/dev/null",
                    "HOME": str(tmp_path),
                    "GOMODCACHE": "/home/nea/go/pkg/mod",
                    "GOCACHE": "/home/nea/.cache/go-build",
                },
                check=False, timeout=30,
            )
            assert proc.returncode == 0, proc.stderr
            return proc.stdout.strip()

        git("init", "-q", "-b", "latest")
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        (repo / "f0.txt").write_text("0", encoding="utf-8")
        git("add", ".gitignore", "f0.txt")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "c0")
        first = git("rev-parse", "HEAD")
        root = make_tree(repo)
        subtree = root / "coder"
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")  # ignored ⇒ untracked
        (repo / "f1.txt").write_text("1", encoding="utf-8")  # a TRACKED commit on top of c0
        git("add", "f1.txt")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "c1")
        git("update-ref", "refs/remotes/origin/latest", first)
        # sanity of the fixture itself: the per-tree count is 1
        assert git("rev-list", "--count", "origin/latest..HEAD") == "1"

        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        gate = mod.CensusGate.acquire(census)
        real_probes = mod.Probes(repo_root=str(repo), process_table=FULL_TABLE)  # the REAL runner
        unit = subtree / "a.txt"
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, real_probes, now=1_000.0)
        assert receipt.unpushed_verdict == elig.UNPUSHED_PRESENT
        assert any(b == "unpushed:1_commits" for b in decision.blockers)
        assert decision.reclaimable is False

        # and when the tree IS pushed: the leg is permissive (negative control)
        git("update-ref", "refs/remotes/origin/latest", git("rev-parse", "HEAD"))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, real_probes, now=1_000.0)
        assert receipt.unpushed_verdict == elig.UNPUSHED_NONE
        assert decision.reclaimable is True

    def test_cleanliness_is_a_trackedness_probe(self, tmp_path, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        gate = mod.CensusGate.acquire(census)

        # TRACKED ⇒ "durable content misfiled" ⇒ dirty ⇒ REFUSED
        probes = make_probes(repo, make_runner(tracked=True, ignored=True, worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert receipt.tracked is True
        assert "cleanliness:dirty" in decision.blockers
        assert decision.reclaimable is False

        # NOT IGNORED ⇒ dirty ⇒ REFUSED
        probes = make_probes(repo, make_runner(tracked=False, ignored=False, worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert receipt.ignored is False
        assert "cleanliness:dirty" in decision.blockers
        assert decision.reclaimable is False

        # an UNREADABLE probe (git rc=128) is UNKNOWN ⇒ refused
        probes = make_probes(repo, make_runner(ls_rc=128, worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert receipt.tracked is None
        assert decision.reclaimable is False

    def test_registration_local_override_under_the_six_conditions(self, tmp_path, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        gate = mod.CensusGate.acquire(census)

        def evaluate(**kw):
            probes = make_probes(repo, make_runner(worktrees=[str(repo)], **kw))
            return mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)

        # positive control: all six conditions hold ⇒ override fires, receipt records
        decision, receipt = evaluate()
        assert decision.reclaimable is True
        assert receipt.override_applied is True
        assert receipt.override_reason == mod.REGISTRATION_OVERRIDE_REASON
        assert receipt.registration_raw_verdict == elig.REGISTRATION_DESCENDANT
        assert "NEVER for a registered non-canonical worktree" in receipt.override_clause

        # condition (3): not ignored ⇒ NO override
        decision, receipt = evaluate(ignored=False)
        assert receipt.override_applied is False
        assert receipt.override_reason == ""
        assert decision.reclaimable is False

        # condition (4): tracked ⇒ NO override
        decision, receipt = evaluate(tracked=True)
        assert receipt.override_applied is False
        assert receipt.override_reason == ""
        assert "cleanliness:dirty" in decision.blockers

        # condition (6): another blocker (unpushed present) ⇒ NO override
        decision, receipt = evaluate(unpushed=3)
        assert receipt.override_applied is False
        assert receipt.override_reason == ""
        assert any(b.startswith("unpushed:") for b in decision.blockers)

        # condition (2): no .ephemeral segment ⇒ NO override
        outside = repo / "scratch" / "a.txt"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text("x" * 10, encoding="utf-8")
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(outside, outside.parent), gate, probes, now=1_000.0)
        assert receipt.override_applied is False
        assert decision.reclaimable is False

        # conditions (1)+(5): the unit ITSELF is a registered path (EXACT) ⇒ NO override
        probes = make_probes(repo, make_runner(worktrees=[str(unit)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert receipt.registration_raw_verdict == elig.REGISTRATION_EXACT_REGISTERED
        assert receipt.override_applied is False
        assert decision.reclaimable is False

    def test_override_never_fires_for_a_registered_non_canonical_worktree(self, tmp_path, monkeypatch):
        repo = tmp_path
        other_wt = tmp_path / "wt-sibling"
        subtree = other_wt / ".ephemeral" / "coder"
        subtree.mkdir(parents=True)
        unit = subtree / "a.txt"
        unit.write_text("x" * 10, encoding="utf-8")
        # a dead-PID CREATOR_PID_MARKER in the unit's container: liveness is
        # KNOWN (dead) — without it the unmarked-unit unknown would mask the
        # canonical-root condition this leg exists to pin (F-1).
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        gate = mod.CensusGate.acquire(census)
        # the containing registered path is the NON-CANONICAL worktree
        probes = make_probes(repo, make_runner(worktrees=[str(repo), str(other_wt)]))
        decision, receipt = mod.evaluate_unit_legs(unit_candidate(unit, subtree), gate, probes, now=1_000.0)
        assert receipt.liveness_verdict == elig.LIVENESS_DEAD  # the mask is off
        assert receipt.override_applied is False
        assert receipt.override_reason == ""
        assert receipt.registration_raw_verdict == elig.REGISTRATION_DESCENDANT
        assert any(b.startswith("registration:REGISTERED_DESCENDANT") for b in decision.blockers)
        assert decision.reclaimable is False


# ---------------------------------------------------------------------------
# TestTapAndPump — the pump's NEVER list
# ---------------------------------------------------------------------------
class TestTapAndPump:
    def _apply(self, repo, tmp_dir, census_state, **kw):
        census = write_census(Path(tmp_dir), census_rows(repo, census_state, **kw.pop("extra", None) or {}))
        rc, report = mod.run_pass(
            str(repo / ".ephemeral"),
            census_path=census,
            apply=True,
            remover=kw.pop("remover", None) or mod._remover,
        )
        return rc, report

    def test_pump_never_reclaims_on_age_or_size_alone(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        os.utime(unit, (1.0, 1.0))  # ancient AND the largest unit
        # over budget, ancient, big — but the owner never tapped (state active)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        rc, report = self._apply(repo, tmp_path, "active")
        assert report["allocation"]["over_budget"] is True
        assert report["removed"] == []
        assert all(c["decision"] != elig.RECLAIMABLE for c in report["candidates"])

    def test_quiet_owner_is_not_a_terminal_event(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        make_tree(repo)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        # a QUIET owner (ancient last activity, state still active) is NOT the tap
        census = write_census(tmp_path, census_rows(repo, "active", last_activity=1.0))
        rc, report = mod.run_pass(str(repo / ".ephemeral"), census_path=census, apply=True)
        assert report["removed"] == []
        assert all(c["ownership"] == elig.OWNERSHIP_LIVE_LANE for c in report["candidates"])

    def test_untapped_unit_is_never_reclaimed(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        make_tree(repo)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        # "claimed" is an ALIVE census state — the lane has NOT completed
        census = write_census(tmp_path, census_rows(repo, "claimed"))
        rc, report = mod.run_pass(str(repo / ".ephemeral"), census_path=census, apply=True)
        assert report["removed"] == []

    def test_tracked_file_and_agents_paths_are_never_reclaimed(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        # a TRACKED unit under .ephemeral/ is durable content misfiled
        census = write_census(tmp_path, census_rows(repo, "closed"))
        probes = make_probes(repo, make_runner(tracked=True, ignored=True, worktrees=[str(repo)]))
        gate = mod.CensusGate.acquire(census)
        decision, _ = mod.evaluate_unit_legs(unit_candidate(subtree / "a.txt", subtree), gate, probes, now=1_000.0)
        assert decision.reclaimable is False
        # an `.agents/` path is STRUCTURALLY out of reach: the janitor refuses
        # any root that is not a `.ephemeral/` root
        (repo / ".agents").mkdir(exist_ok=True)
        rc, report = mod.run_pass(str(repo / ".agents"), census_path=census, apply=True)
        assert rc == EXIT_USAGE_REFUSED
        assert "not-an-ephemeral-root" in report["error"]

    def test_never_writes_to_git(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        make_tree(repo)
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        calls: list[tuple] = []
        runner = make_runner(tracked=False, ignored=True, unpushed=0, worktrees=[str(repo)], calls=calls)
        probes = make_probes(repo, runner)
        mod.run_pass(str(repo / ".ephemeral"), census_path=census, apply=True, probes=probes)
        mutating = {"add", "commit", "push", "checkout", "reset", "clean", "rm", "merge", "rebase"}
        for args in calls:
            assert args[0] not in mutating, f"the janitor issued a mutating git command: {args}"
        assert {args[0] for args in calls} <= {"ls-files", "check-ignore", "rev-list", "worktree"}

    def test_never_deletes_the_ephemeral_root(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        removed: list[str] = []
        spy = lambda p: (removed.append(p), mod._remover(p))[1]
        rc, report = mod.run_pass(
            str(root), census_path=census, apply=True, remover=spy,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        assert rc == EXIT_OK
        assert report["removed"], "the passing world reclaims the units"
        assert str(root) not in removed, "NEVER the .ephemeral/ root"
        assert str(subtree) not in removed, "NEVER the agent subtree dir itself"
        assert all(p.startswith(str(subtree) + os.sep) for p in removed)
        assert os.path.isdir(root)

    def test_never_reclaims_to_a_percentage_target(self, tmp_path, armed_budget, monkeypatch):
        armed_budget.byte_budget = 1000  # excess must be smaller than every candidate
        repo = tmp_path
        root = make_tree(repo, layout=("big.txt", "small.txt"))
        subtree = root / "coder"
        (subtree / "big.txt").write_text("x" * 900, encoding="utf-8")
        (subtree / "small.txt").write_text("x" * 200, encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        rc, report = mod.run_pass(str(root), census_path=census, apply=True)
        measured = report["allocation"]["measured_total"]
        excess = report["allocation"]["excess_bytes"]
        assert excess == measured - armed_budget.byte_budget
        # the bound is the class EXCESS only — never a percentage of the disk
        assert report["selected_bytes"] <= excess
        assert "ceiling_pct" not in json.dumps(report)
        # with excess < every candidate, NOTHING is selected — the excess is
        # the bound, and a percentage never widens it
        assert report["removed"] == []

    def test_never_reclaims_a_registered_non_canonical_worktree(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        other_wt = tmp_path / "wt-sibling"
        subtree = other_wt / ".ephemeral" / "coder"
        subtree.mkdir(parents=True)
        (subtree / "a.txt").write_text("x" * 10, encoding="utf-8")
        os.utime(subtree / "a.txt", (1.0, 1.0))
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        removed: list[str] = []
        spy = lambda p: (removed.append(p), mod._remover(p))[1]
        rc, report = mod.run_pass(
            str(other_wt / ".ephemeral"),
            census_path=census,
            apply=True,
            probes=make_probes(repo, make_runner(worktrees=[str(repo), str(other_wt)])),
            remover=spy,
        )
        assert removed == []
        assert report["removed"] == []
        assert all(
            any(b.startswith("registration:REGISTERED_DESCENDANT") for b in c["blockers"])
            for c in report["candidates"]
        )

    def test_live_lane_subtree_never_reclaimed(self, tmp_path, armed_budget, monkeypatch):
        # B-5: an OWNED_BY_LIVE_LANE subtree is NEVER reclaimed even when it is
        # the oldest and the largest thing in the tree.
        repo = tmp_path
        root = make_tree(repo)
        subtree = root / "coder"
        unit = subtree / "a.txt"
        (subtree / "sub" / "b.txt").write_text("x" * 500, encoding="utf-8")
        os.utime(unit, (1.0, 1.0))
        os.utime(subtree / "sub" / "b.txt", (2.0, 2.0))
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "active"))
        removed: list[str] = []
        spy = lambda p: (removed.append(p), mod._remover(p))[1]
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))
        rc, report = mod.run_pass(str(root), census_path=census, apply=True, remover=spy, probes=probes)
        assert report["allocation"]["over_budget"] is True
        assert removed == []
        assert report["removed"] == []
        # negative control: the SAME subtree with a DEAD owner IS selectable
        census_dead = write_census(tmp_path, census_rows(repo, "closed"))
        rc, report = mod.run_pass(str(root), census_path=census_dead, apply=True, remover=spy, probes=probes)
        assert report["selected"], "the dead-owner world selects the units"
        assert report["removed"], "the dead-owner world reclaims"

    def test_oldest_first_over_the_select_by_bytes_set(self, tmp_path, armed_budget, monkeypatch):
        no_btime(monkeypatch)  # pin the mtime fallback so utime drives the order
        repo = tmp_path
        root = make_tree(repo, layout=("m.txt", "n.txt", "o.txt"))
        subtree = root / "coder"
        for name, ts in (("m.txt", 100.0), ("n.txt", 300.0), ("o.txt", 200.0)):
            os.utime(subtree / name, (ts, ts))
        (subtree / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        removed: list[str] = []
        spy = lambda p: (removed.append(p), mod._remover(p))[1]
        rc, report = mod.run_pass(
            str(root), census_path=census, apply=True, remover=spy,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        assert rc == EXIT_OK
        selected = [os.path.basename(p) for p in report["selected"]]
        # oldest-first removal order over the sibling's selected set
        assert selected[:3] == ["m.txt", "o.txt", "n.txt"]
        assert [os.path.basename(p) for p in report["removed"]][:3] == selected[:3]
        # the unit is the DEEPEST classified leaf — never the root, never the agent dir
        paths = [c["path"] for c in report["candidates"]]
        assert all(os.path.basename(p) for p in paths)
        assert str(root) not in paths and str(subtree) not in paths

    def test_root_set_is_canonical_checkout_plus_roots_outside_registered_worktrees(self, tmp_path, armed_budget, monkeypatch):
        # the canonical checkout's .ephemeral/ is IN scope (override fires);
        # a root INSIDE a registered non-canonical worktree is OUT of scope
        # (pinned by test_never_reclaims_a_registered_non_canonical_worktree).
        repo = tmp_path
        canonical_root = make_tree(repo)
        (canonical_root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        probes = make_probes(repo, make_runner(worktrees=[str(repo)]))
        rc, report = mod.run_pass(str(canonical_root), census_path=census, apply=True, probes=probes)
        assert rc == EXIT_OK
        assert report["removed"], "the canonical checkout's .ephemeral/ is the janitor's target"


# ---------------------------------------------------------------------------
# TestApplyRecheck
# ---------------------------------------------------------------------------
class TestApplyRecheck:
    def test_apply_rechecks_before_each_removal(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        (root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        # the world FLIPS between selection and removal: the ignore line
        # disappears after the first probe ⇒ the recheck must refuse
        flips = {"n": 0}
        base = make_runner(tracked=False, ignored=True, unpushed=0, worktrees=[str(repo)])

        def run(args, cwd):
            if args[0] == "check-ignore":
                flips["n"] += 1
                if flips["n"] > 1:
                    return (1, "")  # no longer ignored ⇒ dirty
                return (0, "")
            return base(args, cwd)

        removed: list[str] = []
        spy = lambda p: (removed.append(p), mod._remover(p))[1]
        rc, report = mod.run_pass(
            str(root), census_path=census, apply=True,
            probes=make_probes(repo, run), remover=spy,
        )
        assert rc == EXIT_BECAME_UNSAFE
        assert report["became_unsafe"], "the recheck caught the candidate that became unsafe"
        assert report["removed"] == []
        assert removed == []


# ---------------------------------------------------------------------------
# TestEvents
# ---------------------------------------------------------------------------
class TestEvents:
    def test_only_run_residue_event_kind_is_emitted(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        (root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        events = tmp_path / "events.json"
        rc, report = mod.run_pass(
            str(root), census_path=census, events_path=str(events), apply=True,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        assert rc == EXIT_OK
        assert report["events_emitted"] == 1
        records = json.loads(events.read_text(encoding="utf-8"))["events"]
        assert len(records) == 1
        assert records[0]["kind"] == "run-residue"
        assert mod.EVENT_KIND in velocity.KNOWN_EVENT_KINDS
        assert mod.EVENT_KIND == "run-residue"
        # a measure-only pass emits NOTHING
        events2 = tmp_path / "events2.json"
        rc, report = mod.run_pass(str(root), census_path=census, events_path=str(events2), apply=False)
        assert report["events_emitted"] == 0
        assert not events2.exists()

    def test_event_has_exactly_the_five_disk_event_keys(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        (root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        events = tmp_path / "events.json"
        rc, report = mod.run_pass(
            str(root), census_path=census, events_path=str(events), apply=True,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        records = json.loads(events.read_text(encoding="utf-8"))["events"]
        expected_keys = set(velocity.DiskEvent(kind="run-residue").as_dict().keys())
        assert expected_keys == {"kind", "bytes_total", "bytes_per_hour", "observed_at", "detail"}
        assert set(records[0].keys()) == expected_keys
        # bytes_total = the DELTA reclaimed in THIS pass — parseable by the
        # sibling consumer WITHOUT tripping its absent-field 10 GiB default
        event, warning = velocity.parse_event(records[0])
        assert warning is None
        assert event.kind == "run-residue"
        assert event.bytes_total == report["bytes_reclaimed"]
        assert event.bytes_total != velocity.VELOCITY_EVENT_DEFAULTS["run-residue"]["bytes_total"]

    def test_every_emitted_event_carries_bytes_total(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        (root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        events = tmp_path / "events.json"
        rc, report = mod.run_pass(
            str(root), census_path=census, events_path=str(events), apply=True,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        records = json.loads(events.read_text(encoding="utf-8"))["events"]
        for record in records:
            assert "bytes_total" in record, "an ABSENT bytes_total reads as 10 GiB at the consumer"
            assert record["bytes_total"] == report["bytes_reclaimed"]
        # and the emitter always builds the delta explicitly
        record = mod.build_reclaim_event(12345, "d")
        assert record["bytes_total"] == 12345
        assert record["bytes_per_hour"] == 0.0

    def test_event_file_is_written_by_read_modify_write_under_lock(self, tmp_path):
        events = tmp_path / "events.json"
        events.write_text(json.dumps({"events": [{"kind": "stage-tree-cut", "bytes_total": 5}]}), encoding="utf-8")
        record = mod.build_reclaim_event(4321, "second")
        warnings = mod.append_event_record(str(events), record)
        assert warnings == []
        assert (tmp_path / "events.json.lock").exists(), "the transport locks <events-file>.lock"
        # the whole file still parses as JSON — a byte-append would corrupt it
        parsed, warn = mod._detector.read_event_records(str(events), state_path="")
        assert warn == []
        assert len(parsed) == 2
        assert parsed[1]["bytes_total"] == 4321
        # second append: both prior records survive (read-modify-write, not truncate)
        mod.append_event_record(str(events), mod.build_reclaim_event(77, "third"))
        parsed, _ = mod._detector.read_event_records(str(events), state_path="")
        assert [r["bytes_total"] for r in parsed] == [5, 4321, 77]
        # THE RED SHAPE this transport exists to prevent: a byte-level append
        # of the same record CORRUPTS the JSON the sibling reader parses
        corrupted = tmp_path / "corrupt.json"
        corrupted.write_text(json.dumps({"events": []}), encoding="utf-8")
        with open(corrupted, "ab") as fh:
            fh.write(json.dumps(record).encode("utf-8"))
        _rows, warn = mod._detector.read_event_records(str(corrupted), state_path="")
        assert warn, "byte-append corrupts the envelope — the transport must never do it"


# ---------------------------------------------------------------------------
# TestCensusAndPolicy — the (a)+(c) atomic evidence
# ---------------------------------------------------------------------------
def _heredoc(text: str, fn: str) -> list[str]:
    m = re.search(rf"^{re.escape(fn)}\(\)\s*\{{\s*\n\s*cat <<'EOF'\n(.*?)\nEOF", text, re.S | re.M)
    assert m, f"could not extract {fn}()"
    return [ln.strip() for ln in m.group(1).split("\n") if ln.strip()]


def _mirror(text: str) -> list[str]:
    m = re.search(r"EXECUTOR_FAMILY_PATHS[^=]*=\s*\((.*?)\n\)", text, re.S)
    assert m, "could not extract EXECUTOR_FAMILY_PATHS"
    out = []
    for ln in m.group(1).split("\n"):
        ln = ln.strip().rstrip(",").strip('"').strip("'")
        if ln:
            out.append(ln)
    return out


MEMBER = "scripts/maintenance/disk_class_ephemeral.py"


class TestCensusAndPolicy:
    def test_executor_family_declaration_edits_a_b_c(self):
        fam = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_paths")
        ex = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_exec_paths")
        mir = _mirror(MIRROR_PY.read_text(encoding="utf-8"))
        assert fam.count(MEMBER) == 1, "the shell list declares the module (edit c)"
        assert mir.count(MEMBER) == 1, "the daemon mirror declares the module (edit c)"
        assert ex.count(MEMBER) == 0, "the module is a non-exec .py — NEVER in the exec list"
        # the same ordering decision lives in the sibling declaration test
        decl = DECLARATION_TEST.read_text(encoding="utf-8")
        assert '"scripts/maintenance/disk_class_ephemeral.py",' in decl

    def test_registration_patch_a_preserves_the_row_shape(self):
        entry = budget.entry_for("ephemeral-dir")
        # ONLY guard/needs/provenance changed — everything else preserved
        assert entry.class_key == "ephemeral-dir"
        assert entry.measured_bytes is None
        assert entry.byte_budget == 0
        assert entry.measured is False
        assert entry.measured_label == "UNMEASURED"
        assert entry.executability == "not-executable"
        assert "5f863964" in entry.needs

    def test_shell_list_and_daemon_mirror_are_byte_parity(self):
        fam = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_paths")
        mir = _mirror(MIRROR_PY.read_text(encoding="utf-8"))
        assert fam == mir, "order or membership drifted between the shell list and the mirror"

    def test_strict_census_holds(self):
        fam = _heredoc(FAMILY_SH.read_text(encoding="utf-8"), "executor_family_paths")
        files = []
        for p in MAINTENANCE_DIR.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                files.append(p.relative_to(REPO_ROOT).as_posix())
        missing = [f for f in files if f not in fam]
        assert not missing, f"undeclared maintenance files (the census is STRICT): {missing}"

    def test_drift_tripwire_skip_predicate_does_not_silently_disable_guarding(self):
        # POK plan-body-ledger-agreement: the tripwire's skip predicate must
        # NOT fire — the policy frontmatter version and the module constant
        # agree, so the guard is ACTIVE (the four-file bump is ruling-gated).
        text = POLICY_PATH.read_text(encoding="utf-8")
        version = budget.parse_frontmatter_version(text)
        assert version == budget.EXPECTED_POLICY_VERSION == "1.3.3"
        assert budget.entry_for("ephemeral-dir") is not None

    def test_exit_codes_are_0_2_3_4_5(self):
        assert (mod.EXIT_OK, mod.EXIT_USAGE_REFUSED, mod.EXIT_CENSUS_INCOMPLETE, mod.EXIT_BECAME_UNSAFE, mod.EXIT_REMOVAL_FAILED) == (0, 2, 3, 4, 5)

    def test_exit_code_0_measure_and_5_removal_failed(self, tmp_path, armed_budget, monkeypatch):
        repo = tmp_path
        root = make_tree(repo)
        (root / "coder" / ".session-pid").write_text("999\n", encoding="utf-8")
        monkeypatch.setattr(mod, "_pid_alive", lambda pid: False)
        census = write_census(tmp_path, census_rows(repo, "closed"))
        rc, _ = mod.run_pass(str(root), census_path=census, apply=False)
        assert rc == EXIT_OK

        def boom(_path):
            raise OSError("disk gone")

        rc, report = mod.run_pass(
            str(root), census_path=census, apply=True, remover=boom,
            probes=make_probes(repo, make_runner(worktrees=[str(repo)])),
        )
        assert rc == EXIT_REMOVAL_FAILED
        assert report["removal_failed"]

    def test_exit_code_2_non_ephemeral_root(self, tmp_path):
        rc, report = mod.run_pass(str(tmp_path), census_path=None, apply=False)
        assert rc == EXIT_USAGE_REFUSED
        assert "not-an-ephemeral-root" in report["error"]
