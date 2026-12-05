"""REGRESSION FIXTURES for the disk RECLAIM-ELIGIBILITY core.

Four fixtures, each EXECUTABLE over the core in
``scripts/maintenance/disk_reclaim_eligibility.py``.  A fixture that cannot
fail is not a fixture: every class below builds the shape, runs the naive
reading that the trap enables, and asserts that the CORE refuses it.

FIXTURE 2 — "a vanished PID is not a dead run".
    The ari-room harness spawns ONE PROCESS PER SHARD.  PID 1635545
    (shard-6) died and the harness was reported dead — it had merely
    ADVANCED to shard-7 under a NEW PID.  Liveness must read the PROCESS
    TABLE AND the ARTIFACT WRITE TIMES AND the run's own PROGRESS FILE —
    never a single PID.

FIXTURE 3 — "clean + pushed != reclaimable".
    Nine pytest-basetemp-tap worktrees are CLEAN, PUSHED and
    ``origin/latest..HEAD = 0`` for every one — and they are the working
    checkouts of a RUNNING commission.  Removing one breaks the in-flight
    re-dispatch.  Reclaimability must consider LIVE LANE OWNERSHIP, not just
    tree hygiene.

FIXTURE 4 — the repo-global unpushed-count artifact.
    All nine worktrees share ONE object store and ONE ref namespace, so
    ``git log --branches --not --remotes`` returned a byte-identical
    "173 unpushed" in EVERY tree.  The per-tree truth is
    ``origin/latest..HEAD``.  A repo-global count must never be used as a
    per-candidate verdict.

FIXTURE 5 — "path names must be RESOLVED, not guessed".
    The briefing named ``ensemble-src-wt-{changelog,conftest,...}``; those
    paths DO NOT EXIST — the real trees carry a ``pbt-r1-`` infix.  A tenth
    adjacent tree, ``ensemble-src-wt-pbt-relbump`` (branch
    ``sonic/pbt-relbump``, HEAD 3a6b2339c — the v0.32.20 original, NOT an
    ancestor of origin/latest), was one prefix-match away from being swept
    up.  A name-match sweep MUST resolve exact registered paths and must
    NEVER catch an adjacent tree by prefix.

THE D4 CLASS — "content that exists NOWHERE ELSE is never reclaimable".
    A tree whose HEAD is reachable from NO branch, NO tag and NO remote
    holds the only copy of its work.  While the class lived only in the
    executor, the CORE could not name it: the refusal read
    ``unpushed:N_commits``, a DIFFERENT class, so the protection was
    invisible here and a loosened unpushed predicate could have dropped it
    silently.  The class is a leg of the core now, with its OWN named
    reason — and that reason is what a census counts.

NO FIXTURE TOUCHES THE HOST: every filesystem shape is built under
``tmp_path``, every clock is injected, and nothing is removed.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_reclaim_eligibility.py"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "disk_reclaim_eligibility_regression_under_test", SCRIPT_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


core = _load_module()

NOW = 1_700_000_000.0
HOUR = 3600.0
STALE = 6 * HOUR


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 2 — a vanished PID is not a dead run
# ─────────────────────────────────────────────────────────────────────────────


class TestFixture2VanishedPidIsNotADeadRun:
    """The ari-room harness advances to the next shard under a NEW PID."""

    RUN_ID = "ari-room-harness"
    DEAD_PID = 1635545  # shard-6
    NEW_PID = 1700001  # shard-7

    def _evidence(self, *, include_new_process=True, artifacts_fresh=True, progress_fresh=True):
        rows = []
        if include_new_process:
            rows.append(
                core.ProcessRow(
                    pid=self.NEW_PID,
                    cmdline=f"python3 /opt/ari-room-harness/run.py --shard shard-7",
                    cwd="/tmp/ari-room-harness",
                    start_time=900000.0,
                )
            )
        artifact_mtime = NOW - 30 if artifacts_fresh else NOW - 100 * HOUR
        progress = core.ProgressState(
            present=True,
            readable=True,
            parsed=True,
            run_id=self.RUN_ID,
            shard="shard-7" if progress_fresh else "shard-6",
            completed=("shard-1", "shard-2", "shard-3", "shard-4", "shard-5", "shard-6"),
            updated_at=(NOW - 30) if progress_fresh else (NOW - 100 * HOUR),
            mtime=(NOW - 30) if progress_fresh else (NOW - 100 * HOUR),
        )
        return core.LivenessEvidence(
            run_id=self.RUN_ID,
            recorded_pid=self.DEAD_PID,
            markers=(self.RUN_ID,),
            process_table=core.ProcessTable(rows=tuple(rows), visibility="full"),
            artifact_mtimes={"/tmp/ari-room-harness/shard-7.log": artifact_mtime},
            unreadable_artifacts=(),
            progress=progress,
            now=NOW,
            stale_after_s=STALE,
        )

    def test_the_recorded_pid_is_genuinely_gone(self) -> None:
        """The premise: PID 1635545 is not in the process table."""
        evidence = self._evidence()
        assert core.evaluate_recorded_pid(evidence.recorded_pid, evidence.process_table) == "DEAD"
        assert all(row.pid != self.DEAD_PID for row in evidence.process_table.rows)

    def test_the_run_is_NOT_dead(self) -> None:
        """The verdict: the run advanced to shard-7 and is alive."""
        decision = core.evaluate_liveness(self._evidence())
        assert decision.verdict == core.LIVENESS_ALIVE
        assert decision.dead is False
        assert decision.matched_pids == (self.NEW_PID,)

    def test_a_pid_only_reading_would_have_said_dead(self) -> None:
        """The trap is real: the naive reading and the core DISAGREE.

        This is the mutation proof: if the core had used the recorded PID
        alone, this fixture would have failed, because the naive reading
        says DEAD and the core says ALIVE.
        """
        evidence = self._evidence()
        naive_pid_only = (
            "DEAD"
            if core.evaluate_recorded_pid(evidence.recorded_pid, evidence.process_table) == "DEAD"
            else "ALIVE"
        )
        assert naive_pid_only == "DEAD", "the premise (a vanished PID) must hold"
        assert core.evaluate_liveness(evidence).verdict == core.LIVENESS_ALIVE

    def test_the_verdict_does_not_depend_on_the_recorded_pid(self) -> None:
        """Drop the recorded PID entirely: the verdict is unchanged."""
        evidence = self._evidence()
        without_pid = core.LivenessEvidence(
            run_id=evidence.run_id,
            recorded_pid=None,
            markers=evidence.markers,
            process_table=evidence.process_table,
            artifact_mtimes=evidence.artifact_mtimes,
            unreadable_artifacts=evidence.unreadable_artifacts,
            progress=evidence.progress,
            now=evidence.now,
            stale_after_s=evidence.stale_after_s,
        )
        assert core.evaluate_liveness(without_pid).verdict == core.LIVENESS_ALIVE

    def test_the_process_table_alone_rescues_the_verdict(self) -> None:
        """Only the process leg is fresh; the artifacts and the progress
        file are stale.  The run is STILL alive."""
        evidence = self._evidence(artifacts_fresh=False, progress_fresh=False)
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["process_table"] == core.LIVENESS_ALIVE
        assert decision.legs["artifact_write_times"] == core.LIVENESS_DEAD
        assert decision.legs["progress_file"] == core.LIVENESS_DEAD
        assert decision.verdict == core.LIVENESS_ALIVE

    def test_the_artifact_write_times_alone_rescue_the_verdict(self) -> None:
        """No matching process, but the artifacts were written 30 s ago."""
        evidence = self._evidence(include_new_process=False, progress_fresh=False)
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["artifact_write_times"] == core.LIVENESS_ALIVE
        assert decision.verdict == core.LIVENESS_ALIVE

    def test_the_progress_file_alone_rescues_the_verdict(self) -> None:
        """No matching process and stale artifacts, but the progress file
        says the run is on shard-7."""
        evidence = self._evidence(include_new_process=False, artifacts_fresh=False)
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["progress_file"] == core.LIVENESS_ALIVE
        assert decision.verdict == core.LIVENESS_ALIVE

    def test_a_genuinely_dead_run_is_still_dead(self) -> None:
        """The fixture must not make everything alive: with no process, no
        fresh artifact and no fresh progress, the run IS dead."""
        evidence = self._evidence(
            include_new_process=False, artifacts_fresh=False, progress_fresh=False
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.verdict == core.LIVENESS_DEAD
        assert decision.dead is True

    def test_a_live_run_makes_its_tree_not_reclaimable(self) -> None:
        """The end-to-end consequence for the reclaim decision."""
        evidence = self._evidence()
        decision = core.decide_reclaim_eligibility(
            "/home/nea/ensemble-src-wt-ari-room",
            registration=core.resolve_registration("/home/nea/ensemble-src-wt-ari-room", ()),
            liveness=core.evaluate_liveness(evidence),
            ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
            unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE, unpushed_commits=0),
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert "liveness:alive" in decision.blockers


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 3 — clean + pushed != reclaimable
# ─────────────────────────────────────────────────────────────────────────────


class TestFixture3CleanAndPushedIsNotReclaimable:
    """Nine pytest-basetemp-tap worktrees: clean, pushed, and LIVE."""

    NINE = (
        "ensemble-src-wt-pbt-r1-changelog",
        "ensemble-src-wt-pbt-r1-conftest",
        "ensemble-src-wt-pbt-r1-daemon",
        "ensemble-src-wt-pbt-r1-agents",
        "ensemble-src-wt-pbt-r1-scripts",
        "ensemble-src-wt-pbt-r1-tests",
        "ensemble-src-wt-pbt-r1-docs",
        "ensemble-src-wt-pbt-r1-tools",
        "ensemble-src-wt-pbt-r1-migrations",
    )
    ROOT = "/home/nea"

    def _paths(self):
        return [f"{self.ROOT}/{name}" for name in self.NINE]

    def _ownership(self):
        """The RUNNING commission that owns the nine working checkouts."""
        return (
            core.LaneOwnership(
                lane_id="pytest-basetemp-tap",
                worktree_paths=tuple(self._paths()),
                owner_state=core.LIVENESS_ALIVE,
                owner_pid=1700001,
                source="kv_census:wt.claim.pytest-basetemp-tap",
            ),
        )

    def _hygiene(self):
        """Every tree is CLEAN and PUSHED: ``origin/latest..HEAD = 0``."""
        return [
            core.UnpushedDecision(
                verdict=core.UNPUSHED_NONE,
                unpushed_commits=0,
                source="per_tree",
                reason="per_tree_count",
            )
            for _ in self.NINE
        ]

    def test_tree_hygiene_alone_would_have_said_reclaimable(self) -> None:
        """The premise: hygiene says YES for all nine."""
        for decision in self._hygiene():
            assert decision.verdict == core.UNPUSHED_NONE
            assert decision.unpushed_commits == 0
            assert decision.has_unpushed_commits is False

    def test_the_ownership_gate_refuses_every_tree(self) -> None:
        for path in self._paths():
            decision = core.evaluate_lane_ownership(
                path, self._ownership(), census_complete=True
            )
            assert decision.verdict == core.OWNERSHIP_LIVE_LANE
            assert decision.owned_by_live_lane is True
            assert decision.lane_id == "pytest-basetemp-tap"

    def test_the_combined_decision_refuses_every_tree(self) -> None:
        registered = self._paths()
        for path, unpushed in zip(self._paths(), self._hygiene()):
            decision = core.decide_reclaim_eligibility(
                path,
                registration=core.resolve_registration(path, registered),
                liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
                ownership=core.evaluate_lane_ownership(
                    path, self._ownership(), census_complete=True
                ),
                unpushed=unpushed,
                d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
                clean=True,
            )
            assert decision.reclaimable is False
            assert decision.verdict == core.REFUSED
            assert any(b.startswith("ownership:") for b in decision.blockers)

    def test_ownership_is_load_bearing_even_with_the_registration_fence_removed(self) -> None:
        """THE discriminating leg.

        With the registration set EMPTY (the shape of a lane scratch tree
        that is not a registered worktree), the registration gate cannot
        refuse.  The nine trees must STILL be refused — by the ownership
        gate alone.
        """
        for path, unpushed in zip(self._paths(), self._hygiene()):
            decision = core.decide_reclaim_eligibility(
                path,
                registration=core.resolve_registration(path, ()),
                liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
                ownership=core.evaluate_lane_ownership(
                    path, self._ownership(), census_complete=True
                ),
                unpushed=unpushed,
                d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
                clean=True,
            )
            assert decision.reclaimable is False
            assert any(b.startswith("ownership:") for b in decision.blockers)

    def test_the_mutation_proof_removing_ownership_makes_them_reclaimable(self) -> None:
        """If the ownership leg were dropped, the same nine trees WOULD be
        reclaimable — which is precisely the sweep that broke the in-flight
        re-dispatch.  The fixture fails if the ownership gate stops working.
        """
        path = self._paths()[0]
        unpushed = self._hygiene()[0]
        without_ownership = core.decide_reclaim_eligibility(
            path,
            registration=core.resolve_registration(path, ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
            unpushed=unpushed,
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert without_ownership.reclaimable is True, (
            "without the ownership gate these trees are reclaimable — the "
            "fixture only discriminates if the gate is what refuses them"
        )

    def test_a_closed_lane_does_release_the_trees(self) -> None:
        """The gate must not be a permanent lock: a DEAD owner releases."""
        closed = (
            core.LaneOwnership(
                lane_id="pytest-basetemp-tap",
                worktree_paths=tuple(self._paths()),
                owner_state=core.LIVENESS_DEAD,
            ),
        )
        path = self._paths()[0]
        decision = core.decide_reclaim_eligibility(
            path,
            registration=core.resolve_registration(path, ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.evaluate_lane_ownership(path, closed, census_complete=True),
            unpushed=self._hygiene()[0],
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is True

    def test_an_unknown_owner_is_unknown_not_a_release(self) -> None:
        unknown = (
            core.LaneOwnership(
                lane_id="pytest-basetemp-tap",
                worktree_paths=tuple(self._paths()),
                owner_state=core.LIVENESS_UNKNOWN,
            ),
        )
        decision = core.decide_reclaim_eligibility(
            self._paths()[0],
            registration=core.resolve_registration(self._paths()[0], ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.evaluate_lane_ownership(self._paths()[0], unknown),
            unpushed=self._hygiene()[0],
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED_UNKNOWN
        assert decision.unknowns == ("ownership:unknown",)

    def test_an_incomplete_census_read_does_not_release_the_trees(self) -> None:
        """A census read that returned NOTHING is not proof that no lane
        claims the trees — it reads as ``{}`` for a partition the reader
        cannot see.  The nine trees stay refused."""
        for path, unpushed in zip(self._paths(), self._hygiene()):
            decision = core.decide_reclaim_eligibility(
                path,
                registration=core.resolve_registration(path, ()),
                liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
                ownership=core.evaluate_lane_ownership(path, (), census_complete=False),
                unpushed=unpushed,
                d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
                clean=True,
            )
            assert decision.reclaimable is False
            assert decision.verdict == core.REFUSED_UNKNOWN
            assert decision.unknowns == ("ownership:unknown",)

    def test_a_not_applicable_class_does_not_release_a_live_lanes_tree(self) -> None:
        """THE JANITOR RULE, as a regression pin.

        The fifth ownership verdict (``NOT_APPLICABLE`` — a class with no
        lane-ownership concept at all) must NEVER release a tree a LIVE lane
        owns: "the owner's lifecycle is the tap", and an owner lane's live
        worktrees stay protected regardless of class match.  The Emperor's
        rule is load-bearing, so it is pinned here, next to the trap it
        belongs to.
        """
        path = self._paths()[0]
        decision = core.decide_reclaim_eligibility(
            path,
            registration=core.resolve_registration(path, ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.evaluate_lane_ownership(
                path,
                self._ownership(),
                census_complete=True,
                ownership_applies=False,
            ),
            unpushed=self._hygiene()[0],
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED
        assert decision.blockers[0].startswith("ownership:OWNED_BY_LIVE_LANE")


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 4 — the repo-global unpushed-count artifact
# ─────────────────────────────────────────────────────────────────────────────


class TestFixture4RepoGlobalUnpushedCountIsNotPerTreeTruth:
    """Nine trees, ONE object store, ONE ref namespace, ONE global number."""

    GLOBAL_COUNT = 173
    NINE = tuple(f"ensemble-src-wt-pbt-r1-{n}" for n in range(1, 10))
    ROOT = "/home/nea"

    def _evidence(self, name, *, per_tree, global_count):
        return core.UnpushedEvidence(
            tree_path=f"{self.ROOT}/{name}",
            upstream_ref="origin/latest",
            head_sha="3a6b2339c",
            upstream_sha="3a6b2339c",
            per_tree_count=per_tree,
            repo_global_count=global_count,
            per_tree_command=f"git -C {self.ROOT}/{name} rev-list --count origin/latest..HEAD",
            global_command="git log --branches --not --remotes | wc -l",
        )

    def test_the_global_count_is_byte_identical_in_every_tree(self) -> None:
        """The premise: the shared ref namespace makes the global query
        return the SAME number in every tree."""
        counts = {
            self._evidence(name, per_tree=0, global_count=self.GLOBAL_COUNT).repo_global_count
            for name in self.NINE
        }
        assert counts == {self.GLOBAL_COUNT}

    def test_the_per_tree_count_is_the_verdict(self) -> None:
        """A tree with ``origin/latest..HEAD = 0`` reports ZERO — not 173."""
        decision = core.evaluate_unpushed_commits(
            self._evidence(self.NINE[0], per_tree=0, global_count=self.GLOBAL_COUNT)
        )
        assert decision.unpushed_commits == 0
        assert decision.verdict == core.UNPUSHED_NONE
        assert decision.global_count == self.GLOBAL_COUNT
        assert decision.global_count_rejected is True
        assert "repo_global_count_rejected" in decision.reason

    def test_a_global_reading_would_have_falsely_refused_the_clean_tree(self) -> None:
        """The safe-direction error the artifact causes: a clean, fully
        pushed tree reported as holding 173 unpushed commits."""
        evidence = self._evidence(self.NINE[0], per_tree=0, global_count=self.GLOBAL_COUNT)
        naive_global = evidence.repo_global_count
        assert naive_global == self.GLOBAL_COUNT
        assert naive_global > 0, "the naive global reading says 'unpushed commits present'"
        decision = core.evaluate_unpushed_commits(evidence)
        assert decision.unpushed_commits == 0
        assert decision.verdict == core.UNPUSHED_NONE

    def test_the_dangerous_direction_global_clean_but_per_tree_dirty(self) -> None:
        """THE dangerous shape: the repo-global query returns NOTHING (the
        shared ref namespace has no branch the candidate's commits are not
        on) while the candidate tree itself holds unpushed commits.  A
        global reading would CLEAR the tree; the per-tree truth refuses it.
        """
        evidence = self._evidence(self.NINE[1], per_tree=4, global_count=0)
        naive_global = evidence.repo_global_count
        assert naive_global == 0, "the naive global reading says 'clean'"
        decision = core.evaluate_unpushed_commits(evidence)
        assert decision.unpushed_commits == 4
        assert decision.verdict == core.UNPUSHED_PRESENT
        assert decision.global_count_rejected is True

    def test_the_dangerous_direction_is_refused_by_the_decision(self) -> None:
        path = f"{self.ROOT}/{self.NINE[1]}"
        evidence = self._evidence(self.NINE[1], per_tree=4, global_count=0)
        decision = core.decide_reclaim_eligibility(
            path,
            registration=core.resolve_registration(path, ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
            unpushed=core.evaluate_unpushed_commits(evidence),
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert "unpushed:4_commits" in decision.blockers

    def test_every_tree_reports_its_own_number(self) -> None:
        """Nine trees, nine per-tree numbers, one rejected global number."""
        per_tree_numbers = [0, 1, 0, 2, 0, 3, 0, 4, 0]
        reported = []
        for name, count in zip(self.NINE, per_tree_numbers):
            decision = core.evaluate_unpushed_commits(
                self._evidence(name, per_tree=count, global_count=self.GLOBAL_COUNT)
            )
            reported.append(decision.unpushed_commits)
            assert decision.global_count_rejected is True
        assert reported == per_tree_numbers
        assert len(set(reported)) > 1, "the per-tree numbers must not be one shared number"

    def test_the_global_count_is_reported_but_never_used(self) -> None:
        """The receipt keeps the artifact visible — it is evidence, not a
        verdict."""
        decision = core.evaluate_unpushed_commits(
            self._evidence(self.NINE[0], per_tree=0, global_count=self.GLOBAL_COUNT)
        )
        assert decision.global_count == self.GLOBAL_COUNT
        assert decision.source == "per_tree"
        assert decision.unpushed_commits != decision.global_count


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURE 5 — path names must be RESOLVED, not guessed
# ─────────────────────────────────────────────────────────────────────────────


class TestFixture5PathsMustBeResolvedNotGuessed:
    """The briefing named paths that do not exist; an adjacent tree was one
    prefix-match away."""

    #: What the briefing asked for.  NONE of these exist: the real trees
    #: carry a ``pbt-r1-`` infix.
    BRIEFING_NAMES = (
        "ensemble-src-wt-changelog",
        "ensemble-src-wt-conftest",
        "ensemble-src-wt-daemon",
        "ensemble-src-wt-agents",
        "ensemble-src-wt-scripts",
        "ensemble-src-wt-tests",
        "ensemble-src-wt-docs",
        "ensemble-src-wt-tools",
        "ensemble-src-wt-migrations",
    )
    #: The REAL trees.
    REAL_NAMES = tuple(f"ensemble-src-wt-pbt-r1-{n}" for n in BRIEFING_NAMES)
    #: The tenth, ADJACENT tree: 402 MB, branch sonic/pbt-relbump, HEAD
    #: 3a6b2339c (the v0.32.20 original, NOT an ancestor of origin/latest).
    ADJACENT_NAME = "ensemble-src-wt-pbt-relbump"
    ADJACENT_BYTES = 402 * 1000 * 1000

    @pytest.fixture()
    def house(self, tmp_path: Path):
        """A fake house root holding the real trees and the adjacent tree.

        The BRIEFING names are NOT created — that is the premise.
        """
        root = tmp_path / "home" / "nea"
        root.mkdir(parents=True)
        for name in self.REAL_NAMES:
            (root / name).mkdir()
        (root / self.ADJACENT_NAME).mkdir()
        registered = [str(root / name) for name in self.REAL_NAMES]
        registered.append(str(root / self.ADJACENT_NAME))
        return root, registered

    def test_the_briefing_names_do_not_exist(self, house) -> None:
        root, _registered = house
        for name in self.BRIEFING_NAMES:
            assert not (root / name).exists(), (
                "the premise: the briefing named paths that DO NOT EXIST"
            )

    def test_the_briefing_names_resolve_to_nothing(self, house) -> None:
        root, registered = house
        resolutions = core.resolve_requested_candidates(
            self.BRIEFING_NAMES,
            registered,
            search_roots=[str(root)],
            path_exists=lambda p: p and Path(p).exists(),
        )
        assert len(resolutions) == len(self.BRIEFING_NAMES)
        for resolution in resolutions:
            assert resolution.verdict == core.REGISTRATION_ABSENT
            assert resolution.resolved is None

    def test_a_name_match_sweep_selects_nothing(self, house) -> None:
        """A sweep driven by the briefing's names must select NO tree."""
        root, registered = house
        resolutions = core.resolve_requested_candidates(
            self.BRIEFING_NAMES,
            registered,
            search_roots=[str(root)],
            path_exists=lambda p: p and Path(p).exists(),
        )
        selected = [r.resolved for r in resolutions if r.resolved is not None]
        assert selected == []
        assert core.select_by_bytes(
            [core.CandidateSize(path=p, bytes=1, eligible=True) for p in selected]
        ).selected == ()

    def test_a_prefix_expansion_would_catch_the_adjacent_tree(self, house) -> None:
        """The trap is real: a prefix expansion over the house root catches
        the adjacent tree, because its name shares the ``ensemble-src-wt-pbt-``
        prefix with the nine real trees."""
        _root, registered = house
        prefix_expansion = [
            path
            for path in registered
            if os.path.basename(path).startswith("ensemble-src-wt-pbt-")
        ]
        assert any(path.endswith(self.ADJACENT_NAME) for path in prefix_expansion)
        assert len(prefix_expansion) == len(self.REAL_NAMES) + 1

    def test_exact_resolution_returns_exactly_the_nine_real_trees(self, house) -> None:
        """The exact resolution — the ONLY shape a sweep may use — returns
        the nine real trees and NOT the adjacent one."""
        root, registered = house
        resolutions = core.resolve_requested_candidates(self.REAL_NAMES, registered)
        resolved = [r.resolved for r in resolutions]
        assert resolved == [str(root / name) for name in self.REAL_NAMES]
        assert str(root / self.ADJACENT_NAME) not in resolved

    def test_a_prefix_request_never_substitutes_the_adjacent_tree(self, house) -> None:
        """``ensemble-src-wt-pbt-rel`` is a PREFIX of the adjacent tree.

        The near match is RECORDED for the operator and NEVER substituted.
        """
        _root, registered = house
        resolutions = core.resolve_requested_candidates(
            ["ensemble-src-wt-pbt-rel"], registered
        )
        resolution = resolutions[0]
        assert resolution.verdict == core.REGISTRATION_ABSENT
        assert resolution.resolved is None
        assert any(path.endswith(self.ADJACENT_NAME) for path in resolution.near_matches)

    def test_the_adjacent_tree_is_not_swept(self, house) -> None:
        """The adjacent tree must not appear in any selection."""
        root, registered = house
        adjacent = str(root / self.ADJACENT_NAME)

        # A name-match sweep driven by the briefing's names.
        resolutions = core.resolve_requested_candidates(
            self.BRIEFING_NAMES,
            registered,
            search_roots=[str(root)],
            path_exists=lambda p: p and Path(p).exists(),
        )
        candidates = [
            core.CandidateSize(path=r.resolved, bytes=100, eligible=True)
            for r in resolutions
            if r.resolved is not None
        ]
        plan = core.select_by_bytes(candidates)
        assert adjacent not in [c.path for c in plan.selected]

        # A prefix-match sweep (the naive behaviour) DOES catch it — which
        # is exactly why the resolver has to refuse the substitution.
        naive_prefix_sweep = [
            path for path in registered if os.path.basename(path).startswith("ensemble-src-wt-pbt-rel")
        ]
        assert adjacent in naive_prefix_sweep, (
            "the premise: a name-match sweep catches the adjacent tree by prefix"
        )
        assert adjacent not in [c.path for c in plan.selected]

        # The same sweep driven by a PREFIX request must not select it
        # either: the prefix request resolves to nothing.
        prefix_resolutions = core.resolve_requested_candidates(
            ["ensemble-src-wt-pbt-rel"], registered
        )
        assert prefix_resolutions[0].resolved is None
        prefix_plan = core.select_by_bytes(
            [
                core.CandidateSize(path=r.resolved, bytes=self.ADJACENT_BYTES, eligible=True)
                for r in prefix_resolutions
                if r.resolved is not None
            ]
        )
        assert adjacent not in [c.path for c in prefix_plan.selected]

    def test_the_adjacent_tree_is_refused_even_when_requested_exactly(self, house) -> None:
        """Double protection: the adjacent tree IS a registered worktree, so
        even an exact request is refused by the registration fence."""
        root, registered = house
        adjacent = str(root / self.ADJACENT_NAME)
        resolution = core.resolve_registration(adjacent, registered)
        assert resolution.verdict == core.REGISTRATION_EXACT_REGISTERED
        assert resolution.registered is True

        decision = core.decide_reclaim_eligibility(
            adjacent,
            registration=resolution,
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
            unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE, unpushed_commits=0),
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert any(b.startswith("registration:") for b in decision.blockers)

    def test_the_adjacent_tree_has_unmerged_work_of_its_own(self, house) -> None:
        """The adjacent tree holds a commit that is NOT an ancestor of
        origin/latest — the reason a sweep would want it and the reason it
        must not be taken by a naming coincidence."""
        path = f"/home/nea/{self.ADJACENT_NAME}"
        evidence = core.UnpushedEvidence(
            tree_path=path,
            upstream_ref="origin/latest",
            head_sha="3a6b2339c",
            upstream_sha="b2cd4cb17",
            per_tree_count=1,
            repo_global_count=173,
        )
        decision = core.evaluate_unpushed_commits(evidence)
        assert decision.unpushed_commits == 1
        assert decision.verdict == core.UNPUSHED_PRESENT


