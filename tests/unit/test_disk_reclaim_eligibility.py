"""Unit pins for the disk RECLAIM-ELIGIBILITY core
(``scripts/maintenance/disk_reclaim_eligibility.py``).

The core DECIDES; it never removes.  These tests pin the decision
functions themselves — the normalisation, the registration resolution, the
three liveness legs, the ownership gate, the per-tree unpushed count and
the byte selection — and the read-only-by-construction guarantee.

The four REGRESSION fixtures (FIXTURE 2, 3, 4, 5) live in the sibling file
``tests/unit/test_disk_reclaim_regressions.py``; this file is the unit layer
underneath them.  The D4 protect class (content that exists nowhere else)
is pinned on BOTH sides: the unit layer here, the trap itself there.

This file also carries the OWNERSHIP VOCABULARY pins: the canonical verdict
set, the ``NOT_APPLICABLE`` semantics, and the completeness detector that
refuses a verdict declared in one module only.

HARD RULES honoured by every fixture here:
  * No test touches /home/nea, the real repos, or the install tree.  Every
    filesystem fixture is built under ``tmp_path``.
  * No test performs a deletion, a worktree mutation, or a network call.
  * Every time-dependent assertion uses an INJECTED clock value, never the
    wall clock.

THE FRONT-DOOR RULING (2026-12-16) is pinned here at the CORE layer: a pid
that would be UNKNOWN (leg read errors, or an undeterminable uid) is
classified by its CGROUP, never by ``comm`` — OUT OF SCOPE only when EVERY
hierarchy line resolves under the tree owner's
``user.slice/user-<uid>.slice/user@<uid>.service/init.scope`` (component-wise,
``init.scope`` LEAF only, the SAME uid, v1 + v2 layouts).  Anything else, or a
cgroup that cannot be read or parsed, is UNKNOWN => REFUSE.  The F1 fix (an
unparseable hold source is an UNKNOWN leg, never a clearance) and the
unparseable-TREE-path guard are pinned here too, on BOTH the collector and
the evaluator.

THE PROCESS DOMAIN SPLIT (M7, 2026-12-17) is pinned here too.  A PROCESS
path (cwd / exe / fd / maps / cmdline / an lsof name) lives in a DIFFERENT
domain from a REGISTRY path: ``normalise_process_path`` refuses ONLY the
genuinely unparseable bytes (NUL, CR, newline) and keeps an interior
WHITESPACE (a POSIX filename may carry a space — 57 tracked paths in THIS
repo do), while ``normalise_path`` (the REGISTRY domain) is BYTE-IDENTICAL
and still refuses interior whitespace.  The F1 guard ("an unparseable hold
source is an UNKNOWN leg, never a clearance") is PRESERVED but NARROWED to
the real refusals.  Four cases are pinned here: a whitespace-bearing
OPEN-FILE name UNDER the tree is HELD (it was UNKNOWN before the split), the
same name OUTSIDE the tree is not-held, a NUL/CR/newline-bearing source is
UNKNOWN (``unparseable-path``), and a TREE path that carries a SPACE is still
COMPARABLE (HELD when a holder is inside it).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_reclaim_eligibility.py"
MAINTENANCE_DIR = REPO_ROOT / "scripts" / "maintenance"

#: The names a sibling module may use to declare an OWNERSHIP verdict.  The
#: canonical names, plus the bare ``NOT_APPLICABLE`` alias the sibling budget
#: module used before the canonical verdict existed — that alias is exactly
#: the shape the completeness pin has to see.
OWNERSHIP_DECLARATION_NAMES = frozenset(
    {
        "OWNERSHIP_LIVE_LANE",
        "OWNERSHIP_DEAD_LANE",
        "OWNERSHIP_UNKNOWN",
        "OWNERSHIP_NOT_OWNED",
        "OWNERSHIP_NOT_APPLICABLE",
        "NOT_APPLICABLE",
    }
)


def _load_module():
    spec = importlib.util.spec_from_file_location("disk_reclaim_eligibility_under_test", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # register BEFORE exec: the dataclass decorator resolves cls.__module__
    # through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


core = _load_module()

NOW = 1_700_000_000.0
HOUR = 3600.0


# ─────────────────────────────────────────────────────────────────────────────
# READ-ONLY BY CONSTRUCTION
# ─────────────────────────────────────────────────────────────────────────────


def test_module_never_calls_a_removal_api() -> None:
    """The core DECIDES.  A removal API anywhere in it is a defect.

    The fence is read-only by construction for the same reason: a decision
    core that can remove is a remover, and a remover does not get reviewed
    as a decision.
    """
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    forbidden_attrs = {
        "remove",
        "unlink",
        "rmdir",
        "removedirs",
        "rmtree",
        "move",
        "system",
        "popen",
        "run",
        "call",
        "check_output",
        "Popen",
    }
    forbidden_modules = {"shutil", "subprocess"}
    offences: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in forbidden_attrs:
                # ``os.stat``-style attribute calls are fine; only the
                # removal/exec names are forbidden.
                offences.append(f"line {node.lineno}: .{func.attr}()")
            if isinstance(func, ast.Name) and func.id in {"eval", "exec"}:
                offences.append(f"line {node.lineno}: {func.id}()")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in forbidden_modules:
                    offences.append(f"line {node.lineno}: import {alias.name}")
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in forbidden_modules:
                offences.append(f"line {node.lineno}: from {node.module} import ...")

    assert not offences, (
        "the reclaim-eligibility core must stay read-only by construction:\n"
        + "\n".join(offences)
    )


def test_module_never_mentions_a_destructive_shell_command() -> None:
    """No ``rm -rf``, no ``git worktree prune``, no ``git worktree remove``.

    Only CODE is scanned — the module's own prose quotes those commands in
    order to forbid them, and a prose mention is not an invocation.
    """
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                for child in ast.walk(node):
                    if (
                        isinstance(child, ast.Expr)
                        and isinstance(child.value, ast.Constant)
                        and isinstance(child.value.value, str)
                    ):
                        docstrings.add(id(child.value))
    offences: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            for forbidden in ("rm -rf", "worktree prune", "worktree remove", "git clean"):
                if forbidden in node.value:
                    offences.append(f"line {node.lineno}: {forbidden!r}")
    assert not offences, (
        "the core proposes removals in code:\n" + "\n".join(offences)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Path normalisation and containment
# ─────────────────────────────────────────────────────────────────────────────


class TestNormalisation:
    def test_surrounding_whitespace_is_stripped(self) -> None:
        assert core.normalise_path("  /tmp/foo  ") == "/tmp/foo"

    def test_a_trailing_cr_normalises_and_an_interior_cr_refuses(self) -> None:
        # A CR at the END is a parsing artifact: the fence's rule is
        # "NORMALISE or REFUSE", and normalising a trailing CR is the
        # safe direction (the path still matches the registry, so it is
        # still refused there).
        assert core.normalise_path("/tmp/foo\r") == "/tmp/foo"
        assert core.normalise_path("/tmp/foo\n") == "/tmp/foo"
        # A CR in the MIDDLE is a different path and is refused outright.
        assert core.normalise_path("/tmp/f\roo") is None

    def test_trailing_slash_is_collapsed_but_the_root_survives(self) -> None:
        assert core.normalise_path("/tmp/foo/") == "/tmp/foo"
        assert core.normalise_path("/tmp/foo///") == "/tmp/foo"
        assert core.normalise_path("/") == "/"

    def test_empty_and_none_are_refused(self) -> None:
        assert core.normalise_path("") is None
        assert core.normalise_path("   ") is None
        assert core.normalise_path(None) is None

    def test_nul_and_interior_whitespace_are_refused(self) -> None:
        assert core.normalise_path("/tmp/f\x00oo") is None
        assert core.normalise_path("/tmp/foo bar") is None

    def test_component_wise_containment(self) -> None:
        assert core.path_is_within("/tmp/foo", "/tmp/foo") is True
        assert core.path_is_within("/tmp/foo/bar", "/tmp/foo") is True
        # A raw string prefix is NOT containment: /tmp/foobar is not under
        # /tmp/foo.
        assert core.path_is_within("/tmp/foobar", "/tmp/foo") is False
        assert core.path_is_within("/tmp/foo", "/tmp/foobar") is False
        assert core.path_is_within(None, "/tmp/foo") is False


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — registration resolution
# ─────────────────────────────────────────────────────────────────────────────


class TestRegistrationResolution:
    REGISTERED = (
        "/home/nea/ensemble-src-wt-pbt-r1-changelog",
        "/home/nea/ensemble-src-wt-pbt-r1-conftest",
        "/home/nea/ensemble-src-wt-pbt-relbump",
    )

    def test_exact_registered_path_is_registered(self) -> None:
        resolution = core.resolve_registration(
            "/home/nea/ensemble-src-wt-pbt-r1-changelog", self.REGISTERED
        )
        assert resolution.verdict == core.REGISTRATION_EXACT_REGISTERED
        assert resolution.registered is True
        assert resolution.resolved == "/home/nea/ensemble-src-wt-pbt-r1-changelog"

    def test_trailing_slash_still_resolves_exactly(self) -> None:
        resolution = core.resolve_registration(
            "/home/nea/ensemble-src-wt-pbt-r1-changelog/", self.REGISTERED
        )
        assert resolution.verdict == core.REGISTRATION_EXACT_REGISTERED

    def test_a_prefix_of_a_registered_path_is_not_a_match(self) -> None:
        resolution = core.resolve_registration(
            "/home/nea/ensemble-src-wt-pbt-r1", self.REGISTERED
        )
        assert resolution.verdict == core.REGISTRATION_UNREGISTERED
        assert resolution.registered is False

    def test_the_container_of_a_registered_worktree_is_refused(self) -> None:
        resolution = core.resolve_registration("/home/nea", self.REGISTERED)
        assert resolution.verdict == core.REGISTRATION_ANCESTOR
        assert resolution.registered is True

    def test_a_path_inside_a_registered_worktree_is_refused(self) -> None:
        resolution = core.resolve_registration(
            "/home/nea/ensemble-src-wt-pbt-r1-changelog/src", self.REGISTERED
        )
        assert resolution.verdict == core.REGISTRATION_DESCENDANT
        assert resolution.registered is True

    def test_an_unrelated_path_is_unregistered(self) -> None:
        resolution = core.resolve_registration("/tmp/scratch-tree", self.REGISTERED)
        assert resolution.verdict == core.REGISTRATION_UNREGISTERED
        assert resolution.registered is False
        assert resolution.resolved == "/tmp/scratch-tree"

    def test_an_unparseable_candidate_is_unknown_not_unregistered(self) -> None:
        resolution = core.resolve_registration("/tmp/f oo", self.REGISTERED)
        assert resolution.verdict == core.REGISTRATION_UNKNOWN
        assert resolution.registered is False
        assert resolution.resolved is None


class TestRequestedCandidateResolution:
    REGISTERED = (
        "/home/nea/ensemble-src-wt-pbt-r1-changelog",
        "/home/nea/ensemble-src-wt-pbt-relbump",
    )

    def test_exact_basename_resolves_to_the_exact_path(self) -> None:
        results = core.resolve_requested_candidates(
            ["ensemble-src-wt-pbt-r1-changelog"], self.REGISTERED
        )
        assert len(results) == 1
        assert results[0].verdict == core.REGISTRATION_EXACT_REGISTERED
        assert results[0].resolved == "/home/nea/ensemble-src-wt-pbt-r1-changelog"

    def test_an_absent_name_resolves_to_nothing_and_records_the_near_match(self) -> None:
        results = core.resolve_requested_candidates(
            ["ensemble-src-wt-pbt-rel"], self.REGISTERED
        )
        assert results[0].verdict == core.REGISTRATION_ABSENT
        assert results[0].resolved is None
        # The near match is RECORDED for the operator ...
        assert "/home/nea/ensemble-src-wt-pbt-relbump" in results[0].near_matches
        # ... and NEVER substituted.
        assert results[0].matched_paths == ()

    def test_an_absent_path_resolves_to_nothing(self) -> None:
        results = core.resolve_requested_candidates(
            ["/home/nea/ensemble-src-wt-changelog"],
            self.REGISTERED,
            path_exists=lambda p: False,
        )
        assert results[0].verdict == core.REGISTRATION_ABSENT
        assert results[0].resolved is None

    def test_a_name_that_exists_under_a_search_root_is_unregistered_not_absent(self) -> None:
        results = core.resolve_requested_candidates(
            ["ensemble-src-wt-changelog"],
            self.REGISTERED,
            search_roots=["/home/nea"],
            path_exists=lambda p: p == "/home/nea/ensemble-src-wt-changelog",
        )
        assert results[0].verdict == core.REGISTRATION_UNREGISTERED
        assert results[0].resolved == "/home/nea/ensemble-src-wt-changelog"

    def test_an_ambiguous_name_resolves_to_nothing(self) -> None:
        results = core.resolve_requested_candidates(
            ["ensemble-src-wt"],
            ("/home/nea/one/ensemble-src-wt", "/home/nea/two/ensemble-src-wt"),
        )
        assert results[0].verdict == core.REGISTRATION_AMBIGUOUS
        assert results[0].resolved is None


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — liveness
# ─────────────────────────────────────────────────────────────────────────────


def _evidence(
    *,
    markers=("ari-room-harness",),
    process_rows=(),
    visibility="full",
    artifact_mtimes=None,
    unreadable_artifacts=(),
    progress=None,
    now=NOW,
):
    return core.LivenessEvidence(
        run_id="ari-room-harness",
        recorded_pid=1635545,
        markers=tuple(markers),
        process_table=core.ProcessTable(rows=tuple(process_rows), visibility=visibility),
        artifact_mtimes=dict(artifact_mtimes or {}),
        unreadable_artifacts=tuple(unreadable_artifacts),
        progress=progress or core.ProgressState(),
        now=now,
        stale_after_s=6 * HOUR,
    )


class TestLivenessLegs:
    def test_a_live_process_makes_the_run_alive(self) -> None:
        evidence = _evidence(
            process_rows=[
                core.ProcessRow(
                    pid=1700001,
                    cmdline="python3 /opt/ari-room-harness/run.py --shard shard-7",
                )
            ],
            artifact_mtimes={"/tmp/run/artifact.bin": NOW - 10},
            progress=core.ProgressState(
                present=True, readable=True, parsed=True, shard="shard-7", updated_at=NOW - 10
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.verdict == core.LIVENESS_ALIVE
        assert decision.legs["process_table"] == core.LIVENESS_ALIVE
        assert decision.matched_pids == (1700001,)

    def test_all_three_legs_dead_makes_the_run_dead(self) -> None:
        evidence = _evidence(
            process_rows=[],
            artifact_mtimes={"/tmp/run/artifact.bin": NOW - 100 * HOUR},
            progress=core.ProgressState(
                present=True,
                readable=True,
                parsed=True,
                shard="shard-6",
                updated_at=NOW - 100 * HOUR,
                mtime=NOW - 100 * HOUR,
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.verdict == core.LIVENESS_DEAD
        assert set(decision.legs.values()) == {core.LIVENESS_DEAD}

    def test_one_unknown_leg_makes_the_whole_verdict_unknown(self) -> None:
        evidence = _evidence(
            process_rows=[],
            artifact_mtimes={"/tmp/run/artifact.bin": NOW - 100 * HOUR},
            progress=core.ProgressState(present=False, readable=False, parsed=False),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.verdict == core.LIVENESS_UNKNOWN
        assert decision.legs["progress_file"] == core.LIVENESS_UNKNOWN

    def test_a_partial_process_table_never_yields_dead(self) -> None:
        """The root-owned blind spot: an unreadable cwd link cannot rule a
        holder out, so the leg is UNKNOWN."""
        evidence = _evidence(
            process_rows=[],
            visibility="partial",
            artifact_mtimes={"/tmp/run/artifact.bin": NOW - 100 * HOUR},
            progress=core.ProgressState(
                present=True,
                readable=True,
                parsed=True,
                shard="shard-6",
                updated_at=NOW - 100 * HOUR,
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["process_table"] == core.LIVENESS_UNKNOWN
        assert decision.verdict == core.LIVENESS_UNKNOWN

    def test_an_unreadable_artifact_makes_the_artifact_leg_unknown(self) -> None:
        evidence = _evidence(
            process_rows=[],
            artifact_mtimes={},
            unreadable_artifacts=("/tmp/run/artifact.bin",),
            progress=core.ProgressState(
                present=True,
                readable=True,
                parsed=True,
                shard="shard-6",
                updated_at=NOW - 100 * HOUR,
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["artifact_write_times"] == core.LIVENESS_UNKNOWN

    def test_no_artifacts_at_all_is_unknown_never_dead(self) -> None:
        evidence = _evidence(
            process_rows=[],
            artifact_mtimes={},
            progress=core.ProgressState(
                present=True,
                readable=True,
                parsed=True,
                shard="shard-6",
                updated_at=NOW - 100 * HOUR,
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.legs["artifact_write_times"] == core.LIVENESS_UNKNOWN

    def test_a_fresh_artifact_alone_makes_the_run_alive(self) -> None:
        evidence = _evidence(
            process_rows=[],
            artifact_mtimes={"/tmp/run/artifact.bin": NOW - 5},
            progress=core.ProgressState(
                present=True,
                readable=True,
                parsed=True,
                shard="shard-6",
                updated_at=NOW - 100 * HOUR,
            ),
        )
        decision = core.evaluate_liveness(evidence)
        assert decision.verdict == core.LIVENESS_ALIVE
        assert decision.legs["artifact_write_times"] == core.LIVENESS_ALIVE


class TestRecordedPid:
    def test_absent_pid_is_absent(self) -> None:
        assert core.evaluate_recorded_pid(None, core.ProcessTable()) == "ABSENT"

    def test_a_vanished_pid_is_dead_as_a_pid(self) -> None:
        table = core.ProcessTable(rows=(core.ProcessRow(pid=1700001),))
        assert core.evaluate_recorded_pid(1635545, table) == "DEAD"

    def test_a_live_pid_is_alive(self) -> None:
        table = core.ProcessTable(rows=(core.ProcessRow(pid=1635545, start_time=42.0),))
        assert core.evaluate_recorded_pid(1635545, table) == "ALIVE"

    def test_a_recycled_pid_is_reused_not_alive(self) -> None:
        table = core.ProcessTable(rows=(core.ProcessRow(pid=1635545, start_time=99.0),))
        assert core.evaluate_recorded_pid(1635545, table, recorded_start_time=42.0) == "REUSED"


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — lane ownership
# ─────────────────────────────────────────────────────────────────────────────


class TestLaneOwnership:
    def test_a_live_lane_owning_the_candidate_blocks_it(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/home/nea/ensemble-src-wt-pbt-r1-changelog",
            [
                core.LaneOwnership(
                    lane_id="pytest-basetemp-tap",
                    worktree_paths=("/home/nea/ensemble-src-wt-pbt-r1-changelog",),
                    owner_state=core.LIVENESS_ALIVE,
                    source="kv_census:wt.claim.pbt",
                )
            ],
        )
        assert decision.verdict == core.OWNERSHIP_LIVE_LANE
        assert decision.owned_by_live_lane is True
        assert decision.lane_id == "pytest-basetemp-tap"

    def test_a_closed_lane_does_not_block(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree",
            [
                core.LaneOwnership(
                    lane_id="closed-lane",
                    worktree_paths=("/home/nea/tree",),
                    owner_state=core.LIVENESS_DEAD,
                )
            ],
            census_complete=True,
        )
        assert decision.verdict == core.OWNERSHIP_DEAD_LANE
        assert decision.owned_by_live_lane is False

    def test_an_unknown_lane_ownership_is_unknown_not_not_owned(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree",
            [
                core.LaneOwnership(
                    lane_id="mystery",
                    worktree_paths=("/home/nea/tree",),
                    owner_state=core.LIVENESS_UNKNOWN,
                )
            ],
        )
        assert decision.verdict == core.OWNERSHIP_UNKNOWN

    def test_no_claim_means_not_owned_when_the_census_read_succeeded(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree", [], census_complete=True
        )
        assert decision.verdict == core.OWNERSHIP_NOT_OWNED

    def test_an_incomplete_census_read_is_unknown_not_not_owned(self) -> None:
        """THE silent-False guard.

        An empty (or failed) census read is NOT proof that no lane claims
        the candidate — the reclaim skill says the census may read ``{}`` for
        a partition it cannot see.  The default is therefore UNKNOWN, which
        refuses.
        """
        decision = core.evaluate_lane_ownership("/home/nea/tree", [])
        assert decision.verdict == core.OWNERSHIP_UNKNOWN
        assert decision.reason == "census_read_incomplete"

    def test_a_closed_lane_does_not_release_a_tree_when_the_census_is_incomplete(self) -> None:
        """A closed lane's row may be the only row the census carried: an
        incomplete read cannot prove no OTHER live lane owns the path."""
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree",
            [
                core.LaneOwnership(
                    lane_id="closed-lane",
                    worktree_paths=("/home/nea/tree",),
                    owner_state=core.LIVENESS_DEAD,
                )
            ],
        )
        assert decision.verdict == core.OWNERSHIP_UNKNOWN
        assert decision.reason == "census_read_incomplete"

    def test_a_live_lane_is_refused_even_when_the_census_is_incomplete(self) -> None:
        """A positive live claim needs no census completeness."""
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree",
            [
                core.LaneOwnership(
                    lane_id="live-lane",
                    worktree_paths=("/home/nea/tree",),
                    owner_state=core.LIVENESS_ALIVE,
                )
            ],
        )
        assert decision.verdict == core.OWNERSHIP_LIVE_LANE

    def test_census_read_completeness_helper(self) -> None:
        assert core.census_read_is_complete({}) is False
        assert core.census_read_is_complete({"wt.claim.x": {"path": "/p"}}) is True

    def test_w4_completeness_is_all_rows_parsed_not_non_empty(self) -> None:
        """W4 (round 2): a NON-EMPTY census of unparseable rows is an
        INCOMPLETE read — the unparseable row may be the claim that owns
        the candidate, so it is never permissive."""
        rows = {
            "wt.claim.ok": {"path": "/p", "state": "closed"},
            "wt.claim.scalar": "wt.claim.scalar: {broken json",  # not a mapping
            "wt.claim.no-path": {"state": "closed"},            # no path
        }
        assert core.census_skipped_rows(rows) == 2
        assert core.census_read_is_complete(rows) is False
        # the ownership verdict for a candidate under that read: UNKNOWN ⇒
        # REFUSING, with the core's own reason string
        decision = core.evaluate_lane_ownership(
            "/p", core.lane_ownerships_from_kv_rows(rows),
            census_complete=core.census_read_is_complete(rows),
        )
        assert decision.verdict == core.OWNERSHIP_UNKNOWN
        assert decision.reason == "census_read_incomplete"
        # a clean census of the same size IS complete
        clean = {"wt.claim.ok": {"path": "/p", "state": "closed"}}
        assert core.census_skipped_rows(clean) == 0
        assert core.census_read_is_complete(clean) is True

    def test_a_lane_that_owns_the_container_also_owns_the_candidate(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/home/nea/tree/src",
            [
                core.LaneOwnership(
                    lane_id="lane",
                    worktree_paths=("/home/nea/tree",),
                    owner_state=core.LIVENESS_ALIVE,
                )
            ],
        )
        assert decision.verdict == core.OWNERSHIP_LIVE_LANE

    def test_kv_census_rows_become_ownership_records(self) -> None:
        rows = {
            "wt.claim.disk-auto-mgmt-m4": {
                "path": "/home/nea/ensemble-src-wt-diskmgmt-m4",
                "slug": "disk-auto-mgmt-m4",
                "state": "active",
                "lane": "sonic-developer",
            },
            "wt.active.some-closed": {
                "path": "/home/nea/tree-closed",
                "slug": "some-closed",
                "state": "closed",
            },
        }
        ownerships = core.lane_ownerships_from_kv_rows(rows)
        assert len(ownerships) == 2
        by_lane = {o.lane_id: o for o in ownerships}
        assert by_lane["disk-auto-mgmt-m4"].owner_state == core.LIVENESS_ALIVE
        assert by_lane["some-closed"].owner_state == core.LIVENESS_DEAD
        decision = core.evaluate_lane_ownership(
            "/home/nea/ensemble-src-wt-diskmgmt-m4",
            ownerships,
            census_complete=core.census_read_is_complete(rows),
        )
        assert decision.verdict == core.OWNERSHIP_LIVE_LANE


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — the per-tree unpushed count
# ─────────────────────────────────────────────────────────────────────────────


class TestUnpushedCommits:
    def test_zero_per_tree_commits_means_no_unpushed(self) -> None:
        decision = core.evaluate_unpushed_commits(
            core.UnpushedEvidence(tree_path="/t", per_tree_count=0)
        )
        assert decision.verdict == core.UNPUSHED_NONE
        assert decision.unpushed_commits == 0
        assert decision.global_count_rejected is False

    def test_a_missing_per_tree_count_is_unknown(self) -> None:
        decision = core.evaluate_unpushed_commits(
            core.UnpushedEvidence(tree_path="/t", per_tree_count=None)
        )
        assert decision.verdict == core.UNPUSHED_UNKNOWN
        assert decision.unpushed_commits is None

    def test_a_repo_global_count_is_rejected_when_it_disagrees(self) -> None:
        decision = core.evaluate_unpushed_commits(
            core.UnpushedEvidence(
                tree_path="/t", per_tree_count=0, repo_global_count=173
            )
        )
        assert decision.unpushed_commits == 0
        assert decision.global_count == 173
        assert decision.global_count_rejected is True
        assert "repo_global_count_rejected" in decision.reason


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4b — the D4 reachability class (content exists nowhere else)
# ─────────────────────────────────────────────────────────────────────────────


class TestD4Reachability:
    """D4 — a candidate whose content exists NOWHERE ELSE is never reclaimable.

    The reachability ANSWER is an INPUT: the core never runs git, so the
    decision is testable without a repository and the purity contract holds.
    """

    def test_content_that_exists_nowhere_else_is_the_protect_class(self) -> None:
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(tree_path="/t", content_exists_elsewhere=False)
        )
        assert decision.verdict == core.D4_NOWHERE_ELSE
        assert decision.protects is True
        assert decision.unknown is False

    def test_content_that_exists_elsewhere_is_clear(self) -> None:
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(tree_path="/t", content_exists_elsewhere=True)
        )
        assert decision.verdict == core.D4_ELSEWHERE
        assert decision.protects is False
        assert decision.unknown is False

    def test_no_evidence_is_unknown_not_a_clear(self) -> None:
        decision = core.evaluate_d4_reachability(core.D4Evidence(tree_path="/t"))
        assert decision.verdict == core.D4_UNKNOWN
        assert decision.unknown is True
        assert decision.content_exists_elsewhere is None

    def test_the_count_form_derives_the_verdict(self) -> None:
        covered = core.evaluate_d4_reachability(core.D4Evidence(uncovered_commits=0))
        assert covered.verdict == core.D4_ELSEWHERE
        assert covered.uncovered_commits == 0
        uncovered = core.evaluate_d4_reachability(core.D4Evidence(uncovered_commits=3))
        assert uncovered.verdict == core.D4_NOWHERE_ELSE
        assert uncovered.uncovered_commits == 3

    def test_the_count_form_and_the_boolean_must_agree(self) -> None:
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(content_exists_elsewhere=True, uncovered_commits=4)
        )
        assert decision.verdict == core.D4_UNKNOWN
        assert "contradiction" in decision.reason

    def test_agreeing_forms_are_accepted(self) -> None:
        decision = core.evaluate_d4_reachability(
            core.D4Evidence(content_exists_elsewhere=False, uncovered_commits=4)
        )
        assert decision.verdict == core.D4_NOWHERE_ELSE
        assert decision.uncovered_commits == 4

    def test_the_command_is_recorded_for_the_receipt_and_never_run(self) -> None:
        evidence = core.D4Evidence(
            tree_path="/t",
            content_exists_elsewhere=False,
            command="git -C /t rev-list --count HEAD --not --branches --tags --remotes",
        )
        decision = core.evaluate_d4_reachability(evidence)
        assert decision.verdict == core.D4_NOWHERE_ELSE
        assert evidence.command, "the caller records what it ran"


class TestD4InTheDecision:
    """The D4 leg inside the assembled verdict."""

    def test_the_protect_class_is_refused_with_the_d4_reason_named(self) -> None:
        inputs = _passing_inputs()
        inputs["d4"] = core.D4Decision(
            verdict=core.D4_NOWHERE_ELSE, content_exists_elsewhere=False
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED
        assert core.D4_REFUSAL_REASON in decision.blockers

    def test_content_that_exists_elsewhere_may_proceed(self) -> None:
        inputs = _passing_inputs()
        inputs["d4"] = core.D4Decision(
            verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is True
        assert decision.verdict == core.RECLAIMABLE
        assert "d4:content_exists_elsewhere" in decision.notes

    def test_an_unknown_d4_leg_refuses(self) -> None:
        inputs = _passing_inputs()
        inputs["d4"] = core.D4Decision(verdict=core.D4_UNKNOWN)
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED_UNKNOWN
        assert "d4:unknown" in decision.unknowns

    def test_an_omitted_d4_leg_refuses_it_cannot_be_switched_off(self) -> None:
        """THE fail-closed pin: omitting the leg is NOT a clearance.

        This is what makes the class load-bearing: a caller that forgets to
        evaluate D4 gets a refusal, never a silent "reclaimable".
        """
        inputs = _passing_inputs()
        del inputs["d4"]
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED_UNKNOWN
        assert "d4:not_evaluated" in decision.unknowns

    def test_an_unrecognised_d4_verdict_is_not_a_clear(self) -> None:
        inputs = _passing_inputs()
        inputs["d4"] = core.D4Decision(verdict="SOMETHING_ELSE")
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert "d4:unknown" in decision.unknowns

    def test_the_d4_reason_is_distinct_from_the_unpushed_reason(self) -> None:
        """THE census pin: the two classes must never read as one."""
        assert core.D4_REFUSAL_REASON.startswith("d4:")
        assert not core.D4_REFUSAL_REASON.startswith("unpushed:")
        assert core.D4_REFUSAL_REASON != "unpushed:0_commits"
        unpushed_values = {
            core.UNPUSHED_NONE,
            core.UNPUSHED_PRESENT,
            core.UNPUSHED_UNKNOWN,
        }
        assert core.D4_ELSEWHERE not in unpushed_values
        assert core.D4_NOWHERE_ELSE not in unpushed_values
        assert core.D4_UNKNOWN not in unpushed_values

    def test_a_d4_refusal_and_an_unpushed_refusal_name_different_reasons(self) -> None:
        d4_inputs = _passing_inputs()
        d4_inputs["d4"] = core.D4Decision(verdict=core.D4_NOWHERE_ELSE)
        d4_decision = core.decide_reclaim_eligibility("/tmp/tree", **d4_inputs)

        unpushed_inputs = _passing_inputs()
        unpushed_inputs["unpushed"] = core.UnpushedDecision(
            verdict=core.UNPUSHED_PRESENT, unpushed_commits=4
        )
        unpushed_decision = core.decide_reclaim_eligibility("/tmp/tree", **unpushed_inputs)

        assert core.D4_REFUSAL_REASON in d4_decision.blockers
        assert "unpushed:4_commits" in unpushed_decision.blockers
        assert core.D4_REFUSAL_REASON not in unpushed_decision.blockers
        assert "unpushed:4_commits" not in d4_decision.blockers

    def test_a_d4_clear_candidate_is_still_refused_by_a_live_lane(self) -> None:
        """The new leg does not weaken the live-lane veto."""
        inputs = _passing_inputs()
        inputs["ownership"] = core.OwnershipDecision(
            verdict=core.OWNERSHIP_LIVE_LANE, lane_id="lane"
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert any(b.startswith("ownership:") for b in decision.blockers)

    def test_a_d4_refusal_does_not_weaken_the_unpushed_refusal(self) -> None:
        inputs = _passing_inputs()
        inputs["d4"] = core.D4Decision(verdict=core.D4_NOWHERE_ELSE)
        inputs["unpushed"] = core.UnpushedDecision(
            verdict=core.UNPUSHED_PRESENT, unpushed_commits=4
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert "unpushed:4_commits" in decision.blockers
        assert core.D4_REFUSAL_REASON in decision.blockers


def _function_node(name: str) -> ast.FunctionDef:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} is not defined in the core")


class TestD4Purity:
    """The reachability evidence is an INPUT — the core never runs git."""

    def test_the_d4_leg_never_shells_out(self) -> None:
        node = _function_node("evaluate_d4_reachability")
        forbidden_attrs = {"run", "call", "check_output", "Popen", "system", "popen"}
        offences: list[str] = []
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                func = child.func
                if isinstance(func, ast.Attribute) and func.attr in forbidden_attrs:
                    offences.append(f"line {child.lineno}: .{func.attr}()")
                if isinstance(func, ast.Name) and func.id in {"eval", "exec", "__import__"}:
                    offences.append(f"line {child.lineno}: {func.id}()")
        assert not offences, (
            "the D4 leg must consume the reachability evidence, not gather it:\n"
            + "\n".join(offences)
        )

    def test_the_core_imports_no_process_or_copy_module(self) -> None:
        tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        offenders = [
            name for name in imported if name.split(".")[0] in {"subprocess", "shutil"}
        ]
        assert not offenders, f"the core must stay pure: {offenders}"


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — bytes and the percentage ceiling
# ─────────────────────────────────────────────────────────────────────────────


class TestCeilingBudget:
    def test_the_ceiling_is_ceiling_arithmetic_and_the_ratio_is_separate(self) -> None:
        budget = core.compute_ceiling_budget(
            total_bytes=1000, used_bytes=950, ceiling_pct=10.0
        )
        assert budget.ceiling_bytes == 100
        # The TRUE ratio is used/(used+available) = 950/1000 = 0.95 here;
        # the df-style display is 95%. They are different numbers.
        assert budget.true_used_ratio == pytest.approx(0.95)
        assert budget.displayed_use_pct == pytest.approx(95.0)

    def test_a_zero_volume_does_not_divide_by_zero(self) -> None:
        budget = core.compute_ceiling_budget(
            total_bytes=0, used_bytes=0, ceiling_pct=10.0
        )
        assert budget.ceiling_bytes == 0
        assert budget.true_used_ratio == 0.0


class TestSelection:
    CANDIDATES = (
        core.CandidateSize(path="/a", bytes=400, eligible=True),
        core.CandidateSize(path="/b", bytes=300, eligible=True),
        core.CandidateSize(path="/c", bytes=200, eligible=True),
        core.CandidateSize(path="/d", bytes=100, eligible=False, note="owned_by_live_lane"),
    )

    def test_the_selection_is_ordered_by_bytes(self) -> None:
        plan = core.select_by_bytes(self.CANDIDATES, byte_target_bytes=None)
        assert [c.path for c in plan.selected] == ["/a", "/b", "/c"]
        assert plan.selected_bytes == 900

    def test_an_ineligible_candidate_is_never_selected(self) -> None:
        plan = core.select_by_bytes(self.CANDIDATES, byte_target_bytes=None)
        assert "/d" not in [c.path for c in plan.selected]
        skipped = {c.path: reason for c, reason in plan.skipped}
        assert skipped["/d"] == "owned_by_live_lane"

    def test_the_ceiling_bounds_the_total(self) -> None:
        plan = core.select_by_bytes(self.CANDIDATES, ceiling_bytes=500)
        assert plan.selected_bytes <= 500
        assert [c.path for c in plan.selected] == ["/a"]
        skipped = {c.path: reason for c, reason in plan.skipped}
        assert skipped["/b"] == "would_exceed_ceiling"

    def test_the_target_stops_the_selection(self) -> None:
        plan = core.select_by_bytes(self.CANDIDATES, byte_target_bytes=500)
        assert plan.selected_bytes == 700  # /a + /b overshoots a 500 B target
        assert plan.target_reached is True

    def test_a_candidate_larger_than_the_whole_ceiling_is_skipped(self) -> None:
        plan = core.select_by_bytes(
            (core.CandidateSize(path="/huge", bytes=10_000, eligible=True),),
            ceiling_bytes=500,
        )
        assert plan.selected == ()
        assert plan.skipped[0][1] == "would_exceed_ceiling"


# ─────────────────────────────────────────────────────────────────────────────
# The assembly
# ─────────────────────────────────────────────────────────────────────────────


def _passing_inputs():
    return dict(
        registration=core.resolve_registration("/tmp/tree", ()),
        liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
        ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
        unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE, unpushed_commits=0),
        d4=core.D4Decision(
            verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True
        ),
        clean=True,
    )


class TestDecision:
    def test_every_gate_passing_is_reclaimable(self) -> None:
        decision = core.decide_reclaim_eligibility("/tmp/tree", **_passing_inputs())
        assert decision.reclaimable is True
        assert decision.verdict == core.RECLAIMABLE
        assert decision.blockers == ()
        assert decision.unknowns == ()

    def test_a_registered_worktree_is_refused(self) -> None:
        inputs = _passing_inputs()
        inputs["registration"] = core.resolve_registration(
            "/tmp/tree", ("/tmp/tree",)
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED
        assert any(b.startswith("registration:") for b in decision.blockers)

    def test_a_live_lane_is_refused(self) -> None:
        inputs = _passing_inputs()
        inputs["ownership"] = core.OwnershipDecision(
            verdict=core.OWNERSHIP_LIVE_LANE, lane_id="lane"
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert any(b.startswith("ownership:") for b in decision.blockers)

    def test_unpushed_commits_are_refused(self) -> None:
        inputs = _passing_inputs()
        inputs["unpushed"] = core.UnpushedDecision(
            verdict=core.UNPUSHED_PRESENT, unpushed_commits=4
        )
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert any(b.startswith("unpushed:") for b in decision.blockers)

    def test_an_unknown_leg_refuses_and_is_reported_separately(self) -> None:
        inputs = _passing_inputs()
        inputs["liveness"] = core.LivenessDecision(verdict=core.LIVENESS_UNKNOWN)
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert decision.verdict == core.REFUSED_UNKNOWN
        assert decision.blockers == ()
        assert decision.unknowns == ("liveness:unknown",)

    def test_an_unevaluated_leg_is_unknown_not_a_pass(self) -> None:
        inputs = _passing_inputs()
        inputs["ownership"] = None
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert "ownership:not_evaluated" in decision.unknowns

    def test_a_dirty_tree_is_refused(self) -> None:
        inputs = _passing_inputs()
        inputs["clean"] = False
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.reclaimable is False
        assert "cleanliness:dirty" in decision.blockers

    def test_a_refusal_always_carries_a_reason(self) -> None:
        inputs = _passing_inputs()
        inputs["clean"] = False
        decision = core.decide_reclaim_eligibility("/tmp/tree", **inputs)
        assert decision.blockers or decision.unknowns


# ─────────────────────────────────────────────────────────────────────────────
# Collectors
# ─────────────────────────────────────────────────────────────────────────────


class TestProgressFile:
    def test_a_progress_file_is_parsed(self, tmp_path: Path) -> None:
        path = tmp_path / "progress.json"
        path.write_text(
            json.dumps(
                {
                    "run_id": "ari-room-harness",
                    "shard": "shard-7",
                    "completed_shards": ["shard-1", "shard-6"],
                    "updated_at": "2026-12-05T10:49:00+00:00",
                }
            ),
            encoding="utf-8",
        )
        state = core.parse_progress_file(str(path))
        assert state.present is True
        assert state.readable is True
        assert state.parsed is True
        assert state.shard == "shard-7"
        assert state.completed == ("shard-1", "shard-6")
        assert state.updated_at is not None

    def test_a_missing_progress_file_is_unknown_not_dead(self, tmp_path: Path) -> None:
        state = core.parse_progress_file(str(tmp_path / "nope.json"))
        assert state.present is False
        assert state.parsed is False
        assert state.error == "progress_file_absent"

    def test_an_unparseable_progress_file_is_unknown(self, tmp_path: Path) -> None:
        path = tmp_path / "progress.json"
        path.write_text("not json at all", encoding="utf-8")
        state = core.parse_progress_file(str(path))
        assert state.parsed is False
        assert state.error == "progress_file_unparseable"


class TestProcessTable:
    def test_the_reader_sees_this_process(self) -> None:
        table = core.read_process_table("/proc")
        assert table.rows, "the process table must not be empty"
        assert any(row.pid == os.getpid() for row in table.rows)

    def test_the_reader_excludes_the_requested_pids(self) -> None:
        table = core.read_process_table("/proc", exclude_pids=(os.getpid(),))
        assert all(row.pid != os.getpid() for row in table.rows)


class TestMaxDescendantMtime:
    def test_the_newest_descendant_wins_not_the_root(self, tmp_path: Path) -> None:
        root = tmp_path / "tree"
        nested = root / "a" / "b"
        nested.mkdir(parents=True)
        old = root / "old.txt"
        old.write_text("x", encoding="utf-8")
        os.utime(old, (NOW - 10 * HOUR, NOW - 10 * HOUR))
        new = nested / "new.txt"
        new.write_text("x", encoding="utf-8")
        os.utime(new, (NOW, NOW))
        newest, path = core.max_descendant_mtime(str(root))
        assert newest == pytest.approx(NOW, abs=2)
        assert path == str(new)


class TestManifest:
    HEADER = (
        "seq\tts_utc\tpath\tkind\tinner_newest_mtime\tage_h\tbytes_alloc\t"
        "bytes_apparent\trank_seq\tclass\tguard_symlink\tguard_registry\t"
        "guard_liveness\tguard_cold\tguard_secret\tguard_system\tguard_mount\t"
        "guard_foreign_owner\tguard_stat_error\tguard_raw_store\treg_files_read\t"
        "reread_ms\troots_n\tmember_set_age_ms\tcensus_age_s\tlsof_window_age_s\t"
        "status\treason"
    )

    def _row(self, seq, path, size, status, ts="2026-12-04T04:55:33Z"):
        cells = [""] * len(self.HEADER.split("\t"))
        cells[0] = str(seq)
        cells[1] = ts
        cells[2] = path
        cells[6] = str(size)
        cells[7] = str(size)
        cells[26] = status
        cells[27] = "reason"
        return "\t".join(cells)

    def test_the_status_column_is_located_by_name_not_by_index(self, tmp_path: Path) -> None:
        manifest = tmp_path / "manifest.tsv"
        manifest.write_text(
            self.HEADER + "\n" + self._row(1, "/tmp/a", 100, "planned") + "\n",
            encoding="utf-8",
        )
        table = core.read_manifest_table(str(manifest))
        assert table.status_index == 26  # zero-based index of column 27
        assert table.header[26] == "status"
        assert len(table.rows) == 1
        assert table.malformed_rows == ()

    def test_a_manifest_without_a_status_column_is_not_a_sweep_manifest(self, tmp_path: Path) -> None:
        manifest = tmp_path / "manifest.tsv"
        manifest.write_text("path\tbytes_apparent\n/tmp/a\t100\n", encoding="utf-8")
        table = core.read_manifest_table(str(manifest))
        assert table.status_index is None
        assert core.manifest_vocabulary_ok(table) is False
        # The byte summary still reads the columns the header declares ...
        summary = core.summarise_census(table)
        assert summary.unique_paths == 1
        assert summary.deduped_sum_bytes == 100

    def test_each_path_is_counted_once(self, tmp_path: Path) -> None:
        manifest = tmp_path / "manifest.tsv"
        manifest.write_text(
            self.HEADER
            + "\n"
            + self._row(1, "/tmp/a", 100, "planned")
            + "\n"
            + self._row(1, "/tmp/a", 100, "removed")
            + "\n"
            + self._row(2, "/tmp/b", 50, "planned")
            + "\n"
            + self._row(2, "/tmp/b", 50, "removed")
            + "\n",
            encoding="utf-8",
        )
        table = core.read_manifest_table(str(manifest))
        summary = core.summarise_census(table)
        assert summary.unique_paths == 2
        assert summary.duplicate_paths == 2
        assert summary.deduped_sum_bytes == 150
        # The unfiltered sum DOUBLE-COUNTS: 4 rows for 2 paths.
        assert summary.unfiltered_sum_bytes == 300

    def test_a_malformed_row_is_recorded_not_dropped(self, tmp_path: Path) -> None:
        manifest = tmp_path / "manifest.tsv"
        manifest.write_text(
            self.HEADER + "\n" + self._row(1, "/tmp/a", 100, "planned") + "\nshort\trow\n",
            encoding="utf-8",
        )
        table = core.read_manifest_table(str(manifest))
        assert table.malformed_rows == (3,)
        assert len(table.rows) == 1

    def test_cr_contamination_is_recorded_and_stripped(self, tmp_path: Path) -> None:
        manifest = tmp_path / "manifest.tsv"
        manifest.write_bytes(
            (self.HEADER + "\r\n" + self._row(1, "/tmp/a", 100, "planned") + "\r\n").encode()
        )
        table = core.read_manifest_table(str(manifest))
        assert table.cr_contaminated is True
        assert table.rows[0][2] == "/tmp/a"


# ─────────────────────────────────────────────────────────────────────────────
# THE OWNERSHIP VOCABULARY — canonical, closed, and completeness-pinned
# ─────────────────────────────────────────────────────────────────────────────


def _module_level_string_constants(path: Path) -> list[tuple[str, str]]:
    """``[(name, value)]`` for the module-scope string constants of a file.

    MODULE SCOPE, not "top-level statement": a declaration inside a
    module-level ``try:`` or ``if:`` block is still a module-scope
    declaration (that is exactly the shape of an import-first block with a
    local fallback).  A constant inside a FUNCTION is local — it is not a
    second source of truth for a vocabulary — so function bodies are
    skipped.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    found: list[tuple[str, str]] = []

    def collect(node: ast.AST) -> None:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found.append((target.id, node.value.value))
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            and isinstance(node.target, ast.Name)
        ):
            found.append((node.target.id, node.value.value))

    def walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue  # function-local: not a module declaration
            collect(child)
            walk(child)

    walk(tree)
    return found


