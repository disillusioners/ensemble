# HANDOFF — sonic-team `ari-wedge-d7-d8-followup` — R2 (fix attempt 1) — v0.32.145 (stage-only, NO promote)

HANDOFF_PATH  = .agents/shared/planning/sonic-team/ari-wedge-d7-d8-followup/HANDOFF.md
R2 BASE       = 0422378dc9982303c5680e4607ee97a9e0d646fb  (= v0.32.144; tag peeled == origin/latest at dispatch)
BRANCH        = fix/ari-wedge-d7-d8-r2
TIP (code)    = c43dd8377563069ce5cd16f088d5ef4875a685e9   (the HANDOFF commit that follows it is DOC-ONLY)
FIX DELTA     = 0422378dc..c43dd8377 — 22 files, +2380 / -109
RELEASE DELTA = 3e626ed7a..c43dd8377 — 39 files, +7467 / -396
VERSION       = 0.32.145 (daemon/__init__.py:3, pyproject.toml:3, uv.lock:482, tests/test_api.py:231 — all four agree)
MERGES        = slots 1,2,3,4,5,6 then the slot-5 amendment — SEVEN `merge --no-ff`, ZERO CONFLICTS

## R2 (fix attempt 1) — scope, verdict blocks answered, provenance

**Why this round exists.** The R1 reviewer (sonic-reviewer 9ab54a7c) returned `REVIEW: NEEDS-REVISION` on
v0.32.144 with ONE BLOCKING finding — the `P-C-UNDISPATCHABLE` conjunct is SOURCE-AGNOSTIC, so a
legitimately-waiting CLASS-D delivery is dropped from the NON-ROOT completion count: the child is stamped
COMPLETED and reports "final" to its parent while its delivery is still queued, and `start_job` then ABORTS
the still-queued JobItem on the terminal instance (incident 777eff96's shape) — plus riders 2,3,4,5,8,10.
The R1 TESTER leg was **VOID**: the tester (b2a7ef1a) died at `turn_budget_exhausted` (recursion limit 300)
before producing any verdict. This round therefore carries BOTH the base-RED control and the GREEN-at-tip
evidence, measured — never quoted.

**Provenance.** The R1 developer (ac344b87) is COMPLETED and was deliberately NOT revived (revive is the D6
path on the live v0.32.142 daemon; this host has wedged revived instances 2/2). Its work was fully on
disk/git at `0422378dc`. The R1 tester's stray worktree `/home/nea/ensemble-src-wt-ari-d7d8-test` (detached
at 0422378dc, no KV claim row) was **ADOPTED** as this round's integration tree; its uncommitted WIP — two
untracked probe packs and a `PACKS.md` diff — was **RESCUED** to `/home/nea/ari-wedge-d7-d8-r2-rescue/` and
re-introduced properly by slot 4 (nothing dropped). The dead tester's scope-probe pack turned out to be the
reviewer's own reproduction harness: its PROBE 1 *is* the blocking finding, and it measured **RED at
0422378dc** — this round's base-RED control.

**Knowledge discipline.** Exactly ONE `explore()` at plan-open, distilled into the briefs (line-neutral
`child_reports.py` edits; the claim-gate rule "queued does not mean undispatchable"; the mandatory grace
bound; the PC-1..PC-10 pin vocabulary). One `experience()` record was written at the moment of learning
(the notice-family membership rule — see Named follow-ups).

## Files touched across modules

Read from git (`git diff --name-only <slot-base>..<slot-tip>`). Every module stayed inside its declared
DISJOINT file set — that is why all seven merges were conflict-free.