# ─────────────────────────────────────────────────────────────────────────────
# THE D4 CLASS — content that exists NOWHERE ELSE is never reclaimable
# ─────────────────────────────────────────────────────────────────────────────


class TestTheD4ProtectClass:
    """A tree whose HEAD no branch, tag or remote ref reaches.

    THE TRAP THIS PINS: while the class lived only in the executor, the CORE
    could not NAME it.  A candidate in this class was refused under the
    reason ``unpushed:N_commits`` — a DIFFERENT class (unpushed is relative
    to ``origin/latest``; D4 is relative to EVERY ref).  The direction was
    safe (D4 ⊆ UNPUSHED, so the unpushed refusal already covered the
    class), but the protection was INVISIBLE here, and a future change to
    the unpushed predicate could have dropped it silently.

    The class is now a leg of the core with its OWN named reason, and the
    reason is what a census counts.
    """

    PATH = "/home/nea/ensemble-src-wt-d4-orphan"

    def _inputs(self, **overrides):
        inputs = dict(
            registration=core.resolve_registration(self.PATH, ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
            unpushed=core.UnpushedDecision(
                verdict=core.UNPUSHED_NONE, unpushed_commits=0
            ),
            d4=core.D4Decision(
                verdict=core.D4_NOWHERE_ELSE, content_exists_elsewhere=False
            ),
            clean=True,
        )
        inputs.update(overrides)
        return inputs

    def test_the_evidence_says_the_content_exists_nowhere_else(self) -> None:
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(tree_path=self.PATH, content_exists_elsewhere=False)
        )
        assert decision.verdict == core.D4_NOWHERE_ELSE
        assert decision.protects is True

    def test_the_candidate_is_refused_with_the_d4_reason_named(self) -> None:
        decision = core.decide_reclaim_eligibility(self.PATH, **self._inputs())
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED
        assert core.D4_REFUSAL_REASON in decision.blockers

    def test_the_protection_survives_a_loosened_unpushed_predicate(self) -> None:
        """THE discriminating leg.

        This is the future edit the class exists to survive: the unpushed
        predicate is loosened, so the tree reads as "no unpushed commits".
        The D4 leg must STILL refuse — under its OWN reason.  The class
        cannot be dropped by loosening a DIFFERENT leg.
        """
        decision = core.decide_reclaim_eligibility(self.PATH, **self._inputs())
        assert not any(b.startswith("unpushed:") for b in decision.blockers)
        assert core.D4_REFUSAL_REASON in decision.blockers

    def test_an_omitted_d4_leg_refuses_as_unknown_not_as_a_clear(self) -> None:
        """The fail-closed half of the mutation proof.

        WITHOUT the D4 leg the same candidate would be CLEARED by every other
        gate (clean, not registered, no live lane, no unpushed commits).  The
        assembly refuses it instead — as UNKNOWN, which is reported
        separately from a positive refusal, and never reads as "it is fine".
        """
        inputs = self._inputs()
        del inputs["d4"]
        decision = core.decide_reclaim_eligibility(self.PATH, **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED_UNKNOWN
        assert "d4:not_evaluated" in decision.unknowns
        assert decision.blockers == ()

    def test_the_d4_reason_is_not_the_unpushed_reason(self) -> None:
        """A census must be able to tell the two classes apart."""
        assert core.D4_REFUSAL_REASON != "unpushed:0_commits"
        assert not core.D4_REFUSAL_REASON.startswith("unpushed:")
        assert core.D4_REFUSAL_REASON.startswith("d4:")

    def test_the_executor_s_own_evidence_shape_is_consumable(self) -> None:
        """The executor measures the UNCOVERED commit count; the core reads
        that count as the same answer — so the bridge needs no new query."""
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(tree_path=self.PATH, uncovered_commits=2)
        )
        assert decision.verdict == core.D4_NOWHERE_ELSE
        assert decision.uncovered_commits == 2

    def test_a_covered_head_is_not_the_protect_class(self) -> None:
        """The mirror: a head a TAG reaches is D4-clear even when it is not
        on ``origin/latest`` — the two classes are genuinely different."""
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(tree_path=self.PATH, uncovered_commits=0)
        )
        assert decision.verdict == core.D4_ELSEWHERE
        assert decision.protects is False
