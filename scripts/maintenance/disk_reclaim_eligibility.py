#!/usr/bin/env python3
"""Disk RECLAIM-ELIGIBILITY core — the decision procedure, separated from removal.

WHY THIS EXISTS
---------------
The disk lanes have a registration fence (``scripts/maintenance/disk_sweep_fence.sh``)
whose scope is REGISTRY INTEGRITY ONLY.  It answers one question — "is this
path inside a registered working tree?" — and it answers it FAIL-CLOSED.  It
is not, and was never, an authorisation to remove anything: the reclaim skill
says so in prose (``agents/giter/skills-template/worktree-reclaim.md``):

    Necessary but not sufficient.  FENCE_OK is a verdict about the fence's
    gates only ... It is NOT an authorisation to delete.

Everything that lives AFTER the fence — liveness, lane ownership, commit
safety, the byte budget — was prose.  Prose is not a rule ("a destructive rule
enforced only in prose is not a rule").  This module is the CODE for that
half: a pure, importable decision core that says whether a candidate MAY be
reclaimed, and why not.

READ-ONLY BY CONSTRUCTION
-------------------------
This module DECIDES.  It never removes, moves, truncates, chmods, prunes, or
writes a path.  It never shells out.  It never touches a worktree's refs.  The
only side effect it can have is reading ``/proc`` and ``stat``-ing files, and
even those are injectable so the decision functions are pure and the tests
never touch the host.

THE FOUR TRAPS THIS CORE PINS
------------------------------
FIXTURE 2 — A VANISHED PID IS NOT A DEAD RUN.
    The ari-room harness spawns ONE PROCESS PER SHARD.  PID 1635545 (shard-6)
    died and the harness was reported dead — it had merely ADVANCED to shard-7
    under a NEW PID.  A liveness check that reads one PID sees "gone" and
    sweeps a tree a live commission is using.  So liveness here reads THREE
    independent legs — the PROCESS TABLE, the ARTIFACT WRITE TIMES, and the
    run's own PROGRESS FILE — and a run is DEAD only when all three agree.
    A missing PID alone is never evidence of death.

FIXTURE 3 — CLEAN + PUSHED != RECLAIMABLE.
    Nine pytest-basetemp-tap worktrees were CLEAN, PUSHED, and
    ``origin/latest..HEAD = 0`` for every one — and they were the working
    checkouts of a RUNNING commission.  Removing one breaks the in-flight
    re-dispatch.  Tree hygiene is therefore NOT a reclaim warrant; LIVE LANE
    OWNERSHIP is a separate, independent gate.

FIXTURE 4 — THE REPO-GLOBAL UNPUSHED COUNT IS AN ARTIFACT.
    All nine worktrees share ONE object store and ONE ref namespace, so
    ``git log --branches --not --remotes`` returned a byte-identical "173
    unpushed" in EVERY tree.  That command is the right check for a
    STANDALONE CLONE (it has its own refs) and the WRONG check for a
    worktree in a shared object store.  The per-tree truth is
    ``origin/latest..HEAD``.  A repo-global count must never be used as a
    per-candidate verdict.

FIXTURE 5 — PATH NAMES MUST BE RESOLVED, NOT GUESSED.
    A briefing named ``ensemble-src-wt-{changelog,conftest,...}``.  Those
    paths DO NOT EXIST; the real trees carry a ``pbt-r1-`` infix.  A tenth
    adjacent tree — ``ensemble-src-wt-pbt-relbump`` — was one prefix-match
    away from being swept up by a name-match.  A sweep must RESOLVE EXACT
    registered paths; when a requested name resolves to nothing, the answer
    is "nothing", never "the nearest thing that looks like it".

THE HOUSE RULES THIS CORE ENCODES
---------------------------------
* This module is the CANONICAL source of the OWNERSHIP VERDICT VOCABULARY
  (``OWNED_BY_LIVE_LANE`` / ``OWNED_BY_DEAD_LANE`` / ``OWNERSHIP_UNKNOWN`` /
  ``NOT_OWNED`` / ``NOT_APPLICABLE``).  A specification authored in two places
  is a specification that drifts — the shape this commission has already been
  bitten by twice — so every sibling IMPORTS these five from here, and the
  completeness pin in ``tests/unit/test_disk_reclaim_eligibility.py`` refuses
  a sibling that declares one of its own.
* A registered worktree is NEVER removed by a class rule alone.  The
  registration fence is not weakened here: this core REFUSES anything the
  fence would refuse, and adds the gates the fence does not carry.
* A class rule is NEVER sufficient on its own.
* An owner lane's LIVE worktrees are protected regardless of class match.
* "CLEAN + PUSHED" is hygiene, not a warrant.
* The percentage is a CEILING; the action selects on BYTES.  ``df`` Use% is
  ceiling arithmetic, not the reclaim denominator (the 2026-12-03 run moved
  Use% 95->91 while the true ratio used/(used+avail) moved 94.46%->90.17%).
  A percentage is never quoted as a ratio.
* Bytes are cited with the row's OWN TIMESTAMP, never a human-readable
  "last read" label.
* A manifest is a VOCABULARY: the header row is read first, the status cell
  is located BY NAME (it is column 27 in the 2026-12-04 manifest, but the
  reader must not hard-code a column index), every path appears TWICE (once
  "planned", once "removed"), so an unfiltered byte-sum DOUBLE-COUNTS.
* Root mtimes are CLOBBERED: activity is measured by btime / the maximum
  DESCENDANT mtime, never by the root's own mtime.
* ext4 has NO reflink, and hardlinks write THROUGH into the source worktree:
  neither is ever proposed by this module.
* Never ``rm -rf`` a worktree: removal is ``git worktree remove``, and
  ``git worktree prune`` is WITHDRAWN (it can retire a foreign actor's
  registration silently).  This module proposes neither.
* The D4 PROTECT CLASS is a leg of this core, not a footnote in a sibling:
  content that exists NOWHERE ELSE is refused under a D4-NAMED reason, and
  the reachability evidence arrives as an INPUT — the core never runs git.

THE UNKNOWN RULE
----------------
Every decision function returns an explicit verdict, and every verdict set
includes an UNKNOWN member.  A leg that cannot be evaluated NEVER returns a
bare ``False`` (which would read as "safe to remove"); it returns UNKNOWN, and
the assembly step treats UNKNOWN as a REFUSAL.  A refusal is safe; a false
clear destroys somebody's work.

THE D4 PROTECT CLASS
--------------------
"D4" is the name of a PROTECT CLASS: a candidate whose content exists
NOWHERE ELSE — its HEAD is reachable from NO local branch, NO tag and NO
remote-tracking ref — is NEVER reclaimable, because removing it destroys the
only copy of that work.

The class used to live ONLY in the executor
(``scripts/maintenance/retire_stage_trees.sh``), so the CORE could not name
it and could not census it: a candidate in this class was refused under the
reason ``unpushed:N_commits``.  That was SAFE — an unpushed head is never
reachable from ``origin/latest``, so D4 ⊆ UNPUSHED and the unpushed refusal
already covered the class — but it was UNEXPRESSIVE: the class was invisible
here, and a future change to the unpushed predicate could have dropped the
protection without anything in this module going red.

It is a leg of its own now:

* the reachability EVIDENCE is an INPUT (``D4Evidence``).  This core never
  runs git and never shells out — the purity pin (no ``subprocess``, no
  ``shutil``, no removal API) still holds, and the decision is testable
  without a repository;
* ``content_exists_elsewhere=False`` ⇒ REFUSED, with the D4 reason NAMED;
* ``content_exists_elsewhere=None`` — or no evidence at all ⇒ UNKNOWN ⇒
  REFUSED.  An unevaluated leg is never a clearance, and the class cannot be
  switched off by omitting it;
* the D4 reason is DISTINCT from the unpushed reason, so a census can tell
  "this content exists nowhere else" apart from "this tree holds unpushed
  commits".

D4 AND UNPUSHED ARE DIFFERENT CLASSES.  Unpushed is relative to ONE upstream
(``origin/latest``); D4 is relative to EVERY ref.  A head that sits on an
unpushed LOCAL branch is unpushed AND D4-clear; a head no ref reaches is
BOTH.

SHIP NOTE (2026-12-05 — CORRECTED 2026-12-05)
-----------------------------------------------
The promote payload ships scripts through the fail-CLOSED executor family
list (``scripts/upgrade/executor_family.sh``) — an undeclared file simply does
not travel.  This module IS declared, by name, in BOTH family sites: the
shell list (``executor_family_paths()``) and the daemon mirror
(``EXECUTOR_FAMILY_PATHS`` in ``daemon/tools/upgrade_journal.py``).  It
therefore DOES ship with the release payload and DOES reach an install tree.
It is deliberately NOT in the exec-bit list (``executor_family_exec_paths()``)
— it is a 100644 non-executable member, imported by its siblings and never
executed as a script.

(The earlier revision of this note claimed the opposite — "NOT in that list
yet".  That was FALSE: the declaration had already landed in both family
sites.  A note that contradicts the code is a note that will be believed, so
it is corrected here rather than left to drift.)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence

__all__ = [
    # vocabularies
    "REGISTRATION_EXACT_REGISTERED",
    "REGISTRATION_ANCESTOR",
    "REGISTRATION_DESCENDANT",
    "REGISTRATION_UNREGISTERED",
    "REGISTRATION_ABSENT",
    "REGISTRATION_AMBIGUOUS",
    "REGISTRATION_UNKNOWN",
    "LIVENESS_ALIVE",
    "LIVENESS_DEAD",
    "LIVENESS_UNKNOWN",
    "OWNERSHIP_LIVE_LANE",
    "OWNERSHIP_DEAD_LANE",
    "OWNERSHIP_UNKNOWN",
    "OWNERSHIP_NOT_OWNED",
    "OWNERSHIP_NOT_APPLICABLE",
    "OWNERSHIP_VERDICTS",
    "OWNERSHIP_VERDICT_NAMES",
    "UNPUSHED_NONE",
    "UNPUSHED_PRESENT",
    "UNPUSHED_UNKNOWN",
    "D4_ELSEWHERE",
    "D4_NOWHERE_ELSE",
    "D4_UNKNOWN",
    "D4_REFUSAL_REASON",
    "RECLAIMABLE",
    "REFUSED",
    "REFUSED_UNKNOWN",
    "DEFAULT_STALE_AFTER_S",
    # data types
    "ProcessRow",
    "ProcessTable",
    "ProgressState",
    "LivenessEvidence",
    "LivenessDecision",
    "RegistrationResolution",
    "LaneOwnership",
    "OwnershipDecision",
    "UnpushedEvidence",
    "UnpushedDecision",
    "D4Evidence",
    "D4Decision",
    "CandidateSize",
    "CeilingBudget",
    "SelectionPlan",
    "ReclaimDecision",
    "ManifestTable",
    "CensusSummary",
    # decision functions
    "normalise_path",
    "path_is_within",
    "resolve_registration",
    "resolve_requested_candidates",
    "evaluate_liveness",
    "evaluate_recorded_pid",
    "evaluate_lane_ownership",
    "ownership_not_applicable",
    "lane_ownerships_from_kv_rows",
    "census_read_is_complete",
    "census_skipped_rows",
    "evaluate_unpushed_commits",
    "evaluate_d4_reachability",
    "compute_ceiling_budget",
    "select_by_bytes",
    "decide_reclaim_eligibility",
    # collectors (read-only)
    "read_process_table",
    "parse_progress_file",
    "collect_liveness_evidence",
    "max_descendant_mtime",
    "read_manifest_table",
    "summarise_census",
    "manifest_vocabulary_ok",
]

# ─────────────────────────────────────────────────────────────────────────────
# Vocabularies
# ─────────────────────────────────────────────────────────────────────────────

#: The candidate IS one of the registered worktree paths (exact match).
REGISTRATION_EXACT_REGISTERED = "EXACT_REGISTERED"
#: The candidate is a COMPONENT-WISE ANCESTOR of a registered path (the
#: container of a working tree).  Refused — a sweep of the container destroys
#: what the container holds (the fence's M1 clause).
REGISTRATION_ANCESTOR = "REGISTERED_ANCESTOR"
#: The candidate is inside a registered working tree.
REGISTRATION_DESCENDANT = "REGISTERED_DESCENDANT"
#: The candidate is a real path that is NOT a registered worktree.
REGISTRATION_UNREGISTERED = "NOT_REGISTERED"
#: The requested name/path does not exist — NOTHING was resolved.  A near
#: match may be RECORDED but is never substituted.
REGISTRATION_ABSENT = "ABSENT"
#: The request matched more than one path — nothing may be resolved.
REGISTRATION_AMBIGUOUS = "AMBIGUOUS"
#: The request could not be evaluated at all (unparseable, empty, whitespace
#: or CR contamination).
REGISTRATION_UNKNOWN = "UNKNOWN"

LIVENESS_ALIVE = "ALIVE"
LIVENESS_DEAD = "DEAD"
LIVENESS_UNKNOWN = "UNKNOWN"

# ── THE OWNERSHIP VOCABULARY (canonical — ONE source of truth) ──────────────
# WHY this block is canonical: the ownership verdict is a SPECIFICATION, and
# a specification authored in two places is a specification that drifts.  This
# commission has already been bitten twice by exactly that shape (the
# budget-table drift and the velocity-constant drift), so the ownership
# vocabulary lives HERE, in the module that owns the ownership GATE, and every
# sibling IMPORTS it.  A sibling that redeclares a verdict locally has created
# a second source of truth; the completeness pin in
# tests/unit/test_disk_reclaim_eligibility.py refuses that.
#
# THE FIVE VERDICTS:
#   OWNED_BY_LIVE_LANE  — a LIVE lane owns the candidate.  A REFUSAL.
#   OWNED_BY_DEAD_LANE  — a lane that owned the candidate is CLOSED and the
#                         ownership census read SUCCEEDED.  Permissive.
#   OWNERSHIP_UNKNOWN   — ownership could NOT be determined.  A REFUSAL
#                         (fail closed: a lane we cannot see is a lane we
#                         must not sweep).
#   NOT_OWNED           — the census read succeeded and NO lane claims the
#                         candidate.  Permissive.
#   NOT_APPLICABLE      — THE CLASS HAS NO LANE-OWNERSHIP CONCEPT AT ALL.
#                         Permissive, and EXPLICITLY CLEARED.

OWNERSHIP_LIVE_LANE = "OWNED_BY_LIVE_LANE"
OWNERSHIP_DEAD_LANE = "OWNED_BY_DEAD_LANE"
OWNERSHIP_UNKNOWN = "OWNERSHIP_UNKNOWN"
OWNERSHIP_NOT_OWNED = "NOT_OWNED"

#: ``OWNERSHIP_NOT_APPLICABLE`` — the class has NO lane-ownership concept.
#:
#: WHAT IT MEANS, EXACTLY: the candidate belongs to a class that no lane can
#: own and no lane can be waiting on — a system path (the journald vacuum, a
#: user cache) whose lifetime is not a lane's lifecycle.  Asking "does a live
#: lane own this?" is not merely unanswered, it is INAPPLICABLE: there is no
#: such question for this class.
#:
#: WHAT IT DOES NOT MEAN — and this is the part that is easy to get wrong:
#:   * It is NOT "unknown".  ``OWNERSHIP_UNKNOWN`` means "we could not tell",
#:     and it REFUSES; NOT_APPLICABLE means "the question does not apply", and
#:     it CLEARS.  Never treat NOT_APPLICABLE as a refusal.
#:   * It is NOT "not owned".  ``OWNERSHIP_NOT_OWNED`` is a POSITIVE reading
#:     of a completed census: we looked, and nobody claims it.  NOT_APPLICABLE
#:     says the lookup was never meaningful for this class.
#:   * It is NOT a licence.  NOT_APPLICABLE clears the OWNERSHIP GATE only.
#:     Every other gate — the registration fence, liveness, the per-tree
#:     unpushed count, cleanliness — still applies, unchanged.
#:
#: WHERE IT IS PRODUCED: the class table knows which classes have no
#: lane-ownership concept; the ownership PREDICATE cannot infer it.  So the
#: CALLER declares it (``evaluate_lane_ownership(..., ownership_applies=False)``
#: or :func:`ownership_not_applicable`), and this module supplies the
#: canonical VERDICT so that no module hand-writes the string.
#:
#: THE ONE VETO: a LIVE lane claim still wins.  "The owner's lifecycle is
#: the tap" — an owner lane's live worktrees stay protected REGARDLESS of
#: class match, so NOT_APPLICABLE can never override a live claim.
OWNERSHIP_NOT_APPLICABLE = "NOT_APPLICABLE"

#: The canonical ownership vocabulary — the CLOSED set of verdict VALUES.
#: A sibling may not introduce a verdict outside this set.
OWNERSHIP_VERDICTS: frozenset[str] = frozenset(
    {
        OWNERSHIP_LIVE_LANE,
        OWNERSHIP_DEAD_LANE,
        OWNERSHIP_UNKNOWN,
        OWNERSHIP_NOT_OWNED,
        OWNERSHIP_NOT_APPLICABLE,
    }
)

#: The canonical ownership vocabulary — the CLOSED set of verdict NAMES.
#: The completeness pin compares a sibling's declared names against this, so
#: a rename or a hand-synced copy is caught rather than merged.
OWNERSHIP_VERDICT_NAMES: tuple[str, ...] = (
    "OWNERSHIP_LIVE_LANE",
    "OWNERSHIP_DEAD_LANE",
    "OWNERSHIP_UNKNOWN",
    "OWNERSHIP_NOT_OWNED",
    "OWNERSHIP_NOT_APPLICABLE",
)

UNPUSHED_NONE = "NO_UNPUSHED_COMMITS"
UNPUSHED_PRESENT = "UNPUSHED_COMMITS_PRESENT"
UNPUSHED_UNKNOWN = "UNKNOWN"

# ── THE D4 VOCABULARY (the protect class: content exists nowhere else) ──────
# WHY a vocabulary of its own: D4 and UNPUSHED are DIFFERENT classes, and
# folding one into the other is how a protect class becomes unnameable.
# UNPUSHED is relative to ONE upstream (``origin/latest``); D4 is relative to
# EVERY ref — every local branch, every tag, every remote-tracking ref.  A
# head that sits on an unpushed LOCAL branch is unpushed AND D4-clear; a head
# that no ref reaches is BOTH.
#
# The three verdicts mirror the house rule of this module: a leg that cannot
# be evaluated is UNKNOWN, and UNKNOWN refuses.

#: The candidate's HEAD is reachable from at least one branch, tag or
#: remote-tracking ref — its content exists ELSEWHERE.  Permissive.
D4_ELSEWHERE = "CONTENT_EXISTS_ELSEWHERE"

#: The candidate's HEAD is reachable from NONE of them — its content exists
#: NOWHERE ELSE.  This is the PROTECT CLASS: a REFUSAL.
D4_NOWHERE_ELSE = "CONTENT_EXISTS_NOWHERE_ELSE"

#: The reachability question could not be answered.  A REFUSAL (fail
#: closed): "we could not tell" must never read as "it is fine".
D4_UNKNOWN = "REACHABILITY_UNKNOWN"

#: The CANONICAL refusal reason for the D4 class, as it appears in a
#: decision's ``blockers``.  It is deliberately NOT the unpushed reason
#: (``unpushed:<N>_commits``): a census must be able to tell "this
#: candidate's content exists nowhere else" apart from "this candidate
#: holds unpushed commits".
D4_REFUSAL_REASON = "d4:content_exists_nowhere_else"

RECLAIMABLE = "RECLAIMABLE"
REFUSED = "REFUSED"
REFUSED_UNKNOWN = "REFUSED_UNKNOWN"

#: Default staleness window for a run that shows no activity.  A run that
#: has not touched its artifacts or its progress file for this long is
#: considered idle — and even then it is only "dead" when the process table
#: agrees with full visibility.
DEFAULT_STALE_AFTER_S = 6 * 3600.0


# ─────────────────────────────────────────────────────────────────────────────
# Data types
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ProcessRow:
    """One row of the PROCESS TABLE.

    ``cwd``/``exe`` are the readlink targets under ``/proc/<pid>``; they are
    ``None`` when the link could not be read (the root-owned blind spot: a
    nea-space probe cannot see a root-owned process parked in a tree).
    ``start_time`` is the kernel's start-time tick counter, which makes a PID
    IDENTITY rather than a number — a recycled PID is a different process.
    """

    pid: int
    cmdline: str = ""
    cwd: str | None = None
    exe: str | None = None
    start_time: float | None = None


@dataclass(frozen=True)
class ProcessTable:
    """A snapshot of the process table plus its VISIBILITY.

    ``visibility`` is ``"full"`` when every live pid's cwd/exe link was
    readable (or the process vanished mid-read, which is a race, not a
    blind spot) and ``"partial"`` when at least one link was unreadable.
    A partial table CANNOT rule out a holder, so a liveness leg may never
    conclude "dead" from it.
    """

    rows: tuple[ProcessRow, ...] = ()
    visibility: str = "full"
    unreadable_cwd_pids: tuple[int, ...] = ()
    unreadable_cmdline_pids: tuple[int, ...] = ()

    @property
    def complete(self) -> bool:
        return self.visibility == "full"


@dataclass(frozen=True)
class ProgressState:
    """The run's own PROGRESS FILE, parsed.

    The file is the run's self-report: which shard it is on, which shards it
    finished, when it last advanced.  A run that advanced to its next shard
    under a new PID updates this file — which is exactly why a single PID
    cannot decide liveness.
    """

    present: bool = False
    readable: bool = False
    parsed: bool = False
    run_id: str | None = None
    shard: str | None = None
    completed: tuple[str, ...] = ()
    updated_at: float | None = None
    mtime: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class LivenessEvidence:
    """Everything the liveness step is allowed to look at.

    The evidence is collected OUTSIDE the decision function so that the
    decision stays pure and the fixtures can drive it without a host.
    """

    run_id: str = ""
    #: The PID the run reported when it started.  CORROBORATION ONLY — it is
    #: never one of the three legs (FIXTURE 2).
    recorded_pid: int | None = None
    recorded_pid_start_time: float | None = None
    #: Substrings that identify the run inside a process' cmdline/cwd/exe.
    markers: tuple[str, ...] = ()
    process_table: ProcessTable = field(default_factory=ProcessTable)
    #: artifact path -> the artifact's OWN last-write time (epoch seconds).
    artifact_mtimes: Mapping[str, float] = field(default_factory=dict)
    #: artifacts whose write time could not be read.
    unreadable_artifacts: tuple[str, ...] = ()
    progress: ProgressState = field(default_factory=ProgressState)
    now: float = 0.0
    stale_after_s: float = DEFAULT_STALE_AFTER_S


@dataclass(frozen=True)
class LivenessDecision:
    """The liveness verdict.

    ``legs`` maps each leg to its own verdict, so a reader can see WHICH
    leg decided and WHICH leg was unknown.  ``verdict`` is one of
    ``LIVENESS_ALIVE`` / ``LIVENESS_DEAD`` / ``LIVENESS_UNKNOWN``.
    """

    verdict: str
    legs: Mapping[str, str] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()
    matched_pids: tuple[int, ...] = ()

    @property
    def alive(self) -> bool:
        return self.verdict == LIVENESS_ALIVE

    @property
    def dead(self) -> bool:
        return self.verdict == LIVENESS_DEAD


@dataclass(frozen=True)
class RegistrationResolution:
    """The result of resolving a candidate (or a REQUESTED NAME) against the
    registered-worktree set."""

    requested: str
    normalised: str | None
    verdict: str
    reason: str
    matched_paths: tuple[str, ...] = ()
    #: Paths that LOOK like the request (a basename prefix match) — RECORDED
    #: for the operator, NEVER substituted (FIXTURE 5).
    near_matches: tuple[str, ...] = ()

    @property
    def registered(self) -> bool:
        return self.verdict in (
            REGISTRATION_EXACT_REGISTERED,
            REGISTRATION_ANCESTOR,
            REGISTRATION_DESCENDANT,
        )

    @property
    def resolved(self) -> str | None:
        """The exact path this request resolved to, or None.

        None means NOTHING was resolved — the caller must not act on the
        request at all.
        """
        if self.verdict == REGISTRATION_EXACT_REGISTERED and self.matched_paths:
            return self.matched_paths[0]
        if self.verdict in (REGISTRATION_ANCESTOR, REGISTRATION_DESCENDANT):
            return self.matched_paths[0] if self.matched_paths else None
        if self.verdict == REGISTRATION_UNREGISTERED:
            return self.normalised
        return None


@dataclass(frozen=True)
class LaneOwnership:
    """One lane's claim on one or more working checkouts.

    ``owner_state`` is ``"ALIVE"`` / ``"DEAD"`` / ``"UNKNOWN"``.  It comes
    from a live claim (the ``wt.active.*`` / ``wt.claim.*`` census, or a
    process that holds the path) — never from an assumption.
    """

    lane_id: str
    worktree_paths: tuple[str, ...] = ()
    owner_state: str = LIVENESS_UNKNOWN
    owner_pid: int | None = None
    source: str = "unknown"


@dataclass(frozen=True)
class OwnershipDecision:
    """Whether a live lane owns the candidate.

    The verdict is one of the FIVE canonical ownership verdicts (see the
    vocabulary block above): ``OWNED_BY_LIVE_LANE`` (a refusal),
    ``OWNED_BY_DEAD_LANE`` / ``NOT_OWNED`` (permissive), ``OWNERSHIP_UNKNOWN``
    (a refusal — fail closed), and ``NOT_APPLICABLE`` (the class has no
    lane-ownership concept: permissive, explicitly cleared, and never a
    refusal).
    """

    verdict: str
    lane_id: str | None = None
    reason: str = ""
    matched_paths: tuple[str, ...] = ()

    @property
    def owned_by_live_lane(self) -> bool:
        return self.verdict == OWNERSHIP_LIVE_LANE

    @property
    def not_applicable(self) -> bool:
        """True when the class has NO lane-ownership concept.

        Permissive: this verdict CLEARS the ownership gate.  It is never a
        refusal, and it is never "unknown".
        """
        return self.verdict == OWNERSHIP_NOT_APPLICABLE


@dataclass(frozen=True)
class UnpushedEvidence:
    """The per-tree unpushed-commit evidence.

    ``per_tree_count`` is the truth: ``git rev-list --count <upstream>..HEAD``
    evaluated IN the candidate tree.  ``repo_global_count`` is the
    ``git log --branches --not --remotes`` artifact, which is REPO-GLOBAL and
    therefore meaningless as a per-candidate verdict for a worktree that
    shares an object store (FIXTURE 4).
    """

    tree_path: str = ""
    upstream_ref: str = "origin/latest"
    head_sha: str | None = None
    upstream_sha: str | None = None
    per_tree_count: int | None = None
    repo_global_count: int | None = None
    per_tree_command: str = ""
    global_command: str = ""


@dataclass(frozen=True)
class UnpushedDecision:
    """The per-tree unpushed verdict.

    ``unpushed_commits`` is ALWAYS the per-tree count.  When a repo-global
    count was supplied and disagrees, ``global_count_rejected`` is True and
    ``global_count`` carries the rejected number for the receipt.
    """

    verdict: str
    unpushed_commits: int | None = None
    source: str = "per_tree"
    global_count: int | None = None
    global_count_rejected: bool = False
    reason: str = ""

    @property
    def has_unpushed_commits(self) -> bool:
        return self.verdict == UNPUSHED_PRESENT


@dataclass(frozen=True)
class D4Evidence:
    """The D4 reachability evidence — the content-exists-elsewhere axis.

    ``content_exists_elsewhere`` is the reachability ANSWER: True when the
    candidate's HEAD is reachable from at least one branch, tag or
    remote-tracking ref (the content exists elsewhere), False when it is
    reachable from NONE of them (the content exists NOWHERE ELSE — the D4
    protect class), and None when the question could not be answered.

    ``uncovered_commits`` is the COUNT form of the same answer: the number
    of commits reachable from HEAD that no branch, tag or remote-tracking
    ref covers.  Zero means the content exists elsewhere; a positive count
    means the D4 class.  When BOTH forms are supplied they must AGREE — a
    contradiction is UNKNOWN, never a clearance.

    THE EVIDENCE IS AN INPUT.  This module never runs git and never shells
    out: the reachability question is answered by the CALLER and handed
    over, which keeps the decision core pure and testable without a
    repository.  ``command`` records what the caller ran, for the receipt
    only — the core does not execute it.
    """

    tree_path: str = ""
    head_sha: str | None = None
    content_exists_elsewhere: bool | None = None
    uncovered_commits: int | None = None
    command: str = ""


@dataclass(frozen=True)
class D4Decision:
    """The D4 verdict for one candidate.

    ``verdict`` is one of :data:`D4_ELSEWHERE` (permissive),
    :data:`D4_NOWHERE_ELSE` (the protect class — a refusal) or
    :data:`D4_UNKNOWN` (unevaluated — a refusal).
    """

    verdict: str
    content_exists_elsewhere: bool | None = None
    uncovered_commits: int | None = None
    reason: str = ""

    @property
    def protects(self) -> bool:
        """True when the D4 PROTECT CLASS refuses this candidate."""
        return self.verdict == D4_NOWHERE_ELSE

    @property
    def unknown(self) -> bool:
        """True when the reachability question could not be answered."""
        return self.verdict == D4_UNKNOWN


@dataclass(frozen=True)
class CandidateSize:
    """One candidate's measured size.

    ``measured_at`` is the ROW'S OWN TIMESTAMP (the census row's ``ts_utc``),
    never a human-readable "last read" label.  ``eligible`` is the decision
    core's own verdict — a size never authorises anything by itself.
    """

    path: str
    bytes: int = 0
    measured_at: float | None = None
    eligible: bool = False
    note: str = ""


@dataclass(frozen=True)
class CeilingBudget:
    """The byte budget derived from a volume.

    ``ceiling_pct`` is CEILING arithmetic (how much of the volume the run is
    allowed to touch).  ``true_used_ratio`` is the reclaim denominator
    (used / (used + available)) — the number the stop rule is written
    against.  ``displayed_use_pct`` is the df-style Use%.  The two percentages
    are DIFFERENT NUMBERS and neither is ever quoted as the other.
    """

    total_bytes: int = 0
    used_bytes: int = 0
    available_bytes: int = 0
    ceiling_pct: float = 0.0
    ceiling_bytes: int = 0
    true_used_ratio: float = 0.0
    displayed_use_pct: float = 0.0


@dataclass(frozen=True)
class SelectionPlan:
    """Which candidates the byte budget selects, and why the rest did not.

    The selection is made on BYTES (largest first).  The percentage only ever
    appears as a CEILING on the total.
    """

    selected: tuple[CandidateSize, ...] = ()
    selected_bytes: int = 0
    skipped: tuple[tuple[CandidateSize, str], ...] = ()
    target_bytes: int | None = None
    ceiling_bytes: int | None = None
    remaining_target_bytes: int = 0
    ceiling_reached: bool = False
    target_reached: bool = False


@dataclass(frozen=True)
class ReclaimDecision:
    """The assembled verdict for ONE candidate.

    ``reclaimable`` is a plain bool: an UNKNOWN leg means ``False`` — the
    decision is "do not reclaim", never "maybe".  The REASON is always
    present: ``blockers`` says which legs refused and ``unknowns`` says which
    legs could not be evaluated, so a refusal is never a silent False that
    reads as safe.
    """

    candidate: str
    reclaimable: bool
    verdict: str
    blockers: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def refused(self) -> bool:
        return not self.reclaimable


@dataclass(frozen=True)
class ManifestTable:
    """A manifest read HEADER-FIRST.

    A manifest is a VOCABULARY, not a column list: the header row decides
    what a column MEANS.  ``column_index`` maps the lower-cased header names
    to their 0-based index; ``status_index`` is the index of the ``status``
    cell (column 27 in the 2026-12-04 manifest, located BY NAME here).
    """

    header: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    column_index: Mapping[str, int] = field(default_factory=dict)
    malformed_rows: tuple[int, ...] = ()
    cr_contaminated: bool = False

    @property
    def status_index(self) -> int | None:
        return self.column_index.get("status")


@dataclass(frozen=True)
class CensusSummary:
    """The byte summary of a census, de-duplicated.

    ``deduped_sum_bytes`` counts each PATH ONCE.  ``unfiltered_sum_bytes`` is
    the sum an unfiltered reader would produce — the manifest carries each
    path TWICE (planned + removed), so the unfiltered number DOUBLE-COUNTS.
    Both are reported so the receipt can show the difference it avoided.
    """

    unique_paths: int = 0
    duplicate_paths: int = 0
    deduped_sum_bytes: int = 0
    unfiltered_sum_bytes: int = 0
    path_bytes: Mapping[str, int] = field(default_factory=dict)


# ─────────────────────────────────────────────────────────────────────────────
# Path normalisation and containment
# ─────────────────────────────────────────────────────────────────────────────


def normalise_path(raw: str | None) -> str | None:
    """Normalise a candidate path, or return None when it cannot be parsed.

    WHY: the fence's clause 3 — "WHITESPACE and CR in a candidate path must
    NORMALISE or REFUSE — a path that cannot be parsed is not a clear".  A
    path that still carries a CR, a NUL, an interior newline or surrounding
    whitespace is a path that would not MATCH the registry, so the safe
    reading is "refuse", never "it looks close enough".

    The normal form strips surrounding whitespace, removes a trailing CR,
    collapses a trailing slash (but keeps the root ``/``), and rejects
    interior whitespace-bearing control characters.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if "\x00" in text or "\n" in text or "\r" in text:
        return None
    if any(ch.isspace() for ch in text):
        # Interior whitespace is legal in a POSIX filename but is never what a
        # registry row means; refuse rather than guess.
        return None
    if text == "/":
        return text
    while len(text) > 1 and text.endswith("/"):
        text = text[:-1]
    return text or None