- slot 1 `undispatchable-narrow-src` @ `ed52f6f2a` — daemon/services/child_reports.py, daemon/services/report_delivery_recovery.py, daemon/manager.py
- slot 2 `undispatchable-pins` @ `c98c003c8` — tests/unit/services/test_child_reports_undispatchable_pending.py, tests/unit/services/test_report_delivery_recovery_idle_undispatchable_lane.py
- slot 3 `d7b-capacity-jobproc` @ `303b570b1` — daemon/repositories/job_queue/models.py, daemon/repositories/job_queue/repository.py, daemon/services/job_processor.py, daemon/services/job_queue_service.py, tests/job_queue/test_d7_paused_slot_accounting.py, tests/job_queue/test_job_processor.py
- slot 4 `packs-ledger` @ `112e6167d` — .agents/tester/PACKS.md, test/packs/ari_wedge_d7_d8_regression_unit_test.sh, test/packs/ari_wedge_d7_d8_child_reports_scope_probe_unit_test.sh (NEW), test/packs/ari_wedge_d7_d8_e2e_semantics_unit_test.sh (NEW)
- slot 5 `release-bump` @ `a4d2ffa63` — CHANGELOG.md, daemon/__init__.py, pyproject.toml, uv.lock, tests/test_api.py
- slot 6 `owner-tap-skip-reason` @ `84efe24d5` (LATE-ADDED — see Known risks 11) — daemon/services/disk_watchdog/owner_tap.py, tests/unit/services/disk_watchdog/test_owner_tap_mid_cycle.py
- integrator (this commit) — .agents/shared/planning/sonic-team/ari-wedge-d7-d8-followup/HANDOFF.md

UNION: **22 files, +2380 / -109**. `daemon/repositories/task/repository.py` is ABSENT from every module
diff — the D3 no-double-drive belt is byte-identical (measured at the final tip:
`git diff --stat 0422378dc..c43dd8377 -- daemon/repositories/task/repository.py` → EMPTY).
`daemon/services/job_queue_service.py` DID change (+143 / -3, slot 3's typed refusal) — the ONE file outside
the previous round's D3 boundary, permitted conditionally by the leader and disclosed in Known risks 7.

## What changed

**1 — BLOCKING, FIXED: the P-C-UNDISPATCHABLE exclusion is narrowed to the NOTICE family at the NON-ROOT
ladder.** The conjunct (`child_reports.py:4350-4356`, `~undispatchable`) is now call-site-gated by a ContextVar
switch (`_COMPONENT_D_APPLY_BROAD_UNDISPATCHABLE`, `:535`; `_undispatchable_call_site`, `:4713` ROOT = broad,
`:5699` NON-ROOT = narrow). The switch's DEFAULT is the SAFE value (narrow): a call site that forgets to set
it defers MORE, never completes early. The notice family (`_undispatchable_notice_sources`, `:436`) is the
existing watchdog discriminator (`_watchdog_notice_sources()`, imported at call time, never re-declared) PLUS
the three sources the previous round guarded: `system:schedule_fire_notify`, `disk_watchdog` and
`system:disk_watchdog_owner_tap` — the last is the source `daemon/services/disk_watchdog/owner_tap.py`
actually enqueues with, and omitting it re-opened the D8 wedge for the owner-tap class (measured: PROBE 2
`pending_tasks=1` where 0 is required). The exclusion's SQL is now two-layer (`_notice_family_exists_expression`,
`:552`: source OR the watchdog metadata keys), closing the divergence with `_is_watchdog_notice_row`.
The ROOT site keeps the BROAD exclusion deliberately — its own-queue `finalizer_counts_as_pending` leg is the
backstop that makes the root safe. The false comment ("the claim path can NEVER take it") is rewritten
truthfully: `queued` is the ORDINARY pre-admission state and the claim guard lifts the moment the dispatcher
admits the job — the conjunct is a grace-window heuristic, not a permanence claim.

**1b — the RDRS lane-8 mirror.** `_find_idle_undispatchable_candidates` (`report_delivery_recovery.py:4324`,
family read at `:4367`) mirrors the SAME family tuple, so the lane re-enters the completion path only for the
instances the guard would actually let through — it can no longer re-drive the drop.

**2 — FIXED: the owner-tap mid-cycle deferral records `skipped_reason="instance-busy"`.** Both mid-cycle
branches (`owner_tap.py:1308` notice path, `:1505` deleted-but-open holder path) now carry the operator's
machine-readable reason; `outcome` stays `"deferred-mid-cycle"` so the two deferral causes remain
distinguishable. All four deferral sites in the file now write the same key (`:1308`, `:1322`, `:1505`, `:1512`).

