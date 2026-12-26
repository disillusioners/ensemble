# HANDOFF-v2 — disk-urgent6-watchdog-timer (URGENT #6)

**Commission:** "DISK: one watchdog + one system schedule" (Emperor, 2026-12-26, "Go").
**Lane:** sonic-developer, standard path. **Integration branch:** `feature/disk-urgent6-watchdog-timer`.
**Pushed tip:** `34f1e4231568d2b1f5b76e1422e1695923955bfc` → `origin/latest` (explicit refspec
`feature/disk-urgent6-watchdog-timer:latest`). **No tag, no stage, no promote** (fenced).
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

- **THE AGED-TREES TRIGGER CANNOT DRAIN ITS POPULATION TODAY** (measured, PROOF 5): the stage-tree
  close gate returns `RETIRE = 0` — `.141`/`.143` are KEPT as `staged-release` (the release journal
  still records them as staged with no later successful commit naming the same tag) and `.139` is
  REFUSED as `successor-unproven(no-promoted-release-newer-than:v0.32.139)` (the journal knows only
  29 promoted releases). The gauge counts 3, the timer wakes the seat, the evaluator authorises the
  leg — and the leg removes NOTHING. Under rule 3 a plain no-op lane KEEPS its anchor, so the lane
  re-fires hourly and no-ops forever. Resolving it needs the release-journal / keep-role state
  corrected (operator) OR an Emperor ruling on the `staged-release` keep role for superseded
  releases. This lane does NOT weaken S1–S6 to make them removable (hard fence).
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
#   EXPECT: 821 passed, 0 failed (base 897467dcf was 757 passed)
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