def path_is_within(child: str | None, parent: str | None) -> bool:
    """True when ``child`` is ``parent`` or lives UNDER it, COMPONENT-WISE.

    WHY component-wise: a raw string prefix never matches.  ``/tmp/foobar``
    is not inside ``/tmp/foo``; the component test is what makes the
    container rule (the fence's M1 clause) safe instead of over-broad.
    """
    c = normalise_path(child)
    p = normalise_path(parent)
    if not c or not p:
        return False
    if c == p:
        return True
    if p == "/":
        return True
    return c.startswith(p + "/")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — candidate vs registered worktree (EXACT registered paths only)
# ─────────────────────────────────────────────────────────────────────────────


def resolve_registration(
    candidate: str | None,
    registered_paths: Sequence[str],
) -> RegistrationResolution:
    """Resolve ONE candidate path against the registered-worktree set.

    WHY exact: a registered worktree is NEVER removed by a class rule alone.
    The membership test must therefore be an EXACT match against a registered
    path (plus the container rule, which is the SAFE direction), never a
    prefix or name match — a prefix match is how an adjacent tree gets swept
    up by a naming coincidence (FIXTURE 5).

    The verdict is one of ``EXACT_REGISTERED`` / ``REGISTERED_ANCESTOR`` /
    ``REGISTERED_DESCENDANT`` / ``NOT_REGISTERED`` / ``UNKNOWN``.  There is
    no "probably fine" branch.
    """
    normalised = normalise_path(candidate)
    if normalised is None:
        return RegistrationResolution(
            requested=candidate if isinstance(candidate, str) else "",
            normalised=None,
            verdict=REGISTRATION_UNKNOWN,
            reason="candidate_unparseable",
        )

    registered = []
    for path in registered_paths:
        norm = normalise_path(path)
        if norm:
            registered.append(norm)
    registered_set = set(registered)

    if normalised in registered_set:
        return RegistrationResolution(
            requested=candidate or "",
            normalised=normalised,
            verdict=REGISTRATION_EXACT_REGISTERED,
            reason="exact_registered_path",
            matched_paths=(normalised,),
        )

    descendants = sorted(p for p in registered if path_is_within(normalised, p))
    if descendants:
        # The candidate is INSIDE a registered working tree.
        return RegistrationResolution(
            requested=candidate or "",
            normalised=normalised,
            verdict=REGISTRATION_DESCENDANT,
            reason="inside_registered_worktree",
            matched_paths=tuple(descendants),
        )

    ancestors = sorted(p for p in registered if path_is_within(p, normalised))
    if ancestors:
        # The candidate is the CONTAINER of a registered working tree: a
        # sweep of the container destroys what the container holds.
        return RegistrationResolution(
            requested=candidate or "",
            normalised=normalised,
            verdict=REGISTRATION_ANCESTOR,
            reason="container_of_registered_worktree",
            matched_paths=tuple(ancestors),
        )

    return RegistrationResolution(
        requested=candidate or "",
        normalised=normalised,
        verdict=REGISTRATION_UNREGISTERED,
        reason="not_a_registered_worktree",
    )