def _ownership_vocabulary_violations(paths: list[Path]) -> list[str]:
    """The vocabulary-completeness detector.

    Two rules, and both are about the SAME failure — a specification
    authored in two places:

    1. a module may not declare an ownership verdict the canonical module
       does not carry (a verdict added in ONE module only);
    2. a module that redeclares a canonical NAME must give it the canonical
       VALUE (a hand-synced copy that drifts).

    The canonical module is
    ``scripts/maintenance/disk_reclaim_eligibility.py``; this function is
    the detector and it is exercised against a synthetic sibling, so the
    pin is proven to be able to fail even when no sibling exists yet.
    """
    canonical_values = set(core.OWNERSHIP_VERDICTS)
    canonical_names = {name: getattr(core, name) for name in core.OWNERSHIP_VERDICT_NAMES}
    violations: list[str] = []
    for path in paths:
        for name, value in _module_level_string_constants(path):
            if name not in OWNERSHIP_DECLARATION_NAMES and not name.startswith("OWNERSHIP_"):
                continue
            if value not in canonical_values:
                violations.append(
                    f"{path.name}:{name} declares ownership verdict {value!r}, "
                    "which the canonical vocabulary does not carry"
                )
            elif name in canonical_names and value != canonical_names[name]:
                violations.append(
                    f"{path.name}:{name} = {value!r} drifts from the canonical "
                    f"{canonical_names[name]!r}"
                )
    return violations