**3 — FIXED (minimum): the D7-B capacity invariant is documented and the resume-over-limit case is bounded.**
`job_queue/models.py:513-515` states the TRUE invariant: at most `concurrency_limit` holders COUNT at
admission time; the ROW count may exceed it (a paused holder keeps its row, new admissions take sparse slots);
a holder that RESUMES re-enters the non-paused count WITHOUT a capacity re-check, so the non-paused holder
count can reach `concurrency_limit + R` (R = paused-then-resumed holders). The resume path itself is NOT
changed (out of scope) — the seam a future fix must live in is named: `InstanceLifecycleService._resume_cascade_db_sync`.

**4 — FIXED: the job-processor no longer spins on a saturated queue, and the admit receipt is honest.**
`start_job`'s refusal is TYPED (`job_queue_service.py:273` `StartJobRefusalReason`, `:315` frozen
`StartJobRefusal` with a `queue_level` discriminator) and recorded on `JobQueueService.last_start_refusal`
(`:390`, `:5123`, `:5128`). The processor reads it job_id-guarded (`job_processor.py:903`) with no intervening
`await`, BREAKS the per-queue scan on a QUEUE-LEVEL refusal (capacity / project paused — every further head
fails the same way, `:1679-1681`) and CONTINUES on a PER-JOB refusal (not found / not QUEUED / cancelled /
instance terminal / the claim-gate sibling belt). MEASURED: a saturated queue makes **1 `start_job` attempt
per tick, down from 32**; phantom ADMIT receipts on refused attempts **4 → 0**; exactly one receipt after a
real start.

**5 — FIXED: the lane-8 re-entry follows the house convention.** It now carries `latest_msg_id or ""` and
`skip_repair=True` (`report_delivery_recovery.py:4412-4419`, `:4434`, `:4451`); `manager.py:13412` gained
`skip_repair: bool = False` (keyword-only) and forwards it. A duck-typed hook without the parameter degrades
gracefully, so the lane never crashes on a test stand-in.

**8 — FIXED: the CHANGELOG no longer overstates schedule-fire.** "DEFER, never DROP / the notice is re-queued"
is kept ONLY for the three paths where it is literally true (owner-tap, deleted-but-open holder, watcher
fan-out — re-derived on a later tick, re-offered, 6 h ledger not consumed); the schedule-fire truth is stated
plainly: THAT fire's receipt is GONE and only the NEXT RECURRENCE's notice is offered. Applied in place under
the house precedent (the cut `v0.32.144` tag is NOT re-cut).

**10 — FIXED: the ledger nits.** PACKS.md "the five NEW suites" → NINE; the regression pack's echo → "the nine";
this HANDOFF's header carries the real TIP/counts and the REAL merge order (1,2,3,4,5,6 + the slot-5 amendment).

### Fix-per-finding table (coordinates at the final tip `c43dd8377`)

| finding | file:line at tip | change | pin / mutant evidence (measured) |
|---|---|---|---|
| 1 BLOCKING | child_reports.py:436, :535, :552, :4350-4356, :4713, :5699 | notice-family narrowing; ROOT broad / NON-ROOT narrow; two-layer SQL; truthful comment | pin (i) RED at base / GREEN at tip; PROBE 1 `COUNT=1`,`child_still_running_defer`,`running`; PROBE 3 `[]`; M3 kills 3 |
| 1b | report_delivery_recovery.py:4324, :4367 | lane-8 mirrors the family | D8-K (api NOT a candidate), D8-L (notice IS) |
| 2 | owner_tap.py:1308, :1505 | `skipped_reason="instance-busy"` on both mid-cycle branches | new pin in test_owner_tap_mid_cycle.py; 104 passed across the owner-tap suites |
| 3 | models.py:513-515; repository.py:4022+ (comment) | true invariant + `concurrency_limit + R` bound + the named seam | docstring-truth pin + bound pin in test_d7_paused_slot_accounting.py |
| 4 | job_processor.py:903, :1679-1681; job_queue_service.py:273, :315, :390, :5123-5128 | typed refusal; queue-level BREAK; admit receipt only after a real start | 32 → 1 attempts/tick; 4 → 0 phantom receipts; 5 typed-refusal tests |
| 5 | report_delivery_recovery.py:4412-4419, :4434, :4451; manager.py:13412 | `latest_msg_id or ""` + `skip_repair=True` | lane pins; import-smoke on the real Manager |
| 8 | CHANGELOG.md:29 (v0.32.144 bullet) | schedule-fire truth; "defer, never drop" only where literal | reviewed against schedule_fire_notify.py:160-179 |
| 10 | PACKS.md header + regression pack:186; this HANDOFF | five → NINE; real TIP/counts/merge order | `grep` evidence in How to verify |

