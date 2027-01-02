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

THE UID-SCOPED OCCUPANCY LEG
-----------------------------
The holder census is the leg that answers "is a LIVE PROCESS standing in a
tree that is about to be removed?".  It used to be a cwd-only, uid-UNSCOPED
read, and that shape had two holes:

  * it could not see an interpreter running FROM the tree, a file handle
    opened inside it, or a mapped file under it (ENSEMBLE-49: the exe leg
    misses tree-local interpreters, so exe-leg silence is NOT unoccupied);
  * the host's PERMANENT partial census (root-owned /proc entries are
    unreadable to an unprivileged run) degraded to "unknown" WITHOUT
    refusing — so a tree could be removed behind a blind holder scan.

The leg is now OWNER-UID-SCOPED and FAILS CLOSED:

  * the SCOPE is the tree OWNER's uid.  A process running as another uid
    cannot hold a nea-owned checkout, so it is OUT OF SCOPE BY CONSTRUCTION
    — and that is exactly what makes a COMPLETE scan possible on this
    host: the root-owned blind spot is no longer inside the scope at all;
  * the LEGS are ``cwd`` + ``exe`` + EVERY ``/proc/<pid>/fd/*`` link + the
    ``maps`` file + the ``cmdline`` (absolute-path tokens only);
  * an UNREADABLE leg is UNKNOWN, and UNKNOWN REFUSES.  "We could not
    tell" is never "it is fine", and a tree is never removed behind an
    incomplete scan;
  * the scanner's OWN process tree (self, direct children, ancestors) is
    excluded, so the scan cannot hold itself.

THE PRIVILEGED LSOF COMPLETENESS LEVER (M6 ADDENDUM, 2026-12-17)
----------------------------------------------------------------
The uid-scoped /proc leg made the census COMPLETE for the tree OWNER's uid
(other-uid processes are out of scope by construction, and the cgroup ruling
classifies the unreadable non-dumpable pids inside that scope).  It is still
UID-SCOPED, and uid-scoping is a SCOPE ruling, not a completeness proof for
the whole process table: a ROOT-owned or otherwise foreign-uid process is
excluded from the census BY CONSTRUCTION, not because it was SEEN.

The privileged lsof leg closes that last hole.  It is ALL-UID (it runs under
``sudo -n lsof``, which this host grants passwordless) and it covers TWO
dimensions:

  * ``cwd``  — ``sudo -n lsof -a -d cwd -Fpn`` (measured: rc=0, ~281 pid
    lines, ~0.2 s — the cwd dimension complete for EVERY uid);
  * open files — ONE GLOBAL ``sudo -n lsof -Fpn``, parsed in Python
    (measured: rc=0, ~538 pids / ~23.5k name fields in ~0.9 s — the
    open-files dimension complete for EVERY uid).

``+D <dir>`` IS FORBIDDEN — NEVER USE IT: it re-walks the whole directory
tree per process and TIMED OUT at 90 s on this host.  The global capture is
parsed in Python instead and filtered against the tree with the same
``path_is_within`` containment helper the /proc leg uses.

THE LSOF EXIT-CODE GOTCHA (the capture is captured with stdout and stderr
SEPARATELY, and the classification reads BOTH):

  * rc 0 with EMPTY stderr  -> COMPLETE;
  * rc 1 with EMPTY stderr  -> COMPLETE (lsof's "no open files" exit —
    complete AND holder-free);
  * rc 1 WITH stderr content (``lsof: WARNING: can't stat(...)``) -> ERROR:
    the capture is a PARTIAL result, and a partial result is never a
    clearance;
  * rc >= 2, a timeout (124 / ``TimeoutExpired``), or a refused probe
    -> ERROR.

"exits 0 => complete" is WRONG as a standalone signal — which is exactly why
stdout and stderr are captured separately and disambiguated here.

THE MERGE IS STRICT (``merge_occupancy_legs``): the lsof leg is PRIMARY and
the uid-scoped /proc leg is the FALLBACK, and BOTH DECIDE (when the lsof leg
participates):

  * HELD if EITHER leg finds a holder (the holder pids are unioned);
  * UNKNOWN if EITHER leg is unknown (an lsof capture error never reads as
    "no holder", and an lsof success never masks a /proc leg error — and
    vice versa);
  * NOT_HELD (the only verdict the per-removal gate may act on) ONLY when
    BOTH legs are COMPLETE and holder-free.

A leg that cannot run at all (sudo refused, spawn failure, timeout) is an
ERROR => UNKNOWN => the census refuses: THE UNKNOWN RULE of this module ("a
leg that cannot be evaluated NEVER returns a bare False") governs the lsof
leg exactly as it governs every other leg.  The /proc scan ALWAYS runs — it
is the fallback evidence and the OWNER-UID authority — so a host without the
privileged lever still gets every HELD refusal named; it simply cannot reach
a NOT_HELD census (retire=0, loudly), which is the fail-closed direction and
the reason the lever exists.

DIMENSION AUTHORITY, STATED PRECISELY: when the lsof leg is COMPLETE, the
ALL-UID dimension — including the root-owned and non-dumpable processes the
unprivileged /proc leg cannot read — is covered by LSOF (cwd + open files);
the /proc leg stays UID-SCOPED and stays authoritative for the OWNER-UID
dimension (cwd + exe + fd + maps + cmdline — legs lsof does not read).  The
commission's "other-uid processes are out of scope by construction" sentence
is TRUE OF THE /PROC LEG and is QUALIFIED, not deleted: it is the /proc leg's
SCOPE rule.  The lsof leg is all-uid and is what makes the census COMPLETE
for every uid.  This is "only strengthen": the lsof leg is a superset of the
coverage, never a replacement for a leg's own ruling.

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
import re
from dataclasses import dataclass, field, replace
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
    "LIVE_INSTANCE_STATUSES",
    "TERMINAL_INSTANCE_STATUSES",
    "OWNER_INSTANCE_FIELDS",
    "UNPUSHED_NONE",
    "UNPUSHED_PRESENT",
    "UNPUSHED_UNKNOWN",
    "D4_ELSEWHERE",
    "D4_NOWHERE_ELSE",
    "D4_UNKNOWN",
    "D4_REFUSAL_REASON",
    "OCCUPANCY_HELD",
    "OCCUPANCY_NOT_HELD",
    "OCCUPANCY_UNKNOWN",
    "LSOF_COMPLETE",
    "LSOF_ERROR",
    "PROOF_COMPLETE",
    "PROOF_ERROR",
    "PROOF_VANISHED",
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
    "InstanceLiveness",
    "ClaimOwner",
    "OwnershipDecision",
    "UnpushedEvidence",
    "UnpushedDecision",
    "D4Evidence",
    "D4Decision",
    "OccupancyPidRow",
    "OccupancyScan",
    "OccupancyDecision",
    "LsofScan",
    "PrivilegedPidProof",
    "CandidateSize",
    "CeilingBudget",
    "SelectionPlan",
    "ReclaimDecision",
    "ManifestTable",
    "CensusSummary",
    # decision functions
    "normalise_path",
    "normalise_process_path",
    "path_is_within",
    "path_is_within_process",
    "resolve_registration",
    "resolve_requested_candidates",
    "evaluate_liveness",
    "evaluate_recorded_pid",
    "evaluate_lane_ownership",
    "ownership_not_applicable",
    "lane_ownerships_from_kv_rows",
    "claim_owner_from_row",
    "census_read_is_complete",
    "census_skipped_rows",
    "evaluate_unpushed_commits",
    "evaluate_d4_reachability",
    "evaluate_occupancy",
    "unclassified_unreadable_pids",
    "privileged_probe_command",
    "probe_unreadable_pid",
    "parse_pid_probe",
    "parse_lsof_fpn",
    "evaluate_lsof_occupancy",
    "merge_occupancy_legs",
    "own_process_tree_pids",
    "compute_ceiling_budget",
    "select_by_bytes",
    "decide_reclaim_eligibility",
    # collectors (read-only)
    "read_process_table",
    "tree_owner_uid",
    "collect_occupancy_scan",
    "parse_progress_file",
    "collect_liveness_evidence",
    "max_descendant_mtime",
    "read_manifest_table",
    "summarise_census",
    "manifest_vocabulary_ok",
    # standing reclaim hold (durable home)
    "_default_hold_dir",
    "is_documentation_file",
    "collect_hold_files",
    "collect_hold_contents",
    "extract_held_paths",
    "is_held_by_name",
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

# ── OWNER-INSTANCE LIVENESS (stage-tree retire ownership gate) ──────────────
# Source of truth: daemon/repositories/instance/models.py InstanceStatus.  This
# core is pure — it MUST NOT import daemon code — so the vocabulary is
# mirrored here by value.  idle/queued are NON-terminal (LIVE), fail-closed.
LIVE_INSTANCE_STATUSES: frozenset[str] = frozenset(
    {"running", "waiting", "paused", "waiting_children", "idle", "queued"}
)
TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset(
    {"completed", "terminated", "error", "failed"}
)
#: FIXED precedence for resolving an owner instance id from a claim row.
OWNER_INSTANCE_FIELDS: tuple[str, ...] = (
    "owner_instance", "instance_id", "developer_instance", "coder_instance",
    "instance",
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

# ── THE OCCUPANCY VOCABULARY (the uid-scoped holder census) ────────────────
# WHY a vocabulary of its own: the holder census answers a DIFFERENT question
# from the D4 class ("is a live process standing in the tree?"), it fails
# CLOSED where D4 fails closed, and a census must be able to tell the two
# classes apart.  The three verdicts mirror the house rule of this module: a
# leg that cannot be evaluated is UNKNOWN, and UNKNOWN refuses.

#: An in-scope process HOLDS the tree — a resolved hold source lies inside
#: the tree, or the tree lies inside that process's cwd.  A REFUSAL.
OCCUPANCY_HELD = "held"

#: No in-scope process holds the tree, and every in-scope leg was READABLE.
#: Permissive.
OCCUPANCY_NOT_HELD = "not-held"

#: The occupancy question could NOT be answered — the owner's uid, a pid's
#: uid, or one of the legs could not be read.  A REFUSAL (fail closed):
#: "we could not tell" must never read as "it is free".
OCCUPANCY_UNKNOWN = "unknown"

# ── THE LSOF LEG'S CAPTURE STATE (the privileged completeness lever) ────────
#: The privileged ``sudo -n lsof`` capture is TRUSTWORTHY: rc 0 with empty
#: stderr, or rc 1 with EMPTY stderr (lsof's "no open files" exit — complete
#: AND holder-free).  Only a COMPLETE capture may contribute a NOT_HELD.
LSOF_COMPLETE = "complete"
#: Anything else: a refused/failed/timed-out spawn, rc >= 2, or rc 1 WITH
#: stderr content (``lsof: WARNING: can't stat(...)`` — a PARTIAL result).
#: An ERROR capture is UNTRUSTWORTHY and the leg's verdict is UNKNOWN.
LSOF_ERROR = "error"

# ── THE PRIVILEGED PID PROOF'S STATE VOCABULARY (the non-dumpable pid) ─────
# WHY a second vocabulary: a NON-DUMPABLE same-uid process (a user systemd
# agent, a gpg-agent, anything that called prctl(PR_SET_DUMPABLE, 0)) makes
# EVERY /proc leg unreadable, so the uid-scoped census answers UNKNOWN and
# the strict merge refuses every candidate.  The pid inspector is a
# PRIVILEGED, READ-ONLY command (`sudo -n -- lsof -a -p <pid> -Fpn`) whose
# output is classified into these three states:
#:   PROOF_COMPLETE  — the capture is trustworthy and the pid's open names
#:                     were read (or, for PROOF_VANISHED, there are none).
#:   PROOF_ERROR     — the capture could not answer (a spawn failure, a
#:                     warning/rc>=2/timeout, or "no names for a LIVE pid"):
#:                     the pid stays UNKNOWN and UNKNOWN refuses.
#:   PROOF_VANISHED  — lsof reported no open files AND the pid is GONE from
#:                     the proc root: a reaped process holds nothing.
PROOF_COMPLETE = "complete"
PROOF_ERROR = "error"
PROOF_VANISHED = "vanished"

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
class InstanceLiveness:
    """Owner-instance liveness input (pure data, no collection).

    ``statuses`` maps instance_id -> lower-cased status.  Built from a
    collector's read (the executor's ``read_instance_status``); the core
    never reads it itself.
    """

    statuses: Mapping[str, str] = field(default_factory=dict)
    read_at: str | None = None
    source: str = "instance_status"

    @classmethod
    def from_mapping(cls, obj, *, read_at=None, source="instance_status"):
        if not isinstance(obj, Mapping):
            return None
        envelope = isinstance(obj.get("statuses"), Mapping)
        if envelope:
            statuses_raw = obj.get("statuses")
            if read_at is None and "read_at" in obj:
                read_at = obj.get("read_at")
            if source == "instance_status" and "source" in obj:
                src = obj.get("source")
                if src is not None:
                    source = src
        else:
            statuses_raw = obj
        if not isinstance(statuses_raw, Mapping):
            return None
        normalized: dict[str, str] = {}
        for key, value in statuses_raw.items():
            k = str(key).strip()
            if not k:
                continue
            normalized[k] = str(value).strip().lower()
        if not normalized:
            return None
        if read_at is not None and not isinstance(read_at, str):
            read_at = str(read_at)
        if isinstance(read_at, str):
            read_at = read_at.strip() or None
        src = str(source).strip() if source is not None else ""
        if not src:
            src = "instance_status"
        return cls(statuses=normalized, read_at=read_at, source=src)


@dataclass(frozen=True)
class ClaimOwner:
    """Resolved owner of a claim row."""

    owner_id: str | None
    source: str | None
    unresolved_reason: str | None


def claim_owner_from_row(row):
    """Resolve the owner instance id of a claim row (pure)."""
    if isinstance(row, Mapping):
        for field_name in OWNER_INSTANCE_FIELDS:
            value = row.get(field_name)
            if isinstance(value, str) and value.strip() != "":
                return ClaimOwner(
                    owner_id=value, source=f"explicit:{field_name}",
                    unresolved_reason=None,
                )
        context_key = row.get("_context_key")
        ambiguous = row.get("_context_key_ambiguous")
        if isinstance(context_key, str) and context_key.strip() != "" and not ambiguous:
            return ClaimOwner(
                owner_id=context_key, source="context_key",
                unresolved_reason=None,
            )
        if ambiguous:
            reason = "owner_unresolved:context-key-ambiguous"
        else:
            reason = "owner_unresolved:no-owner-field:no-context-key"
        return ClaimOwner(owner_id=None, source=None, unresolved_reason=reason)
    return ClaimOwner(
        owner_id=None, source=None,
        unresolved_reason="owner_unresolved:no-owner-field:no-context-key",
    )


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
    owner_instance: str | None = None
    owner_status: str | None = None
    liveness_source: str = "state_vocabulary"
    liveness_read_at: str | None = None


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
    owner_instance: str | None = None
    owner_status: str | None = None
    liveness_source: str = "state_vocabulary"
    liveness_read_at: str | None = None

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
class OccupancyPidRow:
    """ONE process, as the uid-scoped occupancy scan saw it.

    ``uid`` is the process's REAL uid (the first field of the ``Uid:`` line in
    ``/proc/<pid>/status``).  ``uid is None`` means the uid could NOT be
    determined — the process's SCOPE is then unknown, which is a refusal, not
    a clearance.

    The leg results are the RESOLVED hold sources of this process:

    * ``cwd`` — the resolved ``/proc/<pid>/cwd`` target;
    * ``exe`` — the resolved ``/proc/<pid>/exe`` target;
    * ``fd_paths`` — every resolved ``/proc/<pid>/fd/*`` link target;
    * ``maps_paths`` — every resolved pathname in ``/proc/<pid>/maps``;
    * ``cmdline_paths`` — every resolved ABSOLUTE-PATH token in
      ``/proc/<pid>/cmdline``.

    ``leg_errors`` names the pid AND the leg that could not be read (a
    PermissionError, an OSError, anything that is not "the entry is gone").
    ``vanished`` counts the legs that were GONE mid-scan — a race, not a blind
    spot, and a counter (telemetry), never a refusal on its own.

    ``deleted_clears`` counts the cwd/fd LINK legs whose target ended in
    ``" (deleted)"`` — per the M9 ROOT-PREDICATE RULING (2026-12-17) that
    link is a CLEAR: the directory is already gone, so it neither holds the
    tree nor is a blind spot (not a hold, not an UNKNOWN — telemetry only).

    ``comm`` / ``comm_error`` and ``cgroup`` / ``cgroup_error`` are THE
    FRONT-DOOR RULING's EVIDENCE (2026-12-16), read ONLY for the pids that
    would otherwise be UNKNOWN (an undeterminable uid, or leg read errors):
    an unreadable same-uid process is classified by its CGROUP (never by its
    command name).  ``cgroup`` carries the PATH FIELD of every hierarchy
    line in ``/proc/<pid>/cgroup`` (v2's single ``0::<path>`` or v1's
    ``N:controllers:<path>`` lines); an EMPTY tuple with ``cgroup_error``
    set means the file was absent/unreadable/unparseable, and a pid whose
    cgroup cannot be read CANNOT be classified — it stays UNKNOWN
    (fail closed).  The cgroup file remains readable for NON-DUMPABLE pids
    (verified on this host for the user systemd manager and ``(sd-pam)``),
    which is exactly what makes the classification possible where the five
    legs are not.
    """

    pid: int
    uid: int | None = None
    uid_error: str | None = None
    cwd: str | None = None
    exe: str | None = None
    fd_paths: tuple[str, ...] = ()
    maps_paths: tuple[str, ...] = ()
    cmdline_paths: tuple[str, ...] = ()
    leg_errors: tuple[str, ...] = ()
    vanished: int = 0
    deleted_clears: int = 0
    comm: str | None = None
    comm_error: str | None = None
    cgroup: tuple[str, ...] = ()
    cgroup_error: str | None = None


@dataclass(frozen=True)
class OccupancyScan:
    """The uid-scoped process scan — the occupancy leg's EVIDENCE.

    One scan serves every tree whose owner shares a uid, so the /proc read is
    done ONCE per owner uid and per decision pass.  ``rows`` carries EVERY
    scanned pid (each with its uid), because a pid whose uid could not be
    determined is itself a refusal input: its SCOPE is unknown.

    ``excluded_pids`` is the scanner's OWN process tree (self, direct
    children, ancestors) — never scanned, because the scan must not hold
    itself.

    ``vanished_pids`` are the pids that were GONE by the time their uid was
    read (the listing won the race, the read lost it).  They contribute
    NOTHING — a reaped process holds nothing — and they are counted, not
    refused.

    ``scan_error`` is set when the scan ITSELF failed (the proc root could not
    be listed): that is UNKNOWN, and UNKNOWN refuses.
    """

    rows: tuple[OccupancyPidRow, ...] = ()
    excluded_pids: tuple[int, ...] = ()
    vanished_pids: tuple[int, ...] = ()
    scan_error: str | None = None


@dataclass(frozen=True)
class PrivilegedPidProof:
    """The PRIVILEGED, READ-ONLY proof for ONE non-dumpable pid.

    A non-dumpable same-uid process denies every ``/proc`` link, so the
    uid-scoped leg can only say UNKNOWN about it.  ``sudo -n -- lsof -a -p
    <pid> -Fpn`` can still read its open files (a read-only capture), and
    THAT is the proof:

    * ``state`` is one of :data:`PROOF_COMPLETE` / :data:`PROOF_ERROR` /
      :data:`PROOF_VANISHED`;
    * ``source`` names HOW the proof was produced (``sudo-lsof-p`` for the
      real probe, a fixture's own label for the test seam) — telemetry, and
      a token inside the receipt reason;
    * ``paths`` are the pid's RESOLVED absolute open names (COMPLETE only);
    * ``error`` names WHY an ERROR proof could not answer (space-free).
    """

    pid: int
    state: str
    source: str = ""
    paths: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class LsofScan:
    """The PRIVILEGED lsof capture — the completeness lever's EVIDENCE.

    The evidence is an INPUT (the caller runs the two ``sudo -n lsof``
    captures — this module never spawns a process — and hands the parsed
    result here), exactly like ``D4Evidence``: the core stays pure and the
    decision is testable without a host.

    TWO dimensions, ONE cached capture per decision pass:

    * ``cwd_paths``  — pid -> the RESOLVED cwd target, from
      ``sudo -n lsof -a -d cwd -Fpn`` (the cwd dimension, ALL uids);
    * ``open_paths`` — pid -> the RESOLVED ABSOLUTE open-file paths, from
      ONE GLOBAL ``sudo -n lsof -Fpn`` (the open-files dimension, ALL uids;
      ``+D <dir>`` is FORBIDDEN — it timed out at 90 s on this host).

    ``state`` is :data:`LSOF_COMPLETE` (the capture is trustworthy) or
    :data:`LSOF_ERROR` (anything else — the capture is untrustworthy and the
    leg's verdict is UNKNOWN).  ``error`` names WHY an ERROR capture is
    untrusted (``lsof-refused:rc=N`` / ``lsof-rc=N`` / ``lsof-timeout`` /
    ``lsof-warning:<tail>``), space-free so it can travel inside a receipt
    token.  ``source`` records HOW the capture was produced (``sudo`` or a
    test ``fixture``) — telemetry only.
    """

    state: str = LSOF_ERROR
    cwd_paths: Mapping[int, str] = field(default_factory=dict)
    open_paths: Mapping[int, tuple[str, ...]] = field(default_factory=dict)
    pids_seen: int = 0
    error: str | None = None
    source: str = "sudo"


@dataclass(frozen=True)
class OccupancyDecision:
    """The occupancy verdict for ONE candidate tree.

    ``verdict`` is one of :data:`OCCUPANCY_HELD` (a refusal),
    :data:`OCCUPANCY_NOT_HELD` (permissive) or :data:`OCCUPANCY_UNKNOWN`
    (a refusal — fail closed).

    ``reason`` is the named detail: the holder pids AND the leg that saw the
    hold for a HOLD (``pids:<pid>:<leg>`` — the leg is one of ``cwd``,
    ``exe``, ``fd``, ``maps``, ``cmdline``), the pid-and-leg names for an
    UNKNOWN, and a stable marker for a clear.
    ``held_pids`` names the HOLDERS (empty when the verdict is not a hold).
    ``unknown_reasons`` names every leg that could not be evaluated.
    ``deleted_clears`` counts the cwd/fd LINK legs whose target ended in
    ``" (deleted)"`` — a CLEAR under the M9 ROOT-PREDICATE RULING (2026-12-17):
    the directory is already gone, so the link neither holds the tree nor is
    a blind spot (telemetry only, never a refusal and never a clearance
    input).

    NOTE ON OTHER-UID PROCESSES (QUALIFIED — M6 addendum, 2026-12-17): they
    are OUT OF SCOPE BY CONSTRUCTION OF THIS /PROC LEG — a process running
    as another uid cannot hold a nea-owned checkout, so it never enters this
    leg's verdict.  That is a SCOPE rule of the uid-scoped leg, not a
    completeness proof for the whole process table: the PRIVILEGED LSOF LEG
    is ALL-UID and is what makes the census complete for every uid (see
    :class:`LsofScan` / :func:`merge_occupancy_legs`).
    """

    verdict: str
    reason: str = ""
    held_pids: tuple[int, ...] = ()
    unknown_reasons: tuple[str, ...] = ()
    in_scope_pids: tuple[int, ...] = ()
    vanished: int = 0
    deleted_clears: int = 0
    #: THE PRIVILEGED PROOF's contribution (the non-dumpable pid): the pids
    #: the proof CLEARED, and the (pid, source) proof legs that cleared them.
    #: A cleared pid's own leg_errors never reach ``unknown_reasons``.
    cleared_pids: tuple[int, ...] = ()
    proof_legs: tuple[tuple[int, str], ...] = ()

    @property
    def held(self) -> bool:
        """True when an in-scope process holds the tree (a refusal)."""
        return self.verdict == OCCUPANCY_HELD

    @property
    def unknown(self) -> bool:
        """True when the occupancy question could not be answered."""
        return self.verdict == OCCUPANCY_UNKNOWN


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


def normalise_process_path(raw) -> str | None:
    """Normalise a PROCESS path (cwd/exe/fd/maps/cmdline/lsof name), or None.

    WHY a separate normaliser (domain split, M7): ``normalise_path`` is a
    REGISTRY-domain rule — interior whitespace is never what a registry row
    means, so it refuses.  Process paths are POSIX paths where interior
    whitespace is legal and common (57 tracked paths in this repo carry a
    space).  Reusing the registry rule there misclassified one legitimate
    open-file name as UNKNOWN and took 16 of 17 candidates with it.

    Hard refusals here are ONLY the genuinely unparseable bytes: None,
    non-str, empty, NUL, CR, newline.  Surrounding whitespace is NOT
    stripped (stripping would collide distinct paths).  Trailing slashes
    collapse, keeping root ``/``.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    if raw == "":
        return None
    text = raw
    if "\x00" in text or "\r" in text or "\n" in text:
        return None
    if text == "/":
        return text
    while len(text) > 1 and text.endswith("/"):
        text = text[:-1]
    return text or None


def path_is_within_process(child, parent) -> bool:
    """Component-wise containment using the PROCESS normaliser on both sides."""
    c = normalise_process_path(child)
    p = normalise_process_path(parent)
    if not c or not p:
        return False
    if c == p:
        return True
    if p == "/":
        return True
    return c.startswith(p + "/")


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

    The four evidence fields (owner_instance, owner_status, liveness_source,
    liveness_read_at) are copied from the DECIDING ownership; not_owned and
    not_applicable carry None.
    """
    normalised = normalise_path(candidate)
    if normalised is None:
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            reason="candidate_unparseable",
            owner_instance=None,
            owner_status=None,
            liveness_source=None,
            liveness_read_at=None,
        )

    matched_lane: str | None = None
    matched_paths: tuple[str, ...] = ()
    unknown_lane: str | None = None
    unknown_ownership: LaneOwnership | None = None
    matched_ownership: LaneOwnership | None = None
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
            return OwnershipDecision(
                verdict=OWNERSHIP_LIVE_LANE,
                lane_id=ownership.lane_id,
                reason=f"live_lane_owns_candidate:{ownership.source}",
                matched_paths=tuple(hits),
                owner_instance=ownership.owner_instance,
                owner_status=ownership.owner_status,
                liveness_source=ownership.liveness_source,
                liveness_read_at=ownership.liveness_read_at,
            )
        if ownership.owner_state == LIVENESS_UNKNOWN:
            state = OWNERSHIP_UNKNOWN
            if unknown_lane is None:
                unknown_lane = ownership.lane_id
                unknown_ownership = ownership
            if matched_lane is None:
                matched_lane = ownership.lane_id
                matched_paths = tuple(hits)
                matched_ownership = ownership
        elif matched_lane is None:
            matched_lane = ownership.lane_id
            matched_paths = tuple(hits)
            matched_ownership = ownership

    if not ownership_applies:
        return OwnershipDecision(
            verdict=OWNERSHIP_NOT_APPLICABLE,
            reason="class_has_no_lane_ownership_concept",
            matched_paths=matched_paths,
            owner_instance=None,
            owner_status=None,
            liveness_source=None,
            liveness_read_at=None,
        )
    if state == OWNERSHIP_UNKNOWN:
        o = unknown_ownership or matched_ownership
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            lane_id=unknown_lane or matched_lane,
            reason="lane_ownership_unknown",
            matched_paths=matched_paths,
            owner_instance=o.owner_instance if o is not None else None,
            owner_status=o.owner_status if o is not None else None,
            liveness_source=o.liveness_source if o is not None else None,
            liveness_read_at=o.liveness_read_at if o is not None else None,
        )
    if matched_lane is not None:
        if not census_complete:
            o = matched_ownership
            return OwnershipDecision(
                verdict=OWNERSHIP_UNKNOWN,
                lane_id=matched_lane,
                reason="census_read_incomplete",
                matched_paths=matched_paths,
                owner_instance=o.owner_instance if o is not None else None,
                owner_status=o.owner_status if o is not None else None,
                liveness_source=o.liveness_source if o is not None else None,
                liveness_read_at=o.liveness_read_at if o is not None else None,
            )
        o = matched_ownership
        return OwnershipDecision(
            verdict=OWNERSHIP_DEAD_LANE,
            lane_id=matched_lane,
            reason="lane_closed",
            matched_paths=matched_paths,
            owner_instance=o.owner_instance if o is not None else None,
            owner_status=o.owner_status if o is not None else None,
            liveness_source=o.liveness_source if o is not None else None,
            liveness_read_at=o.liveness_read_at if o is not None else None,
        )
    if not census_complete:
        return OwnershipDecision(
            verdict=OWNERSHIP_UNKNOWN,
            reason="census_read_incomplete",
            owner_instance=None,
            owner_status=None,
            liveness_source=None,
            liveness_read_at=None,
        )
    return OwnershipDecision(
        verdict=OWNERSHIP_NOT_OWNED,
        reason="no_lane_claims_candidate",
        owner_instance=None,
        owner_status=None,
        liveness_source=None,
        liveness_read_at=None,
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


def lane_ownerships_from_kv_rows(
    rows: Mapping[str, Mapping[str, object]],
    *,
    instance_liveness: "InstanceLiveness | None" = None,
) -> tuple[LaneOwnership, ...]:
    """Turn ``wt.active.*`` / ``wt.claim.*`` census rows into ownership records.

    WHY: the house census is the visible record of which lane owns which
    working checkout.  A row whose ``state`` is ``active`` is a LIVE claim —
    the lane owns the path right now, whatever the tree's hygiene says.

    The row's ``path`` is matched EXACTLY (component-wise) against the
    candidate; a row that names a directory owns what is under it too.

    Owner-instance liveness is an INPUT (core stays pure).  Decision table
    (evaluated in this order): (a) state in the DEAD vocab -> DEAD; (b) owner
    resolved AND map AND status in the LIVE set -> ALIVE; (c) owner resolved
    AND map AND status in the TERMINAL set -> DEAD; (d) owner resolved AND map
    AND status present but in NEITHER set -> UNKNOWN; (e) owner id resolved but
    NOT in the map -> unresolved for the fallback; (f) fallback (owner
    unresolved, or map is None): state in the LIVE vocab -> ALIVE, else
    UNKNOWN (state_nonlive_owner_unresolved when the owner is unresolved, or
    state_nonlive_owner_unverified when an owner id exists but no map was
    supplied).  HARD RULES: with instance_liveness=None the classification of
    every row is EXACTLY the previous behaviour; NO state value alone clears a
    claim except the pre-existing DEAD vocabulary; an unresolved/unreadable
    owner NEVER yields DEAD.
    """
    statuses = instance_liveness.statuses if instance_liveness is not None else None
    read_at_map = instance_liveness.read_at if instance_liveness is not None else None
    ownerships: list[LaneOwnership] = []
    for key, row in sorted(rows.items()):
        if not isinstance(row, Mapping):
            continue
        path = row.get("path")
        if not isinstance(path, str) or not path:
            continue
        state = str(row.get("state", "")).strip().lower()
        co = claim_owner_from_row(row)
        owner_id = co.owner_id
        owner_instance = owner_id
        owner_status: str | None = None
        liveness_read_at: str | None = None
        liveness_source: str

        dead_vocab = {"closed", "released", "done", "retired", "merged"}
        live_vocab = {"active", "claimed", "running", "open"}

        if state in dead_vocab:
            owner_state = LIVENESS_DEAD
            liveness_source = "state_vocabulary:dead"
        elif (owner_id is not None and statuses is not None
              and owner_id in statuses):
            st = statuses[owner_id]
            owner_status = st
            liveness_read_at = read_at_map
            if st in LIVE_INSTANCE_STATUSES:
                owner_state = LIVENESS_ALIVE
                liveness_source = f"owner_live:{st}"
            elif st in TERMINAL_INSTANCE_STATUSES:
                owner_state = LIVENESS_DEAD
                liveness_source = f"owner_terminal:{st}"
            else:
                owner_state = LIVENESS_UNKNOWN
                liveness_source = f"owner_status_unknown:{st}"
        elif owner_id is not None and statuses is not None and owner_id not in statuses:
            # (e) resolved but not in map -> unresolved for fallback
            if state in live_vocab:
                owner_state = LIVENESS_ALIVE
                liveness_source = "state_vocabulary:live"
            else:
                owner_state = LIVENESS_UNKNOWN
                liveness_source = f"state_nonlive_owner_unresolved:{state or 'missing'}"
        else:
            # fallback: owner unresolved, or map is None
            if state in live_vocab:
                owner_state = LIVENESS_ALIVE
                liveness_source = "state_vocabulary:live"
            else:
                owner_state = LIVENESS_UNKNOWN
                if owner_id is None:
                    liveness_source = f"state_nonlive_owner_unresolved:{state or 'missing'}"
                else:
                    liveness_source = f"state_nonlive_owner_unverified:{state or 'missing'}"

        # owner_instance recorded whenever an id resolves
        if owner_id is None:
            owner_instance = None

        lane_id = str(row.get("slug") or row.get("task") or key)
        ownerships.append(
            LaneOwnership(
                lane_id=lane_id,
                worktree_paths=(path,),
                owner_state=owner_state,
                owner_pid=None,
                source=f"kv_census:{key}",
                owner_instance=owner_instance,
                owner_status=owner_status,
                liveness_source=liveness_source,
                liveness_read_at=liveness_read_at,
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
# STEP 4c — THE UID-SCOPED OCCUPANCY LEG (the holder census)
# ─────────────────────────────────────────────────────────────────────────────

#: THE FRONT-DOOR RULING (2026-12-16, leader-ratified; the commission's ONE
#: refinement of the occupancy leg).  An UNREADABLE same-uid process — a leg
#: read error, or an undeterminable uid — is classified by its CGROUP, never
#: by its command name: the USER systemd manager and its PAM helper sit in
#: ``user.slice/user-<uid>.slice/user@<uid>.service/init.scope`` and can
#: never hold a checkout (they never chdir into one, never open one).  A pid
#: whose EVERY cgroup hierarchy line resolves under that path — with the SAME
#: ``<uid>`` as the TREE OWNER's — is therefore OUT OF SCOPE, exactly like an
#: other-uid process.  ANY other unreadable same-uid process is UNKNOWN =>
#: REFUSE, with ``pid`` + ``comm`` + ``cgroup`` in the reason.  The predicate
#: is the CGROUP (never the bare ``comm``, which any process can set) and
#: only the ``init.scope`` LEAF (never ``user@<uid>.service`` as a whole,
#: whose session/app scopes CAN hold a checkout).  The cgroup file stays
#: readable for non-dumpable pids, which is what makes the classification
#: possible where cwd/exe/fd/maps/cmdline are not.
#:
#: The reason strings stay SPACE-FREE: the receipt parser splits on
#: whitespace, so every token is sanitised (whitespace -> ``_``) and capped.
_RULING_REASON_CAP_CHARS = 120


def _ruling_token(raw: str | None) -> str:
    """A SPACE-FREE, length-capped reason token for the ruling's refusals."""
    text = "".join("_" if ch.isspace() else ch for ch in str(raw or ""))
    return text[:_RULING_REASON_CAP_CHARS] or "none"


def _user_manager_init_scope(owner_uid: int) -> str:
    """The init.scope cgroup path of ONE uid's user systemd manager."""
    return (
        f"user.slice/user-{owner_uid}.slice/"
        f"user@{owner_uid}.service/init.scope"
    )


def _pid_is_out_of_scope_by_cgroup(
    cgroup_paths: Sequence[str],
    owner_uid: int,
) -> bool:
    """THE RULING's predicate: is this pid the OWNER's user-manager unit?

    OUT OF SCOPE only when EVERY hierarchy line in the pid's cgroup file
    resolves under the owner-uid ``init.scope`` path (component-wise: a path
    EQUALS it or lies UNDER it — ``user@1000.service-foo`` never matches
    ``user@1000.service``).  ANY line outside it — or NO usable line at all
    (an absent/unreadable/unparseable cgroup file is carried as an empty
    sequence) — means the pid CANNOT be classified, and an unclassifiable
    pid is UNKNOWN => REFUSE (the leader's explicit fail-closed addition).
    """
    init_scope = _user_manager_init_scope(owner_uid)
    if not cgroup_paths:
        return False
    for raw in cgroup_paths:
        # The kernel writes the path field with a leading "/" (`0::/user.slice/...`)
        # on v2 and v1 alike; strip it so the comparison is on components.
        text = str(raw or "").strip().lstrip("/")
        if not text:
            return False
        if text != init_scope and not text.startswith(init_scope + "/"):
            return False
    return True


def _ruling_unknown_reason(row: OccupancyPidRow, *, uid_error: str | None) -> str:
    """The ruling's SPACE-FREE UNKNOWN reason: pid + comm + cgroup.

    WHY these three: the refusal must be actionable from the receipt alone —
    which process (``pid``), what it calls itself (``comm``, informational
    only — never the predicate), and WHERE it sits (``cgroup``, the
    predicate's evidence, so the reader can see why it was not exempted).
    """
    parts = [f"pid={row.pid}"]
    if uid_error:
        parts.append(f"uid={_ruling_token(uid_error)}")
    if row.comm:
        parts.append(f"comm={_ruling_token(row.comm)}")
    else:
        parts.append(f"comm={_ruling_token(row.comm_error or 'comm-unknown')}")
    if row.cgroup:
        parts.append("cgroup=" + _ruling_token("+".join(row.cgroup)))
    else:
        parts.append(f"cgroup={_ruling_token(row.cgroup_error or 'cgroup-unknown')}")
    return "proc:" + ";".join(parts)


def evaluate_occupancy(
    scan: OccupancyScan,
    tree_real_path: str,
    *,
    owner_uid: int | None = None,
    owner_uid_error: str | None = None,
    privileged_proofs: Mapping[int, PrivilegedPidProof] | None = None,
) -> OccupancyDecision:
    """Decide whether an in-scope process HOLDS the tree.

    THE SCOPE IS THE TREE OWNER'S UID.  A pid is IN SCOPE only when its uid
    equals the tree owner's uid.  OTHER-UID PROCESSES ARE OUT OF SCOPE BY
    CONSTRUCTION: a process running as another uid cannot hold a nea-owned
    checkout, so it is neither a holder nor a blind spot — and that is what
    makes a COMPLETE scan possible on a host whose root-owned /proc entries
    are permanently unreadable to an unprivileged run.

    THE FIVE LEGS, per in-scope pid: the ``cwd`` link, the ``exe`` link,
    EVERY ``/proc/<pid>/fd/*`` link, the ``maps`` file and the ``cmdline``.
    The exe/fd/maps/cmdline legs exist because a cwd-only scan misses a
    tree-local interpreter, an open handle and a mapped file (ENSEMBLE-49).

    HELD iff a resolved hold source lies AT or BELOW the tree's REAL root —
    component-wise, REALPATH ON BOTH SIDES (the M9 ROOT-PREDICATE RULING,
    2026-12-17): the tree's real root is resolved ONCE per decision here, and
    every source is realpath'd before comparison, so a SYMLINK into the tree
    holds.  A cwd STRICTLY ABOVE the tree root NEVER holds it — the former
    ancestor-cwd clause is DELETED (a cwd of ``/`` or any other ancestor is
    not a hold, no special case anywhere).  A cwd or fd LINK whose target
    ends in ``" (deleted)"`` is a CLEAR — the directory is already gone: not
    a hold, not an UNKNOWN, counted as ``deleted_clears`` (telemetry).

    UNKNOWN iff a leg could not be read for a reason OTHER than "the entry is
    gone": a PermissionError, any other OSError, an undeterminable uid, or a
    failed scan.  ENOENT is a race (the pid vanished mid-scan) and is counted
    as VANISHED — telemetry, never a refusal.  UNKNOWN IS A REFUSAL: the tree
    is never removed behind an incomplete scan.

    THE OWNER EVIDENCE IS AN INPUT: ``owner_uid`` is the tree owner's uid
    (the caller stats it once per tree, so the /proc scan can be shared by
    every tree of the same owner) and ``owner_uid_error`` names a stat
    failure.  A missing owner is UNKNOWN, never a clearance.

    THE FRONT-DOOR RULING (2026-12-16): the pids that WOULD be UNKNOWN (leg
    read errors, or an undeterminable uid) are first classified by their
    CGROUP.  A pid whose EVERY cgroup hierarchy line resolves under the tree
    owner's ``user.slice/user-<uid>.slice/user@<uid>.service/init.scope`` —
    the user systemd manager and its PAM helper, which can never hold a
    checkout — is OUT OF SCOPE, exactly like an other-uid process.  ANY other
    unreadable same-uid process is UNKNOWN => REFUSE, the reason naming
    ``pid`` + ``comm`` + ``cgroup``.  An unreadable/unparseable cgroup file
    means the pid cannot be classified => UNKNOWN.  A pid whose legs are ALL
    readable is scanned normally and can still HOLD the tree — the ruling is
    about unreadable processes, never a blanket exemption.

    A HOLD SOURCE THAT CANNOT BE PARSED IS NOT A CLEAR (F1, reviewer
    2026-12-16 — this was a BLOCKING fail-open): ``path_is_within`` returns
    False for any source ``normalise_path`` refuses (interior whitespace —
    57 tracked paths in THIS repo carry a space), so before the fix such a
    source was neither a hold nor an UNKNOWN reason and the pid fell through
    to ``not-held``.  A NON-EMPTY string that fails to normalise is an
    UNKNOWN leg now — ``pid=<pid>;leg=<leg>:unparseable-path``, never a
    clearance.  A source that is ABSENT (``None`` / empty) is not a leg
    failure and stays skipped.
    """
    tree = normalise_process_path(tree_real_path)
    if not tree:
        # ADJUDICATION (kept): the SAME normaliser gates both sides of
        # containment, so an unparseable TREE path would make EVERY
        # comparison False and the tree unconditionally removable.  This guard
        # is what keeps that from happening — no code path may bypass it.
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason="proc:tree-path-unparseable",
        )
    # THE M9 RULING: REALPATH THE TREE ONCE PER DECISION — the comparisons
    # below run against the tree's REAL root, so a candidate named THROUGH a
    # symlink compares against what the holder actually stands in.
    try:
        tree_real = os.path.realpath(tree)
    except (OSError, ValueError) as exc:
        # A tree whose real root cannot be resolved is a leg failure (the
        # same fail-closed class as a source realpath failure): UNKNOWN,
        # never a clearance.
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=f"proc:tree-realpath-failed:{type(exc).__name__}",
        )
    tree = normalise_process_path(tree_real) or ""
    if not tree:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason="proc:tree-path-unparseable",
        )
    if scan.scan_error:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=f"proc:scan-error:{scan.scan_error}",
        )
    if owner_uid is None:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=f"proc:{owner_uid_error or 'owner-uid-unknown'}",
        )

    in_scope: list[int] = []
    unknown_reasons: list[str] = []
    held_pids: list[int] = []
    hold_legs: list[tuple[int, str]] = []
    vanished = 0
    deleted_clears = 0
    cleared_pids_list: list[int] = []
    proof_legs_list: list[tuple[int, str]] = []

    for row in scan.rows:
        if row.uid is None:
            # THIS PID'S SCOPE IS UNKNOWN — we cannot say whether it is in
            # scope, so the scan cannot rule it out.  THE FRONT-DOOR RULING:
            # classify it by its cgroup first — the tree owner's user
            # systemd manager (and its PAM helper) is OUT OF SCOPE (it can
            # never hold a checkout), like an other-uid process.  Anything
            # else — including a pid whose cgroup is itself unreadable —
            # stays UNKNOWN => REFUSE, named with pid + comm + cgroup.
            if _pid_is_out_of_scope_by_cgroup(row.cgroup, owner_uid):
                vanished += row.vanished
                deleted_clears += row.deleted_clears
                continue
            unknown_reasons.append(
                _ruling_unknown_reason(row, uid_error=row.uid_error or "uid-unknown")
            )
            vanished += row.vanished
            deleted_clears += row.deleted_clears
            continue
        if row.uid != owner_uid:
            # OTHER-UID PROCESSES ARE OUT OF SCOPE BY CONSTRUCTION.
            continue
        if row.leg_errors and _pid_is_out_of_scope_by_cgroup(row.cgroup, owner_uid):
            # THE FRONT-DOOR RULING: this SAME-UID process is unreadable (leg
            # errors — it would be UNKNOWN), and EVERY hierarchy line of its
            # cgroup sits under the owner's user-manager init.scope.  It is
            # OUT OF SCOPE entirely: neither the named legs nor any readable
            # source on it can hold a checkout.
            vanished += row.vanished
            deleted_clears += row.deleted_clears
            continue
        # THE PRIVILEGED PROOF (the non-dumpable pid): a pid whose legs are
        # READABLE never consults a proof (a proof must NEVER exempt a
        # readable holder).  Only an UNREADABLE same-uid row that is NOT
        # already cgroup-exempt may be classified by a proof.
        proof = None
        if privileged_proofs is not None:
            proof = privileged_proofs.get(row.pid)
        consulted_proof = bool(proof is not None and row.leg_errors)

        # whether the proof is consulted or not, the READABLE-LEG case (no
        # leg_errors) is evaluated normally below, including its legs.

        if row.leg_errors:
            if consulted_proof:
                # PROOF path: handle the pid's classification here.  THE
                # DISPATCH IS EXHAUSTIVE (B1): VANISHED, COMPLETE (empty or
                # not), ERROR, and the terminal ``else`` — a proof state
                # outside the three named states is UNKNOWN, never a
                # fall-through to NOT_HELD.
                if proof.state == PROOF_VANISHED:
                    vanished += 1 + row.vanished
                    deleted_clears += row.deleted_clears
                    # skip the pid's errors and any ruling reason; it is gone.
                    continue
                if proof.state == PROOF_COMPLETE and not proof.paths:
                    # F3: an EMPTY "complete" proof is never a clearance.
                    unknown_reasons.append(
                        f"proc:pid={row.pid};proof={proof.source}:no-paths")
                    unknown_reasons.extend(row.leg_errors)
                    unknown_reasons.append(_ruling_unknown_reason(row, uid_error=None))
                elif proof.state == PROOF_COMPLETE:
                    hold, unparseable = _evaluate_captured_names(
                        proof.paths, tree,
                        unparseable_reason=(
                            f"proc:pid={row.pid};proof={proof.source}:unparseable-path"),
                        hold_leg=f"proof:{proof.source}",
                    )
                    if unparseable:
                        unknown_reasons.extend(unparseable)
                    if hold is not None:
                        # A proof path inside the tree HOLDS the tree.
                        held_pids.append(row.pid)
                        hold_legs.append((row.pid, f"proof:{proof.source}"))
                    if hold is None and not unparseable:
                        # CLEARED: record the pid and the proof leg; do NOT
                        # add its leg_errors or ruling reason to
                        # unknown_reasons.
                        cleared_pids_list.append(row.pid)
                        proof_legs_list.append((row.pid, proof.source))
                        vanished += row.vanished
                        deleted_clears += row.deleted_clears
                        continue
                    # a proof that held or was unparseable does NOT clear:
                    # fall through to add leg_errors + ruling reason ONLY
                    # when it did not hold (a held pid is a holder, not an
                    # unknown).  An unparseable proof keeps its unknown reason.
                    if hold is None:
                        unknown_reasons.extend(row.leg_errors)
                        unknown_reasons.append(_ruling_unknown_reason(row, uid_error=None))
                elif proof.state == PROOF_ERROR:
                    unknown_reasons.append(
                        f"proc:pid={row.pid};proof={proof.source}:{proof.error or 'error'}")
                    # The pid's own leg_errors + ruling reason still apply —
                    # the same UNKNOWN fall-through as before, now carried by
                    # this one branch.
                    unknown_reasons.extend(row.leg_errors)
                    unknown_reasons.append(_ruling_unknown_reason(row, uid_error=None))
                else:
                    # B1 (BLOCKING fail-open, reviewer 2026-12-20): the
                    # dispatch had NO terminal branch — a state outside the
                    # three named proof states matched nothing, appended
                    # nothing, and the pid fell through the five-leg loop to
                    # NOT_HELD (a silent clearance; only reachable via a
                    # hand-built or typo'd exported dataclass).  FAIL CLOSED:
                    # treat it as UNKNOWN exactly like the ERROR fall-through.
                    # The reason is SPACE-FREE for the receipt.
                    unknown_reasons.append(
                        f"proc:pid={row.pid};proof={proof.source}:unrecognised-state")
                    unknown_reasons.extend(row.leg_errors)
                    unknown_reasons.append(_ruling_unknown_reason(row, uid_error=None))
            else:
                unknown_reasons.extend(row.leg_errors)
                # The ruling's refusal names WHERE the unclassifiable process
                # sits (pid + comm + cgroup) — the legs alone do not.
                unknown_reasons.append(_ruling_unknown_reason(row, uid_error=None))
        else:
            # readable legs: evaluate the five legs normally.  A proof is
            # NEVER consulted for a readable holder.
            pass

        in_scope.append(row.pid)
        vanished += row.vanished
        deleted_clears += row.deleted_clears

        # THE FIVE LEGS, in a fixed order, so the receipt always names the
        # leg that saw the hold.
        legs: tuple[tuple[str, tuple[str, ...]], ...] = (
            ("cwd", (row.cwd,) if row.cwd else ()),
            ("exe", (row.exe,) if row.exe else ()),
            ("fd", row.fd_paths),
            ("maps", row.maps_paths),
            ("cmdline", row.cmdline_paths),
        )
        trigger: str | None = None
        for leg, sources in legs:
            for source in sources:
                if not isinstance(source, str) or not source.strip():
                    # ABSENT is not a leg failure: it stays skipped.
                    continue
                if normalise_process_path(source) is None:
                    # F1 (BLOCKING fail-open): a hold source that cannot be
                    # parsed is NEVER a clearance.  ``path_is_within`` reads
                    # an unparseable source as "not within" — so without
                    # this branch a whitespace-bearing held path (57 tracked
                    # paths in THIS repo) silently fell through to not-held
                    # and the tree could be removed behind a live holder.
                    # It is an UNKNOWN leg — SPACE-FREE for the receipt.
                    unknown_reasons.append(
                        f"proc:pid={row.pid};leg={leg}:unparseable-path")
                    continue
                if leg in ("cwd", "fd") and _deleted_link_clear(source):
                    # THE M9 CLEAR AT THE DECISION BOUNDARY: a cwd/fd LINK
                    # whose target ends in ``" (deleted)"`` is a CLEAR — the
                    # directory is already gone (not a hold, not an
                    # UNKNOWN).  The leg readers already drop these (and
                    # count them as ``deleted_clears``); the check here
                    # keeps the ruling true for a hand-built row too.  The
                    # ``exe``/``maps``/``cmdline``/lsof legs are NOT in this
                    # set — they keep the strip-and-compare behaviour.
                    deleted_clears += 1
                    continue
                # THE M9 RULING: REALPATH EVERY SOURCE BEFORE COMPARISON,
                # symlink-resolved — a SYMLINK into the tree holds.  (The leg
                # readers resolve at collection time too; this is the
                # decision-time guarantee for hand-built rows and for a
                # source that changed between the two moments.)  A realpath
                # FAILURE on a NON-deleted source is a leg failure => UNKNOWN
                # (fail closed) — it is caught and NAMED, never raised out of
                # the scan.
                resolved, realpath_error = _realpath_hold_source(source)
                if realpath_error:
                    unknown_reasons.append(
                        f"proc:pid={row.pid};leg={leg}:realpath-failed:{realpath_error}")
                    continue
                if path_is_within_process(resolved, tree):
                    trigger = leg
                    break
            if trigger is not None:
                break
        # THE ANCESTOR-CWD CLAUSE IS DELETED (M9 ROOT-PREDICATE RULING,
        # 2026-12-17): a cwd STRICTLY ABOVE the tree root NEVER holds it —
        # no special case for ``/`` or any other ancestor.  The direct
        # component-wise test above IS the whole predicate: AT the tree root
        # holds, BELOW holds, ABOVE never holds.
        if trigger is not None:
            held_pids.append(row.pid)
            hold_legs.append((row.pid, trigger))

    if unknown_reasons:
        # One named leg is enough to refuse — dedupe keeps the receipt tidy
        # (the collector and the per-leg check can name the SAME source).
        named = tuple(dict.fromkeys(unknown_reasons))
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=";".join(named),
            held_pids=tuple(sorted(set(held_pids))),
            unknown_reasons=named,
            in_scope_pids=tuple(sorted(in_scope)),
            vanished=vanished,
            deleted_clears=deleted_clears,
            cleared_pids=tuple(sorted(set(cleared_pids_list))),
            proof_legs=tuple(sorted(set(proof_legs_list))),
        )
    if held_pids:
        pids = tuple(sorted(set(held_pids)))
        return OccupancyDecision(
            verdict=OCCUPANCY_HELD,
            reason="proc:pids:" + ",".join(
                f"{pid}:{leg}" for pid, leg in sorted(set(hold_legs))),
            held_pids=pids,
            in_scope_pids=tuple(sorted(in_scope)),
            vanished=vanished,
            deleted_clears=deleted_clears,
            cleared_pids=tuple(sorted(set(cleared_pids_list))),
            proof_legs=tuple(sorted(set(proof_legs_list))),
        )
    # NOT_HELD reason: if cleared_pids, append the proof leg tokens.
    if cleared_pids_list:
        reason = "proc:no-in-scope-holder;" + ";".join(
            f"proc:cleared:pid={pid}:leg={src}"
            for pid, src in sorted(set(proof_legs_list)))
    else:
        reason = "proc:no-in-scope-holder"
    return OccupancyDecision(
        verdict=OCCUPANCY_NOT_HELD,
        reason=reason,
        in_scope_pids=tuple(sorted(in_scope)),
        vanished=vanished,
        deleted_clears=deleted_clears,
        cleared_pids=tuple(sorted(set(cleared_pids_list))),
        proof_legs=tuple(sorted(set(proof_legs_list))),
    )


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4d — THE PRIVILEGED LSOF LEG (the completeness lever, ALL uids)
# ─────────────────────────────────────────────────────────────────────────────

#: Field-output lines of ``lsof -Fpn``: ``p<pid>`` starts a process section,
#: ``n<name>`` names one open file of the CURRENT process section.  Any other
#: field line (``f<fd>``, ``t<type>``) never appears under an explicit
#: ``-Fpn`` request and is ignored if it does.
_LSOF_PID_LINE_MAX_CHARS = 24

#: lsof's OWN annotations appended to an ``n<name>`` field.  They are lsof
#: METADATA, never part of a pathname:
#:   * `` type=<KIND>``            — a socket/pipe kind (``type=STREAM``);
#:   * `` (readlink: <errno>)``    — lsof could not resolve the link (the
#:     entry VANISHED mid-capture: the same RACE class as ENOENT on the
#:     /proc leg, which is counted and never a refusal).
#: A name that still fails ``normalise_path`` AFTER the annotation is
#: stripped stays an UNKNOWN leg (F1 intact) — the strip removes metadata,
#: never a whitespace-bearing PATH.
_LSOF_PAREN_ANNOTATIONS = ("readlink:", "stat:", "lstat:", "opendir:")


def _strip_lsof_annotation(raw: str) -> str:
    """Strip lsof's own trailing annotations from one ``n<name>`` value."""
    head, sep, tail = raw.rpartition(" type=")
    if sep and head.startswith("/") and tail and tail.isalnum():
        raw = head
    if raw.endswith(")"):
        head, sep, tail = raw.rpartition(" (")
        if sep and head.startswith("/") and \
                any(tail.startswith(marker) for marker in _LSOF_PAREN_ANNOTATIONS):
            raw = head
    return raw


def _lsof_error_token(raw: str | None) -> str:
    """A SPACE-FREE, length-capped token for an lsof capture error.

    The error travels inside receipt tokens (``reason=unknown:...`` on the
    per-removal gate line), so it is sanitised exactly like the ruling's
    reason tokens (whitespace -> ``_``, hard-capped).
    """
    return _ruling_token(raw)


def parse_lsof_fpn(
    stdout_text: str | None,
    stderr_text: str | None,
    returncode: int | None,
    *,
    timeout: bool = False,
) -> tuple[str, str | None, dict[int, list[str]]]:
    """Classify and parse ONE ``sudo -n lsof -Fpn`` capture.

    THE EXIT-CODE GOTCHA (stdout and stderr are captured SEPARATELY by the
    caller and BOTH are read here):

    * ``timeout=True`` (or no returncode)      -> ERROR ``lsof-timeout``;
    * ``rc >= 2``                              -> ERROR ``lsof-rc=<rc>``;
    * ``rc == 1`` with EMPTY stderr            -> COMPLETE (lsof's
      "no open files" exit — complete AND holder-free);
    * ``rc == 1`` WITH stderr content          -> ERROR
      ``lsof-warning:<tail>`` — a PARTIAL result is never a clearance;
    * ``rc == 0`` with EMPTY stderr            -> COMPLETE;
    * ``rc == 0`` WITH stderr content          -> ERROR ``lsof-warning:<tail>``
      (a capture that warns about what it could not stat is not a complete
      capture, whatever its exit code — "exits 0 => complete" is wrong as a
      standalone signal, which is why stderr is read at all).

    Returns ``(state, error, names_by_pid)``.  ``names_by_pid`` maps each
    ``p<pid>`` section to the ABSOLUTE names of its ``n<name>`` lines, in
    order: the trailing ``" (deleted)"`` suffix is stripped FIRST (a deleted
    file is still a hold source — the kernel keeps the inode alive), a
    NON-absolute pseudo-name (sockets, pipes, ``/proc/<pid>/exe``-style
    kernel-thread entries) is ignored, and every absolute name is resolved
    with ``os.path.realpath`` (an ``OSError`` while resolving — some
    ``/proc``-namespace names deny even readlink — keeps the RAW text rather
    than dropping the name: an unresolvable name is never silently cleared).
    """
    if timeout or returncode is None:
        return LSOF_ERROR, "lsof-timeout", {}
    rc = int(returncode)
    raw_tail = (stderr_text or "").strip()
    # NOTE: the sanitiser maps EMPTY to the placeholder "none", so the
    # emptiness test must run on the RAW tail — an EMPTY stderr is the
    # rc=1-complete signal, never a warning.
    err_tail = _lsof_error_token(raw_tail) if raw_tail else None
    if rc >= 2:
        suffix = f":stderr={err_tail}" if err_tail else ""
        return LSOF_ERROR, f"lsof-rc={rc}{suffix}", {}
    if err_tail:
        # rc 0 or rc 1 WITH stderr content: the capture is a PARTIAL result.
        return LSOF_ERROR, f"lsof-warning:{err_tail}", {}
    if rc == 1:
        # EMPTY stderr + rc 1: lsof's "no open files" exit — complete and
        # holder-free.  (The empty-output case below parses the same way.)
        return LSOF_COMPLETE, None, {}

    names_by_pid: dict[int, list[str]] = {}
    current: int | None = None
    for line in (stdout_text or "").splitlines():
        if line.startswith("p") and len(line) <= _LSOF_PID_LINE_MAX_CHARS:
            try:
                current = int(line[1:])
            except ValueError:
                current = None
                continue
            names_by_pid.setdefault(current, [])
        elif line.startswith("n") and current is not None:
            raw = line[1:]
            if raw.endswith(" (deleted)"):
                raw = raw[: -len(" (deleted)")].rstrip()
            # lsof appends its OWN annotations to some names (the ` type=KIND`
            # socket tail, the ` (readlink: <errno>)` unresolved-link tail):
            # they are lsof metadata, not pathname bytes.  Stripping them
            # keeps the real socket path (a socket open INSIDE a tree is then
            # a HOLDER, which is stronger than ignoring it), keeps a vanished
            # fd in the RACE class (like ENOENT on the /proc leg), and keeps a
            # mere annotation from poisoning every candidate into UNKNOWN.
            # F1 stays intact: a name that STILL fails normalise_path after
            # the strip is an UNKNOWN leg, never a silent skip.
            raw = _strip_lsof_annotation(raw)
            if not raw.startswith("/"):
                continue  # a pseudo-name is not a filesystem hold source
            try:
                resolved = os.path.realpath(raw)
            except (OSError, ValueError):
                # An unresolvable name keeps its RAW text (an unresolvable
                # name is never silently cleared) — and a ValueError (an
                # embedded NUL) can never escape the parse.
                resolved = raw
            names_by_pid[current].append(resolved)
    return LSOF_COMPLETE, None, names_by_pid


def _evaluate_captured_names(
    names: Sequence[str],
    tree: str,
    *,
    unparseable_reason: str,
    hold_leg: str,
) -> tuple[str | None, tuple[str, ...]]:
    """THE SHARED NAME SEMANTICS of the lsof leg and the privileged proof.

    ONE specification, ONE code path (the sibling proof must behave exactly
    like the lsof leg, so it calls exactly this):

    * an ABSENT (non-str / empty) name is skipped — not a leg failure;
    * a name that ``normalise_process_path`` REFUSES is UNPARSEABLE: it is
      returned as a reason (F1: never a clearance) and the walk continues;
    * every other name is realpath'd; a REALPATH FAILURE keeps the RAW text
      (the lsof-leg fallback: the name was captured by a privileged reader
      that could resolve what this parser cannot, and an unresolvable name
      is never silently cleared) and is still COMPARED;
    * the FIRST name AT or BELOW ``tree`` (component-wise) stops the walk
      and returns ``hold_leg``.

    Returns ``(hold_leg_or_None, unparseable_reasons)``.
    """
    unparseable: list[str] = []
    for source in names:
        if not isinstance(source, str) or not source.strip():
            continue
        if normalise_process_path(source) is None:
            unparseable.append(unparseable_reason)
            continue
        resolved, realpath_error = _realpath_hold_source(source)
        if resolved is None and realpath_error:
            resolved = source
        if path_is_within_process(resolved, tree):
            return hold_leg, tuple(unparseable)
    return None, tuple(unparseable)


def evaluate_lsof_occupancy(
    scan: LsofScan,
    tree_real_path: str,
    *,
    exclude_pids: Sequence[int] = (),
) -> OccupancyDecision:
    """The LSOF leg's verdict for ONE candidate tree (ALL uids).

    HELD iff a captured cwd of ANY pid resolves AT or BELOW the tree's REAL
    root, or an open-file path of ANY pid does — component-wise, REALPATH ON
    BOTH SIDES (the M9 ROOT-PREDICATE RULING, 2026-12-17): the tree's real
    root is resolved ONCE per decision here and every captured source is
    realpath'd before comparison.  A cwd STRICTLY ABOVE the tree root NEVER
    holds it — the former ancestor-cwd clause is DELETED, no special case
    for ``/``.  The pid set is ALL-UID: this leg is what sees the root-owned
    or foreign-uid holder the uid-scoped /proc leg excludes by construction.

    UNKNOWN iff the capture is not :data:`LSOF_COMPLETE` (an untrustworthy
    capture is never a clearance), the tree path is unparseable or its
    realpath fails (the same both-sides guards as the /proc leg), or an
    open-file source cannot be normalised (F1: an unparseable hold source is
    never a silent skip).

    THE REALPATH-FALLBACK ASYMMETRY (stated, and flagged for the front
    door): a captured name that cannot be realpath'd by the UNPRIVILEGED
    parser keeps its RAW text and is still COMPARED — the lsof capture's own
    M6 contract ("an unresolvable name is never silently cleared": the
    captured names are KERNEL-resolved by lsof itself, and the unprivileged
    parser merely cannot traverse a root-owned directory to confirm it).
    The /proc leg keeps the STRICT M9 §5 rule instead — a realpath failure
    on a NON-deleted source is a NAMED UNKNOWN leg (=> REFUSE).  The
    lsof leg cannot take the strict rule without becoming permanently
    UNKNOWN on any host with root-owned files, which would refuse every
    retirement at the per-removal gate.

    ``(deleted)`` NOTE (the M9 asymmetry, stated): the lsof capture is NOT a
    ``/proc`` LINK leg — a captured name whose trailing ``" (deleted)"`` was
    stripped in :func:`parse_lsof_fpn` keeps the strip-and-compare behaviour
    (a deleted name whose stripped path lies in the tree still HOLDS, the
    fail-closed side).  Only the /proc leg's cwd/fd LINK legs treat a
    ``(deleted)`` link as a CLEAR.

    ``exclude_pids`` carries the scanner's OWN process tree (self, its
    ancestors, and its TRANSITIVE descendants — the ``sudo``/``lsof``
    children the capture spawns): a scan must never hold itself.
    """
    tree = normalise_process_path(tree_real_path)
    if not tree:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason="lsof:tree-path-unparseable",
        )
    try:
        tree = normalise_process_path(os.path.realpath(tree)) or ""
    except (OSError, ValueError) as exc:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=f"lsof:tree-realpath-failed:{type(exc).__name__}",
        )
    if not tree:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason="lsof:tree-path-unparseable",
        )
    if scan.state != LSOF_COMPLETE:
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=f"lsof:{_lsof_error_token(scan.error or 'capture-untrusted')}",
        )

    excluded = {int(pid) for pid in exclude_pids}
    held_pids: list[int] = []
    hold_legs: list[tuple[int, str]] = []
    unknown_reasons: list[str] = []

    for pid, cwd in sorted(scan.cwd_paths.items()):
        if pid in excluded:
            continue
        hold, unparseable = _evaluate_captured_names(
            (cwd,), tree,
            unparseable_reason=f"lsof:pid={pid};leg=lsof-cwd:unparseable-path",
            hold_leg="cwd")
        unknown_reasons.extend(unparseable)
        if hold is not None:
            # NO ancestor-cwd clause: a cwd ABOVE the tree never holds it
            # (the M9 ROOT-PREDICATE RULING) — the direct test is the whole
            # predicate.
            held_pids.append(pid)
            hold_legs.append((pid, hold))

    for pid, paths in sorted(scan.open_paths.items()):
        if pid in excluded:
            continue
        hold, unparseable = _evaluate_captured_names(
            paths, tree,
            unparseable_reason=f"lsof:pid={pid};leg=lsof-fd:unparseable-path",
            hold_leg="fd")
        unknown_reasons.extend(unparseable)
        if hold is not None:
            held_pids.append(pid)
            hold_legs.append((pid, hold))

    if unknown_reasons:
        named = tuple(dict.fromkeys(unknown_reasons))
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=";".join(named),
            held_pids=tuple(sorted(set(held_pids))),
            unknown_reasons=named,
        )
    if held_pids:
        pids = tuple(sorted(set(held_pids)))
        return OccupancyDecision(
            verdict=OCCUPANCY_HELD,
            reason="lsof:pids:" + ",".join(
                f"{pid}:{leg}" for pid, leg in sorted(set(hold_legs))),
            held_pids=pids,
        )
    return OccupancyDecision(
        verdict=OCCUPANCY_NOT_HELD,
        reason="lsof:no-all-uid-holder",
    )


def merge_occupancy_legs(
    primary: OccupancyDecision | None,
    fallback: OccupancyDecision,
) -> OccupancyDecision:
    """THE STRICT MERGE of the two occupancy legs (M6 addendum, 2026-12-17).

    ``primary`` is the PRIVILEGED LSOF leg's verdict (ALL uids — the
    completeness lever); ``fallback`` is the UID-SCOPED /PROC leg's verdict
    (the tree owner's uid, under the front-door cgroup ruling — the
    owner-uid authority).  ``primary=None`` means the lsof leg DID NOT
    PARTICIPATE (the ``--proc-root`` TEST SEAM: a fixture proc root cannot
    drive a real-host privileged capture, and a test ``--lsof-fixture``
    never being provided leaves nothing to merge) — the fallback then
    decides ALONE.  A test-seam run is NOT a prod receipt; in prod the leg
    always participates and the strict merge always applies.

    THE MERGE IS STRICT — the stricter side decides a removal:

    * HELD if EITHER leg finds a holder (the holder pids are UNIONED);
    * UNKNOWN if EITHER leg is unknown (an lsof capture error never reads as
      "no holder"; an lsof success never masks a /proc leg error — and vice
      versa);
    * NOT_HELD (the only verdict the per-removal gate may act on) ONLY when
      BOTH legs are COMPLETE and holder-free.

    An UNRECOGNISED verdict on either side is UNKNOWN (never a clearance).
    The reasons are SPACE-FREE: they travel inside receipt tokens.
    """
    known = (OCCUPANCY_HELD, OCCUPANCY_NOT_HELD, OCCUPANCY_UNKNOWN)
    if primary is None:
        # The lsof leg did not participate (TEST SEAM): the fallback decides
        # ALONE — but STILL through the verdict gate (M12, 2026-12-17): an
        # UNRECOGNISED fallback verdict maps to UNKNOWN (fail closed) and is
        # never returned verbatim.  A None primary must not bypass the union
        # rule's guarantee that only HELD / NOT_HELD / UNKNOWN ever leave
        # this function.  The other fields ride through unchanged
        # (dataclasses.replace — same decision, verdict demoted).
        if fallback.verdict not in known:
            return replace(fallback, verdict=OCCUPANCY_UNKNOWN)
        return fallback
    primary_v = primary.verdict if primary.verdict in known else OCCUPANCY_UNKNOWN
    fallback_v = fallback.verdict if fallback.verdict in known else OCCUPANCY_UNKNOWN

    if primary_v == OCCUPANCY_HELD or fallback_v == OCCUPANCY_HELD:
        pids = tuple(sorted(set(primary.held_pids) | set(fallback.held_pids)))
        if primary_v == OCCUPANCY_HELD and fallback_v != OCCUPANCY_HELD:
            reason = primary.reason
        elif fallback_v == OCCUPANCY_HELD and primary_v != OCCUPANCY_HELD:
            reason = fallback.reason
        else:
            reason = f"{primary.reason};{fallback.reason}"
        return OccupancyDecision(
            verdict=OCCUPANCY_HELD,
            reason=reason,
            held_pids=pids,
        )

    unknown_reasons: list[str] = []
    if primary_v == OCCUPANCY_UNKNOWN:
        unknown_reasons.append(primary.reason)
    if fallback_v == OCCUPANCY_UNKNOWN:
        unknown_reasons.append(fallback.reason)
    if unknown_reasons:
        # Both legs' reasons now self-identify (the lsof leg's reasons
        # start with "lsof", the /proc leg's with "proc"); one leg's reason
        # verbatim when it is the ONLY unknown, both compound when neither
        # leg could answer.
        named = tuple(dict.fromkeys(unknown_reasons))
        reason = named[0] if len(named) == 1 else ";".join(named)
        return OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason=reason,
            held_pids=tuple(sorted(set(primary.held_pids) | set(fallback.held_pids))),
            unknown_reasons=named,
        )

    # Both legs COMPLETE and holder-free — the ONLY clearance.  Name BOTH
    # legs, the same way the HELD/UNKNOWN branches do, so a clearance is
    # as attributable as a refusal; keep the `or` fallback only for an
    # empty string.
    if primary.reason and fallback.reason:
        reason = f"{primary.reason};{fallback.reason}"
    else:
        reason = fallback.reason or primary.reason or "lsof-and-proc-complete-no-holder"
    return OccupancyDecision(
        verdict=OCCUPANCY_NOT_HELD,
        reason=reason,
    )


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4e — THE PRIVILEGED PID PROOF (the non-dumpable same-uid process)
# ─────────────────────────────────────────────────────────────────────────────

#: THE ONE ALLOW-LISTED READ-ONLY ARGV for a pid proof.  The ``--`` is
#: LOAD-BEARING: without it sudo parses ``-a``/``-p`` as ITS OWN options and
#: prints its usage (rc=1) instead of running lsof.  ``-a -p <pid>`` ANDs
#: the selection, so only THAT pid's open files are listed; ``+D <dir>`` is
#: never used (it re-walks a directory tree per process and timed out).
_PRIVILEGED_PROBE = ("sudo", "-n", "--", "lsof", "-a", "-p")


def privileged_probe_command(pid: int) -> tuple[str, ...]:
    """The ONE allow-listed read-only argv proving ONE pid's open files."""
    return _PRIVILEGED_PROBE + (str(int(pid)), "-Fpn")


def probe_unreadable_pid(
    pid: int,
    *,
    run_capture: Callable[[tuple], tuple],
    proc_root: str = "/proc",
    source: str = "sudo-lsof-p",
) -> PrivilegedPidProof:
    """Classify ONE privileged pid capture into a :class:`PrivilegedPidProof`.

    ``run_capture(argv)`` is INJECTED (the core never imports ``subprocess``)
    and returns ``(stdout, stderr, rc, timed_out)``.  The classification:

    * the EXISTING :func:`parse_lsof_fpn` decides the capture's trust: a
      spawn failure (rc is None, not a timeout), a timeout, rc >= 2, or
      stderr content is ERROR;
    * a COMPLETE parse with NAMES for this pid is :data:`PROOF_COMPLETE` with
      those names;
    * a COMPLETE parse with NO names (lsof rc=1 + empty stderr = "no open
      files") is only a proof when the pid is GONE from ``proc_root``
      (:data:`PROOF_VANISHED`); a LIVE pid always has at least its cwd, so
      zero names for a live pid is :data:`PROOF_ERROR`
      (``lsof-no-names-pid-alive``) — never a clearance.

    The pid's own proc directory is the only thing read from ``proc_root``
    (an existence check), so a fixture root models it exactly.
    """
    argv = privileged_probe_command(pid)
    stdout, stderr, rc, timed_out = run_capture(argv)
    if rc is None and not timed_out:
        # The runner could not even spawn: parse_lsof_fpn would call this a
        # timeout, but a missing sudo is NOT a race.
        return PrivilegedPidProof(
            pid=int(pid), state=PROOF_ERROR, source=source,
            error="sudo-probe-spawn-failed")
    state, error, names_by_pid = parse_lsof_fpn(
        stdout, stderr, rc, timeout=timed_out)
    if state != LSOF_COMPLETE:
        return PrivilegedPidProof(
            pid=int(pid), state=PROOF_ERROR, source=source,
            error=error or "sudo-probe-error")
    names = names_by_pid.get(int(pid)) or []
    if names:
        return PrivilegedPidProof(
            pid=int(pid), state=PROOF_COMPLETE, source=source,
            paths=tuple(names))
    # rc=1 + EMPTY stderr: lsof saw no open files.  For a LIVE process that
    # is impossible (its cwd is always open) => the capture could not answer.
    if os.path.isdir(os.path.join(proc_root, str(int(pid)))):
        return PrivilegedPidProof(
            pid=int(pid), state=PROOF_ERROR, source=source,
            error="lsof-no-names-pid-alive")
    return PrivilegedPidProof(pid=int(pid), state=PROOF_VANISHED, source=source)


def parse_pid_probe(
    payload,
    pid: int,
    *,
    source: str = "fixture",
) -> PrivilegedPidProof:
    """The TEST-SEAM fixture parser: ONE pid's proof from a JSON payload.

    ``payload`` is a mapping keyed by ``str(pid)`` ->
    ``{"state": "complete"|"error"|"vanished", "paths": [str...],
    "error": str?, "source": str?}``.  ANY malformation (a non-mapping
    payload, a bad pid key, an unknown state, non-list paths, a non-str
    element) is :data:`PROOF_ERROR` with ``pid-probe-fixture-invalid``: a
    broken fixture must never read as a clearance.
    """
    invalid = PrivilegedPidProof(
        pid=int(pid), state=PROOF_ERROR, source=source,
        error="pid-probe-fixture-invalid")
    if not isinstance(payload, Mapping):
        return invalid
    entry = payload.get(str(int(pid)))
    if not isinstance(entry, Mapping):
        return invalid
    state = entry.get("state")
    if state not in (PROOF_COMPLETE, PROOF_ERROR, PROOF_VANISHED):
        return invalid
    paths = entry.get("paths", [])
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        return invalid
    if state == PROOF_COMPLETE and not paths:
        # F3: an EMPTY "complete" proof is not a proof of anything: a live
        # process always has at least its cwd.  Fail closed.
        return invalid
    error = entry.get("error")
    if error is not None and not isinstance(error, str):
        return invalid
    entry_source = entry.get("source")
    if entry_source is not None and not isinstance(entry_source, str):
        return invalid
    return PrivilegedPidProof(
        pid=int(pid),
        state=state,
        source=entry_source if entry_source else source,
        paths=tuple(paths),
        error=error)


def unclassified_unreadable_pids(
    scan: OccupancyScan,
    owner_uid: int,
) -> tuple[int, ...]:
    """The pids a PRIVILEGED PROOF may classify, sorted.

    A pid qualifies when ALL hold:

    * its uid is KNOWN and equals ``owner_uid`` (a uid-UNKNOWN row is NOT
      included: its scope is unknown, so it is not classified by a proof);
    * it has leg read errors (an unreadable process);
    * it is NOT already exempt by the front-door cgroup ruling (the owner's
      ``init.scope`` leaf) — an exempt pid is out of scope and is never
      probed.

    A pid whose LEGS ARE READABLE is never in this set: a proof must never
    exempt a readable holder.
    """
    pids: list[int] = []
    for row in scan.rows:
        if row.uid is None or row.uid != owner_uid:
            continue
        if not row.leg_errors:
            continue
        if _pid_is_out_of_scope_by_cgroup(row.cgroup, owner_uid):
            continue
        pids.append(row.pid)
    return tuple(sorted(set(pids)))


def own_process_tree_pids(
    proc_root: str = "/proc",
    own_pid: int | None = None,
) -> tuple[int, ...]:
    """The scanner's OWN process tree, TRANSITIVE — the lsof leg's exclusion.

    ``_own_process_tree`` covers self + direct children + ancestors (the
    in-process /proc scan needs no more).  The LSOF leg SPAWNS descendants
    (``sudo`` -> ``lsof``), so its exclusion must walk the descendant tree
    TRANSITIVELY: its own ``sudo``/``lsof`` children must not hold a tree.
    The walk stops at PID 1 (init is not the scanner's tree) and is bounded
    by the same hop discipline as the ancestor walk.
    """
    pid = int(own_pid if own_pid is not None else os.getpid())
    excluded = _own_process_tree(proc_root, pid)
    # Transitive descendants: walk the ppid map downward from own_pid.
    children: dict[int, list[int]] = {}
    try:
        entries = [entry for entry in os.listdir(proc_root) if entry.isdigit()]
    except OSError:
        entries = []
    for entry in entries:
        ppid = _read_pid_ppid(os.path.join(proc_root, entry))
        if ppid is not None:
            children.setdefault(ppid, []).append(int(entry))
    queue = [pid]
    while queue:
        current = queue.pop()
        for child in children.get(current, ()):
            if child == pid or child <= 1:
                continue
            if child not in excluded:
                excluded.add(child)
                queue.append(child)
    return tuple(sorted(excluded))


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
    held: bool = False,
    held_by_name: bool = False,
    is_held: bool = False,
    hold: bool = False,
    held_by_marker: bool = False,
    hold_contents: "Sequence[str] | None" = None,
    hold_paths: "Sequence[str] | None" = None,
    held_paths: "Sequence[str] | None" = None,
    excluded_paths: "Sequence[str] | None" = None,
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

    # STANDING RECLAIM HOLD — a candidate named by a hold marker is never
    # eligible.  Fail closed: any signal (explicit flag, hold contents, or a
    # path set) blocks the candidate.
    held_flag = bool(held or held_by_name or is_held or hold or held_by_marker)
    _hc = hold_contents
    if _hc is None and hold_paths is None and held_paths is None and excluded_paths is None and not held_flag:
        try:
            _hc = collect_hold_contents(collect_hold_files([], []))
        except Exception:
            _hc = []
    if _hc is not None and not held_flag:
        try:
            if is_held_by_name(candidate, _hc):
                held_flag = True
        except Exception:
            held_flag = True
    for _set in (hold_paths, held_paths, excluded_paths):
        if _set is not None and not held_flag:
            for _p in _set:
                if _p == candidate or str(_p).rstrip("/") == str(candidate).rstrip("/"):
                    held_flag = True
                    break
    if held_flag:
        blockers.append("held-by-name")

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


# ─────────────────────────────────────────────────────────────────────────────
# The UID-SCOPED OCCUPANCY SCAN (READ-ONLY)
# ─────────────────────────────────────────────────────────────────────────────

#: The bound on the ancestor walk of the scanner's own process tree (hops).
_OCCUPANCY_ANCESTOR_HOPS = 64


def tree_owner_uid(tree_real_path: str) -> tuple[int | None, str | None]:
    """The tree OWNER's uid — the occupancy leg's SCOPE.

    Returns ``(uid, error)``.  A stat failure is an ERROR, never a default:
    the caller turns it into an UNKNOWN verdict, because "we could not read
    the tree's owner" is not "the tree is free".
    """
    path = normalise_process_path(tree_real_path)
    if not path:
        return None, "owner-uid:tree-path-unparseable"
    try:
        info = os.stat(path)
    except OSError as exc:
        return None, f"owner-uid-unreadable:{type(exc).__name__}"
    return int(info.st_uid), None


def _read_pid_uid(pid_dir: str) -> tuple[int | None, str | None]:
    """The process's REAL uid — the first field of the ``Uid:`` line in
    ``/proc/<pid>/status``.

    WHY ``status`` AND NOT THE LINKS: ``status`` is readable for processes
    whose ``cwd``/``exe``/``fd`` links are NOT — which is exactly the
    root-owned blind spot this leg scopes OUT.  Reading the uid first is what
    turns that blind spot into a non-event.

    THE FALLBACK: when ``status`` is ABSENT the pid dir's own owner is used.
    When ``status`` is present but UNREADABLE the uid is UNKNOWN — the
    fallback is for an ABSENT file, never for an unreadable one.
    """
    try:
        with open(
            os.path.join(pid_dir, "status"), "r", encoding="utf-8", errors="replace"
        ) as handle:
            raw = handle.read()
    except FileNotFoundError:
        try:
            return int(os.stat(pid_dir).st_uid), None
        except FileNotFoundError:
            return None, "pid-vanished"
        except OSError as exc:
            return None, f"owner-unreadable:{type(exc).__name__}"
    except OSError as exc:
        return None, f"status-unreadable:{type(exc).__name__}"

    for line in raw.splitlines():
        if not line.startswith("Uid:"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            try:
                return int(parts[1]), None
            except ValueError:
                return None, "uid-unparseable"
        return None, "uid-unparseable"
    return None, "status-no-uid-line"


def _read_pid_ppid(pid_dir: str) -> int | None:
    """The parent pid from ``/proc/<pid>/stat`` (field 4).

    ``None`` means UNREADABLE — and an unreadable ppid means the pid is NOT
    excluded from the scan (fail closed: it is scanned, and a scan that
    cannot place a process may still see it holding the tree).
    """
    try:
        with open(os.path.join(pid_dir, "stat"), "rb") as handle:
            raw = handle.read().decode("utf-8", "replace")
    except OSError:
        return None
    close = raw.rfind(")")
    if close == -1:
        return None
    fields = raw[close + 2 :].split()
    if len(fields) < 2:
        return None
    try:
        return int(fields[1])
    except ValueError:
        return None


def _own_process_tree(proc_root: str, own_pid: int) -> set[int]:
    """The scanner's OWN process tree: itself, its direct children and its
    ancestors.

    WHY: a scan that runs alongside a ``git -C`` on the same tree sees the
    scan's own child sitting in the tree and reports the tree as held — the
    ``git -C`` cwd trap.  The ancestors matter for the same reason: the
    scanner's parent chain is standing wherever the scanner was started.

    The walk is bounded (:data:`_OCCUPANCY_ANCESTOR_HOPS` hops) and STOPS AT
    PID 1 — init is not the scanner's tree.  (The pre-M9 comment pinned this
    to the ancestor-cwd clause; that clause is DELETED — under the ruled
    semantics init's ``/`` cwd could never hold a checkout anyway, and the
    exclusion stands for its own reason: a scan must never hold ITSELF.)
    """
    excluded = {own_pid}
    try:
        entries = [entry for entry in os.listdir(proc_root) if entry.isdigit()]
    except OSError:
        entries = []
    for entry in entries:
        if _read_pid_ppid(os.path.join(proc_root, entry)) == own_pid:
            excluded.add(int(entry))
    current = own_pid
    for _ in range(_OCCUPANCY_ANCESTOR_HOPS):
        if current <= 1:
            break
        ppid = _read_pid_ppid(os.path.join(proc_root, str(current)))
        if ppid is None:
            break
        if ppid == 1:
            break
        if ppid in excluded:
            break
        excluded.add(ppid)
        current = ppid
    return excluded


def _resolve_hold_source(raw: str | None) -> tuple[str | None, str | None]:
    """Resolve ONE hold source: strip, absolute-check, realpath.

    Returns ``(resolved, error)``:

    * the trailing ``" (deleted)"`` suffix is stripped FIRST — the caller
      decides what a deleted source MEANS per leg (the M9 RULING: a CLEAR on
      the /proc cwd/fd LINK legs, strip-and-compare on ``exe``/maps/cmdline
      and the lsof capture — see :func:`_deleted_link_clear`);
    * only ABSOLUTE paths are hold sources at all — anything else resolves
      to ``(None, None)`` (not a hold source, not a failure);
    * a REALPATH FAILURE (OSError, or ValueError on embedded NUL) returns
      ``(None, <ExcName>)`` — the caller records a NAMED LEG FAILURE =>
      UNKNOWN (fail closed, M9 ruling §5); it never raises out of the scan.
    """
    if not raw:
        return None, None
    text = raw.strip()
    if text.endswith(" (deleted)"):
        text = text[: -len(" (deleted)")].rstrip()
    if not text.startswith("/"):
        return None, None
    try:
        return os.path.realpath(text), None
    except (OSError, ValueError) as exc:
        return None, type(exc).__name__


def _realpath_hold_source(raw: str) -> tuple[str | None, str | None]:
    """Decision-time realpath of ONE hold source (M9: realpath BOTH sides).

    The leg readers already resolve at collection time; this is the
    comparison-time guarantee — a source that arrives unresolved (a
    hand-built row, a captured name) still resolves before it is compared,
    so a SYMLINK into the tree holds.  A failure is ``(None, <ExcName>)`` —
    a named leg failure, never a clearance, never a raise.
    """
    text = raw.strip()
    if not text.startswith("/"):
        return None, None
    try:
        return os.path.realpath(text), None
    except (OSError, ValueError) as exc:
        return None, type(exc).__name__


def _deleted_link_clear(raw: str | None) -> bool:
    """True when a LINK TARGET ends in ``" (deleted)"`` — the M9 CLEAR.

    THE M9 ROOT-PREDICATE RULING (2026-12-17), scoped LITERALLY to the
    ruling's wording: a ``cwd`` or ``fd`` LINK whose target ends in
    ``" (deleted)"`` does NOT hold the tree — the directory is already gone.
    It is a CLEAR (not a hold, not an UNKNOWN; counted as
    ``deleted_clears``).  ``exe``, the ``maps`` pathname, ``cmdline`` tokens
    and the lsof capture KEEP the strip-and-compare behaviour (a deleted
    name whose stripped path lies in the tree still holds — the fail-closed
    side): that asymmetry is the ruling's own wording, stated in the
    runbook §S4b and the module report.
    """
    if not raw:
        return False
    return raw.strip().endswith(" (deleted)")


def _resolve_hold_path(raw: str | None) -> str | None:
    """Resolve a hold source to an absolute real path — the LEG READERS use
    :func:`_resolve_hold_source`, which surfaces a realpath FAILURE as a
    named leg error (UNKNOWN, fail closed).

    The trailing ``" (deleted)"`` suffix is stripped FIRST — a deleted file
    is still a hold source ON THE STRIP-AND-COMPARE LEGS (``exe``, maps,
    cmdline, lsof — the kernel keeps the inode alive) — and only ABSOLUTE
    paths are hold sources at all.  A realpath FAILURE resolves to ``None``
    here.
    """
    resolved, _error = _resolve_hold_source(raw)
    return resolved


def _read_link(path: str) -> tuple[str | None, str | None, bool]:
    """``(target, error, vanished)`` for one symlink.

    ENOENT is VANISHED — the entry is gone (a race), not a blind spot.
    Anything else is an ERROR, and an error is UNKNOWN, and UNKNOWN refuses.
    """
    try:
        return os.readlink(path), None, False
    except FileNotFoundError:
        return None, None, True
    except OSError as exc:
        return None, f"{type(exc).__name__}", False


def _read_fd_paths(pid_dir: str, pid: int) -> tuple[tuple[str, ...], list[str], int, int]:
    """EVERY open file descriptor's target — ``(paths, errors, vanished,
    deleted_clears)``.

    The fd leg is what catches a process holding a file INSIDE the tree
    without its cwd being there (a daemon with the tree's config open, a
    build with the tree's output open).

    A resolved target that CANNOT BE NORMALISED (F1: interior whitespace in
    a legal POSIX filename) is a leg ERROR — ``unparseable-path`` — never a
    silent drop: a source the scan cannot parse is not a clear.  A REALPATH
    failure on a NON-deleted target is likewise a NAMED leg error (UNKNOWN,
    fail closed).  A target ending in ``" (deleted)"`` is a CLEAR — the M9
    ruling: the fd's file is already gone, so it neither holds nor is a
    blind spot (counted as ``deleted_clears``, telemetry only).
    """
    fd_dir = os.path.join(pid_dir, "fd")
    try:
        names = sorted(os.listdir(fd_dir))
    except FileNotFoundError:
        return (), [], 1, 0
    except OSError as exc:
        return (), [f"proc:pid={pid};leg=fd:{type(exc).__name__}"], 0, 0
    paths: list[str] = []
    errors: list[str] = []
    vanished = 0
    deleted_clears = 0
    for name in names:
        target, error, gone = _read_link(os.path.join(fd_dir, name))
        if error:
            errors.append(f"proc:pid={pid};leg=fd/{name}:{error}")
            continue
        if gone:
            vanished += 1
            continue
        if _deleted_link_clear(target):
            # THE M9 ROOT-PREDICATE RULING: a deleted fd LINK is a CLEAR.
            deleted_clears += 1
            continue
        resolved, realpath_error = _resolve_hold_source(target)
        if realpath_error:
            # M9 §5: a realpath failure on a NON-deleted source is a leg
            # failure => UNKNOWN — caught and named, never a raise.
            errors.append(f"proc:pid={pid};leg=fd/{name}:realpath-failed:{realpath_error}")
            continue
        if resolved and normalise_process_path(resolved) is None:
            # F1: a NON-EMPTY source that fails to normalise is an UNKNOWN
            # leg, never a clearance (recorded here so no consumer of the
            # row can see it as a clean miss).
            errors.append(f"proc:pid={pid};leg=fd/{name}:unparseable-path")
            continue
        if resolved:
            paths.append(resolved)
    return tuple(paths), errors, vanished, deleted_clears


def _read_maps_paths(pid_dir: str, pid: int) -> tuple[tuple[str, ...], list[str], int]:
    """Every mapped file under the tree — ``(paths, errors, vanished)``.

    A mapped file inside the tree is a hold source the cwd leg cannot see:
    the process may have opened it long ago and moved on.
    """
    maps_path = os.path.join(pid_dir, "maps")
    try:
        with open(maps_path, "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return (), [], 1
    except OSError as exc:
        return (), [f"proc:pid={pid};leg=maps:{type(exc).__name__}"], 0
    paths: list[str] = []
    errors: list[str] = []
    for line in raw.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        pathname = parts[5].strip()
        if not pathname or pathname.startswith("["):
            continue  # [heap], [stack], [vdso], [anon:...] — pseudo paths, not files
        if "\x00" in pathname or "\r" in pathname or "\n" in pathname:
            # THE M9 MAPS-GUARD FIX — this branch WAS UNREACHABLE (the
            # pre-M9 guard sat AFTER realpath, where a NUL had already
            # raised ValueError and CR/LF were consumed by splitlines()/
            # split()).  The hard refusals are now checked on the RAW
            # pathname BEFORE the resolver: NUL is the reachable
            # case (a NUL byte in the maps pathname field no longer crashes
            # the scan — it names the leg), CR/LF cannot survive
            # ``splitlines()``/``split(None, 5)`` on this file but are
            # checked anyway so the guard is TOTAL against the process
            # normaliser's hard refusals.  ``pid=<pid>;leg=maps:
            # unparseable-path`` is UNKNOWN — never a clearance.
            errors.append(f"proc:pid={pid};leg=maps:unparseable-path")
            continue
        resolved, realpath_error = _resolve_hold_source(pathname)
        if realpath_error:
            # M9 §5: a realpath failure on a NON-deleted source is a leg
            # failure => UNKNOWN — caught and named, never a raise.
            errors.append(f"proc:pid={pid};leg=maps:realpath-failed:{realpath_error}")
            continue
        if resolved is None:
            # The resolver drops NON-ABSOLUTE pathnames — and that is
            # correct here: the kernel prints an ABSOLUTE path for every real
            # file, so anything else in the pathname field is an in-kernel
            # pseudo-name (`anon_inode:[io_uring]`, measured on this host's
            # daemons) — the same class as `[heap]`, never a checkout hold.
            # A non-absolute string can never lie inside an ABSOLUTE tree, so
            # dropping it loses no hold evidence (it is NOT the F1 case).
            continue
        if normalise_process_path(resolved) is None:
            # F1 (kept — REACHABLE after the raw pre-check): an ABSOLUTE
            # pathname whose FS-resolved target carries CR/LF (legal POSIX
            # filenames the RAW maps line can never carry — the kernel
            # prints them, ``splitlines()`` splits them) fails the process
            # normaliser on the RESOLVED side.  UNKNOWN, never a clearance.
            errors.append(f"proc:pid={pid};leg=maps:unparseable-path")
            continue
        paths.append(resolved)
    return tuple(paths), errors, 0


def _read_cmdline_paths(pid_dir: str, pid: int) -> tuple[tuple[str, ...], list[str], int]:
    """Every ABSOLUTE-PATH token in the cmdline — ``(paths, errors, vanished)``.

    A relative token ("python3", "pytest") is not a path and is ignored; an
    absolute token is a hold source (a tree-local interpreter's path is how
    ENSEMBLE-49's blind spot shows up in a cmdline).

    The cmdline is ALSO A READ-HEALTH LEG: an unreadable cmdline is an
    unknown leg, not a silent skip.
    """
    cmdline_path = os.path.join(pid_dir, "cmdline")
    try:
        with open(cmdline_path, "rb") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return (), [], 1
    except OSError as exc:
        return (), [f"proc:pid={pid};leg=cmdline:{type(exc).__name__}"], 0
    paths: list[str] = []
    errors: list[str] = []
    for part in raw.split(b"\x00"):
        token = part.decode("utf-8", "replace").strip()
        if not token or not token.startswith("/"):
            # A RELATIVE token is a command name, not a path — a documented
            # SKIP (runbook §S4b item 3), never a leg failure: turning every
            # "python3" into an UNKNOWN would refuse every tree on every host.
            continue
        resolved, realpath_error = _resolve_hold_source(token)
        if realpath_error:
            # M9 §5: a realpath failure on a NON-deleted source is a leg
            # failure => UNKNOWN — caught and named, never a raise.
            errors.append(f"proc:pid={pid};leg=cmdline:realpath-failed:{realpath_error}")
            continue
        if resolved and normalise_process_path(resolved) is None:
            # F1: an ABSOLUTE token that fails to normalise is a source the
            # scan cannot parse — UNKNOWN, never a clearance.
            errors.append(f"proc:pid={pid};leg=cmdline:unparseable-path")
            continue
        if resolved:
            paths.append(resolved)
    return tuple(paths), errors, 0


def _read_pid_comm(pid_dir: str) -> tuple[str | None, str | None]:
    """The process's ``comm`` (``/proc/<pid>/comm``) — RULING EVIDENCE ONLY.

    ``comm`` is NEVER a predicate (any process may call itself ``systemd``);
    it is carried so an UNKNOWN refusal can NAME the process.  A read
    failure degrades the NAME, never the verdict: the classification uses
    the cgroup, and a pid whose cgroup cannot prove out-of-scope refuses
    either way.
    """
    try:
        with open(os.path.join(pid_dir, "comm"), "r", encoding="utf-8",
                  errors="replace") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return None, "comm-absent"
    except OSError as exc:
        return None, f"comm-unreadable:{type(exc).__name__}"
    text = raw.strip()
    if not text:
        return None, "comm-empty"
    return text, None


def _read_pid_cgroup(pid_dir: str) -> tuple[tuple[str, ...], str | None]:
    """The PATH FIELD of every hierarchy line in ``/proc/<pid>/cgroup``.

    WHY parse BOTH layouts: cgroup-v2 writes ONE ``0::<path>`` line; cgroup-v1
    writes several ``N:controllers:<path>`` lines.  Each line is split on ':'
    with ``maxsplit=2`` and the THIRD field is the path.  An empty or
    unparseable line is a FAILURE, not a skip (the leader's fail-closed
    addition): a cgroup the scan cannot fully parse cannot prove the pid
    out-of-scope.

    The cgroup file is readable for NON-DUMPABLE pids (verified on this host
    for pids 2327019/2327020 — the user systemd manager and ``(sd-pam)``),
    even though their cwd/exe/fd links are not — that asymmetry is what the
    front-door ruling rests on.
    """
    try:
        with open(os.path.join(pid_dir, "cgroup"), "r", encoding="utf-8",
                  errors="replace") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return (), "cgroup-absent"
    except OSError as exc:
        return (), f"cgroup-unreadable:{type(exc).__name__}"
    lines: list[str] = []
    for line in raw.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3 or not parts[2].strip():
            return (), "cgroup-line-unparseable"
        lines.append(parts[2].strip())
    if not lines:
        return (), "cgroup-no-lines"
    return tuple(lines), None


def _with_ruling_evidence(pid_dir: str, row: OccupancyPidRow) -> OccupancyPidRow:
    """Attach the ruling's evidence (comm + cgroup) to ONE row.

    Read ONLY for rows that would otherwise be UNKNOWN (an undeterminable
    uid, or leg read errors) — a fully readable same-uid pid is scanned by
    its legs and still HOLDS the tree, so it never pays for this read.
    """
    comm, comm_error = _read_pid_comm(pid_dir)
    cgroup, cgroup_error = _read_pid_cgroup(pid_dir)
    return OccupancyPidRow(
        pid=row.pid,
        uid=row.uid,
        uid_error=row.uid_error,
        cwd=row.cwd,
        exe=row.exe,
        fd_paths=row.fd_paths,
        maps_paths=row.maps_paths,
        cmdline_paths=row.cmdline_paths,
        leg_errors=row.leg_errors,
        vanished=row.vanished,
        deleted_clears=row.deleted_clears,
        comm=comm,
        comm_error=comm_error,
        cgroup=cgroup,
        cgroup_error=cgroup_error,
    )


def _scan_pid_legs(pid_dir: str, row: OccupancyPidRow) -> OccupancyPidRow:
    """Read the FIVE legs of ONE process and fold them into its row."""
    errors: list[str] = []
    vanished = 0
    deleted_clears = 0
    cwd: str | None = None
    exe: str | None = None

    target, error, gone = _read_link(os.path.join(pid_dir, "cwd"))
    if error:
        errors.append(f"proc:pid={row.pid};leg=cwd:{error}")
    elif gone:
        vanished += 1
    elif _deleted_link_clear(target):
        # THE M9 ROOT-PREDICATE RULING: a cwd LINK whose target ends in
        # ``" (deleted)"`` is a CLEAR — the directory is already gone; not a
        # hold, not an UNKNOWN, counted (telemetry only).
        deleted_clears += 1
    else:
        cwd, realpath_error = _resolve_hold_source(target)
        if realpath_error:
            # M9 §5: a realpath failure on a NON-deleted source is a leg
            # failure => UNKNOWN — caught and named, never a raise.
            errors.append(f"proc:pid={row.pid};leg=cwd:realpath-failed:{realpath_error}")
        elif cwd is not None and normalise_process_path(cwd) is None:
            # F1: a NON-EMPTY cwd that fails to normalise (interior
            # whitespace) is not a clear — an UNKNOWN leg.
            errors.append(f"proc:pid={row.pid};leg=cwd:unparseable-path")

    target, error, gone = _read_link(os.path.join(pid_dir, "exe"))
    if error:
        errors.append(f"proc:pid={row.pid};leg=exe:{error}")
    elif gone:
        vanished += 1
    else:
        # THE M9 ASYMMETRY (stated): ``exe`` KEEPS the strip-and-compare
        # behaviour — a deleted exe whose stripped path lies in the tree
        # still HOLDS (the fail-closed side); only the cwd/fd LINK legs are
        # clears.
        exe, realpath_error = _resolve_hold_source(target)
        if realpath_error:
            errors.append(f"proc:pid={row.pid};leg=exe:realpath-failed:{realpath_error}")
        elif exe is not None and normalise_process_path(exe) is None:
            errors.append(f"proc:pid={row.pid};leg=exe:unparseable-path")

    fd_paths, fd_errors, fd_gone, fd_deletes = _read_fd_paths(pid_dir, row.pid)
    errors.extend(fd_errors)
    vanished += fd_gone
    deleted_clears += fd_deletes

    maps_paths, maps_errors, maps_gone = _read_maps_paths(pid_dir, row.pid)
    errors.extend(maps_errors)
    vanished += maps_gone

    cmdline_paths, cmdline_errors, cmdline_gone = _read_cmdline_paths(pid_dir, row.pid)
    errors.extend(cmdline_errors)
    vanished += cmdline_gone

    return OccupancyPidRow(
        pid=row.pid,
        uid=row.uid,
        uid_error=row.uid_error,
        cwd=cwd,
        exe=exe,
        fd_paths=fd_paths,
        maps_paths=maps_paths,
        cmdline_paths=cmdline_paths,
        leg_errors=tuple(errors),
        vanished=vanished,
        deleted_clears=deleted_clears,
    )


def collect_occupancy_scan(
    proc_root: str = "/proc",
    *,
    exclude_pids: Sequence[int] = (),
    uids: Sequence[int] | None = None,
) -> OccupancyScan:
    """The UID-SCOPED process scan (READ-ONLY).

    Every pid's uid is read first; the FIVE LEGS are then read only for the
    pids whose uid is in ``uids`` (the tree owner's uid).  That ordering is
    the whole point of the leg: a root-owned process — whose links are
    permanently unreadable to an unprivileged run — is OUT OF SCOPE for a
    nea-owned tree, so its unreadable links are never a blind spot.

    OTHER-UID PROCESSES ARE OUT OF SCOPE BY CONSTRUCTION: a process running
    as another uid cannot hold a nea-owned checkout.

    The scanner's OWN process tree (self, direct children, ancestors) is
    excluded, so the scan can never hold itself.

    A proc root that cannot be listed is a ``scan_error`` — UNKNOWN, and
    UNKNOWN refuses.
    """
    try:
        entries = sorted(entry for entry in os.listdir(proc_root) if entry.isdigit())
    except OSError as exc:
        return OccupancyScan(scan_error=f"proc-census-unreadable:{type(exc).__name__}")

    excluded = {int(pid) for pid in exclude_pids}
    excluded |= _own_process_tree(proc_root, os.getpid())
    wanted = None if uids is None else {int(uid) for uid in uids}

    rows: list[OccupancyPidRow] = []
    vanished_pids: list[int] = []
    for entry in entries:
        pid = int(entry)
        if pid in excluded:
            continue
        pid_dir = os.path.join(proc_root, entry)
        uid, uid_error = _read_pid_uid(pid_dir)
        if uid_error == "pid-vanished":
            # THE ENTRY IS GONE (the listing won the race, the read lost it):
            # it contributes NOTHING and is counted, not refused.  A reaped
            # process holds nothing.
            vanished_pids.append(pid)
            continue
        row = OccupancyPidRow(pid=pid, uid=uid, uid_error=uid_error)
        if uid is None:
            # The pid's SCOPE is unknown: its legs are not read (the verdict
            # is already UNKNOWN), but the pid IS recorded — the refusal
            # names it.  THE FRONT-DOOR RULING's evidence (comm + cgroup) is
            # read here so the DECISION can classify it by cgroup.
            rows.append(_with_ruling_evidence(pid_dir, row))
            continue
        if wanted is not None and uid not in wanted:
            rows.append(row)
            continue
        row = _scan_pid_legs(pid_dir, row)
        if row.leg_errors:
            # An UNREADABLE same-uid process: the ruling's evidence decides
            # OUT OF SCOPE (the owner's user-manager unit) vs UNKNOWN =>
            # REFUSE, so it is read exactly for this class.
            row = _with_ruling_evidence(pid_dir, row)
        rows.append(row)

    return OccupancyScan(
        rows=tuple(rows),
        excluded_pids=tuple(sorted(excluded)),
        vanished_pids=tuple(sorted(vanished_pids)),
    )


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
    held_paths = None,
    excluded_paths = None,
    hold_contents = None,
    hold_files = None,
    hold_dirs = None,
    exclude_held: bool = True,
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

    held_set: set[str] = set()
    if held_paths is not None:
        for _p in held_paths:
            held_set.add(str(_p).rstrip("/"))
    if excluded_paths is not None:
        for _p in excluded_paths:
            held_set.add(str(_p).rstrip("/"))
    if hold_contents is not None:
        for _c in (hold_contents if not isinstance(hold_contents, str) else [hold_contents]):
            for _hp in extract_held_paths(_c):
                held_set.add(str(_hp).rstrip("/"))
    if hold_files is not None or hold_dirs is not None:
        for _f in collect_hold_files(hold_files or [], hold_dirs or []):
            try:
                with open(_f, "r", encoding="utf-8", errors="replace") as _fh:
                    for _hp in extract_held_paths(_fh.read()):
                        held_set.add(str(_hp).rstrip("/"))
            except OSError:
                continue
    if exclude_held and not held_set:
        try:
            for _f in collect_hold_files([], []):
                try:
                    with open(_f, "r", encoding="utf-8", errors="replace") as _fh:
                        for _hp in extract_held_paths(_fh.read()):
                            held_set.add(str(_hp).rstrip("/"))
                except OSError:
                    continue
        except Exception:
            pass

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
        if str(path).rstrip("/") in held_set:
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


# ─────────────────────────────────────────────────────────────────────────────
# STANDING RECLAIM HOLD — durable home (.agents/shared/maintenance/holds/)
# ─────────────────────────────────────────────────────────────────────────────
# Mirrors scripts/maintenance/disk_class_tmp_unattended.py so the eligibility
# core reads the same markers as a first-class input.  A candidate named by a
# hold marker is never eligible and never reported as reclaimable.

def _default_hold_dir() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        ".agents", "shared", "maintenance", "holds",
    )


def is_documentation_file(path: str) -> bool:
    base = os.path.basename(path)
    if base.lower().startswith("readme"):
        return True
    if base.lower().endswith(".md"):
        return True
    return False


def collect_hold_files(hold_files, hold_dirs) -> list[str]:
    files: list[str] = list(hold_files or [])
    for d in (hold_dirs or []):
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if os.path.isfile(p) and not is_documentation_file(p):
                    files.append(p)
    dd = _default_hold_dir()
    if os.path.isdir(dd):
        for name in sorted(os.listdir(dd)):
            p = os.path.join(dd, name)
            if os.path.isfile(p) and not is_documentation_file(p):
                files.append(p)
    seen = set()
    out = []
    for f in files:
        if f in seen:
            continue
        seen.add(f)
        out.append(f)
    return out


def collect_hold_contents(hold_files_list) -> list[str]:
    contents = []
    for f in (hold_files_list or []):
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                contents.append(fh.read())
        except OSError:
            continue
    return contents


_HELD_LINE_RE_ELIG = re.compile(r"^\s*(?:held\s+)?path\s*[:=]\s*(\S+)\s*$")


def extract_held_paths(content: str) -> list[str]:
    out = []
    for line in (content or "").splitlines():
        m = _HELD_LINE_RE_ELIG.match(line)
        if not m:
            continue
        val = m.group(1).strip()
        if val.startswith("/"):
            out.append(val)
    return out


def is_held_by_name(cand_real: str, hold_contents) -> bool:
    for content in (hold_contents or []):
        for held in extract_held_paths(content):
            if held == cand_real or held.rstrip("/") == (cand_real or "").rstrip("/"):
                return True
    return False

