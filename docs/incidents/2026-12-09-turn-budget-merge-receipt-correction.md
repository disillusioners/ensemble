# Turn-Budget Merge Receipt — Correction Note (2026-12-09)

**Date:** 2026-12-09
**Subject commit:** `b47c66580124f0380f09636d2cede30e9c108d1c` — *merge(turn-budget): land the turn-step-budget guard on origin/latest*
**Corrected claim:** the "per-node triage table / no verdict file survives on disk" paragraph of that merge message.
**Status:** correction only. The merge itself is unchanged and stays landed. Nothing is rewritten, force-pushed, or reverted.

---

## 1. The false claim, quoted, and what is actually true

The merge message says:

> "THE PER-NODE TRIAGE TABLE IS NOT IN THIS RECEIPT. The six rows with their class and
> evidence are not reproducible from the merging agent position: the head-leg scratch
> (`/tmp/headleg.Z6p9R1`) was deleted before this merge and **no verdict file survives on
> disk**. The table must be supplied by the tester. It is NOT fabricated here."

**The last two sentences are false.** A complete verdict artifact does survive on disk, at a
path the tester declared in its own report:

| what | where |
|---|---|
| report (8,513 B, mode 644, mtime 2026-12-09T07:48:34Z) | `/home/nea/turn-step-budget-headleg/REPORT.md` |
| sha256 of that report | `fd6731c48fa650641051528847161061b6f8ac78413e5f87547d5e51bdabb7e9` |
| the six-row triage table | `REPORT.md` lines 57–65 |
| bundle | **26 files**, `/home/nea/turn-step-budget-headleg/` (mode 700, outside every repo tree) |
| net-new vs the 3-run union (6 rows) | `netnew_vs_union.txt` (766 B) |
| net-new vs base stable (20 rows) | `netnew_vs_stable.txt` (2,281 B) |
| net-new ERRORS | `netnew_errs.txt` — **0 bytes** (zero) |
| base-flaky only (14 rows) | `baseflaky_only.txt` (1,515 B) |

The tester's own report closes with *"Evidence bundle: `/home/nea/turn-step-budget-headleg/`
(mode 700, outside every repo tree)"* — the declared path. The bundle was written to
`/home/nea` **on purpose**, precisely so it would outlive the ephemeral `/tmp` scratch.

**What went wrong, stated plainly:** the merging agent checked the one location it expected
to be empty (`/tmp/headleg.Z6p9R1`, correctly gone) and generalised that absence to the whole
filesystem. The refusal to *fabricate* the table was correct and stands; the error is only the
claim that it was **unobtainable**. An absence in one location is not an absence in the world —
and this one was published to a permanent branch, where a future reader would have been told to
go ask the tester for a table that already existed.

**House rule (for the record): read the DECLARED path before publishing that something is lost.**

---

## 2. The verdict's actual letter

From `REPORT.md` line 3, verbatim:

> **Verdict: NET-NEW REDS = 20 (FAILED) / 0 (ERROR) vs base stable sets — 0 ours.**