## What is UNTESTED

- **LIVE / POSTGRES: unexercised.** No live DB write, no daemon boot, no network, no systemctl, no live daemon
  restart — by design (stage-only, NO promote). The postgres-marked tests are deselected by the repo's own addopts.
- **The resume-path capacity re-check is NOT implemented** — only bounded and named (Known risks 12). A queue
  whose paused holders resume can run `concurrency_limit + R` non-paused holders; admission stays refused until
  the count falls back under the limit, but the over-limit window is real.
- **The feedback observer still tests `is None`** (`daemon/services/job_feedback_observer.py`) — correct today,
  and the named follow-up that would let `start_job` return the refusal directly and delete the side channel.
- **The deleted-but-open mid-cycle `skipped_reason` is not directly assertable from the public API** (the
  finding dict is local, not returned) — covered by code symmetry only (slot 6's own disclosure).
- **The real-daemon end-to-end notice minting** is covered by UNIT fakes only; the schedule-fire re-delivery is
  a SECOND CALL of the same function, not a wall-clock recurrence.
- **The terminal-write census fixture was NOT re-pinned** — it is red AT BASE too (Known risks 14).
- **The "37-file blast set" was NOT recoverable** — the inherited HANDOFF recorded the count but never the list.
  This round reconstructed a 36-file set (disclosed in How to verify) and compared failure-ID SETS.
- **`test_supersession_fence.py::…::test_no_unregistered_shadow_copy_exists`** and
  **`test_mission_reconciliation_sweep.py::…::test_the_stop_event_is_honored_mid_batch`** remain RED — inherited,
  proven identical at base and tip.

## Known risks

1. **The reclaim move-within-same-FS amplifier (TOP-PRIORITY FOLLOW-UP — NOT FIXED HERE, by explicit operator
   instruction).** The watchdog's reclaim lanes MOVE files into `/home/nea/reclaim-archive` on the SAME
   filesystem; a same-filesystem move frees ZERO bytes, so the cap leg's sustained-breach verdict never cleared,
   the owner-tap notices never stopped, the backstop kept spawning ari, and the D8 trap kept re-arming. If the
   watchdog is re-enabled without that fix, the notice storm returns and re-arms D8. Carried from R1 unchanged.
2. **Inherited reds, proven inherited.** The failure-ID SET at the final tip is BYTE-IDENTICAL to the base's
   (sha256 `e55a33f194d00ff5e1117721d4d7ae5a1b8be6d103162e94957880ec4408e58d`, 13 ids each): 11
   `tests/test_api.py` ids + the two above. ZERO delta — no regression introduced, no test silently hidden.
   The terminal-write census pair is ALSO inherited (red at base with the identical stale-anchor list).
3. **CORRECTED — the chat/FE shared predicate: the residual is now a DELAY on BOTH ladders, not a drop.**
   `daemon/sources/registry.py` (chat intake) and `daemon/routers/messages.py` (FE router) both gate the
   Task-free RAM-injection lane on `INJECTION_ELIGIBLE_STATUSES ∧ has_live_graph_task` — a TURN-IN-FLIGHT
   predicate, not an instance-status predicate, so in the trap state both mint a durable Task on a busy target.
   AFTER R2 the harm is a DELAYED message everywhere: the ROOT defers via its own-queue `message_queue` gate
   (`finalizer_counts_as_pending`), and the NON-ROOT now defers via the NARROWED `P-C-UNDISPATCHABLE` (a
   CLASS-D delivery is never excluded from the count, so completion waits until the delivery actually runs).
   The DROP the reviewer found — a non-root child stamped COMPLETED with its delivery still queued — is CLOSED
   and pinned (`test_d8a_non_root_queued_job_task_still_defers`, PROBE 1). The shared predicate itself is NOT
   changed; the named follow-up stands.
4. **The busy status set is still DUPLICATED in three files** (`owner_tap.py`, `alerts.py`,
   `schedule_fire_notify.py`); `daemon/constants.py` is SHA256-sealed. Carried from R1.
5. **R1's 11 dead compatibility aliases remain** (carried). R2 adds NONE — slot 1 removed the three it had
   drafted before merge, and the family-name table was reduced to the ONE name the RDRS lane reads.
6. **Semantic shift on the owner-tap delivery path** (carried): a notice is delivered only to a NON-BUSY,
   non-terminal owner; the R1 fixture re-pins (fixtures only, zero assertions deleted) still hold.
7. **DESIGN DEVIATION, disclosed: the typed refusal rides on an attribute, not the return value.** The leader
   asked for "a typed return from `start_job`"; slot 3 kept `JobItem | None` and records the typed refusal on
   `JobQueueService.last_start_refusal` because the other callers test `is None` and the D7 pins assert
   `assert_called_once_with("job-b")`. Sound in the single-threaded asyncio model (job_id-guarded, read with no
   intervening `await`), but it is NOT the literal ask. Named follow-up: migrate the observer, then return the
   refusal directly and delete the side channel.
8. **D7's scan bound is 32 blocked heads per tick** (carried): a queue with more than 32 consecutive
   unstartable heads still needs two ticks to reach a startable job.
9. **No `--f2-verified-closed` attestation was produced and none is implied.** F2 is open by design.
10. **Stage-only.** NOT promoted; the live daemon still carries D6/D7/D8 (it is v0.32.142). Nothing here is
    live until the operator runs the promote ceremony.
11. **PROCESS RISK (mine, disclosed): rider 2 was dropped by the R2 module split.** No module owned
    `owner_tap.py`, while slot 5's CHANGELOG already claimed the fix. Caught by checking the release note
    against the tree; slot 6 was added and merged LAST, and slot 5's count was corrected ("five" → "six").
    The CHANGELOG is now true, but the sequence is a reminder that a release note can describe work that does
    not exist — the tree is the authority.
12. **The resume-over-limit window is real:** `concurrency_limit + R` non-paused holders, R = paused-then-resumed.
    Bounded and documented; the fix seam is named (What changed 3). NOT fixed here.
13. **TRACED (the reviewer's open question): the fate of a PENDING task whose JobItem `start_job` ABORTS on a
    COMPLETED instance.** (corrected 2026-12-25) The claim gate excludes PAUSED/TERMINATED instances but NOT
    COMPLETED — and it does NOT whitelist a live set (running / paused / waiting_children); that triple is the
    `_LIVE_INSTANCE_NOT_EXISTS_GUARD` in `reconcile_turn_mirror`, a different site. The abort path transitions
    ONLY the JobItem (queued → done) and returns None; the PENDING Task row is NOT touched and is left
    ORPHANED until the recovery sweep cancels it — `JobRecoveryService.reconcile_drift_states` Pattern (d)
    ("orphan_pending_terminal_job"), via `cancel_pending_tasks_for_instance`, running on the recovery cadence
    (NOT at abort time; wired in `daemon/api.py`). No data loss, no double-drive — but an orphaned row is the
    residue. Named follow-up: cancel the Task in the abort path.
14. **The terminal-write census anchors drift further.** `child_reports.py` grew 7937 → 8074 lines (+137) in R2;
    `tests/job_queue/test_terminal_write_census.py` pins notify sites by line number (±5) and is RED AT BASE
    with the identical stale-anchor list (23 entries, `child_reports.py:3941` and `:5457` among them). This
    release did not break it and did not fix it — it moved two anchors further from their pinned positions.
    Named follow-up: re-pin the fixture (a separate, mechanical change).
15. **The RDRS lane's candidate set is a SUPERSET of the family's source set** (the metadata-key layer): a row
    carrying a watchdog metadata marker with a non-family source becomes a lane candidate. Consistent with the
    guard's two-layer semantics and count-neutral (such rows are already excluded by the unconditional
    NOTICES-EXCLUDED conjunct) — recorded, not a defect.

## How to verify

Run from the integration worktree `/home/nea/ensemble-src-wt-ari-d7d8-test` (or any checkout at `c43dd8377`).
ALWAYS the WORKTREE's own `.venv`; NEVER a bare full-suite pytest; scratch root OUTSIDE the tree;
`--ignore=tests/packs` with EXPLICIT paths; per-variable env scrub (never `env -u POSTGRES_*`); both sweep
pins (`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`); `ENSEMBLE_SELF_ENV=dev`;
`PYTHONPATH=$PWD`; import guard first.

    cd /home/nea/ensemble-src-wt-ari-d7d8-test
    PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__)"   # must print THIS tree
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_hotfix_regression_unit_test.sh
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_d7_d8_regression_unit_test.sh
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_d7_d8_child_reports_scope_probe_unit_test.sh
    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_d7_d8_e2e_semantics_unit_test.sh

