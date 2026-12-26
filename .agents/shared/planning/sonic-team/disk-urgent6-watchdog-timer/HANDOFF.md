# HANDOFF-v2 — disk-urgent6-watchdog-timer (URGENT #6)

**Commission:** "DISK: one watchdog + one system schedule" (Emperor, 2026-12-26, "Go").
**Lane:** sonic-developer, standard path. **Integration branch:** `feature/disk-urgent6-watchdog-timer`.
**Pushed tip (fix attempt 1):** `1461996a158c3681faa8415c3f777b8ed7eab3ad` → `origin/latest`
(explicit refspec `fix/disk-urgent6-review-fixes:latest`; the pre-fix tip was `ea54be05f`).
**No tag, no stage, no promote** (fenced). The fix record follows the original seven sections.
**Base:** the worktree was cut at `897467dcf` (origin/latest had moved from the commissioned
`27e9bc8b7` by 2 docs-only combined-lane commits); the trunk moved AGAIN to `19f304445` during the
lane and was merged before the push (`34f1e4231` contains `19f304445`; zero file overlap).

## Files touched across modules

**M1 — the stale head** (4 files)
- `agents/maintenancer/skills-template/lane-disk-sweep.md` — the repo-file export (the head's body)
- `daemon/services/disk_watchdog/skill_head_guard.py` (NEW)
- `daemon/services/disk_watchdog/actuation.py` (the step-1.5 hook)
- `tests/unit/services/disk_watchdog/test_skill_head_guard.py` (NEW, 13 nodes)

**M2 — the window** (6 files)
- `daemon/services/disk_watchdog/{lane_state.py,storage.py,service.py,fences.py,config.py}`
- `tests/unit/services/disk_watchdog/test_self_check_void.py` (NEW, 797 L)

**M3a — the work-due metric** (19 files)
- `daemon/services/disk_watchdog/{stage_tree_census.py (NEW),liveness.py,service.py,engine_job.py,config.py}`
- `daemon/services/system_schedules/registry.py`, `daemon/services/settings_service.py`,
  `daemon/{config.py,constants.py}`
- `tests/unit/services/disk_watchdog/{test_aged_stage_trees.py (NEW),test_liveness.py,
  test_backstop.py,test_b2_review_rounds.py,test_config.py,test_h1_backstop_boot.py,
  test_k4a_static_pins.py,test_room_throttle.py}`
- `tests/unit/services/{test_disk_watchdog_liveness_metric.py,
  test_system_locked_settings_unit.py,test_system_schedules_registry.py}`

**M3b — the timer path** (7 files)
- `daemon/services/disk_watchdog/{evaluator.py,actuation.py,service.py}`
- `daemon/services/system_schedules/registry.py` (the seat's conduct text)
- `tests/unit/services/disk_watchdog/{test_timer_path.py (NEW, 16 nodes),test_run_now.py,test_trigger_matrix.py}`

**M4 + M6 — fail loud · guideline + pins** (7 files)
- `daemon/services/disk_watchdog/schedule_health.py` (NEW), `daemon/services/disk_watchdog/service.py`,
  `daemon/services/disk_watchdog/__init__.py` (docstring)
- `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md`, `docs/runbooks/disk-watchdog.md`
- `tests/unit/services/disk_watchdog/{test_fail_loud_health.py (NEW),test_trigger_matrix_pins.py (NEW)}`

**M5 — the sweep** (3 files)
- `daemon/services/disk_watchdog/stage_tree_leg.py` (NEW, 1117 L), `daemon/services/disk_watchdog/actuation.py`
- `tests/unit/services/disk_watchdog/test_stage_tree_leg.py` (NEW, 459 L)

**Fenced files touched by this lane:** NONE (`agents/.prompt-artifacts.sha256`,
`agents/{jober,project-manager,sonic-leader,adaptive-leader,leader,ari}/*`,
`daemon/tools/job_queue.py`, `daemon/tools/_tool_registry.py`, `.agents/tester/PACKS.md`,
`scripts/upgrade/*`, `daemon/tools/upgrade_tools.py`, `scripts/maintenance/retire_stage_trees.sh`,
`scripts/maintenance/worktree_retire.py` — all untouched; the trunk merge brought the combined
lane's versions of the fenced files in, which is not this lane authoring them).

## What changed

1. **A stale-skill-head lane can no longer be dispatched silently.** `skill_head_guard.py` READS
   (never writes) the body that would actually be served — replicating
   `SkillCloneService.clone_on_miss_sync`'s resolution (the gen-0 row if servable, REFRESHED from
   the bank template when its lineage is `bank_clone`; else the freshest servable sibling in the
   SAME scope; else NOTHING) — and compares it with the lineage head (`resolve_head_for_name`,
   name-only across scopes). Typed verdicts `OK` / `STALE_SKILL_HEAD` / `SKILL_HEAD_UNRESOLVABLE` /
   `SKILL_HEAD_UNKNOWN` (fail-closed). Hooked at step 1.5 of `Actuator.dispatch_reclaim_lane` —
   AFTER the verdict gate, BEFORE the dispatch lock / token burn / anchor reservation — so a
   refusal spends NOTHING.
2. **The repo template carries the head's body** (`v1.12.0`, sha256 `6ed1995deaefe66d75019855654554e3ef49a7e7a210b797541190b9ce152e30`, 94 238 B). The bank is seeded from the repo file, so this is what makes the head survive the next seed.
3. **A self-check-stopped lane releases its rule-6 anchor** instead of spending the 24 h window:
   `classify_self_check_stop` reads the lane's own PD-4a block (`status failed` + a summary
   starting `stale_delivery:`/`no_rm_batch`, 0 B), the anchor is VOIDED, the post-void backoff is
   armed 3600 → 7200 → 14400 → 21600 → 21600 s, the outcome `self-check-stop` is recorded and ONE
   alert names the lane/kind/markers/version/sha/anchor/deadline. A lane that DELETED bytes keeps
   its anchor; a PLAIN no-op lane does not void.
4. **A consecutive-void cap** (3) STOPS the automatic dispatch with a typed reason + ONE deduped
   critical notice; not time-based; a productive lane lifts it.
5. **The sampler publishes `ensemble_disk_watchdog_aged_stage_trees` on EVERY sample** (0 when
   nothing is due: stage worktrees past the 24 h floor by HEAD-commit age) and ONE combined
   `ensemble_disk_watchdog_work_due` (sustained breach OR aged ≥ 1). The system row's condition is
   that ONE metric (no OR logic in the condition model) and it RE-SEEDS AT BOOT (pinned).
6. **The timer path no longer mints an operator override** at a non-breaching level: `aged ≥ 1` →
   `mint_work_due(kind=stage-tree)` → the stage-tree leg under rule 6 + spacing + backoff + census;
   `aged == 0` → the typed "no work due" refusal, nothing dispatched. `trigger="manual"` is NEVER
   minted on the timer path and the seat's conduct text says so; the seat NEVER deletes (the LANE
   runs S1–S6).