def resolve_requested_candidates(
    requested: Sequence[str],
    registered_paths: Sequence[str],
    *,
    search_roots: Sequence[str] = (),
    path_exists: Callable[[str], bool] | None = None,
) -> tuple[RegistrationResolution, ...]:
    """Resolve REQUESTED NAMES/PATHS to exact paths — never to near matches.

    WHY: a briefing is a set of NAMES; the filesystem holds PATHS.  When a
    briefing names something that does not exist (``ensemble-src-wt-changelog``
    when the real trees carry a ``pbt-r1-`` infix), the honest answer is
    "ABSENT".  Substituting the nearest existing path is how
    ``ensemble-src-wt-pbt-relbump`` — a 402 MB tree on its own branch — gets
    swept up by a name-match (FIXTURE 5).

    A bare NAME is matched against the BASENES of the registered paths, and
    only an EXACT basename match resolves.  A prefix match is RECORDED in
    ``near_matches`` and NEVER substituted.  A name that matches more than
    one path is AMBIGUOUS and resolves to nothing.

    With ``search_roots``, a bare name is also looked up as
    ``<root>/<name>`` so that an existing-but-unregistered tree can be
    reported as ``NOT_REGISTERED`` instead of ``ABSENT``.
    """
    exists = path_exists if path_exists is not None else os.path.exists
    registered_norm: list[str] = []
    for path in registered_paths:
        norm = normalise_path(path)
        if norm:
            registered_norm.append(norm)

    results: list[RegistrationResolution] = []
    for raw in requested:
        normalised = normalise_path(raw)
        if normalised is None:
            results.append(
                RegistrationResolution(
                    requested=raw if isinstance(raw, str) else "",
                    normalised=None,
                    verdict=REGISTRATION_UNKNOWN,
                    reason="request_unparseable",
                )
            )
            continue

        if "/" in normalised:
            # A PATH request: exact registration, then existence.
            resolution = resolve_registration(normalised, registered_norm)
            if resolution.verdict == REGISTRATION_UNREGISTERED and not exists(normalised):
                results.append(
                    RegistrationResolution(
                        requested=raw,
                        normalised=normalised,
                        verdict=REGISTRATION_ABSENT,
                        reason="path_absent",
                    )
                )
            else:
                results.append(resolution)
            continue

        # A bare NAME request: EXACT basename match only.
        exact = sorted({p for p in registered_norm if os.path.basename(p) == normalised})
        if len(exact) == 1:
            results.append(
                RegistrationResolution(
                    requested=raw,
                    normalised=exact[0],
                    verdict=REGISTRATION_EXACT_REGISTERED,
                    reason="exact_basename_match",
                    matched_paths=tuple(exact),
                )
            )
            continue
        if len(exact) > 1:
            results.append(
                RegistrationResolution(
                    requested=raw,
                    normalised=None,
                    verdict=REGISTRATION_AMBIGUOUS,
                    reason="multiple_exact_matches",
                    matched_paths=tuple(exact),
                )
            )
            continue

        found_under_root: list[str] = []
        for root in search_roots:
            root_norm = normalise_path(root)
            if not root_norm:
                continue
            candidate_path = f"{root_norm}/{normalised}"
            if exists(candidate_path):
                found_under_root.append(candidate_path)
        if len(found_under_root) == 1:
            results.append(
                RegistrationResolution(
                    requested=raw,
                    normalised=found_under_root[0],
                    verdict=REGISTRATION_UNREGISTERED,
                    reason="exists_under_search_root",
                    matched_paths=tuple(found_under_root),
                )
            )
            continue
        if len(found_under_root) > 1:
            results.append(
                RegistrationResolution(
                    requested=raw,
                    normalised=None,
                    verdict=REGISTRATION_AMBIGUOUS,
                    reason="exists_under_multiple_roots",
                    matched_paths=tuple(found_under_root),
                )
            )
            continue

        near = sorted(
            {
                p
                for p in registered_norm
                if os.path.basename(p).startswith(normalised)
            }
        )
        results.append(
            RegistrationResolution(
                requested=raw,
                normalised=None,
                verdict=REGISTRATION_ABSENT,
                reason="no_exact_match",
                near_matches=tuple(near),
            )
        )
    return tuple(results)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — liveness (process table + artifact write times + progress file)