MEASURED AT THE TIP (`c43dd8377`, and at `0ea829644` which differs from it ONLY by `CHANGELOG.md`):

| Leg | Command | Measured |
|---|---|---|
| Hotfix pack (no-double-drive belt) | `ari_wedge_hotfix_regression_unit_test.sh` | **`RESULT: PASS` — 78 passed** (33.24 s) |
| d7d8 regression pack (9 targets + the R2 pins) | `ari_wedge_d7_d8_regression_unit_test.sh` | **`RESULT: PASS` — 69 passed** (17.08 s; 62 at base → +7 with the R2 pins) |
| Scope-probe pack (pin i/ii/iii) | `ari_wedge_d7_d8_child_reports_scope_probe_unit_test.sh` | **`RESULT: PASS` — 4 passed**; PROBE 1 `COUNT=1` / `child_still_running_defer` / `running`; PROBE 3 `[]` |
| e2e semantics pack (D8-B/D8-C) | `ari_wedge_d7_d8_e2e_semantics_unit_test.sh` | **`RESULT: PASS` — 5 passed** (4.74 s) |
| Pin (i) at BASE `0422378dc` | the same scope-probe pack on a scratch checkout | **`RESULT: FAIL` — 1 failed, 3 passed**; PROBE 1 `COUNT=0` / `regular_child_completed` / `completed`; PROBE 3 selected the CLASS-D child |
| Pin (i) in the registered suite | the two R2 files | **27 passed** (22 original + 5 new; the 2 base-RED now green) |
| Mutant M1 (instance-status guard neutralized at ONE notice site) | scratch copy, `owner_tap.py` | **3 failed** — `test_run_busy_running_deferred`, `test_run_busy_waiting_children_deferred`, `test_run_defer_not_drop_no_ledger`; unmutated control 19 passed |
| Mutant M2 (head-only scan, `pending[:32]` → `pending[:1]`) | scratch copy, `job_processor.py` | **2 failed** — `test_d7_stale_owner_tap_head_does_not_starve_fresh_message`, `test_d7_advances_past_paused_head` |
| Mutant M3 (narrowed exclusion removed) | scratch copy, `child_reports.py` | **3 failed** — `test_d8i[owner_tap]`, `test_d8i[schedule_fire]`, `test_d8b_root_queued_job_task_does_not_defer` |
| Mutant M4 (positive control) | the unmutated tip | pin (i) PASSES — the narrowing is load-bearing in the intended direction |
| Blast radius by failure-ID SET | 36 explicit files (see the note below) | **tip 13 failed / 741 passed** (595.28 s); **base 13 failed / 726 passed** (647.63 s); **IDENTICAL SETS, sha256 `e55a33f1…` on both** |
| LEG-2 subset (the prior release's 14-file gate) | explicit paths | **1 failed, 277 passed** (217.94 s) — the failure is the inherited census debt, exactly the prior release's expectation |
| `tests/test_api.py` by-ID | explicit path | **11 failed / 36 passed** at tip AND at base — failure-ID SETS byte-identical (`e8f2d36d…`) |
| D3 belt | `git diff --stat 0422378dc..c43dd8377 -- daemon/repositories/task/repository.py` | **EMPTY — byte-identical** |
| Version agreement | the four sites | all read **0.32.145** |

**Blast-set reconstruction (disclosed):** the inherited HANDOFF recorded "37 files" but never the list. This
round ran a **36-file** set = the prior release's LEG-2 gate (14 files, recovered from the `ari-wedge-hotfix`
handoff) ∪ the previous round's 20 changed test files (`git diff --name-only 3e626ed7a..0422378dc -- tests/`)
∪ the two core completion-guard suites (`test_parent_completion_guard_pins.py`, `test_child_reports.py`).
Failure-ID SETS were compared, never counts.