class TestOwnershipVocabulary:
    """The canonical ownership vocabulary: closed, exported, and pinned."""

    def test_the_canonical_vocabulary_is_exactly_five_verdicts(self) -> None:
        assert core.OWNERSHIP_VERDICTS == frozenset(
            {
                core.OWNERSHIP_LIVE_LANE,
                core.OWNERSHIP_DEAD_LANE,
                core.OWNERSHIP_UNKNOWN,
                core.OWNERSHIP_NOT_OWNED,
                core.OWNERSHIP_NOT_APPLICABLE,
            }
        )
        assert len(core.OWNERSHIP_VERDICT_NAMES) == 5
        assert set(core.OWNERSHIP_VERDICT_NAMES) == {
            "OWNERSHIP_LIVE_LANE",
            "OWNERSHIP_DEAD_LANE",
            "OWNERSHIP_UNKNOWN",
            "OWNERSHIP_NOT_OWNED",
            "OWNERSHIP_NOT_APPLICABLE",
        }

    def test_the_constant_is_exported(self) -> None:
        assert "OWNERSHIP_NOT_APPLICABLE" in core.__all__
        assert "OWNERSHIP_VERDICTS" in core.__all__
        assert "OWNERSHIP_VERDICT_NAMES" in core.__all__

    def test_the_fifth_verdict_is_distinct_from_the_other_four(self) -> None:
        others = {
            core.OWNERSHIP_LIVE_LANE,
            core.OWNERSHIP_DEAD_LANE,
            core.OWNERSHIP_UNKNOWN,
            core.OWNERSHIP_NOT_OWNED,
        }
        assert core.OWNERSHIP_NOT_APPLICABLE == "NOT_APPLICABLE"
        assert core.OWNERSHIP_NOT_APPLICABLE not in others
        assert len(others) == 4, "the four original verdicts must stay distinct"

    def test_the_canonical_names_map_into_the_canonical_values(self) -> None:
        for name in core.OWNERSHIP_VERDICT_NAMES:
            assert getattr(core, name) in core.OWNERSHIP_VERDICTS

    def test_the_completeness_detector_is_not_spuriously_red(self, tmp_path: Path) -> None:
        """A sibling that agrees with the canonical vocabulary is clean."""
        sibling = """
OWNERSHIP_LIVE_LANE = "OWNED_BY_LIVE_LANE"
OWNERSHIP_DEAD_LANE = "OWNED_BY_DEAD_LANE"
OWNERSHIP_UNKNOWN = "OWNERSHIP_UNKNOWN"
OWNERSHIP_NOT_OWNED = "NOT_OWNED"
NOT_APPLICABLE = "NOT_APPLICABLE"
"""
        path = tmp_path / "sibling.py"
        path.write_text(sibling, encoding="utf-8")
        assert _ownership_vocabulary_violations([path]) == []

    def test_the_completeness_detector_catches_a_verdict_added_in_one_module_only(
        self, tmp_path: Path
    ) -> None:
        """THE pin: a sixth verdict declared ONLY in a sibling is refused."""
        sibling = """
OWNERSHIP_LIVE_LANE = "OWNED_BY_LIVE_LANE"
OWNERSHIP_SHARED = "SHARED_BY_TWO_LANES"
"""
        path = tmp_path / "sibling.py"
        path.write_text(sibling, encoding="utf-8")
        violations = _ownership_vocabulary_violations([path])
        assert violations, "a verdict declared in one module only must be caught"
        assert any("OWNERSHIP_SHARED" in v for v in violations)

    def test_the_completeness_detector_catches_a_drifted_copy(self, tmp_path: Path) -> None:
        """A hand-synced copy that renames a verdict is caught too."""
        sibling = """
OWNERSHIP_LIVE_LANE = "OWNED_BY_A_LIVE_LANE"
"""
        path = tmp_path / "sibling.py"
        path.write_text(sibling, encoding="utf-8")
        violations = _ownership_vocabulary_violations([path])
        assert violations
        assert any("OWNERSHIP_LIVE_LANE" in v for v in violations)

    def test_the_completeness_detector_catches_a_swapped_copy(self, tmp_path: Path) -> None:
        """A copy that swaps two canonical values is caught: the name is
        canonical, the value is not THAT name's value."""
        sibling = """
OWNERSHIP_LIVE_LANE = "NOT_OWNED"
"""
        path = tmp_path / "sibling.py"
        path.write_text(sibling, encoding="utf-8")
        violations = _ownership_vocabulary_violations([path])
        assert violations
        assert any("drifts from the canonical" in v for v in violations)

    def test_no_sibling_module_declares_a_verdict_this_module_lacks(self) -> None:
        """The live pin over the real maintenance modules.

        VACUOUS on this branch (the sibling budget module has not landed
        here); it bites once it does.  The detector itself is proven by the
        synthetic-sibling tests above.
        """
        siblings = [
            p
            for p in sorted(MAINTENANCE_DIR.glob("*.py"))
            if p.name != SCRIPT_PATH.name
        ]
        violations = _ownership_vocabulary_violations(siblings)
        assert not violations, (
            "the ownership vocabulary lives in ONE module:\n" + "\n".join(violations)
        )