# ─────────────────────────────────────────────────────────────────────────────


def _process_matches(row: ProcessRow, markers: Sequence[str]) -> bool:
    if not markers:
        return False
    haystacks = (row.cmdline or "", row.cwd or "", row.exe or "")
    for marker in markers:
        if not marker:
            continue
        for hay in haystacks:
            if marker in hay:
                return True
    return False


def evaluate_recorded_pid(
    recorded_pid: int | None,
    process_table: ProcessTable,
    *,
    recorded_start_time: float | None = None,
) -> str:
    """Classify the run's RECORDED PID — corroboration only.

    WHY it is not a leg: FIXTURE 2.  A harness that spawns one process per
    shard moves to a NEW PID on every shard, so a recorded PID that has gone
    away says nothing about the run.  This helper exists so the receipt can
    SHOW the PID's state; the liveness verdict never rests on it.

    ``REUSED`` means the PID exists but its start time differs — a recycled
    PID is a DIFFERENT process, so the recorded identity is gone even though
    the number is alive.
    """
    if recorded_pid is None:
        return "ABSENT"
    for row in process_table.rows:
        if row.pid != recorded_pid:
            continue
        if recorded_start_time is not None and row.start_time is not None:
            if row.start_time != recorded_start_time:
                return "REUSED"
        return "ALIVE"
    return "DEAD"