**Scratch provenance:** every scratch leg ran on a `git archive` extract OUTSIDE the worktrees
(`/home/nea/ari-wedge-d7-d8-r2-scratch/{base-0422378dc,tip}`), with the integration tree's venv and
`PYTHONPATH=$PWD`; the pack's own import guard printed the scratch tree's `daemon/__init__.py` each time.
Scratch trees are plain directories, not worktrees — they carry no close-gate obligation and are removed at close.

## Bash-raises used

NONE. The frozen `[sonic-bash-rule-v1]` default (≤600 s per command) was never exceeded by a blocking call.
Every long leg ran under `proc_run` with an explicit timeout, never as a blocking bash call: the base blast
(647.63 s, 900 s cap), the final blast (595.28 s, 900 s cap), LEG-2 (217.94 s, 600 s cap). The stage's
FE-build and PyInstaller raises are recorded in the release report, not here.

## Complexity self-assessment

**Verdict: `medium` — assessed at plan-open, NOT softened, and NOT overridden.** Six modules with DISJOINT file
sets (the only reason all seven merges were conflict-free), each a single coder turn: a predicate narrowing
with a leader-pre-adjudicated shape, five pins, a typed refusal, a docstring/bound, a pack adoption and a
version bump. The heaviest item — the typed `start_job` refusal — touches the one file outside the D3 boundary
and was permitted conditionally. No handover was raised: nothing here needed a new subsystem, and the two
defects found mid-flight (the notice-family membership, the dropped rider 2) were both repairable inside the
existing split. The R1 assessment (`medium`, "borderline given the 681-line restructure") is not contradicted:
this round is smaller than the round it corrects.