class TestOwnershipNotApplicable:
    """``NOT_APPLICABLE`` — a class with NO lane-ownership concept."""

    def test_the_predicate_returns_it_when_the_class_has_no_ownership_concept(self) -> None:
        decision = core.evaluate_lane_ownership(
            "/var/log/journal",
            (),
            census_complete=True,
            ownership_applies=False,
        )
        assert decision.verdict == core.OWNERSHIP_NOT_APPLICABLE
        assert decision.not_applicable is True
        assert decision.owned_by_live_lane is False

    def test_it_is_produced_even_with_an_incomplete_census(self) -> None:
        """The class has no ownership concept, so the census's completeness
        is irrelevant to it — and it must never read as UNKNOWN."""
        decision = core.evaluate_lane_ownership(
            "/var/log/journal",
            (),
            census_complete=False,
            ownership_applies=False,
        )
        assert decision.verdict == core.OWNERSHIP_NOT_APPLICABLE

    def test_it_is_permissive_and_never_a_refusal(self) -> None:
        """The whole point: NOT_APPLICABLE CLEARS the ownership gate."""
        decision = core.decide_reclaim_eligibility(
            "/var/log/journal",
            registration=core.resolve_registration("/var/log/journal", ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.ownership_not_applicable(),
            unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE, unpushed_commits=0),
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is True
        assert decision.verdict == core.RECLAIMABLE
        assert decision.blockers == ()
        assert decision.unknowns == ()

    def test_it_is_not_unknown_and_not_not_owned(self) -> None:
        """Three different statements, three different verdicts."""
        assert core.OWNERSHIP_NOT_APPLICABLE != core.OWNERSHIP_UNKNOWN
        assert core.OWNERSHIP_NOT_APPLICABLE != core.OWNERSHIP_NOT_OWNED
        assert core.OWNERSHIP_UNKNOWN != core.OWNERSHIP_NOT_OWNED

    def test_the_canonical_helper_builds_the_verdict(self) -> None:
        decision = core.ownership_not_applicable()
        assert decision.verdict == core.OWNERSHIP_NOT_APPLICABLE
        assert decision.not_applicable is True

    def test_a_live_lane_still_wins_over_a_not_applicable_declaration(self) -> None:
        """THE JANITOR RULE: "the owner's lifecycle is the tap".

        An owner lane's live worktrees stay protected REGARDLESS of class
        match, so NOT_APPLICABLE can never override a live claim.  This is
        the Emperor's rule and it is load-bearing.
        """
        decision = core.evaluate_lane_ownership(
            "/home/nea/ensemble-src-wt-live",
            [
                core.LaneOwnership(
                    lane_id="live-lane",
                    worktree_paths=("/home/nea/ensemble-src-wt-live",),
                    owner_state=core.LIVENESS_ALIVE,
                )
            ],
            ownership_applies=False,
        )
        assert decision.verdict == core.OWNERSHIP_LIVE_LANE
        assert decision.not_applicable is False

    def test_a_live_lane_still_blocks_the_assembly_under_a_not_applicable_class(self) -> None:
        decision = core.decide_reclaim_eligibility(
            "/home/nea/ensemble-src-wt-live",
            registration=core.resolve_registration("/home/nea/ensemble-src-wt-live", ()),
            liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
            ownership=core.evaluate_lane_ownership(
                "/home/nea/ensemble-src-wt-live",
                [
                    core.LaneOwnership(
                        lane_id="live-lane",
                        worktree_paths=("/home/nea/ensemble-src-wt-live",),
                        owner_state=core.LIVENESS_ALIVE,
                    )
                ],
                ownership_applies=False,
            ),
            unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE, unpushed_commits=0),
            d4=core.D4Decision(verdict=core.D4_ELSEWHERE, content_exists_elsewhere=True),
            clean=True,
        )
        assert decision.reclaimable is False
        assert any(b.startswith("ownership:") for b in decision.blockers)

    def test_the_four_original_verdicts_are_unchanged(self) -> None:
        """The default (``ownership_applies=True``) keeps the four verdicts
        exactly as they were."""
        live = core.evaluate_lane_ownership(
            "/t",
            [
                core.LaneOwnership(
                    lane_id="l", worktree_paths=("/t",), owner_state=core.LIVENESS_ALIVE
                )
            ],
        )
        assert live.verdict == core.OWNERSHIP_LIVE_LANE
        dead = core.evaluate_lane_ownership(
            "/t",
            [
                core.LaneOwnership(
                    lane_id="l", worktree_paths=("/t",), owner_state=core.LIVENESS_DEAD
                )
            ],
            census_complete=True,
        )
        assert dead.verdict == core.OWNERSHIP_DEAD_LANE
        unknown = core.evaluate_lane_ownership(
            "/t",
            [
                core.LaneOwnership(
                    lane_id="l", worktree_paths=("/t",), owner_state=core.LIVENESS_UNKNOWN
                )
            ],
        )
        assert unknown.verdict == core.OWNERSHIP_UNKNOWN
        not_owned = core.evaluate_lane_ownership("/t", [], census_complete=True)
        assert not_owned.verdict == core.OWNERSHIP_NOT_OWNED


# ─────────────────────────────────────────────────────────────────────────────
# THE UID-SCOPED OCCUPANCY LEG — the holder census (fail-closed on UNKNOWN)
# ─────────────────────────────────────────────────────────────────────────────


def _fake_proc_pid(root, pid, *, uid=None, cwd=None, exe=None, fds=None,
                   maps=None, cmdline=None, status=True, unreadable=False,
                   unreadable_fd=False, cgroup=None, comm=None):
    """ONE fake /proc/<pid> entry — the shape the occupancy scan reads.

    THE LEGS: ``status`` (the ``Uid:`` line — the process's SCOPE), ``cwd``,
    ``exe``, every ``fd/*`` link, ``maps`` and ``cmdline``.  Every leg is
    optional, so one fixture can model ONE leg at a time.

    THE FRONT-DOOR RULING'S EVIDENCE: ``comm`` (a bare name, written to
    ``comm``) and ``cgroup`` (the RAW LINES of ``cgroup`` — a string that is
    written verbatim, or a sequence written one line each).  Both are
    OPTIONAL and default to ABSENT, which is exactly the shape the ruling
    must treat as UNCLASSIFIABLE (fail closed).

    ``uid`` defaults to THIS PROCESS's uid — the same uid that owns the
    fixture tree, so a fixture pid is IN SCOPE by default.  ``status=False``
    models the ABSENT-status fallback (the pid dir's own owner), which is
    the SAME uid — so the scope does not change with the fixture's shape.

    ``unreadable=True`` models the root-owned blind spot (mode 000 on the pid
    dir: the ``status`` cannot be read, so the uid is UNDETERMINABLE).
    ``unreadable_fd=True`` models the other blind spot: a READABLE ``status``
    (the uid IS known) with an UNREADABLE ``fd`` directory.
    """
    d = Path(root) / str(pid)
    d.mkdir(parents=True)
    real_uid = os.getuid() if uid is None else int(uid)
    if status:
        (d / "status").write_text(
            f"Name:\tsleeper\nState:\tS (sleeping)\n"
            f"Uid:\t{real_uid}\t{real_uid}\t{real_uid}\t{real_uid}\n",
            encoding="utf-8")
    tokens = ["sleeper", "arg"] + list(cmdline or [])
    (d / "cmdline").write_bytes(
        b"".join(t.encode("utf-8") + b"\x00" for t in tokens))
    if cwd:
        os.symlink(cwd, d / "cwd")
    if exe:
        os.symlink(exe, d / "exe")
    fd_dir = d / "fd"
    fd_dir.mkdir()
    for name, target in (fds or {}).items():
        os.symlink(target, fd_dir / str(name))
    (d / "maps").write_text(
        "".join(f"7f1c00000000-7f1c00002000 r-xp 00000000 08:01 4242 {p}\n"
                for p in (maps or [])), encoding="utf-8")
    if comm is not None:
        (d / "comm").write_text(f"{comm}\n", encoding="utf-8")
    if cgroup is not None:
        text = (cgroup if isinstance(cgroup, str)
                else "".join(f"{line}\n" for line in cgroup))
        (d / "cgroup").write_text(text, encoding="utf-8")
    if unreadable_fd:
        os.chmod(fd_dir, 0o000)
    if unreadable:
        os.chmod(d, 0o000)
    return d


class TestOccupancyLeg:
    """THE UID-SCOPED OCCUPANCY LEG — the holder census.

    THE RULING: the SCOPE is the tree OWNER's uid; a process running as
    another uid is OUT OF SCOPE BY CONSTRUCTION; an UNREADABLE leg, an
    undeterminable uid, a failed owner stat or a failed scan is UNKNOWN; and
    UNKNOWN REFUSES — "we could not tell" must never read as "it is free".
    """

    @staticmethod
    def _fixture(tmp_path):
        """A tree, a directory that is NOT inside it, and a fake /proc root."""
        tree = tmp_path / "tree"
        tree.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        return tree, outside, proc

    @staticmethod
    def _decide(proc, tree, *, uids=None):
        scan = core.collect_occupancy_scan(str(proc), uids=uids)
        owner_uid, owner_error = core.tree_owner_uid(str(tree))
        return core.evaluate_occupancy(scan, str(tree), owner_uid=owner_uid,
                                       owner_uid_error=owner_error)

    def test_a_cwd_inside_the_tree_is_a_hold(self, tmp_path):
        """CASE 1 — an in-scope pid whose cwd resolves INSIDE the tree."""
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42401, cwd=str(tree))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held is True
        assert decision.held_pids == (42401,)
        assert decision.reason == "proc:pids:42401:cwd"
        assert decision.in_scope_pids == (42401,)

    def test_an_open_fd_inside_the_tree_is_a_hold(self, tmp_path):
        """CASE 2 — an OPEN FILE DESCRIPTOR inside the tree holds it, even
        though that process's cwd is OUTSIDE the tree."""
        tree, outside, proc = self._fixture(tmp_path)
        handle = tree / "config.yaml"
        handle.write_text("x: 1\n", encoding="utf-8")
        _fake_proc_pid(proc, 42402, cwd=str(outside), fds={"3": str(handle)})
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (42402,)
        assert decision.reason == "proc:pids:42402:fd"

    def test_a_mapped_file_inside_the_tree_is_a_hold(self, tmp_path):
        """CASE 2 (sibling) — a MAPPED file inside the tree holds it: the
        process may have mapped it long ago and moved on."""
        tree, outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42403, cwd=str(outside),
                       maps=[str(tree / "lib.so")])
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.reason == "proc:pids:42403:maps"

    def test_a_cmdline_token_inside_the_tree_is_a_hold(self, tmp_path):
        """CASE 2 (sibling) — an ABSOLUTE-PATH token in the cmdline holds
        it: a tree-local interpreter is how the exe-leg blind spot shows up."""
        tree, outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42405, cwd=str(outside),
                       cmdline=[str(tree / "bin" / "runner")])
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.reason == "proc:pids:42405:cmdline"

    def test_every_leg_outside_the_tree_is_not_held(self, tmp_path):
        """CASE 3 — an in-scope pid whose cwd/exe/fd/maps/cmdline ALL resolve
        OUTSIDE the tree is NOT a holder."""
        tree, outside, proc = self._fixture(tmp_path)
        handle = outside / "handle"
        handle.write_text("x\n", encoding="utf-8")
        _fake_proc_pid(proc, 42404, cwd=str(outside), exe="/bin/true",
                       fds={"3": str(handle)},
                       maps=["/lib/x86_64-linux-gnu/libc.so.6"],
                       cmdline=["/bin/sleeper"])
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert decision.unknown_reasons == ()
        assert decision.in_scope_pids == (42404,)
        assert decision.reason == "proc:no-in-scope-holder"

    def test_an_unreadable_leg_is_unknown_never_a_clearance(self, tmp_path):
        """CASE 4 — a READABLE status (the uid IS known) with an UNREADABLE
        fd directory: the leg that could not be evaluated is UNKNOWN, and it
        is never a silent skip."""
        tree, outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42406, cwd=str(outside), unreadable_fd=True)
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert decision.unknown is True
            assert decision.held_pids == ()
            assert decision.unknown_reasons, "the refusal must NAME the leg"
            assert "pid=42406" in decision.reason
            assert "leg=fd" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_an_undeterminable_uid_is_unknown(self, tmp_path):
        """CASE 4 — the blind spot: the ``status`` cannot be read, so the
        uid is UNDETERMINABLE, so the pid's SCOPE is unknown, so the scan
        cannot rule it out.  Fail closed."""
        tree, _outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42407, cwd=str(tree), unreadable=True)
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert decision.unknown_reasons
            assert "pid=42407" in decision.reason
            assert "uid=" in decision.reason
        finally:
            os.chmod(entry, 0o755)

    def test_a_process_running_as_another_uid_is_out_of_scope(self, tmp_path):
        """CASE 5 — a pid whose status carries a DIFFERENT uid is OUT OF
        SCOPE: it is neither a holder nor a blind spot.

        A process running as another uid cannot hold a nea-owned checkout,
        so its cwd INSIDE the tree must not make the tree held — and it must
        not make the scan unknown either.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42408, cwd=str(tree), uid=0)
        owner_uid = tree.stat().st_uid
        # the SCOPED scan never reads the other uid's legs ...
        scoped = self._decide(proc, tree, uids={owner_uid})
        assert scoped.verdict == core.OCCUPANCY_NOT_HELD
        assert scoped.in_scope_pids == ()
        assert scoped.held_pids == ()
        assert "42408" not in scoped.reason
        # ... and the DECISION ignores it even when every leg IS read.
        unscoped = self._decide(proc, tree, uids=None)
        assert unscoped.verdict == core.OCCUPANCY_NOT_HELD
        assert unscoped.in_scope_pids == ()
        assert unscoped.held_pids == ()
        assert "42408" not in unscoped.reason

    def test_a_cwd_that_is_the_trees_ancestor_is_NOT_a_hold(self, tmp_path):
        """THE M9 ROOT-PREDICATE RULING (2026-12-17) — the ANCESTOR-CWD
        CLAUSE IS DELETED.

        A process whose cwd is the tree's PARENT does NOT hold the tree: a
        cwd STRICTLY ABOVE the tree's real root never holds it (the direct
        component-wise test IS the whole predicate — AT holds, BELOW holds,
        ABOVE never holds).  The former clause made a cwd of ``/`` an
        ancestor of every tree, which was degenerate; the front door ruled
        it out ENTIRELY, with no special case for ``/``.
        """
        parent = tmp_path / "parent"
        parent.mkdir()
        tree = parent / "tree"
        tree.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        _fake_proc_pid(proc, 42409, cwd=str(parent))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert decision.reason == "proc:no-in-scope-holder"

    def test_the_ancestor_cwd_clause_is_gone(self):
        """THE CLAUSE IS DELETED — no constant, no clause, no dead code
        that reads as coverage.  The direct test carries the semantics."""
        assert not hasattr(core, "OCCUPANCY_ANCESTOR_CWD_HOLDS")
        # ABOVE never holds — the direct component-wise test.
        assert core.path_is_within_process("/home/nea", "/home/nea/tree") is False
        assert core.path_is_within_process("/", "/home/nea/tree") is False
        # AT holds, BELOW holds.
        assert core.path_is_within_process("/home/nea/tree", "/home/nea/tree") is True
        assert core.path_is_within_process("/home/nea/tree/sub",
                                           "/home/nea/tree") is True

    def test_a_vanished_leg_is_telemetry_never_a_refusal(self, tmp_path):
        """ENOENT is a RACE (the process died mid-scan), not a blind spot:
        it is counted, and it never refuses on its own."""
        tree, outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42410, cwd=str(outside))
        os.unlink(entry / "cwd")  # the entry is gone mid-scan
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.vanished >= 1
        assert decision.unknown_reasons == ()

    def test_the_scan_cannot_hold_itself(self, tmp_path):
        """The scanner's OWN process tree is excluded.

        A scan that saw its own child sitting in the tree would report every
        tree as held (the ``git -C`` cwd trap) — the exclusion is what makes
        the verdict mean anything.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42411, cwd=str(tree))
        # the entry claims to be a DIRECT CHILD of the scanner
        (entry / "stat").write_text(
            f"42411 (sleeper) R {os.getpid()} " + " ".join(["1"] * 18)
            + " 999999\n", encoding="utf-8")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert 42411 not in decision.in_scope_pids


# ─────────────────────────────────────────────────────────────────────────────
# THE M9 ROOT-PREDICATE RULING (2026-12-17) — THE SEVEN RULE TESTS
# ─────────────────────────────────────────────────────────────────────────────
#
# THE RULING (component-wise, REALPATH BOTH SIDES, symlink-resolved): a tree
# is HELD iff (a) some process's cwd is AT or BELOW the tree's real root, OR
# (b) some open fd / exe / mapped file resolves AT or BELOW the tree's real
# root.  A cwd STRICTLY ABOVE the tree root NEVER holds it — the former
# ancestor-cwd clause is DELETED (no special case for ``/``).  A cwd or fd
# LINK whose target ends in ``" (deleted)"`` is a CLEAR: not a hold, not an
# UNKNOWN.
#
# THE SEVEN CASES live in ONE class so the mutation check can target them
# exactly (``-k M9RootPredicate``): restoring the pre-M9 core must turn
# these RED.