- vs base **STABLE** (277 FAILED / 60 ERROR): **20 net-new FAILED, 0 net-new ERROR**
- vs base **3-run UNION** (300 FAILED / 60 ERROR): **6 net-new FAILED, 0 net-new ERROR**
- **0 ours** — the lane footprint `1c606bd6e..51c495b1f` contains none of the six failing files.
- 14 of the 20 are **base-flaky** (present in `flaky_reds.derived.txt`; 1–2 of the base's 3 runs).
- **18** base stable reds **RESOLVED** at head.
- `tests/test_api.py::test_health_check` **PASSES** at head ⇒ no tree-mixing.
- 14,039 nodes vs base 14,035 (+4, one upstream file; the removed base id was green).

**The label is FAILED on the count.** "0 ours" is the qualifier, not a substitute for the
count. A receipt that reports only "0 ours" is the false-clean shape; the count and the cause
must travel together.

---

## 3. The six rows (verbatim from `REPORT.md` lines 57–65)

| # | node | class | evidence |
|---|---|---|---|
| 1 | `tests/test_chart_tools_reuse_integration.py::TestT1RealDispatchReviveWalk::test_second_call_revives_same_charter_via_real_enqueue` | PRE-EXISTING, context-sensitive | Fails at the BASE sha in the base's own surface; the base's partition masked it |
| 2 | `tests/unit/repositories/test_source_gc_repository.py::TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` | SURFACE ARTEFACT + upstream drift | git-based pin; base surface non-git ⇒ vacuous green |
| 3 | `tests/unit/test_maintenancer_agent.py::TestConventionCompliance::test_no_forbidden_system_tokens[one-time-task-ledger.md]` | UPSTREAM | `2fec73a8f` added `daemon/` at L50 of the maintenancer skill doc (base 0, head 1) |
| 4 | `tests/unit/test_nest_report_rest_route.py::TestAM1TheRouteSetPin::test_the_metrics_router_source_is_untouched_by_this_lane` | SURFACE ARTEFACT + upstream drift | same git-pin mechanism (the door gained a 4th route upstream) |
| 5 | `tests/unit/tools/test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms` | UPSTREAM | PASSES at base, FAILS at head; `8f82d4afe` re-pin makes preflight refuse the synthetic fixture |
| 6 | `tests/unit/tools/test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible` | UPSTREAM | same root cause as #5 (`assert 'refuse' == 'arm'`) |

Both blamed upstream commits (`2fec73a8f`, `8f82d4afe`) are **already ancestors of the
pre-merge tip `d2a32989e`**, so those reds are pre-existing on the tip today, merge or not.

---

## 4. The 7-vs-6 bucket sum — RECONCILED (arithmetic defect, not a missing red)

The summary bucket line read *"0 ours / 4 upstream / 2 surface-artefact / 1 pre-existing"*
= **7 counted over 6 rows**. Measured from the surviving files:

- **Two of the six rows are dual-labelled** (`SURFACE ARTEFACT + upstream drift`): #2 and #4.
  One dual-labelled row was counted in **both** the upstream and the surface-artefact bucket.
  Label tally in the table: **1** PRE-EXISTING, **2** SURFACE ARTEFACT + upstream drift,
  **3** UPSTREAM ⇒ 1+2+3 = 6 rows; **4+2+1 = 7 counted**. That is the whole discrepancy.
- `baseflaky_only.txt` (14) and `netnew_vs_union.txt` (6) are **disjoint** — overlap **0**.
- Their union is **20**, and it **exactly equals** `netnew_vs_stable.txt` (20):
  `0` rows in the union but not the stable set; `0` rows in the stable set but not the union.
- ⇒ **14 + 6 = 20, unexplained rows 0, extra rows 0. THERE IS NO SEVENTH RED AND NO UNLISTED RED.**

**Lesson:** a dual-labelled row breaks a bucket sum. A partition needs a primary-class column,
or an explicit "counted once, as X" rule.

---

## 5. Merge identity and the four safety legs (re-measured on the merged tree)

- **Merged sha == measured sha.** Merge parents `d2a32989e` + `51c495b1f`; `51c495b1f` is
  exactly the sha the head leg pinned. `06a2ba3e5` is **not** an ancestor ⇒ nothing unmeasured shipped.
- **Merge tree `8462bad01c3687c5e3410b717c07b27181f36336`**, and `git diff 51c495b1f 8462bad01c`
  → **0 files**: *the subject measured IS the subject merged.*

| leg | result |
|---|---|
| four agent metas byte-identical to the pre-merge tip | **IDENTICAL ×4** (`93267e31`, `c6800b23`, `b99ce4db`, `8f4b5d50`) — the ×7 rides no further |
| redaction absent from `daemon/graph.py` | **0** hits for `tok in work_path`; the only occurrence anywhere is the quoted REJECTED patch inside the guard test's xfail reason (the **pinned leak**, intended) |
| no absolute `recursion_limit` | **0** metas; `graph_recursion_limit: int = Field(default=100)` unchanged |
| `turn_step_budget` default / mode | `default=240`, `report`; wiring test asserts 240 |

**A merge is not a promote.** Verified directly against the deployed install (read-only):

- `releases/current` resolves to **`v0.32.38`** — unchanged by this merge.
- deployed `config.yaml` line 206: **`graph_recursion_limit: 300`** — unchanged.
- each of the four deployed metas (`developer`, `developer[v2]`, `wanderer`, `architect`):
  **0 occurrences** of `recursion_limit_multiplier` — the key does not exist there at all,
  so the deployed ceiling is the 300 base and no ×7 applies live.
- **0 occurrences** of an absolute `recursion_limit` key in those four deployed metas.

**The guard is in the tree; the live ceiling did not move.** No tag, no version bump, no
release cut, no restart, no promote.

> **Not verified here, therefore not asserted:** a release-journal `current/previous/in_flight`
> triple was reported upstream as `v0.32.38 / v0.32.35 / None`. No release-journal file is
> present at any path reachable from the install root under this reader, so that triple is
> **quoted, not re-measured**, and this note does not rely on it. The deployed-release claims
> above stand on their own evidence.

---

## 6. The dropped commit `06a2ba3e5` (also recorded in the merge message — kept in both places)

`06a2ba3e5d368c1712fb9bfd062391733efad1e4` — *test(turn-budget): quote the rejected Fix-1
redaction in the H8 xfail reason* — was orphaned at **07:59:01Z** by an **authorised**
`git reset --soft 51c495b1f` (the lane leader's stand-down of the developer's revert-half),
performed only after proving `git diff 91f0fe0d6 51c495b1f -- tests/unit/test_turn_step_budget_guard.py`
was EMPTY. It was **never pushed**:

- delta: **1 file, +8/−1**, all 9 changed lines string literals, **0** code lines, **0** test
  defs, **0** markers changed;
- the file is **absent from the frozen 510-file RUNSET**;
- content already met by `91f0fe0d6` (docstring quotes the patch; reason names the rejected variant).

It now survives as an object reachable from **no ref**. Its content is safe in this note and in
the merge message. **Standing rule: anchor an outgoing commit before moving a HEAD or resetting a branch.**

---

## 7. Two house-wide findings about the instrument (not about the code)

1. **The frozen 510-file RUNSET contains none of the lane's own new test files** —
   `test_turn_step_budget_{guard,wiring,label_fallback}`, `test_developer_recursion_multiplier`,
   `test_observer_channel`, `test_recursion_error_classification`: **0 occurrences each**. The
   runset structurally **cannot** see a lane-introduced failure in the lane's own tests. The
   lane's separate run — **228 passed, 2 xfailed, rc=0** — is what covers them.
2. **The baseline was measured on a non-git surface.** `/tmp/base_clean` is a `git archive`,
   not a repo, so its git-pin tests were **vacuously green** at base and failed in the clone
   where git works. The merge tree *is* a repo; that asymmetry is structural. ⇒ **"net-new"
   against that baseline is over-counted by the baseline's own blindness.**

Both are facts about the instrument, not the code. A receipt that names them is the deliverable;
one that hides them is the same false clean wearing different clothes.