def evaluate_liveness(evidence: LivenessEvidence) -> LivenessDecision:
    """Decide whether a run is ALIVE, DEAD, or UNKNOWN.

    THREE INDEPENDENT LEGS, and the run is DEAD only when ALL THREE agree:

    1. ``process_table`` — is any live process still the run?  (The run's
       identity is a MARKER, not a PID.)
    2. ``artifact_write_times`` — has the run touched its artifacts within
       the staleness window?  (A run that advanced to its next shard wrote
       something.)
    3. ``progress_file`` — does the run's own progress file show recent
       advancement?

    The combination rule is deliberately asymmetric: ANY leg that says ALIVE
    makes the run ALIVE, and ANY leg that cannot be evaluated makes the run
    UNKNOWN.  Only three agreeing DEAD legs make a run DEAD.  A run that is
    UNKNOWN is not reclaimable evidence — it is a refusal.
    """
    legs: dict[str, str] = {}
    reasons: list[str] = []
    matched: list[int] = []

    # ── leg 1: the process table ────────────────────────────────────────────
    table = evidence.process_table
    if not table.complete:
        legs["process_table"] = LIVENESS_UNKNOWN
        reasons.append(
            "process_table_visibility_partial:"
            f"{len(table.unreadable_cwd_pids)}_unreadable_cwd_links"
        )
    else:
        hits = [
            row.pid
            for row in table.rows
            if _process_matches(row, evidence.markers)
        ]
        if hits:
            legs["process_table"] = LIVENESS_ALIVE
            matched.extend(sorted(hits))
            reasons.append(f"process_table_matched:{','.join(str(p) for p in sorted(hits))}")
        else:
            legs["process_table"] = LIVENESS_DEAD
            reasons.append("process_table_no_matching_process")

    # ── leg 2: the artifact write times ────────────────────────────────────
    if not evidence.artifact_mtimes and not evidence.unreadable_artifacts:
        legs["artifact_write_times"] = LIVENESS_UNKNOWN
        reasons.append("artifact_write_times_no_artifacts")
    else:
        newest: float | None = None
        newest_path: str | None = None
        for path, mtime in evidence.artifact_mtimes.items():
            if newest is None or mtime > newest:
                newest = mtime
                newest_path = path
        if evidence.unreadable_artifacts:
            legs["artifact_write_times"] = LIVENESS_UNKNOWN
            reasons.append(
                "artifact_write_times_unreadable:"
                f"{len(evidence.unreadable_artifacts)}"
            )
        elif newest is None:
            legs["artifact_write_times"] = LIVENESS_UNKNOWN
            reasons.append("artifact_write_times_no_timestamp")
        elif (evidence.now - newest) <= evidence.stale_after_s:
            legs["artifact_write_times"] = LIVENESS_ALIVE
            reasons.append(f"artifact_write_times_fresh:{newest_path}")
        else:
            legs["artifact_write_times"] = LIVENESS_DEAD
            reasons.append(f"artifact_write_times_stale:{newest_path}")

    # ── leg 3: the run's own progress file ──────────────────────────────────
    progress = evidence.progress
    if not progress.present or not progress.readable or not progress.parsed:
        legs["progress_file"] = LIVENESS_UNKNOWN
        reasons.append(f"progress_file_unreadable:{progress.error or 'absent'}")
    else:
        stamp = progress.updated_at if progress.updated_at is not None else progress.mtime
        if stamp is None:
            legs["progress_file"] = LIVENESS_UNKNOWN
            reasons.append("progress_file_no_timestamp")
        elif (evidence.now - stamp) <= evidence.stale_after_s:
            legs["progress_file"] = LIVENESS_ALIVE
            reasons.append(f"progress_file_fresh:{progress.shard or 'unknown-shard'}")
        else:
            legs["progress_file"] = LIVENESS_DEAD
            reasons.append(f"progress_file_stale:{progress.shard or 'unknown-shard'}")

    verdicts = set(legs.values())
    if LIVENESS_ALIVE in verdicts:
        verdict = LIVENESS_ALIVE
    elif LIVENESS_UNKNOWN in verdicts:
        verdict = LIVENESS_UNKNOWN
    else:
        verdict = LIVENESS_DEAD
    return LivenessDecision(
        verdict=verdict,
        legs=legs,
        reasons=tuple(reasons),
        matched_pids=tuple(sorted(set(matched))),
    )


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — live-lane ownership
# ─────────────────────────────────────────────────────────────────────────────


def evaluate_lane_ownership(
    candidate: str | None,
    ownerships: Sequence[LaneOwnership],
    *,
    census_complete: bool = False,
    ownership_applies: bool = True,
) -> OwnershipDecision:
    """Decide whether a LIVE lane owns the candidate.

    WHY: FIXTURE 3.  Nine worktrees were clean, pushed and
    ``origin/latest..HEAD = 0`` — and were the working checkouts of a RUNNING
    commission.  Tree hygiene is not a warrant; a live lane's working
    checkouts are protected REGARDLESS of class match.  The reclaim skill
    says the same in its own words: the exclusions of RULE 3(c) include "any
    tree named in a live commission or carrying a ``wt.active.*``/
    ``wt.claim.*`` census row".

    ``census_complete`` says whether the ownership census read SUCCEEDED.
    It defaults to False because the dangerous reading is the silent one: an
    empty (or failed) census read is not proof that no lane claims the
    candidate, and the reclaim skill says so — "If the census read returns
    ``{}`` for your own partition, liveness + the 48h filter are the only
    real protection for other lanes' trees".  So an incomplete census yields
    UNKNOWN, which REFUSES; only a complete census may report NOT_OWNED.

    ``ownership_applies`` says whether the candidate's CLASS has a
    lane-ownership concept at all.  It defaults to True (the four original
    verdicts, unchanged).  When the caller sets it False — a system path no
    lane owns, e.g. the journald vacuum or a user cache — the verdict is
    ``OWNERSHIP_NOT_APPLICABLE``: the lookup is INAPPLICABLE, not unknown,
    so the ownership gate does NOT block and the class is explicitly CLEARED
    of the ownership question.

    THE ORDER OF THE VERDICTS (the one thing a reader must not get wrong):

    1. a LIVE lane claim wins over EVERYTHING — "the owner's lifecycle is
       the tap": an owner lane's live worktrees stay protected regardless of
       class match, so NOT_APPLICABLE can never override a live claim;
    2. ``ownership_applies=False`` yields NOT_APPLICABLE — permissive, never
       a refusal;
    3. an owner whose state cannot be established is UNKNOWN, and UNKNOWN
       refuses — a lane we cannot see is a lane we must not sweep;
    4. a CLOSED lane releases the tree, but only when the census read
       SUCCEEDED (an incomplete read may simply not carry the row of ANOTHER
       live lane that owns the same path);
    5. a complete census with no claim is NOT_OWNED.

    An owner whose state cannot be established is UNKNOWN, and UNKNOWN
    refuses — a lane we cannot see is a lane we must not sweep.
    """
    normalised = normalise_path(candidate)
    if normalised is None:
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            reason="candidate_unparseable",
        )

    matched_lane: str | None = None
    matched_paths: tuple[str, ...] = ()
    unknown_lane: str | None = None
    state = OWNERSHIP_NOT_OWNED
    for ownership in ownerships:
        hits = sorted(
            {
                p
                for p in ownership.worktree_paths
                if path_is_within(normalised, p) or path_is_within(p, normalised)
            }
        )
        if not hits:
            continue
        if ownership.owner_state == LIVENESS_ALIVE:
            # (1) A LIVE lane claim wins over everything, including a
            # not-applicable declaration.
            return OwnershipDecision(
                verdict=OWNERSHIP_LIVE_LANE,
                lane_id=ownership.lane_id,
                reason=f"live_lane_owns_candidate:{ownership.source}",
                matched_paths=tuple(hits),
            )
        if ownership.owner_state == LIVENESS_UNKNOWN:
            state = OWNERSHIP_UNKNOWN
            unknown_lane = ownership.lane_id
            if matched_lane is None:
                matched_lane = ownership.lane_id
                matched_paths = tuple(hits)
        elif matched_lane is None:
            matched_lane = ownership.lane_id
            matched_paths = tuple(hits)

    if not ownership_applies:
        # (2) The class has no lane-ownership concept: the lookup is
        # inapplicable, so the ownership gate does not block.  This is NOT
        # "unknown" (which refuses) and NOT "not owned" (a positive reading
        # of a completed census).
        return OwnershipDecision(
            verdict=OWNERSHIP_NOT_APPLICABLE,
            reason="class_has_no_lane_ownership_concept",
            matched_paths=matched_paths,
        )
    if state == OWNERSHIP_UNKNOWN:
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            lane_id=unknown_lane or matched_lane,
            reason="lane_ownership_unknown",
            matched_paths=matched_paths,
        )
    if matched_lane is not None:
        # A CLOSED lane released the tree — but only a COMPLETE census can
        # say that: an incomplete census may simply not carry the row of
        # the live lane that also owns this path.
        if not census_complete:
            return OwnershipDecision(
                verdict=OWNERSHIP_UNKNOWN,
                lane_id=matched_lane,
                reason="census_read_incomplete",
                matched_paths=matched_paths,
            )
        return OwnershipDecision(
            verdict=OWNERSHIP_DEAD_LANE,
            lane_id=matched_lane,
            reason="lane_closed",
            matched_paths=matched_paths,
        )
    if not census_complete:
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            reason="census_read_incomplete",
        )
    return OwnershipDecision(
        verdict=OWNERSHIP_NOT_OWNED,
        reason="no_lane_claims_candidate",
    )