7. **The backstop row's health is observable**: a never-published metric turns it RED and fires ONE
   critical notice; recovery emits one `resolved`. It observes and notices — `on_no_data=closed`
   is untouched and the row is never opened.
8. **The stage-tree leg rides the EXISTING close gate** (`retire_stage_trees.sh` /
   `worktree_retire.py`, dry-run default) with the 24 h floor applied as an ADDITIONAL PROTECTION
   (under-floor trees are `--protect`-ed), and its receipt carries the per-tree gate verdict + the
   gate's own reason string.

**THE BYTE EFFECT (explicit):** a stage-tree close FREES bytes because `git worktree remove`
DELETES the working-tree files. The S-gate has NO archive-first step (archive-first belongs to the
general worktree-reclaim path, not this gate). A same-filesystem move presented as reclaim frees
ZERO bytes and is forbidden by the leg's commission.

## What is UNTESTED

- NO live-DB / live-daemon leg for ANY module — every module was proven hermetically (no DB, no
  network, no daemon boot). The live DB was touched READ-ONLY (measurements + the dry pass).
- The stage-tree leg has NEVER executed in apply mode against the live volume — and per the dry
  pass it would remove NOTHING today (`RETIRE = 0`).
- The bank-row operator act (`skill_bank` 5fbdff22 `.content` := the head body) is NOT exercised by
  this lane — it is the operator's hand, and it is the ONLY piece with effect TODAY.
