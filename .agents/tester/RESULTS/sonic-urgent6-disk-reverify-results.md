<!-- PROVENANCE HEADER — added by sonic-developer docs module 2026-12-26 -->
> **Provenance (URGENT #6-REPAIR, leader ITEM 6).**
> (1) Authored by the previous tester lane (26578784) in its verify tree
>     `/home/nea/ensemble-src-wt-sonic-verify-disk6` at `450d12577`, UNCOMMITTED there.
> (2) That lane's REVIEW verdict was FAIL — so this record is evidence of the dry pass
>     at `450d12577`, NOT a clean bill for that tip (the fail-open the review found is
>     what the URGENT #6-REPAIR wave fixed).
> (3) Carried into the repo unchanged in body by the sonic-developer's docs module on
>     2026-12-26 under commission URGENT #6-REPAIR (leader's ITEM 6).
> (4) sha256 of the ORIGINAL file as read from the verify tree:
>     `f28c8805310c685faf90133f52da78b1afd65d0652317e5a63bf03543eb6a0ed`
>     sha256 of the body below this header (must be equal):
>     `f28c8805310c685faf90133f52da78b1afd65d0652317e5a63bf03543eb6a0ed`

# Sonic Tester Results — URGENT #6 DISK — fresh re-verify of fix attempt 1

TEST: PASS

- **Tree:** `/home/nea/ensemble-src-wt-sonic-verify-disk6` (REUSED, not created)
- **HEAD under test:** `450d12577c54ea0edcb8b9dabaa3276ec793389e` (= `origin/latest`, leader-verified)
- **Fix base:** `ea54be05f` (the pre-fix tip) · **lane base:** `897467dcf`
- **Handoff read:** `.agents/shared/planning/sonic-team/disk-urgent6-watchdog-timer/HANDOFF.md` (250 L, FIX-ATTEMPT-1 record)
- **Merged diff:** `ea54be05f..450d12577` — 9 commits, 35 files, +2770/−192 (12 production files under `daemon/services/disk_watchdog/`, 23 test files)
- **Scratch:** every pytest run wrote OUTSIDE the tree (`mktemp -d` + `--basetemp`); no live DB write; no release cut/stage/promote; NO host-disk removal
- **Tree left at:** `450d12577` (HEAD unchanged), plus the two tester-owned additions below

## Untrusted artifacts carried in the tree (NOT part of this verdict)

| Artifact | Disposition |
|---|---|
| `.agents/tester/RESULTS/sonic-urgent6-disk-results.md` (untracked, a DEAD lane's results at the OLD tip `ea54be05f`) | READ for cross-reference only; NOT overwritten; my results are in THIS file |
| `tests/unit/services/disk_watchdog/test_zzz_sonic_livelock_probe.py` (untracked) | RUN as part of Leg A; it is the ONLY red in Leg A and is ignored per the commission; NOT counted |
| `tests/unit/services/disk_watchdog/test_zzz_sonic_positive_control.py` (untracked) | RUN as part of Leg A; 2 nodes PASS; excluded from the committed count |

## LEG A — REAL COUNTS (claim: 854 passed / 0 failed; pre-fix 821; base 757)

Command (the commission's scope verbatim + a scratch `--basetemp`):

```bash
cd /home/nea/ensemble-src-wt-sonic-verify-disk6 && env -u POSTGRES_DB -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/ tests/unit/services/test_disk_watchdog_liveness_metric.py \
  tests/unit/services/test_system_schedules_registry.py tests/unit/services/test_system_locked_settings_unit.py \
  tests/unit/routers/test_schedules_system_row.py tests/unit/routers/test_sources_system_owned_guard.py \
  tests/unit/services/test_gc_system_row_exemption.py tests/unit/services/test_retention_never_touches_system_row.py \
  tests/unit/services/test_schedule_row_class_unit.py tests/unit/services/test_schedule_run_now_service.py \
  tests/unit/test_disk_executor_family_declaration.py tests/unit/test_executor_family_declarations.py \
  -q -p no:cacheprovider --basetemp="$SCRATCH/pytest"
```

| Run | Result |
|---|---|
| As specified (INCLUDING the 3 untracked zzz nodes) | **856 passed, 1 failed** in 79.86 s — the 1 red is `test_zzz_sonic_livelock_probe.py::test_probe_timer_refire_cadence` (untrusted) |
| `--collect-only` (same scope) | **857 tests collected** = 854 committed + 3 untracked zzz nodes |
| COMMITTED scope only (the two untracked zzz probes excluded) | **854 passed, 0 failed** in 80.81 s |

**Divergence from the claim: NONE.** 854 passed / 0 failed is reproduced EXACTLY on the committed scope. The claim's arithmetic reconciles: 854 (committed) + 2 (untracked zzz positive-control nodes) = 856 passed, + 1 untracked zzz livelock red = 857 collected.

**The one red, named and attributed:** `test_zzz_sonic_livelock_probe.py::test_probe_timer_refire_cadence` fails with
`AssertionError: 'rule 6' in ('anti-runaway spacing: next automatic dispatch not before 2026-12-26T11:29:37.067132 (conse…')`.
Its SUBSTANCE still holds at this tip — the second hourly wake did NOT re-fire (`dispatched is False`); only the refusal-reason STRING differs (`anti-runaway spacing` instead of `rule 6`). The file is an untracked dead-lane probe and is not committed code, so it is not a net-new red.

## LEG B — THE TWO M7 SENSITIVITY MUTANTS (each MUST go RED)

### (i) REVERT the drain-safe eligibility filter → `test_drain_safe_census.py` RED

**Exact edit** — `daemon/services/disk_watchdog/stage_tree_census.py`, in `_drain_safe_split()` (the block at lines 249–266), replaced by:

```python
    # --- SONIC VERIFY MUTANT (M7-i): REVERT the drain-safe eligibility
    # filter — count by AGE ALONE again (the pre-fix behaviour). ...
    return list(aged_members), [], "", False
```

**Red (6 failed, 4 passed in 5.26 s):**

| Failing node id | Assertion |
|---|---|
| `test_drain_safe_census.py::test_all_refused_means_no_work_due_and_the_timer_refuses` | `AssertionError: an all-refused class must not be work due` / `assert 2 == 0` (count 2 where 0 is required) — **THE NAMED all-refused case** |
| `test_drain_safe_census.py::test_count_is_drainable_only` | count/refused split destroyed |
| `test_drain_safe_census.py::test_the_count_never_uses_the_age_alone` | an aged member with no verdict counted |
| `test_drain_safe_census.py::test_name_count_regression_pin` | the undotted `v032145` keep-role lost |
| `test_drain_safe_census.py::test_one_retire_eligible_means_work_due` | work-due mis-derived |
| `test_drain_safe_census.py::test_the_mutation_reverting_the_filter_goes_red` | the self-describing mutation pin |

**Restore:** `git checkout --` → sha256 `dd5f05ce4e27e6ab4c1403cc78eb0c286608c21df2ec83a610adb853a1d9b3ce` (unchanged) → re-run **10 passed** (GREEN).

### (ii) REINTRODUCE the eligibility divergence → `test_leg_parity_and_cap.py` RED

**Exact edit** — `daemon/services/disk_watchdog/stage_tree_leg.py`, in `dry_pass()` (the block at lines 943–964), replaced by:

```python
    # --- SONIC VERIFY MUTANT (M7-ii): the ONE eligibility call is BYPASSED.
    # The leg falls back to the executor's OWN embedded ladder ...
    elig_report = None
```

**Red (2 failed, 5 passed in 1.50 s):**

| Failing node id | Assertion |
|---|---|
| `test_leg_parity_and_cap.py::test_parity_documented_retire_makes_leg_retire` | `AssertionError` — the leg no longer says `retire` for the gate's RETIRE verdict |
| `test_leg_parity_and_cap.py::test_parity_mutation_divergence_red` | the leg now answers `verdict='refuse' … reason='successor-unproven'` — i.e. **the executor's own ladder, not the documented close-gate command** |

**Restore:** `git checkout --` → sha256 `e30c1bd9e9ad4d0544320f0fdef5b1e8e31c354851f9b3ed6ffbd1afcc7da8c5` (unchanged) → re-run **7 passed** (GREEN).

## LEG C — POSITIVE CONTROL + the pre-existing red

**Baseline GREEN:** `test_guard_fail_closed.py` + `test_fail_loud_health.py` → **25 passed** in 3.43 s.

**Counter-mutation M-C (the fail-loud health):** `daemon/services/disk_watchdog/schedule_health.py` — the `read_reason == "metric_never_published"` branch changed from `state="red"` to `state="green"`.
→ **2 failed, 9 passed**: `test_fail_loud_health.py::test_health_metric_never_published` (RED) and `::test_health_notice_red_once_and_recovery_resolves` (`assert 0 == 1` red notices). Restore sha256 `a7f985b9d770d785decaa9587443932f7cfefa7015a8ad7b4696edfcfc63f281` (unchanged).

**Counter-mutation M-A (the M1 fail-closed pin):** `daemon/services/disk_watchdog/actuation.py` — `if _guard_verdict is None:` → `if False and _guard_verdict is None:` (the dispatch layer's fail-closed on a MISSING verdict disabled).
→ **2 failed, 12 passed**: `test_guard_fail_closed.py::test_guard_module_unavailable_refuses` and `::test_none_guard_refuses_at_dispatch` (`assert True is False` — the dispatch PROCEEDED). Restore sha256 `d0b0c53a44415b39e9a028e9abe914605c7d767bde2cbc743eef4ca752449066` (unchanged).

**The pre-existing red is UNCHANGED and is the ONLY red on the retire surface:**
`tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary` → **RED** with the byte-identical signature recorded on base `897467dcf`:

```
AssertionError: role must be NAMED: KEEP  /home/nea/ensemble-src-wt-stage-v032145 role=rollback-target tag=v0.32.145 … reasons=rollback-target
assert 'rollback-target' == 'staged-release'
```

The lane does not touch that surface (`git diff --stat 897467dcf..450d12577 -- scripts/maintenance/retire_stage_trees.sh scripts/maintenance/worktree_retire.py tests/unit/test_retire_stage_trees.py tests/unit/test_worktree_retire.py tests/unit/scripts/maintenance/test_stage_tree_retention.py` → EMPTY). **Pre-existing, base-attributed, NOT a net-new red.** It is NOT in `.agents/tester/QUARANTINE.md` (it is documented in the handoff §"What is UNTESTED" as the pre-existing red with base evidence).

## LEG D — LIVE RE-PROBE (read-only; `apply=False`; NOTHING removed)

### (i) The leg's own entry point

```bash
cd /home/nea/ensemble-src-wt-sonic-verify-disk6 && env -u POSTGRES_DB -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_HOST -u DATABASE_URL PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m daemon.services.disk_watchdog.stage_tree_leg --dry-run --json
```

`apply=false · removed=false · ok=true · errors=[] · bytes_freed=null · runtime 18 s` — **9 verdicts, 2 RETIRE + 7 KEEP**:

| Tree | Verdict | Age | Protected | Gate reason |
|---|---|---|---|---|
| `wt-stage-v0.32.139` | **retire** | 75.2 h | no | `superseded(version=v0.32.139,current=v0.32.147),clean,latest-contained` (guard `unheld`) |
| `wt-stage-v0.32.141` | **retire** | 57.9 h | no | `superseded(version=v0.32.141,current=v0.32.147),clean,latest-contained` (guard `unheld`) |
| `wt-stage-v032143` | keep | 37.8 h | no | `keep-role:in-pipeline` |
| `wt-stage-v032144` | keep | 22.4 h | YES | `keep-role:in-pipeline` |
| `wt-stage-v032145` | keep | 19.7 h | YES | `keep-role:in-pipeline` |
| `wt-stage-v032146-dwr` | keep | 16.8 h | YES | `keep-role:in-pipeline` |
| `wt-stage-v032147-dwr` | keep | 15.3 h | YES | `keep-role:in-pipeline` |
| `wt-ari-room-stage` | keep | 102.7 h | no | `not-a-stage-class-member(…)` |
| `wt-ram-guard-rederive-stage` | keep | 63.9 h | no | `not-a-stage-class-member(…)` |

**DRAINABLE = 2** (`.139`, `.141`) ✓ — both `superseded(current=v0.32.147)`, `clean`, `latest-contained`.
**HELD BACK = 5** with `keep-role:in-pipeline` ✓ — `v032143`, `v032144`, `v032145`, `v032146-dwr`, `v032147-dwr`.
(Ages differ from the handoff's figures by ~0.3 h — the wall clock moved on since the lane's measurement; the set is identical.)

**The census's own drain-safe count, measured live (warm cache):** `count=2 · aged_count=5 · refused=3` — the 3 refused are `ari-room-stage` (`not-a-stage-class-member`), `ram-guard-rederive-stage` (`not-a-stage-class-member`) and `v032143` (`keep-role:in-pipeline`). A COLD cache returns `count=0` + `error="eligibility-cache-miss(the verdict is being refreshed out of band; no tree is drainable until it lands)"` — the fail-closed path, which returned in <1 s while the refresh landed 15 s later.

### (ii) The documented close-gate command

```bash
cd /home/nea/ensemble-src-wt-sonic-verify-disk6 && timeout 900 env -u POSTGRES_DB -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_HOST -u DATABASE_URL python3 scripts/maintenance/worktree_retire.py \
  --dry-run --json --no-fetch --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble \
  --receipt-dir "$SCRATCH/receipts"
```

Receipt `worktree-retire-receipt/v1`: `mode=dry-run · runtime_s=393.268 · repo=/home/nea/ensemble-src · latest_sha=450d12577… · retired=[] (NOTHING removed) · candidates=70 · blocked=44 · reported=13`. Stage class (7 trees):

| Tree | Gate verdict | Reasons |
|---|---|---|
| `wt-stage-v0.32.139` | **RETIRE** | `superseded(version=v0.32.139,current=v0.32.147)`, `clean`, `latest-contained` (held `unheld`) |
| `wt-stage-v0.32.141` | **RETIRE** | `superseded(version=v0.32.141,current=v0.32.147)`, `clean`, `latest-contained` (held `unheld`) |
| `wt-stage-v032143` / `-v032144` / `-v032145` / `-v032146-dwr` / `-v032147-dwr` | REPORT | `keep-role:in-pipeline` (held `unknown`) |

### DO THE TWO AGREE? — YES, on the RETIRE-eligible set

**Leg RETIRE-eligible = {`.139`, `.141`} (n=2) == Gate RETIRE-eligible = {`.139`, `.141`} (n=2).** Every one of the 7 stage-class trees carries an IDENTICAL verdict and an IDENTICAL reason string on both sides (`retire`↔`RETIRE`, `keep`↔`REPORT`, guard↔held). The divergence the prior tester measured at the OLD tip (`ea54be05f`: the leg's entry point answered RETIRE=0 from the executor's journal-derived ladder while the documented command answered RETIRE=2) is **CLOSED** at `450d12577`.

**The one remaining, DELIBERATE difference — reported, not a failure:** the two CONTENT-class members that are NOT in the gate's stage glob (`ari-room-stage`, `ram-guard-rederive-stage`) are RETIRE-eligible under the gate's GENERAL worktree ladder (`merged-into-latest,porcelain-empty,pushed`) while the leg reports them `keep / not-a-stage-class-member`. That is the documented design (`stage_tree_eligibility.py` docstring lines 45–51; `EligibilityReport.verdict_for()` lines 167–180): "a general-worktree verdict is NOT a stage-tree close-gate verdict", and such a member is never counted as drainable. The census confirms it — both are `refused` (keep), not counted.

## LEG E — THE PERFORMANCE CONSTRAINT (confirmed from the CODE, not by timing)

**The ~219 s close-gate classify is NOT run on the 60 s sample tick.**

| Item | Citation |
|---|---|
| **Cache key** | `key = (str(repo), install)` — `daemon/services/disk_watchdog/stage_tree_eligibility.py:436` (`eligibility`) and `:481` (`eligibility_cached`) — the (repo root, install root) pair |
| **TTL** | `TTL_S = 6 * 3600.0` — `stage_tree_eligibility.py:109`; freshness test `(now_ts - entry[0]) < TTL_S` at `:440` and `:486` |
| **Miss path** | `eligibility_cached()` — `stage_tree_eligibility.py:464-503`: on a stale/missing cache it calls `_request_refresh(key, repo, install)` (`:489`) and returns IMMEDIATELY with the last-known report (`:491`) or an empty report + `error="eligibility-cache-miss(…)"` + `stale=True` (`:492-503`) |
| **Out-of-band refresh** | `_request_refresh()` — `stage_tree_eligibility.py:506-544`: a `daemon=True` thread (`:539-544`) runs `_classify()` (`:519`) OFF the tick |
| **The blocking call** | `eligibility()` — `stage_tree_eligibility.py:417-461`, classifying at `:443` (`_classify` at `:336-411`, which runs the documented command's own `make_context`/`capture_occupancy`/`evaluate` in-process) |
| **The tick's reader** | `daemon/services/disk_watchdog/stage_tree_census.py:236` → `report = eligibility_cached(root)` — the READ-ONLY accessor; the census NEVER calls `eligibility()` (grep: the blocking call has exactly ONE production call site — `stage_tree_leg.py:947`, the leg's own dry pass, a DISPATCHED job) |
| **Tick cadence** | `sample_interval_s: int = 60` — `daemon/services/disk_watchdog/config.py:180` (consumed at `service.py:236`); the census runs on that tick at `service.py:489` |
| **Pins (tests)** | `test_drain_safe_census.py:400` `test_the_second_call_inside_the_ttl_does_not_reclassify` (the classify runs ONCE inside the TTL) and `:439` `test_a_cache_miss_never_blocks_the_tick` (asserts `elapsed < 1.0` while the stubbed classify sleeps 2 s) |
| **Live confirmation** | the cold census returned in <1 s with `count=0` + the cache-miss error and the refresh landed 15 s later; the leg's own synchronous classify took 18 s; the documented command took 393 s — all far above the 60 s tick, which is exactly WHY it must not be on it |

**Verdict: the constraint HOLDS.** No FAIL.

## The registered gate (gate-verifiable = registered)

- **Pack:** `test/packs/sonic_disk6_m7_verification.sh` (NEW, tester-owned) — 7 phases, 12 legs, SERIAL, hermetic, per-variable `POSTGRES_*` scrub, scratch outside the tree, mutants restored byte-exactly.
- **Registration:** `.agents/tester/PACKS.md` — ONE row, tagged `sonic`, block `<!-- sonic-disk6-m7-gate-20261226-begin -->`.
- **Last run:** 2026-12-26 @ `450d12577` → **RESULT: PASS** (12 legs PASS / 0 FAIL; pack exit 0), re-run twice green.

## NOT-VERIFIABLE (explicit)

1. **The live DAEMON was never booted** — no arm-time, no live tick, no live metric publication was exercised. Every product leg is hermetic (in-memory SQLite). The live legs are READ-ONLY measurements.
2. **The APPLY path was NOT exercised** — the stage-tree leg has never run in apply mode against the live volume, and nothing was removed by this lane (`retired=[]`, `removed=false`, `apply=false`).
3. **The release journal's ROLES are asserted, not re-derived** — the `keep-role:in-pipeline` verdicts depend on the live install root's release state (`current=v0.32.147`, `previous=v0.32.145`); a future promote will move them.
4. **The base-side re-derivation of the pre-existing red was NOT repeated** (per the commission: confirm only). The base evidence is the handoff's `git diff --stat 897467dcf..<tip>` over the retire surface (EMPTY) plus the prior tester's base run at `897467dcf`. This leg re-confirmed the red's IDENTITY and signature at the new tip, and the diff-emptiness at the new tip.
5. **No full-repository regression sweep** — the scope is blast-radius-bounded (the commission's 12 paths). The wider `tests/unit/test_retire_stage_trees.py` file was NOT run whole (only the one canary node), so a new red OUTSIDE the named scope would not be caught by this leg.
6. **The Emperor's-words-verbatim pin** (handoff finding 11) has no independent source available to a tester — content-only, NOT VERIFIABLE.
7. **The dry-pass receipt is not committed** — it is reproducible only by re-running the two commands above; the receipt I measured was written to a `/tmp` scratch dir and is not part of the repo.
8. **The 3 untracked dead-lane artifacts** were read and run but not adjudicated as committed code; the livelock probe's refusal-reason STRING differs from what it asserted (`anti-runaway spacing` vs `rule 6`) — its substance (the second wake does not re-fire) still holds, but the probe is not a committed gate.

## Anomalies observed (reported, NOT fixed — fixing code is the coders' job)

- **A1 (minor):** the leg's JSON reports `census_count=0` on a cold cache while its own verdict table says 2 RETIRE — the census's count is read through the never-blocking accessor (0 on a miss) and the leg then classifies synchronously for the verdicts. The DRAINABLE number is 2 (proven live, warm cache); the `census_count` field is the census's own fail-closed count at census time. Cosmetic, not a gate.
- **A2 (minor):** the untracked `test_zzz_sonic_livelock_probe.py` asserts the refusal string `rule 6` but the live refusal at this tip is `anti-runaway spacing` — a dead-lane probe pinned to the OLD tip's wording.