def ownership_not_applicable(
    reason: str = "class_has_no_lane_ownership_concept",
) -> OwnershipDecision:
    """Build the canonical ``OWNERSHIP_NOT_APPLICABLE`` verdict.

    WHY this exists: the CLASS TABLE knows which classes have no
    lane-ownership concept (the journald vacuum, a user cache) — the
    ownership predicate cannot infer it, so the CALLER declares it.  This
    function is the canonical CONSTRUCTION, so a caller never hand-writes
    the verdict string and never invents a sixth one.

    The caller may equally call
    ``evaluate_lane_ownership(candidate, ownerships, ownership_applies=False)``,
    which produces the same verdict after the live-lane veto.
    """
    return OwnershipDecision(verdict=OWNERSHIP_NOT_APPLICABLE, reason=reason)


def census_skipped_rows(rows: Mapping[str, Mapping[str, object]]) -> int:
    """Count the census rows that could NOT be parsed into an ownership.

    A non-empty census is NOT automatically a complete read: a row that is
    not a mapping, or that carries no usable ``path``, cannot be evaluated —
    and a row we cannot evaluate may be the very claim that owns the
    candidate.  Counting them is what makes the completeness answer honest
    (W4, 2026-12-15): a garbage/truncated census must not read "complete".
    """
    skipped = 0
    for _key, row in (rows or {}).items():
        if not isinstance(row, Mapping):
            skipped += 1
            continue
        path = row.get("path")
        if not isinstance(path, str) or not path.strip():
            skipped += 1
    return skipped


def census_read_is_complete(rows: Mapping[str, Mapping[str, object]]) -> bool:
    """True when the ownership census read returned something AND every row
    parsed.

    WHY: a census read that returned NOTHING is not proof that nothing is
    claimed — it is the documented failure shape (a partition the reader
    cannot see reads as ``{}``).  The same is true of a NON-EMPTY read whose
    rows cannot be parsed: the unparseable row may be the claim that owns
    the candidate, so a garbage row is an INCOMPLETE read, not a permissive
    one.  The house rule is to SAY SO in the report (and refuse) rather than
    imply the census covered the lanes it did not.
    """
    if not rows:
        return False
    return census_skipped_rows(rows) == 0


def lane_ownerships_from_kv_rows(rows: Mapping[str, Mapping[str, object]]) -> tuple[LaneOwnership, ...]:
    """Turn ``wt.active.*`` / ``wt.claim.*`` census rows into ownership records.

    WHY: the house census is the visible record of which lane owns which
    working checkout.  A row whose ``state`` is ``active`` is a LIVE claim —
    the lane owns the path right now, whatever the tree's hygiene says.

    The row's ``path`` is matched EXACTLY (component-wise) against the
    candidate; a row that names a directory owns what is under it too.
    """
    ownerships: list[LaneOwnership] = []
    for key, row in sorted(rows.items()):
        if not isinstance(row, Mapping):
            continue
        path = row.get("path")
        if not isinstance(path, str) or not path:
            continue
        state = str(row.get("state", "")).strip().lower()
        if state in {"active", "claimed", "running", "open"}:
            owner_state = LIVENESS_ALIVE
        elif state in {"closed", "released", "done", "retired", "merged"}:
            owner_state = LIVENESS_DEAD
        else:
            owner_state = LIVENESS_UNKNOWN
        lane_id = str(row.get("slug") or row.get("task") or key)
        ownerships.append(
            LaneOwnership(
                lane_id=lane_id,
                worktree_paths=(path,),
                owner_state=owner_state,
                owner_pid=None,
                source=f"kv_census:{key}",
            )
        )
    return tuple(ownerships)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — the per-tree unpushed-commit count
# ─────────────────────────────────────────────────────────────────────────────


def evaluate_unpushed_commits(evidence: UnpushedEvidence) -> UnpushedDecision:
    """Decide the per-tree unpushed-commit verdict.

    WHY: FIXTURE 4.  ``git log --branches --not --remotes`` is a REPO-GLOBAL
    query.  Nine worktrees that share ONE object store and ONE ref namespace
    therefore return the SAME "173 unpushed" in EVERY tree — it is an
    artifact of the shared ref namespace, not a fact about any candidate.  For
    a worktree the per-tree truth is ``origin/latest..HEAD``.

    The rule this function enforces: the verdict is ALWAYS derived from the
    per-tree count.  A repo-global count is recorded and REJECTED when it
    disagrees — in either direction, because the dangerous direction (a
    global count of 0 while the tree holds unpushed commits) is exactly the
    one that authorises a removal.
    """
    if evidence.per_tree_count is None:
        return UnpushedDecision(
            verdict=UNPUSHED_UNKNOWN,
            unpushed_commits=None,
            source="per_tree",
            global_count=evidence.repo_global_count,
            global_count_rejected=evidence.repo_global_count is not None,
            reason="per_tree_count_unavailable",
        )

    per_tree = int(evidence.per_tree_count)
    global_count = evidence.repo_global_count
    rejected = global_count is not None and int(global_count) != per_tree
    verdict = UNPUSHED_PRESENT if per_tree > 0 else UNPUSHED_NONE
    reason = "per_tree_count"
    if rejected:
        reason = (
            f"per_tree_count_used;repo_global_count_rejected:"
            f"{int(global_count)}!={per_tree}"
        )
    return UnpushedDecision(
        verdict=verdict,
        unpushed_commits=per_tree,
        source="per_tree",
        global_count=global_count,
        global_count_rejected=rejected,
        reason=reason,
    )


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4b — the D4 reachability class (content exists nowhere else)
# ─────────────────────────────────────────────────────────────────────────────


def evaluate_d4_reachability(evidence: D4Evidence) -> D4Decision:
    """Decide the D4 verdict: does the candidate's content exist elsewhere?

    WHY a leg of its own: D4 and UNPUSHED are DIFFERENT classes.  Unpushed
    is relative to ONE upstream (``origin/latest``); D4 is relative to EVERY
    ref — every local branch, every tag, every remote-tracking ref.  A head
    that sits on an unpushed LOCAL branch is unpushed AND D4-clear; a head
    that no ref reaches is BOTH.  While the class lived only in the
    executor, this core could not NAME it and could not CENSUS it: the
    refusal read ``unpushed:N_commits`` for a candidate whose real problem
    was "its content exists nowhere else".

    THE EVIDENCE IS AN INPUT.  This core never runs git and never shells
    out — the caller answers the reachability question and hands the
    answer over.  That keeps the purity contract intact (the AST pin: no
    ``subprocess``, no ``shutil``, no removal API) and keeps the decision
    testable without a repository.

    FAIL CLOSED: no evidence at all is UNKNOWN, and UNKNOWN refuses.  A leg
    that cannot be evaluated is never a clearance, and two forms of the
    evidence that DISAGREE are UNKNOWN rather than a guess.
    """
    boolean = evidence.content_exists_elsewhere
    count = evidence.uncovered_commits

    if boolean is None and count is None:
        return D4Decision(
            verdict=D4_UNKNOWN,
            content_exists_elsewhere=None,
            uncovered_commits=None,
            reason="reachability_unavailable",
        )

    if count is not None:
        count = int(count)
        derived = count == 0
        if boolean is None:
            boolean = derived
        elif derived != boolean:
            # Two forms of the SAME answer that disagree: the evidence is
            # not trustworthy, and an untrustworthy answer is UNKNOWN.
            return D4Decision(
                verdict=D4_UNKNOWN,
                content_exists_elsewhere=boolean,
                uncovered_commits=count,
                reason="reachability_evidence_contradiction",
            )

    exists = bool(boolean)
    verdict = D4_ELSEWHERE if exists else D4_NOWHERE_ELSE
    reason = "content_exists_elsewhere" if exists else "content_exists_nowhere_else"
    if count is not None:
        reason = f"{reason};uncovered_commits={count}"
    return D4Decision(
        verdict=verdict,
        content_exists_elsewhere=exists,
        uncovered_commits=count,
        reason=reason,
    )


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — the byte-vs-percentage selection
# ─────────────────────────────────────────────────────────────────────────────