- M2's front-door dispatch-ledger anchor leg (`storage.latest_reclaim_lane_anchor`) is untouched and
  untested here — it already shipped.
- M2 does NOT touch `Actuator.dispatch_reclaim_lane`; the settle-by-outcome machinery
  (`add_done_callback` / compensated flag / shield) is UNMODIFIED and untested-by-this-lane (its
  own shipped tests still pass).
- M4's boot `ensure_backstop_schedule` failure path stays LOG-ONLY (named residual, not widened).
- **PRE-EXISTING RED, WITH EVIDENCE (not a claim):**
  `tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary` — observed RED on
  the BASE sha `897467dcf8b138acd004c0e2489e4facf3efe69d` (= origin/latest at lane start, BEFORE any
  lane commit) with `assert 'rollback-target' == 'staged-release'` (a LIVE-INVENTORY canary; it went
  stale when the release state advanced to current=v0.32.147 / previous=v0.32.145). GIT EVIDENCE the
  lane does not touch it: `git diff --stat 897467dcf..feature/disk-urgent6-watchdog-timer --
  scripts/maintenance/retire_stage_trees.sh scripts/maintenance/worktree_retire.py
  tests/unit/test_retire_stage_trees.py tests/unit/test_worktree_retire.py
  tests/unit/scripts/maintenance/test_stage_tree_retention.py` => EMPTY. Identical at the
  integration tip, at the M3a tip and on the merged+pushed tip.

## Known risks