## Per-site audit — every `enqueue_message_job` call site (carried from R1, UNCHANGED by R2)

The 16-row audit table stands as written in the R1 record (visible at `git show
0422378dc:.agents/shared/planning/sonic-team/ari-wedge-d7-d8-followup/HANDOFF.md`, lines 116-139). R2 changed
NO enqueue site: it narrowed a COMPLETION-GUARD conjunct, mirrored that narrowing in a recovery lane, and
added a machine-readable reason to two deferral branches. The classification rule is unchanged: **CLASS-N** =
a system-originated NOTICE that does not require a turn (watchdog + schedule notices) — must never mint a Task
on a busy target; **CLASS-D** = a DELIVERY that requires a turn (user messages, agent work, re-sends) — minting
a durable Task there is the designed behaviour.

## Named follow-ups

1. **TOP PRIORITY — the reclaim move-within-same-FS amplifier** (Known risks 1). Not fixed, by operator instruction.
2. **The messaging-layer default-deny invariant** (Known risks 3): an EXPLICIT OPT-IN for callers that genuinely
   need a durable task on a RUNNING instance, applied to the SHARED predicate of the FE router and the chat arm
   together. Assessed as unsafe for this release; deferred with that rationale, not silently omitted.
3. **Re-pin the terminal-write census fixture** (Known risks 14) — mechanical, separate change.
4. **The resume-path capacity re-check** (Known risks 12) — `InstanceLifecycleService._resume_cascade_db_sync`.
5. **Cancel the orphaned PENDING Task in the `start_job` abort path** (Known risks 13).
6. **Return the typed refusal directly from `start_job`** (Known risks 7) — migrate the feedback observer first.
7. **Hoist the busy status set into one home** (Known risks 4); **trim R1's 11 dead aliases** (Known risks 5).
8. **Close the `husk_recovery.py:1732` `parent_id` leg** (audit row 9); **D7's 32-head scan bound** (Known risks 8).