def compute_ceiling_budget(
    *,
    total_bytes: int,
    used_bytes: int,
    ceiling_pct: float,
) -> CeilingBudget:
    """Derive the byte budget from a volume's numbers.

    WHY: the percentage is a CEILING — how much of the volume this run is
    allowed to touch — while the ACTION selects on BYTES.  The reclaim
    denominator is the TRUE ratio ``used / (used + available)``; ``df``'s
    Use% is ceiling arithmetic and is a DIFFERENT NUMBER (the 2026-12-03 run
    moved Use% 95->91 while the true ratio moved 94.46%->90.17%).  Neither
    percentage is ever quoted as the other.
    """
    total = max(0, int(total_bytes))
    used = max(0, int(used_bytes))
    available = max(0, total - used)
    pct = float(ceiling_pct)
    ceiling_bytes = int(total * pct / 100.0)
    denominator = used + available
    true_ratio = (used / denominator) if denominator > 0 else 0.0
    displayed = ((used / total) * 100.0) if total > 0 else 0.0
    return CeilingBudget(
        total_bytes=total,
        used_bytes=used,
        available_bytes=available,
        ceiling_pct=pct,
        ceiling_bytes=ceiling_bytes,
        true_used_ratio=true_ratio,
        displayed_use_pct=displayed,
    )