- **THE AGED-TREES TRIGGER — FIXED IN FIX ATTEMPT 1, with the residual stated.** Before the fix the
  trigger defined work-due as `aged >= 1` (age alone), so `work_due` stayed 1.0 forever, the hourly
  row woke forever, each lane settled `no-op` and KEPT its anchor, and the cap never engaged — a
  perpetual wake. After the fix the published count is the **DRAINABLE** count (only the close
  gate's RETIRE-eligible members, via the ONE cached eligibility call), `work_due = sustained OR
  drainable >= 1`, and an all-KEEP/REFUSE aged set yields NO work-due (the timer path refuses).
  **Measured live after the fix (read-only probe): DRAINABLE = 2** — `wt-stage-v0.32.139` (74.9 h)
  and `wt-stage-v0.32.141` (57.7 h), both `superseded(version=…,current=v0.32.147)`, `clean`,
  `latest-contained`; **HELD BACK = 5** — `v032143` (37.5 h), `v032144` (22.1 h), `v032145`
  (19.4 h), `v032146-dwr` (16.5 h), `v032147-dwr` (15.1 h), all `keep-role:in-pipeline`.
  **The S1–S6 refusals were NOT weakened** — `.143`'s KEEP is a NOTICE naming the retention
  question (the Emperor's decision 5.2 on wi-ad45cf25, "retention PIN HOLD"), not the sweeper's.
  **RESIDUAL:** the stranded bytes (7.77 GiB across the 5 aged class members) are NOT freed by
  this lane — the two drainable trees are the ones the gate will actually remove on the next
  authorised dispatch; the three KEEP trees need the retention decision, not a code change.
- The `.144`/`.145`/`.146-dwr` trees the commission called "REGISTERED but ABSENT on disk" are
  PRESENT (Dec 25 builds) — a discrepancy against the brief's fact (g). All are UNDER the 24 h floor
  (15 h / 12 h / 9 h), so not candidates regardless.
- M2 cosmetic nit: the marker-list parser splits `[X, Y]` into `'[X'` / `'Y]'` (kind detection
  unaffected; the alert text is sloppy).
- M2's `void_streak_cap` rides the ARM-TIME config snapshot, not a managed settings key (an operator
  cannot tune it without a restart).
- M3a's census spawns THREE read-only git subprocesses per sample tick (60 s cadence, 30 s timeout).
  The K4(a) no-subprocess pin now carries ONE allowlisted file whose surface is AST-pinned to a
  single call site with fixed argv and exactly three read-only shapes — the net gate is STRONGER,
  but the census is the sole sanctioned subprocess in the package.
- M5's leg executes the repo's own tracked script's embedded python **in-process via `exec`**
  (rather than spawning a subprocess, which the K4(a) pin forbids). If the script's heredoc markers
  move, the leg reports an error instead of raising. It was validated against the live volume and
  reproduced the developer's verdict table byte-for-byte.
- `limits.disk_watchdog_stage_tree_repo` defaults to EMPTY: the census falls through to
  `ENSEMBLE_STAGE_TREE_REPO` and then a `.git` walk-up from the daemon cwd. On the live install the
  daemon cwd is the install dir (not a git repo) → the census is DISABLED and emits a caution
  notice. **The operator must set the key (or the env) at the promote for the aged-trees trigger to
  arm.** Intentional (no host path hardcoded) — but the trigger is inert until set.
- RULE 3 IS KIND-FILTERED (design §6, preserved NOT weakened): a live `disk-cleanup` lane does NOT
  suppress a `stage-tree` lane; rule 6's population-only 24 h window still serialises the dispatches.
- The M1 skill-head guard maps `KIND_LANE_SKILL` only for `disk-cleanup`, so it is a NO-OP for
  `stage-tree` (there is no stage-tree lane skill in the bank). Do not "fix" this by inventing one
  or weakening the guard.
- **The code parts take effect ONLY WITH THE NEXT RELEASE.** Nothing in this lane changes the live
  daemon today.

## How to verify

On the MERGED tree (any clean checkout at `34f1e4231` or later):
```bash
# 1. the widened honest scope (the narrow scope missed a red in this lane)
cd <tree> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/ tests/unit/services/test_disk_watchdog_liveness_metric.py \
  tests/unit/services/test_system_schedules_registry.py tests/unit/services/test_system_locked_settings_unit.py \
  tests/unit/routers/test_schedules_system_row.py tests/unit/routers/test_sources_system_owned_guard.py \
  tests/unit/services/test_gc_system_row_exemption.py tests/unit/services/test_retention_never_touches_system_row.py \
  tests/unit/services/test_schedule_row_class_unit.py tests/unit/services/test_schedule_run_now_service.py \
  tests/unit/test_disk_executor_family_declaration.py tests/unit/test_executor_family_declarations.py \
  -q -p no:cacheprovider
#   EXPECT: 854 passed, 0 failed (pre-fix tip ea54be05f was 821; base 897467dcf was 757)
# 2. the retire-path surfaces
#   EXPECT: 246 passed, 1 failed (test_real_inventory_partition_canary — PRE-EXISTING, see above), 1 skipped
# 3. PROOF 5 — the operator dry pass (REPORT ONLY; apply=False; NOTHING removed)
python3 scripts/maintenance/worktree_retire.py --dry-run --json --no-fetch \
  --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble --receipt-dir <scratch>
#   or the leg's own entry point: python -m daemon.services.disk_watchdog.stage_tree_leg --dry-run --json
#   EXPECT: KEEP=7, REFUSE=2, RETIRE=0 (the table in Known risks)
# 4. the pushed tip
git ls-remote origin refs/heads/latest   # => 34f1e4231568d2b1f5b76e1422e1695923955bfc (or a descendant)
```

## Bash-raises used

none — no command exceeded the 600 s default. The longest were the stage-tree dry pass (219 s) and
the retire-surface test scope (274 s), both inside the rule.

## Complexity self-assessment

**MEDIUM** — assessed after the explore + plan, BEFORE any dispatch (the fixed order). No handover
was raised; no override was needed. Out of HIGH because: every module is additive and bounded; the
destructive piece rides an EXISTING battle-tested gate (dry-run default) and may only ADD
protections; every semantic change runs in the STRICTER direction (the timer path now REFUSES when
no work is due, the void fires only on a POSITIVE self-check signal, `trigger="manual"` is never
minted on the timer path); and the worktree budget forced sequential modules in one worktree, so
there was no parallel-merge contention. Not LOW because: six modules across one 11k-line subsystem
(`service.py` touched by four of them), a new lane kind + mint + target agent, a new metric +
condition + managed key, a settle-path change next to the most delicate cancellation code in the
service, and a proof burden of five proof lines plus a live dry pass.

---

# FIX ATTEMPT 1 — the review wave (REVIEW: NEEDS-REVISION governing + TEST: PASS), M7 funded

**Fix base:** `ea54be05f` (the first pushed tip). **Fix branch:** `fix/disk-urgent6-review-fixes`.
**Fix tip:** `1461996a158c3681faa8415c3f777b8ed7eab3ad` → `origin/latest` (explicit refspec, no tag/stage/promote).

## Per-finding disposition (all 12)

| # | Finding | Disposition |
|---|---|---|
| 1 | The livelock is the lane's own defect (the trigger defines "work due" as `aged >= 1`, ignoring drainability) + the handoff under-counted (5 aged class members, not 3 — a NAME-based count against a CONTENT-defined class) | **FIXED.** (a) FIX-1a: the published count is the **DRAINABLE** count (only the close gate's RETIRE-eligible members); `work_due = sustained OR drainable >= 1`; all-KEEP/REFUSE ⇒ `work_due` false ⇒ the timer path refuses. The NAME-count regression is pinned (`wt-ram-guard-rederive-stage` at v0.32.140 and the undotted `v032145` registration ARE counted). (b) FIX-1b: `_void_streak_cap_reason` widened to **all** non-productive outcomes. (c) FIX-1b: the typed **`removed-nothing`** outcome releases the anchor **and** feeds the cap. The S1–S6 refusals were NOT weakened. |
| 2 | The M2 spec sentence was re-read ("a SELF-CHECK-STOP lane releases it" vs the spec's "a true no-op lane") | **LEADER-RATIFIED (2026-12-26), recorded verbatim:** releasing on a plain no-op would make the loop hourly, not daily — so a plain no-op KEEPS its anchor. The condition is satisfied: the plain no-op path no longer stays uncapped (the cap now covers every non-productive outcome). The leader-ratified pin asserts a plain no-op keeps its anchor AND feeds the cap. |
| 3 | M1 fail-OPEN at the seam (`_run_skill_head_guard` returns `None` → dispatch proceeds) | **FIXED (FIX-2).** The guard FAILS CLOSED: a None/error/exception maps to a REFUSING `SKILL_HEAD_UNKNOWN` verdict on EVERY path; pinned per path with no token burned and no anchor row written. The ordering claim is preserved (the guard precedes the lock / token burn / anchor reservation). |
| 4 | Undisclosed loop-thread blocking read — a SECOND census on the dispatch path, synchronous on the event loop, AFTER the anchor + token | **FIXED (FIX-2).** The dispatch path performs ZERO census calls; it reuses the cached census. Pinned with a spy. Disclosed here. |
| 5 | The leader's discrepancy, resolved mostly against the leader; the real gap is that ~8 GB stranded is never quantified | **RECORD CORRECTED + QUANTIFIED.** `.145`/`.146-dwr` ARE present (their registrations are undotted `v032145`, so a `v0.32.145` lookup misses them); `.140` is on disk as `wt-ram-guard-rederive-stage`. **Stranded bytes measured (`du -s --block-size=1`): 8,339,148,800 B = 7.77 GiB** across the 5 aged class members (`ari-room-stage` 1.66 GB · `v0.32.139` 1.69 GB · `ram-guard-rederive-stage` 1.66 GB · `v0.32.141` 1.66 GB · `v032143` 1.66 GB). |
| 6 | M2's "why 15:31Z was not voided": mechanism EVIDENCED, incident ASSERTED | **RECORDED AS STATED.** The mechanism is evidenced in code (only FAILED/DEAD void; a DONE/COMPLETED lane settles and never voids; an absent task row settles `unknown`). The incident specifics — anchor id=7, lane `50b7ba35`, the absent task row — have NO committed artifact and are **NOT-VERIFIABLE**; they are recorded as measured-on-the-live-DB-at-the-time, not as a verifiable claim. |
| 7 | M3 verified (one metric; drift contract includes `condition`; no new row; no timer in the evaluator; the timer path genuinely refuses) | **NO ACTION** (verified by the reviewer). |
| 8 | The health reads the REGISTRY definition, not the LIVE row — a deleted/never-minted row with a published metric reads green | **FIXED (FIX-2).** The health reads the LIVE row and turns RED when the row is ABSENT even if the metric is published. Pinned: row present + metric published ⇒ GREEN; row ABSENT + metric published ⇒ RED; metric never published ⇒ RED. |
| 9 | M5 verified — nothing weakened | **NO ACTION** (verified by the reviewer). |
| 10 | FENCES confirmed (40-file diff, no named surface) | **NO ACTION** (verified by the reviewer). |
| 11 | NOT-VERIFIABLE list (the 821/246 counts are the tester's surface; the Emperor's-words-verbatim pin; the dry-pass receipt not committed) | **RECORDED AS STATED.** The counts are re-verified by the tester (TEST: PASS, Leg A: 821/0). The Emperor's-words pin is a content pin with no independent source available to the reviewer. The dry-pass receipt is reproducible by the documented command and the leg's entry point, which now agree. |
| 12 | Complexity: MEDIUM is understated | **RE-ASSESSED AFTER THE FIX — see below.** |

## M7 — the drain-safe census (funded; folded into this fix)

- **The ONE eligibility call:** `stage_tree_eligibility.eligibility(...)` runs the **documented** close-gate command's decision core (`worktree_retire.py --dry-run --json --no-fetch`) **in-process**, and is **cached 6 h** (`TTL_S`) — the performance constraint is honored: the ~219 s classify is NOT run per 60 s sample tick; the per-tick publish only reads the cache and a cache miss never blocks the tick.
- **The divergence found and closed:** the leg's entry point ran the OTHER script's journal-derived ladder (`retire_stage_trees.sh`) and answered **RETIRE=0**; the documented command answers **RETIRE=2** (`.139`, `.141`) with `.143`–`.147` REPORT/`keep-role:in-pipeline`. The census AND the leg now consume the ONE call, so their tables agree. Pinned by a parity fixture + a mutation that reintroduces the divergence ⇒ RED.
- **Drain-safe semantics:** a KEEP/REFUSE member is RECORDED (id/path, HEAD-commit age, verdict, the gate's reason), EXCLUDED from the count, and RAISED AS A NOTICE once per `(path, verdict)` — no silent standstill. All-refused ⇒ `work_due=false` ⇒ the timer path refuses (no daily no-op dispatch, no hourly refused wakes).
- **Default stays INERT:** `limits.disk_watchdog_stage_tree_repo` unset ⇒ nothing fires.
- **Expected live state AFTER the fix:** `.139` and `.141` RETIRE-eligible (drainable **2**); `.143` KEEP — recorded + noticed, NOT retried hourly.
- **`.143`'s KEEP is a NOTICE naming the retention question** — it is the Emperor's decision 5.2 on wi-ad45cf25 ("retention PIN HOLD"), NOT the sweeper's.
- **The "successor-unproven" refusal for `.139`** existed because the journal knew only 29 promoted releases (hand flips were journaled as rollbacks). Urgent #1's accounting fix and an operator-attested promote make successors provable going forward.

## Re-assessed complexity (finding 12)

**HIGH** — re-assessed AFTER the fix, and the original MEDIUM verdict is kept visible rather than
softened. What the fix revealed: the lane added a **third authorisation leg** (work-due mint), re-seeded a **live row's condition**, and shipped a **perpetual-wake condition** whose predicate excluded the one outcome its own measurement predicted — a defect class the original verdict did not price. The fix adds a **fourth** moving part (a cached, in-process eligibility call that must agree byte-for-byte with an external CLI), a **fifth** (a typed outcome that releases an anchor and feeds a cap), and a **sixth** (a fail-closed seam across every dispatch path). The original verdict was MEDIUM because each module was additive and bounded; that reasoning missed that **additive parts can compose into a livelock**, which is precisely what happened. Recorded as HIGH with the original MEDIUM kept visible and the override attribution: the leader adjudicated the fix in scope rather than handing the lane up.