class TestM9RootPredicateRuling:
    """THE M9 ROOT-PREDICATE RULING — the seven rule cases."""

    @staticmethod
    def _fixture(tmp_path):
        """A tree, a directory OUTSIDE it, and a fake /proc root."""
        tree = tmp_path / "tree"
        tree.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        return tree, outside, proc

    @staticmethod
    def _decide(proc, tree, *, uids=None):
        scan = core.collect_occupancy_scan(str(proc), uids=uids)
        owner_uid, owner_error = core.tree_owner_uid(str(tree))
        return core.evaluate_occupancy(scan, str(tree), owner_uid=owner_uid,
                                       owner_uid_error=owner_error)

    def test_rule_1_a_cwd_at_the_filesystem_root_holds_nothing(self, tmp_path):
        """RULE 1 — a cwd of ``/`` holds NOTHING.

        ``/`` is an ancestor of every tree, so the DELETED ancestor-cwd
        clause would have made it hold every candidate on the host.  Under
        the ruled semantics a cwd STRICTLY ABOVE the tree root never holds
        it, and there is no special case for ``/``.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43001, cwd="/")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert decision.unknown_reasons == ()

    def test_rule_2_a_cwd_above_the_tree_holds_nothing(self, tmp_path):
        """RULE 2 — a cwd ABOVE the tree (``/home/nea``, and the fixture's
        own parent) holds NOTHING."""
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43002, cwd="/home/nea")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        # the fixture's parent directory — the same shape, one level up
        proc2 = tmp_path / "proc2"
        proc2.mkdir()
        _fake_proc_pid(proc2, 43003, cwd=str(tmp_path))
        decision2 = self._decide(proc2, tree)
        assert decision2.verdict == core.OCCUPANCY_NOT_HELD
        assert decision2.held_pids == ()

    def test_rule_3_a_cwd_at_the_tree_root_holds(self, tmp_path):
        """RULE 3 — a cwd AT the tree's real root HOLDS it."""
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43004, cwd=str(tree))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43004,)
        assert decision.reason == "proc:pids:43004:cwd"

    def test_rule_4_a_cwd_in_a_subdirectory_holds(self, tmp_path):
        """RULE 4 — a cwd BELOW the tree's real root (a subdirectory) HOLDS
        it."""
        tree, _outside, proc = self._fixture(tmp_path)
        sub = tree / "sub" / "deeper"
        sub.mkdir(parents=True)
        _fake_proc_pid(proc, 43005, cwd=str(sub))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43005,)
        assert decision.reason == "proc:pids:43005:cwd"

    def test_rule_5_an_open_fd_under_the_tree_holds_with_the_cwd_elsewhere(
            self, tmp_path):
        """RULE 5 — an open fd UNDER the tree holds it, even when the
        process's cwd is somewhere else entirely."""
        tree, outside, proc = self._fixture(tmp_path)
        handle = tree / "data.bin"
        handle.write_bytes(b"x")
        _fake_proc_pid(proc, 43006, cwd=str(outside),
                       fds={"3": str(handle)})
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43006,)
        assert decision.reason == "proc:pids:43006:fd"

    def test_rule_6_a_deleted_cwd_is_a_clear_not_an_unknown(self, tmp_path):
        """RULE 6 — a cwd LINK whose target ends in ``" (deleted)"`` is a
        CLEAR: the directory is already gone, so it neither holds the tree
        nor is a blind spot.  NOT a hold, NOT an UNKNOWN.

        THE TARGET IS INSIDE THE TREE ON PURPOSE: the pre-M9 code stripped
        ``" (deleted)"`` and compared the STRIPPED path, so it HELD this
        tree.  The ruling says a deleted link is a CLEAR — the directory is
        already gone — so the verdict is not-held.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43007, cwd=str(tree / "gone (deleted)"))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert decision.unknown_reasons == ()
        assert decision.deleted_clears == 1

    def test_rule_7_a_symlinked_path_into_the_tree_holds(self, tmp_path):
        """RULE 7 — a SYMLINK into the tree holds it (REALPATH BOTH SIDES).

        The source is named through a symlink; the comparison runs against
        the RESOLVED path on both sides, so the holder is seen.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        link = tmp_path / "link-into-tree"
        os.symlink(str(tree), str(link))
        _fake_proc_pid(proc, 43008, cwd=str(link))
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43008,)
        assert decision.reason == "proc:pids:43008:cwd"

    # ── the companions the ruling names alongside the seven ────────────────

    def test_a_deleted_fd_link_is_a_clear_not_an_unknown(self, tmp_path):
        """THE SAME CLEAR ON THE fd LINK LEG — a deleted fd is a CLEAR (the
        stripped path would lie INSIDE the tree, so the pre-M9 code held
        it)."""
        tree, outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43009, cwd=str(outside),
                       fds={"3": str(tree / "gone (deleted)")})
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()
        assert decision.unknown_reasons == ()
        assert decision.deleted_clears == 1

    def test_a_deleted_exe_keeps_the_strip_and_compare_behaviour(self, tmp_path):
        """THE (deleted) ASYMMETRY, PINNED: only the cwd/fd LINK legs are
        clears.  ``exe`` KEEPS strip-and-compare — a deleted exe whose
        stripped path lies in the tree still HOLDS (the fail-closed side)."""
        tree, _outside, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 43010, cwd=str(tmp_path / "outside-cwd"),
                       exe=str(tree / "runner (deleted)"))
        (tmp_path / "outside-cwd").mkdir(exist_ok=True)
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43010,)
        assert decision.reason == "proc:pids:43010:exe"

    def test_the_lsof_leg_never_holds_on_a_cwd_above_the_tree(self, tmp_path):
        """THE LSOF LEG'S ANCESTOR CLAUSE IS DELETED TOO — a captured cwd
        ABOVE the tree holds nothing."""
        tree = tmp_path / "tree"
        tree.mkdir()
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={77: "/home/nea"},
            open_paths={},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.held_pids == ()

    def test_the_lsof_leg_holds_a_symlinked_path_into_the_tree(self, tmp_path):
        """THE LSOF LEG REALPATHS BOTH SIDES TOO — a symlink into the tree
        holds."""
        tree = tmp_path / "tree"
        tree.mkdir()
        link = tmp_path / "link-into-tree"
        os.symlink(str(tree), str(link))
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={88: (str(link),)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (88,)

    def test_a_hand_built_row_with_a_symlinked_source_holds(self, tmp_path):
        """REALPATH EVERY SOURCE BEFORE COMPARISON — a source that arrives
        UNRESOLVED (a hand-built row, a captured name) is resolved before it
        is compared, so a SYMLINK into the tree holds.

        THE DECISION-TIME REALPATH (the leg readers also resolve at
        collection time; this pins the decision-site guarantee).
        """
        tree = tmp_path / "tree"
        tree.mkdir()
        link = tmp_path / "link-into-tree"
        os.symlink(str(tree), str(link))
        row = core.OccupancyPidRow(pid=43014, uid=os.getuid(), cwd=str(link))
        scan = core.OccupancyScan(rows=(row,))
        decision = core.evaluate_occupancy(scan, str(tree),
                                           owner_uid=os.getuid())
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.held_pids == (43014,)
        assert decision.reason == "proc:pids:43014:cwd"

    def test_the_lsof_leg_keeps_an_unresolvable_name_instead_of_going_unknown(
            self, tmp_path, monkeypatch):
        """THE LSOF LEG'S OWN REALPATH FALLBACK (its M6 capture contract,
        KEPT) — an unresolvable captured name keeps its RAW text and is still
        COMPARED; the lsof leg does NOT go UNKNOWN on it.

        THE ASYMMETRY (stated in the code, the runbook §S4b and the module
        report, and flagged for the front door): the /proc leg keeps the
        STRICT M9 §5 rule (a realpath failure on a non-deleted source is a
        NAMED UNKNOWN leg => REFUSE), the lsof leg keeps its capture
        contract.  The captured names are KERNEL-resolved by lsof itself and
        the unprivileged parser cannot traverse a root-owned directory to
        confirm that — the strict rule would make the PRIMARY leg
        permanently UNKNOWN on any host with root-owned files.
        """
        tree = tmp_path / "tree"
        tree.mkdir()
        magic = "/m9-magic-unresolvable-name"
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={99: (magic,)},
            pids_seen=1,
        )
        real_realpath = os.path.realpath

        def exploding_realpath(path, *args, **kwargs):
            if str(path) == magic:
                raise OSError(13, "Permission denied")
            return real_realpath(path, *args, **kwargs)

        monkeypatch.setattr(core.os.path, "realpath", exploding_realpath)
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.unknown_reasons == ()
        assert decision.held_pids == ()

    def test_a_realpath_failure_on_a_source_is_a_named_unknown_leg(
            self, tmp_path, monkeypatch):
        """M9 §5 — a REALPATH FAILURE on a NON-deleted source is a LEG
        FAILURE => UNKNOWN => REFUSE.  It is caught and NAMED, never raised
        out of the scan."""
        tree, outside, proc = self._fixture(tmp_path)
        handle = tree / "data.bin"
        handle.write_bytes(b"x")
        _fake_proc_pid(proc, 43011, cwd=str(outside),
                       fds={"3": str(handle)})
        real_realpath = os.path.realpath

        def exploding_realpath(path, *args, **kwargs):
            if str(path) == str(handle):
                raise OSError(40, "Too many levels of symbolic links")
            return real_realpath(path, *args, **kwargs)

        monkeypatch.setattr(core.os.path, "realpath", exploding_realpath)
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert decision.held_pids == ()
        assert any("realpath-failed" in reason
                   for reason in decision.unknown_reasons), decision.reason

    def test_the_maps_leg_names_a_nul_pathname_instead_of_crashing(self,
                                                                   tmp_path):
        """THE MAPS-GUARD FIX — the pre-M9 guard was UNREACHABLE (a NUL
        raised ValueError inside realpath before it could fire).  The raw
        pathname is now checked FIRST: the leg is NAMED
        (``pid=<pid>;leg=maps:unparseable-path`` => UNKNOWN), and the scan
        does not crash."""
        pid_dir = tmp_path / "pid"
        pid_dir.mkdir()
        (pid_dir / "maps").write_text(
            "7f1c00000000-7f1c00002000 r-xp 00000000 08:01 4242 "
            "/tmp/tree/li\x00b.so\n", encoding="utf-8")
        paths, errors, vanished = core._read_maps_paths(str(pid_dir), 43012)
        assert paths == ()
        assert vanished == 0
        assert errors, "the leg must NAME the failure"
        assert any("leg=maps:unparseable-path" in err for err in errors), errors

    def test_a_maps_leg_unparseable_path_is_unknown_never_a_clear(self,
                                                                   tmp_path):
        """THE SAME, END TO END — the maps leg's named error reaches the
        verdict as UNKNOWN, never as a clearance."""
        tree, outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 43013, cwd=str(outside))
        (entry / "maps").write_text(
            "7f1c00000000-7f1c00002000 r-xp 00000000 08:01 4242 "
            "/tmp/tree/li\x00b.so\n", encoding="utf-8")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert any("leg=maps:unparseable-path" in reason
                   for reason in decision.unknown_reasons), decision.reason


# ─────────────────────────────────────────────────────────────────────────────
# THE FRONT-DOOR RULING — an unreadable same-uid pid is classified by CGROUP
# ─────────────────────────────────────────────────────────────────────────────
#
# THE RULING (2026-12-16, leader-ratified): a pid that would be UNKNOWN (leg
# read errors, or an undeterminable uid) is classified by its CGROUP — NEVER
# by ``comm``.  It is OUT OF SCOPE only when EVERY hierarchy line of
# ``/proc/<pid>/cgroup`` resolves under the tree owner's
# ``user.slice/user-<uid>.slice/user@<uid>.service/init.scope`` (component-
# wise, ``init.scope`` LEAF only, the SAME uid as the tree owner; both the v2
# ``0::<path>`` and the v1 ``N:controllers:<path>`` layouts).  Anything else —
# a path outside that leaf, a bare ``user@<uid>.service``, a sibling
# component sharing the prefix (``user@<uid>.service-foo``), a missing /
# empty / unparseable / unreadable cgroup — means the pid CANNOT be
# classified, and an unclassifiable pid is UNKNOWN => REFUSE.
#
# THE TWO HALVES THAT MUST BOTH HOLD (and are pinned below):
#   * the exemption is NOT belt-and-braces: the user systemd manager and its
#     PAM helper are the ONLY exempt shape, so a blind spot on a real build
#     process still refuses;
#   * the exemption is NOT a blanket clearance: a FULLY READABLE pid sitting
#     in init.scope whose cwd resolves inside the tree still HOLDS it.

#: the owner-uid init.scope path, built the same way the core builds it.
def _init_scope(uid):
    return (f"user.slice/user-{uid}.slice/user@{uid}.service/init.scope")