def select_by_bytes(
    candidates: Sequence[CandidateSize],
    *,
    byte_target_bytes: int | None = None,
    ceiling_bytes: int | None = None,
) -> SelectionPlan:
    """Select candidates ON BYTES, bounded by the percentage CEILING.

    WHY: the action selects on BYTES — a percentage is not a size and cannot
    order candidates.  The percentage enters only as a CEILING on the total
    selected: the sum of the selected candidates' bytes may never exceed it.

    Only candidates the decision core marked ``eligible`` may be selected —
    a size never authorises anything by itself.

    The order is largest-first, so the budget frees the most bytes per
    candidate removed.  A candidate that does not fit under the remaining
    ceiling is SKIPPED (never partially selected) and the selection
    continues with the next smaller one.
    """
    eligible = [c for c in candidates if c.eligible]
    ineligible = [c for c in candidates if not c.eligible]

    ordered = sorted(eligible, key=lambda c: (-c.bytes, c.path))
    selected: list[CandidateSize] = []
    skipped: list[tuple[CandidateSize, str]] = []
    selected_bytes = 0
    ceiling_reached = False

    for candidate in ordered:
        if byte_target_bytes is not None and selected_bytes >= byte_target_bytes:
            skipped.append((candidate, "target_already_met"))
            continue
        if ceiling_bytes is not None:
            if selected_bytes + candidate.bytes > ceiling_bytes:
                skipped.append((candidate, "would_exceed_ceiling"))
                ceiling_reached = True
                continue
        selected.append(candidate)
        selected_bytes += candidate.bytes

    for candidate in ineligible:
        skipped.append((candidate, candidate.note or "not_eligible"))

    remaining = 0
    if byte_target_bytes is not None:
        remaining = max(0, byte_target_bytes - selected_bytes)

    return SelectionPlan(
        selected=tuple(selected),
        selected_bytes=selected_bytes,
        skipped=tuple(skipped),
        target_bytes=byte_target_bytes,
        ceiling_bytes=ceiling_bytes,
        remaining_target_bytes=remaining,
        ceiling_reached=ceiling_reached,
        target_reached=(
            byte_target_bytes is not None and selected_bytes >= byte_target_bytes
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# The assembly — the decision procedure
# ─────────────────────────────────────────────────────────────────────────────


def decide_reclaim_eligibility(
    candidate: str,
    *,
    registration: RegistrationResolution,
    liveness: LivenessDecision | None = None,
    ownership: OwnershipDecision | None = None,
    unpushed: UnpushedDecision | None = None,
    d4: D4Decision | None = None,
    clean: bool | None = None,
    protected: bool = False,
) -> ReclaimDecision:
    """Assemble the per-candidate reclaim verdict.

    WHY the assembly is separate: each leg is a measurement with its own
    failure modes, and the ORDER of the gates is what keeps a measurement
    error from reading as a clearance.  The registration gate comes first
    (the fence's verdict is a veto, not a licence), and an UNKNOWN on ANY
    later gate refuses the candidate.

    The result is a plain ``reclaimable`` bool plus the reasons.  A refusal
    always carries its reason, and an UNKNOWN leg is reported SEPARATELY
    from a positive refusal — "we could not tell" must never be readable as
    "it is fine".

    The ownership leg has three shapes: a LIVE lane REFUSES, an UNKNOWN
    ownership refuses, and ``OWNERSHIP_NOT_APPLICABLE`` (the class has no
    lane-ownership concept) does NOT block — it is permissive, and it is not
    "unknown".  It clears the ownership gate ONLY: every other gate still
    applies, unchanged.

    The D4 leg is the content-exists-nowhere-else protect class, and it
    FAILS CLOSED: no D4 decision at all is UNKNOWN (and UNKNOWN refuses),
    so the class cannot be switched off by omitting the leg.  Its refusal
    carries its OWN named reason (:data:`D4_REFUSAL_REASON`), which is
    deliberately distinct from the unpushed reason — the two are different
    classes and a census must be able to tell them apart.
    """
    blockers: list[str] = []
    unknowns: list[str] = []
    notes: list[str] = []

    if registration.verdict == REGISTRATION_UNKNOWN:
        unknowns.append(f"registration:{registration.reason}")
    elif registration.verdict != REGISTRATION_UNREGISTERED:
        blockers.append(f"registration:{registration.verdict}:{registration.reason}")

    if protected:
        blockers.append("protected:path_is_in_the_protected_set")

    if liveness is None:
        unknowns.append("liveness:not_evaluated")
    elif liveness.verdict == LIVENESS_ALIVE:
        blockers.append("liveness:alive")
    elif liveness.verdict == LIVENESS_UNKNOWN:
        unknowns.append("liveness:unknown")
        notes.extend(liveness.reasons)
    else:
        notes.append("liveness:dead")

    if ownership is None:
        unknowns.append("ownership:not_evaluated")
    elif ownership.verdict == OWNERSHIP_LIVE_LANE:
        blockers.append(
            f"ownership:{OWNERSHIP_LIVE_LANE}:{ownership.lane_id or 'unknown-lane'}"
        )
    elif ownership.verdict == OWNERSHIP_UNKNOWN:
        unknowns.append("ownership:unknown")
    elif ownership.verdict == OWNERSHIP_NOT_APPLICABLE:
        # The class has no lane-ownership concept: the ownership gate does
        # NOT block.  This is permissive, never a refusal — and it is NOT
        # "unknown", which refuses.
        notes.append(f"ownership:{OWNERSHIP_NOT_APPLICABLE}:{ownership.reason}")
    elif ownership.verdict == OWNERSHIP_DEAD_LANE:
        notes.append(f"ownership:dead_lane:{ownership.lane_id or 'unknown-lane'}")

    if unpushed is None:
        unknowns.append("unpushed:not_evaluated")
    elif unpushed.verdict == UNPUSHED_PRESENT:
        blockers.append(f"unpushed:{unpushed.unpushed_commits}_commits")
    elif unpushed.verdict == UNPUSHED_UNKNOWN:
        unknowns.append("unpushed:unknown")
    else:
        notes.append("unpushed:none")

    # THE D4 LEG — the protect class: content that exists NOWHERE ELSE.
    # It FAILS CLOSED: an unevaluated leg is UNKNOWN, and UNKNOWN refuses.
    if d4 is None:
        unknowns.append("d4:not_evaluated")
    elif d4.verdict == D4_NOWHERE_ELSE:
        blockers.append(D4_REFUSAL_REASON)
    elif d4.verdict == D4_ELSEWHERE:
        notes.append("d4:content_exists_elsewhere")
    else:
        # D4_UNKNOWN — and any verdict this module does not recognise.
        # An unrecognised verdict is never a clearance.
        unknowns.append("d4:unknown")

    if clean is None:
        unknowns.append("cleanliness:not_evaluated")
    elif not clean:
        blockers.append("cleanliness:dirty")

    reclaimable = not blockers and not unknowns
    if blockers:
        verdict = REFUSED
    elif unknowns:
        verdict = REFUSED_UNKNOWN
    else:
        verdict = RECLAIMABLE
    return ReclaimDecision(
        candidate=candidate,
        reclaimable=reclaimable,
        verdict=verdict,
        blockers=tuple(blockers),
        unknowns=tuple(unknowns),
        notes=tuple(notes),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Collectors — READ-ONLY, and injectable so the decisions stay pure
# ─────────────────────────────────────────────────────────────────────────────


def read_process_table(
    proc_root: str = "/proc",
    *,
    exclude_pids: Sequence[int] = (),
) -> ProcessTable:
    """Read the PROCESS TABLE.

    WHY the visibility field exists: the reclaim skill measured that 224 of
    283 ``/proc/*/cwd`` links were UNREADABLE to the ``nea`` user (root-owned
    processes).  A nea-space probe therefore CANNOT rule out a root-owned
    process parked in a tree, so a table with unreadable links is
    ``partial`` and may never produce a "dead" verdict.

    ``exclude_pids`` is the scanner's own pid and children: the ``git -C``
    cwd trap — a scan that runs alongside a ``git -C`` on the same tree sees
    the scan's own child sitting in the tree and reports the tree as LIVE.
    """
    rows: list[ProcessRow] = []
    unreadable_cwd: list[int] = []
    unreadable_cmdline: list[int] = []
    excluded = set(exclude_pids)
    try:
        entries = sorted(os.listdir(proc_root))
    except OSError:
        return ProcessTable(rows=(), visibility="partial", unreadable_cwd_pids=())

    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid in excluded:
            continue
        pid_dir = os.path.join(proc_root, entry)
        cmdline = ""
        cmdline_path = os.path.join(pid_dir, "cmdline")
        try:
            with open(cmdline_path, "rb") as handle:
                raw = handle.read()
            cmdline = " ".join(
                part.decode("utf-8", "replace")
                for part in raw.split(b"\x00")
                if part
            )
        except FileNotFoundError:
            continue  # the process exited between the listing and the read
        except PermissionError:
            unreadable_cmdline.append(pid)
            continue
        except OSError:
            unreadable_cmdline.append(pid)
            continue

        cwd: str | None = None
        exe: str | None = None
        for name in ("cwd", "exe"):
            link = os.path.join(pid_dir, name)
            try:
                target = os.readlink(link)
            except FileNotFoundError:
                target = None
            except PermissionError:
                unreadable_cwd.append(pid)
                target = None
            except OSError:
                unreadable_cwd.append(pid)
                target = None
            if name == "cwd":
                cwd = target
            else:
                exe = target

        start_time = _read_process_start_time(pid_dir)
        rows.append(
            ProcessRow(
                pid=pid,
                cmdline=cmdline,
                cwd=cwd,
                exe=exe,
                start_time=start_time,
            )
        )

    visibility = "full" if not unreadable_cwd and not unreadable_cmdline else "partial"
    return ProcessTable(
        rows=tuple(rows),
        visibility=visibility,
        unreadable_cwd_pids=tuple(sorted(set(unreadable_cwd))),
        unreadable_cmdline_pids=tuple(sorted(set(unreadable_cmdline))),
    )


def _read_process_start_time(pid_dir: str) -> float | None:
    """Read the kernel start-time tick counter from ``/proc/<pid>/stat``.

    Field 22 is the start time, counted in clock ticks since boot.  It makes
    a PID an IDENTITY: a recycled PID has a different start time.
    """
    try:
        with open(os.path.join(pid_dir, "stat"), "rb") as handle:
            raw = handle.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return None
    close = raw.rfind(")")
    if close == -1:
        return None
    fields = raw[close + 2 :].split()
    # fields[0] is state (field 3); starttime is field 22 -> index 19 here.
    if len(fields) < 20:
        return None
    try:
        return float(fields[19])
    except ValueError:
        return None


def parse_progress_file(path: str | None) -> ProgressState:
    """Parse the run's own PROGRESS FILE.

    WHY: FIXTURE 2's second witness.  The harness that spawns one process per
    shard records where it is; when it advances to the next shard under a
    NEW pid, the progress file is what proves the run moved on.

    The format is a JSON object; ``run_id``, ``shard``, ``completed_shards``
    and ``updated_at`` are read.  ``updated_at`` accepts an ISO-8601 stamp
    or an epoch number.  An unreadable or unparseable file is UNKNOWN, never
    "the run is over".
    """
    if not path:
        return ProgressState(present=False, readable=False, parsed=False, error="no_progress_file")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return ProgressState(present=False, readable=False, parsed=False, error="progress_file_absent")
    except OSError as exc:
        return ProgressState(present=False, readable=True, parsed=False, error=f"progress_file_unreadable:{exc.errno}")

    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        mtime = None

    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return ProgressState(
            present=True,
            readable=True,
            parsed=False,
            mtime=mtime,
            error="progress_file_unparseable",
        )
    if not isinstance(payload, Mapping):
        return ProgressState(
            present=True,
            readable=True,
            parsed=False,
            mtime=mtime,
            error="progress_file_not_an_object",
        )

    run_id = payload.get("run_id")
    shard = payload.get("shard")
    completed = payload.get("completed_shards") or payload.get("completed") or ()
    if isinstance(completed, str):
        completed = (completed,)
    updated_at = _parse_timestamp(payload.get("updated_at"))
    return ProgressState(
        present=True,
        readable=True,
        parsed=True,
        run_id=str(run_id) if isinstance(run_id, str) else None,
        shard=str(shard) if isinstance(shard, str) else None,
        completed=tuple(str(item) for item in completed),
        updated_at=updated_at,
        mtime=mtime,
        error=None,
    )


def _parse_timestamp(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            pass
        iso = text.replace("Z", "+00:00")
        try:
            from datetime import datetime

            return datetime.fromisoformat(iso).timestamp()
        except ValueError:
            return None
    return None


def collect_liveness_evidence(
    *,
    run_id: str,
    recorded_pid: int | None = None,
    markers: Sequence[str] = (),
    artifact_paths: Sequence[str] = (),
    progress_file: str | None = None,
    now: float | None = None,
    stale_after_s: float = DEFAULT_STALE_AFTER_S,
    process_table: ProcessTable | None = None,
    proc_root: str = "/proc",
    exclude_pids: Sequence[int] = (),
) -> LivenessEvidence:
    """Collect the three liveness legs' evidence (READ-ONLY).

    The artifact write times are the artifacts' OWN mtimes.  The caller
    supplies the paths deliberately: a ROOT's own mtime is CLOBBERED (a
    checkout re-stamps its root), so the activity measurement must be the
    maximum DESCENDANT mtime — see :func:`max_descendant_mtime`.
    """
    import time as _time

    stamp = _time.time() if now is None else float(now)
    effective_markers = tuple(markers) if markers else ((run_id,) if run_id else ())

    table = process_table
    if table is None:
        table = read_process_table(proc_root, exclude_pids=exclude_pids)

    artifact_mtimes: dict[str, float] = {}
    unreadable: list[str] = []
    for path in artifact_paths:
        try:
            info = os.stat(path)
        except OSError:
            unreadable.append(path)
            continue
        artifact_mtimes[path] = info.st_mtime

    recorded_start: float | None = None
    if recorded_pid is not None:
        for row in table.rows:
            if row.pid == recorded_pid:
                recorded_start = row.start_time
                break

    return LivenessEvidence(
        run_id=run_id,
        recorded_pid=recorded_pid,
        recorded_pid_start_time=recorded_start,
        markers=effective_markers,
        process_table=table,
        artifact_mtimes=artifact_mtimes,
        unreadable_artifacts=tuple(unreadable),
        progress=parse_progress_file(progress_file),
        now=stamp,
        stale_after_s=stale_after_s,
    )


def max_descendant_mtime(root: str) -> tuple[float | None, str | None]:
    """Return ``(newest_descendant_mtime, path)`` under ``root``.

    WHY: root mtimes are CLOBBERED.  A checkout re-stamps its own root on
    almost any operation, so "the root's mtime" is not an activity measure;
    the newest DESCENDANT's mtime is.  ``(None, None)`` means the walk found
    nothing readable — the caller must treat that as UNKNOWN, never as
    "cold".
    """
    newest: float | None = None
    newest_path: str | None = None
    try:
        walker = os.walk(root, onerror=lambda exc: None)
        for dirpath, _dirnames, filenames in walker:
            for name in filenames:
                path = os.path.join(dirpath, name)
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                if newest is None or info.st_mtime > newest:
                    newest = info.st_mtime
                    newest_path = path
    except OSError:
        return None, None
    return newest, newest_path


# ─────────────────────────────────────────────────────────────────────────────
# The census — a manifest is a VOCABULARY
# ─────────────────────────────────────────────────────────────────────────────


def read_manifest_table(path: str) -> ManifestTable:
    """Read a TSV manifest HEADER-FIRST.

    WHY: a manifest is a VOCABULARY, not a column list.  The header row
    decides what a column MEANS; the reader locates ``status`` BY NAME (it
    is column 27 in the 2026-12-04 manifest — hard-coding an index is how a
    vocabulary silently changes meaning under you).

    A row whose field count differs from the header's is recorded as
    MALFORMED rather than dropped: a silently dropped row is a silently
    shrunk byte sum.

    A CR at the end of a line is recorded (``cr_contaminated``) and stripped:
    a CR-contaminated cell is the shape that hides a path from a reader.
    """
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        raw = handle.read()

    lines = raw.split("\n")
    if not lines:
        return ManifestTable()

    header_line = lines[0]
    cr_contaminated = header_line.endswith("\r")
    if cr_contaminated:
        header_line = header_line[:-1]
    header = tuple(cell.strip() for cell in header_line.split("\t"))
    column_index = {
        name.lower(): idx for idx, name in enumerate(header) if name
    }

    rows: list[tuple[str, ...]] = []
    malformed: list[int] = []
    for number, line in enumerate(lines[1:], start=2):
        if not line:
            continue
        if line.endswith("\r"):
            cr_contaminated = True
            line = line[:-1]
        if not line.strip():
            continue
        cells = tuple(line.split("\t"))
        if len(cells) != len(header):
            malformed.append(number)
            continue
        rows.append(cells)

    return ManifestTable(
        header=header,
        rows=tuple(rows),
        column_index=column_index,
        malformed_rows=tuple(malformed),
        cr_contaminated=cr_contaminated,
    )


def summarise_census(
    table: ManifestTable,
    *,
    path_column: str = "path",
    bytes_column: str = "bytes_apparent",
) -> CensusSummary:
    """Sum a census by path, counting each path ONCE.

    WHY: every path appears TWICE in a sweep manifest (once ``planned``,
    once ``removed``), so an unfiltered byte-sum DOUBLE-COUNTS.  This
    summary reports the de-duplicated total AND the unfiltered total it
    avoided, so the receipt can show the difference rather than assert it.
    """
    path_idx = table.column_index.get(path_column.lower())
    bytes_idx = table.column_index.get(bytes_column.lower())
    if path_idx is None or bytes_idx is None:
        return CensusSummary()

    per_path: dict[str, int] = {}
    unfiltered = 0
    for row in table.rows:
        if path_idx >= len(row) or bytes_idx >= len(row):
            continue
        path = row[path_idx]
        try:
            size = int(row[bytes_idx] or 0)
        except ValueError:
            continue
        unfiltered += size
        # Keep the FIRST row per path: that is the pre-removal row, and it
        # carries the measurement with its OWN timestamp.  The second row
        # (the removal pass) repeats the path — summing both double-counts.
        if path not in per_path:
            per_path[path] = size

    return CensusSummary(
        unique_paths=len(per_path),
        duplicate_paths=max(0, len(table.rows) - len(per_path)),
        deduped_sum_bytes=sum(per_path.values()),
        unfiltered_sum_bytes=unfiltered,
        path_bytes=per_path,
    )


def manifest_vocabulary_ok(table: ManifestTable) -> bool:
    """True when the table carries the columns a sweep manifest must have.

    WHY: a manifest is a VOCABULARY.  ``path`` says WHICH path a row is
    about and ``status`` says WHAT HAPPENED to it; a file whose header lacks
    either is not a sweep manifest, and reading it as one is how a reader
    ends up summing rows that mean something else.  The columns are located
    BY NAME — ``status`` is column 27 in the 2026-12-04 manifest, but the
    index is read from the header, never hard-coded.
    """
    return "path" in table.column_index and table.status_index is not None