class TestTheFrontDoorRuling:
    """The cgroup predicate and the decision that consumes it."""

    @staticmethod
    def _fixture(tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        return tree, outside, proc

    @staticmethod
    def _decide(proc, tree, *, owner_uid=None):
        scan = core.collect_occupancy_scan(str(proc))
        uid, uid_error = core.tree_owner_uid(str(tree))
        return core.evaluate_occupancy(
            scan, str(tree),
            owner_uid=uid if owner_uid is None else owner_uid,
            owner_uid_error=uid_error)

    def test_the_predicate_matches_the_owner_uid_init_scope_leaf(self):
        """The predicate is the CGROUP PATH FIELD, component-wise."""
        uid = os.getuid()
        scope = _init_scope(uid)
        assert core._pid_is_out_of_scope_by_cgroup([scope], uid) is True
        # the kernel's leading "/" is stripped before the comparison
        assert core._pid_is_out_of_scope_by_cgroup(["/" + scope], uid) is True
        # an init.scope path for ANOTHER uid is NOT the owner's unit
        assert core._pid_is_out_of_scope_by_cgroup(
            [_init_scope(uid + 1)], uid) is False

    @pytest.mark.parametrize("path,exempt", [
        # the exempt shape, and the shape one component deeper
        (_init_scope(1000), True),
        (_init_scope(1000) + "/", True),
        # a BARE user@<uid>.service is NOT the init.scope leaf: its session
        # and app scopes CAN hold a checkout
        ("user.slice/user-1000.slice/user@1000.service", False),
        # ANY sibling component sharing the prefix must never match
        ("user.slice/user-1000.slice/user@1000.service-foo/init.scope", False),
        ("user.slice/user-1000.slice/user@1000.service/init.scope-evil", False),
        ("user.slice/user-1000.slice/user@1000.servicex/init.scope", False),
        ("user.slice/user-1000.slice/user@10000.service/init.scope", False),
        # a session scope, an app scope, and a plain system scope
        ("user.slice/user-1000.slice/user@1000.service/app.slice/x.scope", False),
        ("user.slice/user-1000.slice/session-3.scope", False),
        ("system.slice/ensemble-main.service", False),
        # the root cgroup / an empty field can never prove the exemption
        ("/", False),
        ("", False),
        ("   ", False),
    ])
    def test_the_predicate_is_component_wise_never_a_string_prefix(self, path, exempt):
        assert core._pid_is_out_of_scope_by_cgroup([path], 1000) is exempt, path

    def test_no_usable_cgroup_line_is_never_out_of_scope(self):
        """An EMPTY sequence (an absent/unreadable/unparseable cgroup) cannot
        prove the exemption — the leader's explicit fail-closed addition."""
        assert core._pid_is_out_of_scope_by_cgroup((), 1000) is False

    def test_every_v1_line_must_resolve_under_the_leaf(self):
        """The predicate consumes the PARSED PATH FIELDS of every hierarchy
        line: ALL of them must resolve under the owner's init.scope, one
        line outside is enough to refuse.  (The ``N:controllers:<path>``
        line parsing itself is pinned through the fake /proc below.)"""
        all_inside = [_init_scope(1000), _init_scope(1000)]
        assert core._pid_is_out_of_scope_by_cgroup(all_inside, 1000) is True
        one_outside = [_init_scope(1000), "/system.slice/other.service"]
        assert core._pid_is_out_of_scope_by_cgroup(one_outside, 1000) is False

    # ── the DECISION, on a fake /proc ───────────────────────────────────────
    def test_the_owners_user_manager_unit_is_out_of_scope(self, tmp_path):
        """THE EXEMPTION — init.scope + the SAME uid + unreadable legs.

        The real shape: the user systemd manager (and its ``(sd-pam)``
        helper) answers ``status`` — so its uid IS the tree owner's — but
        its ``cwd``/``exe``/``fd``/``maps``/``cmdline`` links are NOT
        readable (non-dumpable).  Every hierarchy line sits under the
        owner's init.scope leaf, so the pid is OUT OF SCOPE exactly like an
        other-uid process: not held, not unknown, NOT in ``in_scope_pids``.
        """
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(proc, 42501, cwd=str(outside),
                               unreadable_fd=True, comm="systemd",
                               cgroup=[f"0::{_init_scope(uid)}"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_NOT_HELD
            assert decision.unknown_reasons == (), decision.reason
            assert decision.reason == "proc:no-in-scope-holder"
            assert decision.held_pids == ()
            assert 42501 not in decision.in_scope_pids
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_the_exemption_does_not_ride_on_comm(self, tmp_path):
        """The predicate is the CGROUP, never the command name: a pid that
        calls itself ``systemd`` but sits in an app scope is UNKNOWN."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42502, cwd=str(outside), unreadable_fd=True, comm="systemd",
            cgroup=[f"0::user.slice/user-{uid}.slice/user@{uid}.service/"
                    "app.slice/build.scope"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert decision.reason != "proc:no-in-scope-holder"
            assert "pid=42502" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_the_same_init_scope_path_for_another_uid_is_not_exempt(self, tmp_path):
        """The uid IN THE PATH is compared with the TREE OWNER's uid.

        Same leaf, different ``<uid>`` component: the exemption is about the
        OWNER's user manager, so this pid cannot be classified by it.
        """
        tree, _outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42503,
                               cgroup=[f"0::{_init_scope(os.getuid() + 424242)}"])
        # the status file carries NO Uid: line — the uid is UNDETERMINABLE,
        # which is the front door of the ruling (an undeterminable uid is
        # normally UNKNOWN; the cgroup decides).  The cgroup here names
        # ANOTHER uid's manager, so the pid stays UNKNOWN.
        (entry / "status").write_text("Name:\tsleeper\n", encoding="utf-8")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert "pid=42503" in decision.reason

    def test_an_undeterminable_uid_in_the_owners_init_scope_is_out_of_scope(self, tmp_path):
        """The OTHER front door: an unreadable ``status`` (uid unknown) whose
        cgroup IS the owner's init.scope leaf is out of scope too — the
        cgroup file stays readable for exactly this class."""
        tree, outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42504, cwd=str(outside),
                               comm="(sd-pam)",
                               cgroup=[f"0::{_init_scope(os.getuid())}"])
        (entry / "status").write_text("Name:\t(sd-pam)\n", encoding="utf-8")
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD, decision.reason
        assert decision.unknown_reasons == ()
        assert 42504 not in decision.in_scope_pids

    def test_a_sibling_component_sharing_the_prefix_is_unknown(self, tmp_path):
        """``user@<uid>.service-foo/init.scope`` must NOT match: the
        comparison is COMPONENT-WISE, never a string prefix."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42505, cwd=str(outside), unreadable_fd=True,
            cgroup=[f"0::user.slice/user-{uid}.slice/"
                    f"user@{uid}.service-foo/init.scope"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "pid=42505" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_the_bare_service_path_is_unknown(self, tmp_path):
        """A ``user@<uid>.service`` path that is NOT the init.scope leaf is
        not exempt: the service's session/app scopes CAN hold a checkout."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42506, cwd=str(outside), unreadable_fd=True,
            cgroup=[f"0::user.slice/user-{uid}.slice/user@{uid}.service"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "pid=42506" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_a_v1_multiline_cgroup_all_inside_is_out_of_scope(self, tmp_path):
        """v1: SEVERAL ``N:controllers:<path>`` lines — all inside => exempt."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42507, cwd=str(outside), unreadable_fd=True,
            cgroup=[f"9:cpuset:{_init_scope(uid)}",
                    f"5:memory:{_init_scope(uid)}"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_NOT_HELD, decision.reason
            assert decision.unknown_reasons == ()
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_a_v1_multiline_cgroup_with_one_line_outside_is_unknown(self, tmp_path):
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42508, cwd=str(outside), unreadable_fd=True,
            cgroup=[f"9:cpuset:{_init_scope(uid)}",
                    "5:memory:/system.slice/other.service"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "pid=42508" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    @pytest.mark.parametrize("cgroup,label", [
        (None, "absent"),
        ("", "empty"),
        ("not-a-cgroup-line\n", "unparseable"),
        ("0::\n", "empty-path-field"),
        ("0::/user.slice/user-1000.slice/user@1000.service/init.scope\n"
         "garbage\n", "one-good-one-unparseable"),
    ])
    def test_a_cgroup_that_cannot_be_read_or_parsed_is_unknown(self, tmp_path, cgroup, label):
        """An absent / empty / unparseable cgroup cannot PROVE the exemption,
        so the pid stays UNKNOWN => REFUSE (fail closed)."""
        tree, outside, proc = self._fixture(tmp_path)
        entry = _fake_proc_pid(proc, 42509, cwd=str(outside),
                               unreadable_fd=True, cgroup=cgroup)
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN, label
            assert "pid=42509" in decision.reason, label
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_an_unreadable_cgroup_file_is_unknown(self, tmp_path):
        """A cgroup FILE the scan cannot read cannot classify the pid."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(proc, 42510, cwd=str(outside),
                               unreadable_fd=True,
                               cgroup=[f"0::{_init_scope(uid)}"])
        cg = entry / "cgroup"
        os.chmod(cg, 0o000)
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "pid=42510" in decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)
            os.chmod(cg, 0o644)

    def test_a_fully_readable_pid_in_init_scope_that_holds_the_tree_is_held(self, tmp_path):
        """THE OTHER HALF OF THE RULING: the exemption is about UNREADABLE
        processes.  A FULLY READABLE pid (no leg errors) whose cgroup is the
        owner's init.scope and whose cwd resolves INSIDE the tree HOLDS it —
        a blanket cgroup exemption would be a fail-open."""
        tree, _outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        _fake_proc_pid(proc, 42511, cwd=str(tree), comm="systemd",
                       cgroup=[f"0::{_init_scope(uid)}"])
        decision = self._decide(proc, tree)
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.held_pids == (42511,)
        assert decision.reason == "proc:pids:42511:cwd"
        assert 42511 in decision.in_scope_pids

    def test_the_unknown_reason_names_pid_comm_and_cgroup_space_free(self, tmp_path):
        """The ruling's refusal is ACTIONABLE from the receipt alone: pid +
        comm (the name) + cgroup (the predicate's evidence), SPACE-FREE
        because the receipt parser splits on whitespace."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42512, cwd=str(outside), unreadable_fd=True,
            comm="my build helper",  # a comm WITH a space, on purpose
            cgroup=[f"0::user.slice/user-{uid}.slice/user@{uid}.service/"
                    "app.slice/my build.scope"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "pid=42512" in decision.reason
            assert "comm=" in decision.reason
            assert "cgroup=" in decision.reason
            assert "app.slice" in decision.reason
            assert not any(ch.isspace() for ch in decision.reason), decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)

    def test_the_leg_error_refusal_is_space_free_too(self, tmp_path):
        """The OTHER UNKNOWN class (a leg error on a non-exempt pid) carries
        pid + comm + cgroup as well, and is space-free."""
        tree, outside, proc = self._fixture(tmp_path)
        uid = os.getuid()
        entry = _fake_proc_pid(
            proc, 42513, cwd=str(outside), unreadable_fd=True,
            comm="weird name", cgroup=[f"0::{_init_scope(uid)}-sibling"])
        try:
            decision = self._decide(proc, tree)
            assert decision.verdict == core.OCCUPANCY_UNKNOWN
            assert "leg=fd" in decision.reason
            assert "pid=42513" in decision.reason
            assert "comm=" in decision.reason and "cgroup=" in decision.reason
            assert not any(ch.isspace() for ch in decision.reason), decision.reason
        finally:
            os.chmod(entry / "fd", 0o755)


# ─────────────────────────────────────────────────────────────────────────────
# F1 — A HOLD SOURCE THAT CANNOT BE PARSED IS NEVER A CLEAR
# ─────────────────────────────────────────────────────────────────────────────
#
# THE F1 DEFECT (reviewer 2026-12-16, BLOCKING fail-open):
# ``path_is_within`` returns False for any source ``normalise_path`` refuses
# (interior whitespace — 57 tracked paths in THIS repo carry a space), so a
# whitespace-bearing hold source was neither a hold nor an UNKNOWN reason and
# the pid fell through to ``not-held``: the tree could be removed behind a
# live holder.
#
# THE FIX, pinned on BOTH sides below: a NON-EMPTY source that fails to
# normalise is an UNKNOWN leg (``...:unparseable-path``) — recorded by the
# COLLECTOR and refused by the EVALUATOR.  What stays SKIPPED (never a leg
# failure): an ABSENT source, a bracketed pseudo-path (``[heap]``), a kernel
# pseudo-name (``anon_inode:[...]``) and a RELATIVE cmdline token.
#
# THE DOMAIN SPLIT (M7, 2026-12-17) NARROWED THE GUARD — and that is what
# these pins now carry.  The PROCESS domain has its own normaliser
# (``normalise_process_path``): its hard refusals are ONLY the genuinely
# unparseable bytes (NUL, CR, newline).  An interior WHITESPACE is NOT
# unparseable in the process domain — a POSIX filename may carry a space, and
# 57 tracked paths in THIS repo do — so a whitespace-bearing source is an
# ORDINARY hold source now (it is HELD when it sits under the tree, and
# simply not-held when it sits outside it).  The pins below therefore feed a
# source that carries a CR or a newline, never a space.
#
# WHAT STAYS SKIPPED (never a leg failure): an ABSENT source, a bracketed
# pseudo-path (``[heap]``), a kernel pseudo-name (``anon_inode:[...]``) and a
# RELATIVE cmdline token.

#: the legs and the way each one is fed an UNPARSEABLE source (a byte the
#: process domain refuses: CR for the link legs, a newline for the cmdline).
#:
#: THE MAPS LEG IS NOT IN THIS LIST, and that is a MEASURED GAP, not an
#: oversight: its pathname is the SIXTH field of a LINE, and
#: ``str.splitlines()`` truncates a CR/newline at the line boundary BEFORE the
#: guard can see it — the leg reads a shortened path and never raises the
#: ``unparseable-path`` error.  (A NUL would reach the guard, but the path
#: resolver raises ``ValueError: embedded null character`` on an embedded NUL
#: — reported to the leader as a gap, NOT pinned here as correct.)
F1_CASES = ("cwd", "exe", "fd", "cmdline")

#: the byte each leg's unparseable source carries — CR for the link legs
#: (a symlink target may carry any byte except NUL), a newline for the
#: cmdline (its tokens are NUL-separated, so a newline survives).
F1_BYTES = {"cwd": "\r", "exe": "\r", "fd": "\r", "cmdline": "\n"}


def _unparseable_pid(proc, pid, leg):
    """A fake /proc entry whose ONE hold source (``leg``) is UNPARSEABLE.

    The source carries an interior CR (or a newline for the cmdline) — the
    bytes the PROCESS domain refuses.  It is NOT a whitespace-bearing source:
    interior whitespace is legal in a POSIX filename and is an ORDINARY hold
    source since the M7 domain split (the sibling class
    ``TestProcessDomain`` pins that half).
    """
    bad = F1_BYTES[leg]
    kwargs = {"cmdline": ["/bin/sleeper"]}
    if leg == "cwd":
        kwargs["cwd"] = f"/tmp/hold{bad}er/checkout"
    elif leg == "exe":
        kwargs["exe"] = f"/opt/bui{bad}ld/runner"
    elif leg == "fd":
        kwargs["fds"] = {"3": f"/tmp/hold{bad}er/config.yaml"}
    elif leg == "cmdline":
        kwargs["cmdline"] = [f"/tmp/hold{bad}er/bin/runner"]
    else:  # pragma: no cover - guarded by the parametrisation
        raise AssertionError(leg)
    return _fake_proc_pid(proc, pid, **kwargs)


class TestUnparseableHoldSources:
    """F1 (NARROWED, M7): an unparseable hold source is UNKNOWN, never a
    clearance.

    THE NARROWING: the source is UNPARSEABLE in the PROCESS domain — it
    carries a CR or a newline (the bytes ``normalise_process_path`` refuses).
    A source that merely carries a SPACE is NOT unparseable any more: it is
    an ordinary hold source (see ``TestProcessDomain``).
    """

    @staticmethod
    def _fixture(tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        return tree, proc

    @pytest.mark.parametrize("leg", F1_CASES)
    def test_the_collector_records_the_leg_error(self, tmp_path, leg):
        """COLLECTOR side: the leg readers record an error instead of
        silently dropping the source."""
        _tree, proc = self._fixture(tmp_path)
        _unparseable_pid(proc, 42601, leg)
        scan = core.collect_occupancy_scan(str(proc))
        row = [r for r in scan.rows if r.pid == 42601][0]
        assert row.leg_errors, f"the {leg} leg error was dropped"
        assert any("unparseable-path" in err for err in row.leg_errors), row.leg_errors
        assert any(f"leg={leg}" in err for err in row.leg_errors), row.leg_errors

    @pytest.mark.parametrize("leg", F1_CASES)
    def test_the_evaluator_refuses_the_tree(self, tmp_path, leg):
        """EVALUATOR side: the decision is UNKNOWN (=> REFUSE), never
        ``proc:no-in-scope-holder``."""
        tree, proc = self._fixture(tmp_path)
        _unparseable_pid(proc, 42602, leg)
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN, decision.reason
        assert decision.reason != "proc:no-in-scope-holder"
        assert "unparseable-path" in decision.reason, decision.reason
        assert "pid=42602" in decision.reason
        assert not any(ch.isspace() for ch in decision.reason), decision.reason

    def test_the_evaluator_also_refuses_a_source_handed_straight_to_it(self, tmp_path):
        """The EVALUATOR's own per-leg check (not only the collector's) sees
        an unparseable source: an OccupancyScan built by hand refuses."""
        tree, _proc = self._fixture(tmp_path)
        row = core.OccupancyPidRow(
            pid=42603, uid=os.getuid(), uid_error=None,
            exe="/opt/bui\rld/runner")
        scan = core.OccupancyScan(rows=(row,))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert "leg=exe:unparseable-path" in decision.reason, decision.reason
        assert "unparseable-path" in decision.reason

    def test_an_absent_source_is_skipped_never_a_leg_failure(self, tmp_path):
        """ABSENT is not a leg failure: a pid with no ``cwd``/``exe`` links
        and empty ``fd``/``maps``/``cmdline`` is NOT held and NOT unknown."""
        tree, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42604)
        scan = core.collect_occupancy_scan(str(proc))
        row = [r for r in scan.rows if r.pid == 42604][0]
        assert row.leg_errors == (), row.leg_errors
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.reason == "proc:no-in-scope-holder"
        assert decision.unknown_reasons == ()

    def test_pseudo_paths_and_relative_tokens_are_never_leg_failures(self, tmp_path):
        """``[heap]``-class maps entries, ``anon_inode:[...]`` kernel
        pseudo-names and RELATIVE cmdline tokens are documented SKIPS: on a
        real host every pid carries them, so turning them into leg failures
        would refuse every tree on every host."""
        tree, proc = self._fixture(tmp_path)
        _fake_proc_pid(
            proc, 42605,
            maps=["[heap]", "[stack]", "[vdso]", "anon_inode:[io_uring]",
                  "/lib/x86_64-linux-gnu/libc.so.6"],
            cmdline=["/bin/sleeper", "python3", "-q", "--flag=1"])
        scan = core.collect_occupancy_scan(str(proc))
        row = [r for r in scan.rows if r.pid == 42605][0]
        assert row.leg_errors == (), row.leg_errors
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD
        assert decision.unknown_reasons == ()

    def test_an_unparseable_tree_path_is_unknown(self, tmp_path):
        """THE ADJUDICATION'S OWN CASE: the SAME process normaliser gates
        both sides of ``path_is_within_process``, so a TREE path the process
        domain cannot parse would make every comparison False and the tree
        unconditionally removable.  It is UNKNOWN — ``tree-path-unparseable``.

        THE NARROWED GUARD (M7): only the genuinely unparseable bytes trip
        it — a tree path that merely carries a SPACE is COMPARABLE (the
        sibling pin below).  The unparseable tree path here is a NUL-bearing
        STRING: it never touches the filesystem (a path with a NUL cannot
        name a real file).
        """
        tree, proc = self._fixture(tmp_path)
        _fake_proc_pid(proc, 42606, cwd=str(tree))
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree) + "\x00", owner_uid=os.getuid(),
            owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert decision.reason == "proc:tree-path-unparseable", decision.reason
        assert decision.held_pids == ()

    def test_a_whitespace_bearing_tree_path_is_still_comparable(self, tmp_path):
        """THE DOMAIN SPLIT (M7): a TREE path that carries a SPACE is NOT
        unparseable — the process domain keeps interior whitespace, so the
        holder inside such a tree is HELD (the tree is NOT unconditionally
        removable, and it is not an UNKNOWN either).

        THIS IS THE CASE THE SPLIT EXISTED FOR: before it, the registry
        normaliser refused the whitespace-bearing tree, every comparison came
        out False, and the tree looked free.
        """
        parent = tmp_path / "par ent"
        parent.mkdir()
        tree = parent / "board tree"
        tree.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        _fake_proc_pid(proc, 42607, cwd=str(tree))
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.reason == "proc:pids:42607:cwd", decision.reason
        assert decision.held_pids == (42607,)


# ─────────────────────────────────────────────────────────────────────────────
# THE PROCESS DOMAIN SPLIT (M7, 2026-12-17) — the normalisers and the four
# cases the split decided
# ─────────────────────────────────────────────────────────────────────────────
#
# WHY THE SPLIT EXISTS: a PROCESS path and a REGISTRY path are different
# domains.  ``normalise_path`` (the registry domain) refuses interior
# whitespace — a registry row never means a path with a space — and that rule
# was WRONG for the occupancy legs: a legal POSIX filename may carry a space
# (57 tracked paths in THIS repo do), so ONE legitimate open-file name was
# misread as UNKNOWN and took 16 of 17 candidates with it.
#
# THE SPLIT: ``normalise_process_path`` (the process domain) refuses ONLY the
# genuinely unparseable bytes — NUL, CR, newline — and keeps interior
# whitespace; ``path_is_within_process`` compares component-wise on the
# process domain.  ``normalise_path`` is BYTE-IDENTICAL (the registry domain
# is untouched) and the D7 ``held=`` leg still uses it.
#
# THE FOUR CASES (the leader's list), pinned on BOTH occupancy legs:
#   1. a whitespace-bearing OPEN-FILE name UNDER the tree => HELD;
#   2. the same name OUTSIDE the tree => not-held;
#   3. a NUL / CR / newline-bearing source => UNKNOWN (``unparseable-path``);
#   4. a TREE path containing a SPACE => still comparable (HELD when a
#      holder is inside it).


class TestProcessDomain:
    """THE PROCESS NORMALISER — its contract, and the four split cases."""

    # ── the normaliser's own contract ───────────────────────────────────────

    def test_interior_whitespace_survives_the_process_normaliser(self):
        """A POSIX filename may carry a space: the process domain KEEPS it."""
        assert core.normalise_process_path("/tmp/hold er/config.yaml") == \
            "/tmp/hold er/config.yaml"

    def test_the_process_normaliser_refuses_the_unparseable_bytes(self):
        """THE HARD REFUSALS: NUL, CR, newline — and nothing else."""
        for raw in ("/tmp/hold\x00er/x", "/tmp/hold\rer/x", "/tmp/hold\ner/x"):
            assert core.normalise_process_path(raw) is None, raw

    def test_the_process_normaliser_refuses_none_non_str_and_empty(self):
        assert core.normalise_process_path(None) is None
        assert core.normalise_process_path(17) is None
        assert core.normalise_process_path("") is None

    def test_the_process_normaliser_does_not_strip_surrounding_whitespace(self):
        """NO surrounding strip: stripping would COLLIDE two distinct paths
        (``/tmp/x`` and ``/tmp/x `` are different directories)."""
        assert core.normalise_process_path(" /tmp/x ") == " /tmp/x "

    def test_the_process_normaliser_collapses_trailing_slashes_but_keeps_root(self):
        assert core.normalise_process_path("/tmp/x/") == "/tmp/x"
        assert core.normalise_process_path("/") == "/"

    def test_the_process_containment_is_component_wise(self):
        """A raw string prefix never matches: ``/tmp/foobar`` is NOT inside
        ``/tmp/foo``."""
        assert core.path_is_within_process("/tmp/foo/bar", "/tmp/foo") is True
        assert core.path_is_within_process("/tmp/foo", "/tmp/foo") is True
        assert core.path_is_within_process("/tmp/foobar", "/tmp/foo") is False
        assert core.path_is_within_process("/tmp/foo", "/tmp") is True
        assert core.path_is_within_process("/tmp/foo", "/") is True

    def test_the_process_containment_refuses_an_unparseable_side(self):
        """An unparseable side is NOT "not within" — it is not a comparison
        at all: the containment answer is False (never a silent clearance)."""
        assert core.path_is_within_process("/tmp/x\x00y", "/tmp") is False
        assert core.path_is_within_process("/tmp/x", "/tmp\x00y") is False

    def test_the_registry_normaliser_still_refuses_interior_whitespace(self):
        """THE SPLIT IS REAL: the REGISTRY domain is untouched — a registry
        row never means a path with a space."""
        assert core.normalise_path("/tmp/hold er/config.yaml") is None
        assert core.normalise_path("/tmp/plain/config.yaml") == \
            "/tmp/plain/config.yaml"

    # ── CASE 1 + 2: a whitespace-bearing OPEN-FILE name ─────────────────────

    @staticmethod
    def _proc_fixture(tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        return tree, outside, proc

    def test_a_whitespace_bearing_open_file_under_the_tree_is_held(self, tmp_path):
        """CASE 1 — the open-file name carries a SPACE and sits UNDER the
        tree: HELD.  (Before the split this same source was UNKNOWN, and an
        UNKNOWN that was never a hold could read as a clearance.)"""
        tree, outside, proc = self._proc_fixture(tmp_path)
        held = tree / "hold er"
        held.mkdir()
        handle = held / "config.yaml"
        handle.write_text("x: 1\n", encoding="utf-8")
        _fake_proc_pid(proc, 42610, cwd=str(outside), fds={"3": str(handle)})
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.reason == "proc:pids:42610:fd", decision.reason
        assert decision.held_pids == (42610,)
        assert decision.unknown_reasons == ()

    def test_a_whitespace_bearing_open_file_outside_the_tree_is_not_held(self, tmp_path):
        """CASE 2 — the same name OUTSIDE the tree: not-held.  It is an
        ORDINARY source now, not an UNKNOWN one."""
        tree, outside, proc = self._proc_fixture(tmp_path)
        held = outside / "hold er"
        held.mkdir()
        handle = held / "config.yaml"
        handle.write_text("x: 1\n", encoding="utf-8")
        _fake_proc_pid(proc, 42611, cwd=str(outside), fds={"3": str(handle)})
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_NOT_HELD, decision.reason
        assert decision.reason == "proc:no-in-scope-holder", decision.reason
        assert decision.unknown_reasons == ()

    def test_a_whitespace_bearing_open_file_is_held_by_the_lsof_leg(self, tmp_path):
        """CASE 1 (the ALL-UID lsof leg) — the privileged leg sees the SAME
        whitespace-bearing open-file name under the tree and HOLDS it.

        THE LSOF LEG IS THE OPEN-FILES DIMENSION: it is where an open-file
        name matters most, and it is ALL-UID (the /proc leg is scoped to the
        owner's uid).  The lsof leg needs no fixture proc root — it is driven
        by a synthetic capture.
        """
        tree = tmp_path / "tree"
        tree.mkdir()
        inside = tree / "hold er" / "config.yaml"
        inside.parent.mkdir()
        inside.write_text("x: 1\n", encoding="utf-8")
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42612: (str(inside),)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.reason == "lsof:pids:42612:fd", decision.reason
        assert decision.held_pids == (42612,)

    def test_a_whitespace_bearing_open_file_outside_the_tree_is_not_held_by_the_lsof_leg(
            self, tmp_path):
        """CASE 2 (the ALL-UID lsof leg) — the same name OUTSIDE the tree:
        not-held."""
        tree = tmp_path / "tree"
        tree.mkdir()
        outside = tmp_path / "hold er" / "config.yaml"
        outside.parent.mkdir()
        outside.write_text("x: 1\n", encoding="utf-8")
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42613: (str(outside),)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_NOT_HELD, decision.reason
        assert decision.reason == "lsof:no-all-uid-holder", decision.reason

    # ── CASE 3: a NUL / CR / newline-bearing source ─────────────────────────

    def test_a_nul_bearing_source_is_unknown_by_the_lsof_leg(self, tmp_path):
        """CASE 3 (the ALL-UID lsof leg) — a NUL-bearing open-file name is
        UNKNOWN (``unparseable-path``): the narrowed F1 guard still refuses,
        it simply refuses ONLY the genuinely unparseable bytes."""
        tree = tmp_path / "tree"
        tree.mkdir()
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42614: ("/tmp/hold\x00er/config.yaml",)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_UNKNOWN, decision.reason
        assert "unparseable-path" in decision.reason, decision.reason
        assert "leg=lsof-fd" in decision.reason, decision.reason
        assert "pid=42614" in decision.reason, decision.reason

    def test_a_nul_bearing_source_is_unknown_by_the_proc_leg(self, tmp_path):
        """CASE 3 (the uid-scoped /proc leg) — a hand-built row whose source
        carries a NUL is UNKNOWN (``leg=exe:unparseable-path``)."""
        tree = tmp_path / "tree"
        tree.mkdir()
        row = core.OccupancyPidRow(
            pid=42615, uid=os.getuid(), uid_error=None,
            exe="/opt/bui\x00ld/runner")
        scan = core.OccupancyScan(rows=(row,))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN, decision.reason
        assert "leg=exe:unparseable-path" in decision.reason, decision.reason

    # ── CASE 4: a TREE path that carries a SPACE ───────────────────────────

    def test_a_tree_path_with_a_space_is_comparable_by_the_lsof_leg(self, tmp_path):
        """CASE 4 — a TREE path that carries a SPACE is still COMPARABLE: a
        holder inside it is HELD (the lsof leg)."""
        parent = tmp_path / "par ent"
        parent.mkdir()
        tree = parent / "board tree"
        tree.mkdir()
        inside = tree / "config.yaml"
        inside.write_text("x: 1\n", encoding="utf-8")
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42616: (str(inside),)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.reason == "lsof:pids:42616:fd", decision.reason

    def test_a_tree_path_with_a_space_is_comparable_by_the_proc_leg(self, tmp_path):
        """CASE 4 (the uid-scoped /proc leg) — the same tree, a holder whose
        cwd sits inside it: HELD."""
        parent = tmp_path / "par ent"
        parent.mkdir()
        tree = parent / "board tree"
        tree.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        _fake_proc_pid(proc, 42617, cwd=str(tree))
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_HELD, decision.reason
        assert decision.reason == "proc:pids:42617:cwd", decision.reason



# ─────────────────────────────────────────────────────────────────────────────
# M11 LEG ATTRIBUTION (2026-12-17) — every verdict names its leg
# ─────────────────────────────────────────────────────────────────────────────
class TestM11LegAttribution:
    """Principle (2): every occupancy verdict names its leg, so a
    disagreement between the two legs is VISIBLE instead of averaged
    away.  The union rule (1) is untouched."""

    def test_proc_only_held_names_the_proc_leg(self, tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        proc = tmp_path / "proc"
        proc.mkdir()
        _fake_proc_pid(proc, 42901, cwd=str(tree))
        scan = core.collect_occupancy_scan(str(proc))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.reason == "proc:pids:42901:cwd", decision.reason

    def test_lsof_only_held_names_the_lsof_leg(self, tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        (tree / "config.yaml").write_text("x\n", encoding="utf-8")
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42902: (str(tree / "config.yaml"),)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_HELD
        assert decision.reason == "lsof:pids:42902:fd", decision.reason

    def test_both_legs_held_pins_the_combined_format(self):
        lsof_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_HELD, reason="lsof:pids:7:fd",
            held_pids=(7,))
        proc_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_HELD, reason="proc:pids:9:cwd",
            held_pids=(9,))
        merged = core.merge_occupancy_legs(lsof_dec, proc_dec)
        assert merged.verdict == core.OCCUPANCY_HELD
        assert merged.reason == "lsof:pids:7:fd;proc:pids:9:cwd", merged.reason
        assert merged.held_pids == (7, 9)

    def test_proc_only_unknown_names_the_proc_leg(self, tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        row = core.OccupancyPidRow(
            pid=42903, uid=os.getuid(), uid_error=None,
            exe="/opt/bui\x00ld/runner")
        scan = core.OccupancyScan(rows=(row,))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert decision.reason.startswith("proc:"), decision.reason
        assert "pid=42903" in decision.reason

    def test_lsof_only_unknown_names_the_lsof_leg(self, tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        scan = core.LsofScan(
            state=core.LSOF_COMPLETE,
            cwd_paths={},
            open_paths={42904: ("/tmp/hold\x00er/config.yaml",)},
            pids_seen=1,
        )
        decision = core.evaluate_lsof_occupancy(scan, str(tree))
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        assert decision.reason.startswith("lsof:"), decision.reason
        assert "pid=42904" in decision.reason

    def test_not_held_merged_names_both_legs(self):
        lsof_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_NOT_HELD, reason="lsof:no-all-uid-holder",
            held_pids=())
        proc_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_NOT_HELD, reason="proc:no-in-scope-holder",
            held_pids=())
        merged = core.merge_occupancy_legs(lsof_dec, proc_dec)
        assert merged.verdict == core.OCCUPANCY_NOT_HELD
        assert merged.reason == "lsof:no-all-uid-holder;proc:no-in-scope-holder", merged.reason


# ---------------------------------------------------------------------------
# M13 blocker pins
# ---------------------------------------------------------------------------

def test_blocker1_core_owner_uid_unreadable_names_permission_error(tmp_path):
    """BLOCKER 1 (core leg) — a tree whose parent is unreadable yields
    owner-uid-unreadable:PermissionError from tree_owner_uid, and the
    executor prefixes it with ``proc:``.
    """
    target = tmp_path / "tree"
    target.mkdir()
    parent = tmp_path
    try:
        os.chmod(parent, 0o000)
        uid, err = core.tree_owner_uid(str(target))
        assert uid is None
        assert err == "owner-uid-unreadable:PermissionError", err
    finally:
        os.chmod(parent, 0o755)


# ---------------------------------------------------------------------------
# M13 optional core fix + union-rule pins
# ---------------------------------------------------------------------------

class TestM13MergeOccupancyLegs:
    def test_merge_with_none_primary_maps_unrecognised_verdict_to_unknown(self):
        dec = core.merge_occupancy_legs(
            None, core.OccupancyDecision(verdict="garbage"))
        assert dec.verdict == core.OCCUPANCY_UNKNOWN

    def test_merge_with_none_primary_returns_recognised_verdicts_verbatim(self):
        for v in (core.OCCUPANCY_HELD, core.OCCUPANCY_NOT_HELD,
                  core.OCCUPANCY_UNKNOWN):
            dec = core.merge_occupancy_legs(
                None, core.OccupancyDecision(verdict=v, reason="r"))
            assert dec.verdict == v
            assert dec.reason == "r"

    def test_merge_two_leg_clearance_unchanged(self):
        lsof_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_NOT_HELD, reason="lsof:no-all-uid-holder",
            held_pids=())
        proc_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_NOT_HELD, reason="proc:no-in-scope-holder",
            held_pids=())
        merged = core.merge_occupancy_legs(lsof_dec, proc_dec)
        assert merged.verdict == core.OCCUPANCY_NOT_HELD
        assert merged.reason == "lsof:no-all-uid-holder;proc:no-in-scope-holder"

    def test_unrecognised_verdict_on_either_leg_is_never_a_clearance(self):
        for primary_v in ("garbage", core.OCCUPANCY_HELD):
            for fallback_v in ("garbage",):
                lsof_dec = core.OccupancyDecision(verdict=primary_v, reason="l")
                proc_dec = core.OccupancyDecision(verdict=fallback_v, reason="p")
                merged = core.merge_occupancy_legs(lsof_dec, proc_dec)
                assert merged.verdict != core.OCCUPANCY_NOT_HELD

    def test_unknown_over_not_held_is_host_independent_via_fixture(self, tmp_path):
        tree = tmp_path / "tree"
        tree.mkdir()
        row = core.OccupancyPidRow(
            pid=99999, uid=os.getuid(), uid_error=None,
            leg_errors=("proc:pid=99999;leg=fd:unparseable-path",))
        scan = core.OccupancyScan(rows=(row,))
        decision = core.evaluate_occupancy(
            scan, str(tree), owner_uid=os.getuid(), owner_uid_error=None)
        assert decision.verdict == core.OCCUPANCY_UNKNOWN
        lsof_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_NOT_HELD, reason="lsof:no-all-uid-holder",
            held_pids=())
        merged = core.merge_occupancy_legs(lsof_dec, decision)
        assert merged.verdict == core.OCCUPANCY_UNKNOWN

    def test_both_legs_held_shape_pinned(self):
        lsof_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_HELD, reason="lsof:pids:7:fd",
            held_pids=(7,))
        proc_dec = core.OccupancyDecision(
            verdict=core.OCCUPANCY_HELD, reason="proc:pids:9:cwd",
            held_pids=(9,))
        merged = core.merge_occupancy_legs(lsof_dec, proc_dec)
        assert merged.verdict == core.OCCUPANCY_HELD
        assert merged.reason == "lsof:pids:7:fd;proc:pids:9:cwd", merged.reason
        assert merged.held_pids == (7, 9)


# ─────────────────────────────────────────────────────────────────────────────
# OWNER-INSTANCE LIVENESS (stage-tree retire ownership gate)
# ─────────────────────────────────────────────────────────────────────────────

class TestOwnerLiveness:
    def _row(self, state="active", ctx="inst-1", **extra):
        r = {"path": "/p", "state": state}
        if ctx is not None:
            r["_context_key"] = ctx
        r.update(extra)
        return {"wt.claim.x": r}

    def test_live_owner_parametrized(self, tmp_path):
        import pytest
        statuses = ["running", "waiting", "paused", "waiting_children", "idle", "queued"]
        for s in statuses:
            il = core.InstanceLiveness.from_mapping({ "inst-1": s.upper() if False else s })
            rows = self._row(state="active", ctx="inst-1")
            owns = core.lane_ownerships_from_kv_rows(rows, instance_liveness=il)
            assert owns[0].owner_state == core.LIVENESS_ALIVE, s
            assert owns[0].liveness_source == f"owner_live:{s}", s
            assert owns[0].owner_instance == "inst-1"
            assert owns[0].owner_status == s
            assert owns[0].liveness_read_at == il.read_at
            dec = core.evaluate_lane_ownership("/p", owns, census_complete=True)
            assert dec.verdict == core.OWNERSHIP_LIVE_LANE, s

    def test_terminal_owner_parametrized(self):
        for s in ["completed", "terminated", "error", "failed"]:
            il = core.InstanceLiveness.from_mapping({"inst-1": s})
            rows = self._row(state="active", ctx="inst-1")
            owns = core.lane_ownerships_from_kv_rows(rows, instance_liveness=il)
            assert owns[0].owner_state == core.LIVENESS_DEAD, s
            assert owns[0].liveness_source == f"owner_terminal:{s}", s
            dec = core.evaluate_lane_ownership("/p", owns, census_complete=True)
            assert dec.verdict == core.OWNERSHIP_DEAD_LANE, s
            dec2 = core.evaluate_lane_ownership("/p", owns, census_complete=False)
            assert dec2.verdict == core.OWNERSHIP_UNKNOWN, s

    def test_terminal_owner_state_staged(self):
        il = core.InstanceLiveness.from_mapping({"inst-1": "completed"})
        rows = self._row(state="staged", ctx="inst-1")
        owns = core.lane_ownerships_from_kv_rows(rows, instance_liveness=il)
        assert owns[0].owner_state == core.LIVENESS_DEAD
        assert owns[0].liveness_source == "owner_terminal:completed"

    def test_unknown_liveness(self):
        # no map + staged + ctx -> unverified
        rows = self._row(state="staged", ctx="inst-1")
        owns = core.lane_ownerships_from_kv_rows(rows)
        assert owns[0].owner_state == core.LIVENESS_UNKNOWN
        assert owns[0].liveness_source == "state_nonlive_owner_unverified:staged"
        # map supplied, ctx not in map -> unresolved
        il = core.InstanceLiveness.from_mapping({"other": "running"})
        owns2 = core.lane_ownerships_from_kv_rows(self._row(state="staged", ctx="inst-1"), instance_liveness=il)
        assert owns2[0].owner_state == core.LIVENESS_UNKNOWN
        assert owns2[0].liveness_source == "state_nonlive_owner_unresolved:staged"
        # zombie status
        il3 = core.InstanceLiveness.from_mapping({"inst-1": "zombie"})
        owns3 = core.lane_ownerships_from_kv_rows(self._row(state="active", ctx="inst-1"), instance_liveness=il3)
        assert owns3[0].liveness_source == "owner_status_unknown:zombie"
        assert owns3[0].owner_state == core.LIVENESS_UNKNOWN
        # explicit field naming an id absent from the map -> unresolved
        il4 = core.InstanceLiveness.from_mapping({"other": "running"})
        rows4 = {"wt.claim.x": {"path": "/p", "state": "staged", "owner_instance": "inst-x"}}
        owns4 = core.lane_ownerships_from_kv_rows(rows4, instance_liveness=il4)
        assert owns4[0].owner_state == core.LIVENESS_UNKNOWN
        assert owns4[0].liveness_source == "state_nonlive_owner_unresolved:staged"
        assert owns4[0].owner_instance == "inst-x"

    def test_regression_no_map(self):
        # dead-vocab row no map -> DEAD
        rows = {"wt.claim.x": {"path": "/p", "state": "closed"}}
        owns = core.lane_ownerships_from_kv_rows(rows)
        assert owns[0].owner_state == core.LIVENESS_DEAD
        assert owns[0].liveness_source == "state_vocabulary:dead"
        # live-vocab no map -> ALIVE
        rows2 = {"wt.claim.x": {"path": "/p", "state": "active"}}
        owns2 = core.lane_ownerships_from_kv_rows(rows2)
        assert owns2[0].owner_state == core.LIVENESS_ALIVE
        assert owns2[0].liveness_source == "state_vocabulary:live"
        # mixed fixture: without kwarg equals instance_liveness=None
        rows3 = {
            "a": {"path": "/p1", "state": "active"},
            "b": {"path": "/p2", "state": "closed"},
        }
        o1 = core.lane_ownerships_from_kv_rows(rows3)
        o2 = core.lane_ownerships_from_kv_rows(rows3, instance_liveness=None)
        assert [(o.owner_state, o.liveness_source) for o in o1] == [(o.owner_state, o.liveness_source) for o in o2]

    def test_unresolved_owner_staged_named_reason(self):
        rows = self._row(state="staged", ctx=None)
        # remove _context_key
        rows["wt.claim.x"].pop("_context_key", None)
        owns = core.lane_ownerships_from_kv_rows(rows)
        assert owns[0].liveness_source.startswith("state_nonlive_owner_unresolved:")
        co = core.claim_owner_from_row(rows["wt.claim.x"])
        assert co.unresolved_reason in ("owner_unresolved:context-key-ambiguous", "owner_unresolved:no-owner-field:no-context-key")

    def test_explicit_precedence(self):
        row = {"path": "/p", "state": "active", "instance_id": "inst-live", "_context_key": "inst-dead"}
        il = core.InstanceLiveness.from_mapping({"inst-live": "running", "inst-dead": "completed"})
        owns = core.lane_ownerships_from_kv_rows({"r": row}, instance_liveness=il)
        assert owns[0].owner_state == core.LIVENESS_ALIVE
        assert owns[0].owner_instance == "inst-live"

    def test_context_ambiguous(self):
        row = {"path": "/p", "state": "staged", "_context_key": "inst-1", "_context_key_ambiguous": True}
        co = core.claim_owner_from_row(row)
        assert co.owner_id is None
        assert co.unresolved_reason == "owner_unresolved:context-key-ambiguous"

    def test_empty_map_from_mapping_none(self):
        assert core.InstanceLiveness.from_mapping({}) is None
        assert core.InstanceLiveness.from_mapping({"statuses": {}}) is None

    def test_case_whitespace_normalization(self):
        il = core.InstanceLiveness.from_mapping({" Inst-1 ": " RuNNing "})
        assert "Inst-1" in il.statuses
        assert il.statuses["Inst-1"] == "running"

    def test_owner_instance_fields_order(self):
        assert core.OWNER_INSTANCE_FIELDS == ("owner_instance", "instance_id", "developer_instance", "coder_instance", "instance")

    def test_all_carries_new_names(self):
        for n in ["LIVE_INSTANCE_STATUSES", "TERMINAL_INSTANCE_STATUSES", "OWNER_INSTANCE_FIELDS",
                  "InstanceLiveness", "ClaimOwner", "claim_owner_from_row"]:
            assert n in core.__all__

    def test_five_verdict_vocabulary(self):
        assert core.OWNERSHIP_VERDICTS == frozenset({
            core.OWNERSHIP_LIVE_LANE, core.OWNERSHIP_DEAD_LANE, core.OWNERSHIP_UNKNOWN,
            core.OWNERSHIP_NOT_OWNED, core.OWNERSHIP_NOT_APPLICABLE})


# ─────────────────────────────────────────────────────────────────────────────
# THE PRIVILEGED PID PROOF (the non-dumpable same-uid process)
# ─────────────────────────────────────────────────────────────────────────────

class TestPrivilegedPidProof:
    @staticmethod
    def _proc_with_unreadable_pid(tmp_path, pid=7):
        proc = tmp_path / "proc"
        proc.mkdir()
        pdir = proc / str(pid)
        pdir.mkdir()
        (pdir / "status").write_text(
            f"Name:\tsleeper\nState:\tS\nUid:\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\n",
            encoding="utf-8")
        (pdir / "cmdline").write_bytes(b"sleeper\x00")
        fd = pdir / "fd"
        fd.mkdir()
        os.chmod(fd, 0o000)
        (pdir / "comm").write_text("gpg-agent\n", encoding="utf-8")
        (pdir / "cgroup").write_text(
            f"0::/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/gpg-agent.service\n",
            encoding="utf-8")
        return proc

    def test_privileged_probe_command_exact(self):
        assert core.privileged_probe_command(42) == (
            "sudo", "-n", "--", "lsof", "-a", "-p", "42", "-Fpn")

    def test_probe_complete_with_names(self, tmp_path):
        def run(argv):
            return ("p7\nn/some/file\n", "", 0, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path))
        assert pr.state == core.PROOF_COMPLETE
        assert pr.paths == ("/some/file",)

    def test_probe_complete_inside_tree_is_held(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        handle = tree / "x"; handle.write_text("x")
        os.chmod(proc / "7" / "fd", 0o755)
        # make fd readable but empty (leg readable? need unreadable fd for leg_errors)
        os.chmod(proc / "7" / "fd", 0o000)
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=(str(handle),))
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_HELD
        assert dec.held_pids == (7,)

    def test_probe_complete_outside_clears(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=("/totally/outside",))
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_NOT_HELD
        assert dec.cleared_pids == (7,)
        assert "proc:cleared:pid=7:leg=sudo-lsof-p" in dec.reason

    def test_probe_unparseable_name_unknown(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=("/bad\x00path",))
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_UNKNOWN
        assert "unparseable-path" in dec.reason

    def test_proof_vanished_clears_nothing(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_VANISHED,
                                        source="sudo-lsof-p")
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_NOT_HELD
        assert dec.cleared_pids == ()
        assert dec.vanished >= 1

    def test_probe_vanished(self, tmp_path):
        def run(argv):
            return ("", "", 1, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path / "nope"))
        assert pr.state == core.PROOF_VANISHED

    def test_probe_vanished_live_pid_is_error(self, tmp_path):
        proc = tmp_path / "proc"; proc.mkdir()
        (proc / "7").mkdir()
        def run(argv):
            return ("", "", 1, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(proc))
        assert pr.state == core.PROOF_ERROR
        assert pr.error == "lsof-no-names-pid-alive"

    def test_probe_warned_stderr_is_error(self, tmp_path):
        def run(argv):
            return ("", "warn", 1, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path / "nope"))
        assert pr.state == core.PROOF_ERROR

    def test_probe_rc2_is_error(self, tmp_path):
        def run(argv):
            return ("", "", 2, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path / "nope"))
        assert pr.state == core.PROOF_ERROR

    def test_probe_timeout_is_error(self, tmp_path):
        def run(argv):
            return (None, None, None, True)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path / "nope"))
        assert pr.state == core.PROOF_ERROR
        assert pr.error == "lsof-timeout"

    def test_probe_spawn_failed(self, tmp_path):
        def run(argv):
            return (None, None, None, False)
        pr = core.probe_unreadable_pid(7, run_capture=run, proc_root=str(tmp_path / "nope"))
        assert pr.state == core.PROOF_ERROR
        assert pr.error == "sudo-probe-spawn-failed"

    def test_parse_pid_probe_valid(self):
        pr = core.parse_pid_probe(
            {"7": {"state": "complete", "paths": ["/a"], "source": "fx"}}, 7)
        assert pr.state == core.PROOF_COMPLETE
        assert pr.paths == ("/a",)
        assert pr.source == "fx"

    def test_parse_pid_probe_invalid_malformations(self):
        assert core.parse_pid_probe("nope", 7).error == "pid-probe-fixture-invalid"
        assert core.parse_pid_probe({"7": {"state": "bogus"}}, 7).error == "pid-probe-fixture-invalid"
        assert core.parse_pid_probe({"7": {"state": "complete", "paths": "x"}}, 7).error == "pid-probe-fixture-invalid"
        assert core.parse_pid_probe({"7": {"state": "complete", "paths": [1]}}, 7).error == "pid-probe-fixture-invalid"
        assert core.parse_pid_probe({"7": {"state": "complete", "paths": ["/a"], "source": 5}}, 7).error == "pid-probe-fixture-invalid"

    def test_parse_pid_probe_empty_complete_paths_invalid(self):
        # F3a: an EMPTY "complete" proof is not a proof of anything.
        pr = core.parse_pid_probe({"7": {"state": "complete", "paths": []}}, 7)
        assert pr.state == core.PROOF_ERROR
        assert pr.error == "pid-probe-fixture-invalid"

    def test_empty_complete_proof_is_unknown_not_cleared(self, tmp_path):
        # F3b: an empty-path COMPLETE proof ⇒ UNKNOWN, never cleared.
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=())
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_UNKNOWN
        assert dec.cleared_pids == ()
        assert "proof=sudo-lsof-p:no-paths" in dec.reason

    def test_unrecognised_proof_state_is_unknown_never_not_held(self, tmp_path):
        # B1 (BLOCKING fail-open): a hand-built/typo'd proof STATE outside
        # the three named states must NEVER reach NOT_HELD — the terminal
        # ``else`` treats it as UNKNOWN exactly like the ERROR fall-through,
        # named SPACE-FREE, with the pid's leg errors and the ruling reason
        # carried.  No ``__post_init__`` raise pins this: the dataclass must
        # accept a bogus state at construction (that is how the bug ships)
        # and the DECISION must still refuse.
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state="bogus", source="x")
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_UNKNOWN
        assert dec.verdict != core.OCCUPANCY_NOT_HELD
        assert dec.cleared_pids == ()
        assert "proc:pid=7;proof=x:unrecognised-state" in dec.reason
        row = next(r for r in scan.rows if r.pid == 7)
        assert row.leg_errors, "fixture must be an unreadable same-uid pid"
        for leg_error in row.leg_errors:
            assert leg_error in dec.unknown_reasons, leg_error
        assert core._ruling_unknown_reason(row, uid_error=None) in dec.unknown_reasons
        # SPACE-FREE: the token lands in a whitespace-delimited receipt.
        assert " " not in "proc:pid=7;proof=x:unrecognised-state"

    def test_unclassified_unreadable_pids_filters(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        # readable pid (no leg_errors) not included
        pdir2 = proc / "8"; pdir2.mkdir()
        (pdir2 / "status").write_text(
            f"Name:\tsleeper\nState:\tS\nUid:\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\n",
            encoding="utf-8")
        (pdir2 / "cmdline").write_bytes(b"sleeper\x00")
        (pdir2 / "fd").mkdir()
        (pdir2 / "cgroup").write_text(
            f"0::/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/init.scope\n",
            encoding="utf-8")
        # cgroup-exempt pid (init.scope) not included
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        pids = core.unclassified_unreadable_pids(scan, os.getuid())
        assert 7 in pids
        assert 8 not in pids

    def test_cgroup_exempt_unreadable_not_included(self, tmp_path):
        proc = tmp_path / "proc"; proc.mkdir()
        pdir = proc / "11"; pdir.mkdir()
        (pdir / "status").write_text(
            f"Name:\tsleeper\nState:\tS\nUid:\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\n",
            encoding="utf-8")
        (pdir / "cmdline").write_bytes(b"sleeper\x00")
        fd = pdir / "fd"; fd.mkdir(); os.chmod(fd, 0o000)
        (pdir / "cgroup").write_text(
            f"0::/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/init.scope\n",
            encoding="utf-8")
        try:
            scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        finally:
            os.chmod(fd, 0o755)
        pids = core.unclassified_unreadable_pids(scan, os.getuid())
        assert 11 not in pids

    def test_uid_none_not_included(self, tmp_path):
        proc = tmp_path / "proc"; proc.mkdir()
        pdir = proc / "9"; pdir.mkdir()
        # no status => uid None
        (pdir / "cmdline").write_bytes(b"sleeper\x00")
        (pdir / "fd").mkdir()
        os.chmod(pdir, 0o000)
        try:
            scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        finally:
            os.chmod(pdir, 0o755)
        pids = core.unclassified_unreadable_pids(scan, os.getuid())
        assert 9 not in pids

    def test_readable_holder_not_exempted(self, tmp_path):
        # proof provided for a readable pid must be ignored
        proc = tmp_path / "proc"; proc.mkdir()
        pdir = proc / "10"; pdir.mkdir()
        (pdir / "status").write_text(
            f"Name:\tsleeper\nState:\tS\nUid:\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\n",
            encoding="utf-8")
        (pdir / "cmdline").write_bytes(b"sleeper\x00")
        (pdir / "cwd").symlink_to(tmp_path)  # not needed
        fd = pdir / "fd"; fd.mkdir()
        (pdir / "cgroup").write_text("0::/x\n", encoding="utf-8")
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=10, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=())
        # make fd readable with a handle inside tree so pid holds
        os.unlink(pdir / "cwd")
        handle = tree / "h"; handle.write_text("x")
        os.symlink(str(handle), fd / "3")
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={10: proof})
        # readable holder still held by its own legs
        assert dec.verdict == core.OCCUPANCY_HELD

    def test_proof_for_absent_pid_ignored(self, tmp_path):
        proc = tmp_path / "proc"; proc.mkdir()
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=999, state=core.PROOF_COMPLETE,
                                        source="sudo-lsof-p", paths=(str(tree / "x"),))
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={999: proof})
        # no rows => not held, no cleared
        assert dec.cleared_pids == ()

    def test_proof_error_fallthrough(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_ERROR,
                                        source="sudo-lsof-p", error="boom")
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert dec.verdict == core.OCCUPANCY_UNKNOWN
        assert "proof=sudo-lsof-p:boom" in dec.reason

    def test_comm_never_decides(self, tmp_path):
        proc = self._proc_with_unreadable_pid(tmp_path)
        # change comm name
        (proc / "7" / "comm").write_text("x\n", encoding="utf-8")
        tree = tmp_path / "tree"; tree.mkdir()
        proof = core.PrivilegedPidProof(pid=7, state=core.PROOF_ERROR,
                                        source="sudo-lsof-p", error="boom")
        scan = core.collect_occupancy_scan(str(proc), uids={os.getuid()})
        uid, err = core.tree_owner_uid(str(tree))
        dec = core.evaluate_occupancy(scan, str(tree), owner_uid=uid,
                                      owner_uid_error=err, privileged_proofs={7: proof})
        assert "comm=x" in dec.reason or "comm=gpg-agent" not in dec.reason
