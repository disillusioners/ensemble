# RAM-guard admission hotfix — independent verification gate

**Date:** 2026-12-10 (UTC) · **Tester instance:** `a496a530-4bdc-4e8c-9a70-fc1af1d73111`
**Subject:** commit `831f746b6e3b6dfab9f80d291ed1683e9642a099` (parent `c113e00cd14cbf69139633d2778f3ee3b7949b9f` = remote v0.32.48), branch `fix/ram-gate-reservation`
**Worktree:** `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-ram-gate-reservation`
**Design:** `.agents/shared/planning/ram-gate-reservation/architecture-recommendation-v2.md`
**Host:** macOS darwin arm64 · Python 3.13.3 · pytest 9.0.2 · pytest-timeout 2.4.0 · xdist 3.8.0 · `timeout` = `/opt/homebrew/bin/timeout` (GNU coreutils 9.10)

## Verdict

> **`831f746b6` alone: DO NOT SHIP AS-IS** — the production change is verified, but the commit carries **one branch-caused test red** outside the developer's run scope (a stale exact-order pin: `tests/unit/routers/test_resources_ram_guard.py::TestEndpointShape::test_the_b5_counters_are_the_pin_verbatim`).
>
> **With the tester's test-only commits on the branch: SHIP-READY pending Tier-2** — Tier-1 scoped dual-side gate is CLOSED GREEN (red set byte-identical to base at the final tip), negative control, host-shape admission, envelope, packs and non-vacuity legs all pass.
>
> **Tier-2 (whole-tree dual-side, mechanically required because the diff touches `daemon/api.py`): GREEN** — 46,696 nodes at tip vs 46,641 at base, both legs complete with zero accounting delta; raw digest diff 12 tip-only / 2 base-only, **net-new = ∅ after 3× node-level adjudication**. Wall-clock ≈ 2h32m against the 90-minute advisory budget — breach disclosed, coverage complete.
>
> **Overall: SHIP the branch at `a2b91363b` (or later) — i.e. `831f746b6` WITH the tester's test-only commits. Do not merge `831f746b6` in isolation.**
>
> Standing caveat: this gate ran on darwin. The Linux-only legs (cgroup/systemd containment, real kill ordering, breach detection) are not verified here and rest on the developer's Linux stamps in PACKS.md.

**Tester commits on the branch (local only, NOT pushed; never touched `latest`/main):**

| sha | kind | content |
|---|---|---|
| `3d11e72b6ec812c0cfd8e032480af4819473ae5d` | test-only, +4/−0 | extend the resources B5 counter pin with `ram_budget_inflight_reclaimed` (closes finding F1) |
| `ba095978e18667ba0c3079b10e60213424af3880` | test-only, +101/−0 | pin the proc-lane ledger-first release, 4 nodes (closes finding F2) |
| `a2b91363ba9fb73896478241bef74e7d9e771b97` | tester doc, 1+/1− | PACKS.md reservation pack row 26 → 30 nodes |

Branch state at gate close: `a2b91363b` = `c113e00cd` → `831f746b6` → `3d11e72b6` → `ba095978e` → `a2b91363b` (local only; `origin/fix/ram-gate-reservation` does not exist).

**Scope decision.** Full suite requested. Tier chosen per `ensure.md` Gate Tiers: **Tier 1** scoped dual-side over the declared blast radius (D1 lane-owned + D2 dual-side files), **escalated to Tier 2** (whole-tree) mechanically because `daemon/api.py` is in the diff. Not run: Release-Gate E2E (needs a live daemon — forbidden here), Linux-only legs (host is darwin).

---

## 1. Independent RED at base (reproduced, not trusted)

Scratch = `git -C <worktree> archive c113e00cd | tar -x` + `git init` inside; **only** the two A-status test files overlaid from `831f746b6`; all 12 changed `daemon/` files proven `BASE-IDENTICAL` by `cmp`.

`test_ram_guard_reservation_ledger.py` at base — rc=1:

```
FFF.ssssssss.                                                            [100%]
FAILED tests/unit/services/test_ram_guard_reservation_ledger.py::TestTheBriefsEnvelopeShape::test_three_executions_are_admitted_with_full_ceilings
E   AssertionError: a healthy host refused a fresh execution — the static grant saturates the fleet by construction: {'fleet_limit_bytes': 6442450944, 'fleet_reserved_bytes': 6442450944, 'fleet_remaining_bytes': 0, 'lane_limit_bytes': 4831838208, 'lane_reserved_bytes': 2147483648, 'execution_ceiling_bytes': 0}
FAILED tests/unit/services/test_ram_guard_reservation_ledger.py::TestTheBriefsEnvelopeShape::test_the_fresh_paper_stays_at_the_floor
E   AssertionError: 4294967296
E   assert 4294967296 <= 268435456
FAILED tests/unit/services/test_ram_guard_reservation_ledger.py::TestTheSameLaneStarvation::test_the_second_and_third_same_lane_execs_keep_full_ceilings
E   AssertionError: ... {'fleet_limit_bytes': 6313601925, 'fleet_reserved_bytes': 4735201443, 'fleet_remaining_bytes': 1578400482, 'lane_limit_bytes': 4735201443, 'lane_reserved_bytes': 4735201443, 'execution_ceiling_bytes': 440234147}
E   assert 440234147 == (4 * 1073741824)
3 failed, 2 passed, 8 skipped in 0.32s
```

All three developer-reported markers reproduced verbatim (`fleet_remaining_bytes: 0`; `4294967296 <= 268435456`; same-lane `440234147`).

- `test_ram_guard_reservation_leaks.py` at base: **collection ERROR (weaker RED shape)** — `ImportError: cannot import name 'INFLIGHT_TTL_S' from 'daemon.services.ram_guard.budget'`; the file needs the new production API. Its non-vacuity was therefore proven by mutation (§6).
- Base-passing (honest): the starved-host control and a base-degenerate formula test (2); 8 skips by design (`registry_view is not on this tree`).
- TIP control, same shape: `26 passed in 1.16s`, rc=0.

## 2. Independent GREEN at tip

- New suites direct: `26 passed` (later 30 — §6).
- Pack `bash test/packs/ram_guard_reservation_unit_test.sh` under `timeout 300`: `RESULT: PASS`, rc=0, `26 passed in 0.54s` → after F2 closure `30 passed in 2.13s`.
- Committed pins moved with the code: `test_ram_guard_errors.py` tip `23 passed`, base `17 passed`.

## 3. Negative control — the gate still refuses

Committed negative tests at tip: 3 passed. Direct harness against the production `BudgetLedger` → refusal-envelope path (rc=0):

| Scenario | Result |
|---|---|
| S1a measured shortage (A = 9.8 GiB fixed, L = 5.88 GiB, measured 6.0 GiB) | refused `budget-exhausted`, `budget_kind=measured`, `containment:"none"` |
| S1b design-faithful (A = 4.3 GiB, measured 5.5 GiB) | refused `budget-exhausted`, `budget_kind=measured` |
| boundary: measured = L − F exactly | `budget-reservation-saturated` / `projection` |
| boundary: measured = L − F + 1 byte | `budget-exhausted` / `measured` |
| S2 starved host (A = 2 GiB, D = 2.8 GiB, L = 0) | refused `budget-exhausted` / `measured` |
| S3 control (measured = 0) | admitted, 4 GiB |
| S4 projection-only (8 fresh) | 8 admitted; 9th refused `budget-reservation-saturated` / `projection` |

Raw guard line (S1a): `ram-guard: budget REFUSED (lane=i-fresh requested=4294967296 lane_remaining=4735201443 fleet_remaining=-128849019 floor=268435456 reason=budget-exhausted measured=6442450944 unmeasured=0) — the execution is REFUSED before spawn`

**Non-vacuity:** unique anchor `genuinely_short = measured + floor > fleet_limit` (`budget.py:649`, count = 1) forced to `False` in a throwaway clone → both negative controls flipped to RED (2 FAILED, relabelled `budget-reservation-saturated`); restored → 2 passed; tree diff empty.

## 4. Host-shape admission (operator host)

Production `BudgetLedger` + `resolve_execution_ceiling`, same harness and interpreter on both legs; requested ceiling = 4.00 GiB.

| Scenario | BASE c113e00cd | TIP 831f746b6 |
|---|---|---|
| H1 fresh exec, D = 2.0 GiB | admitted 4.00 GiB | admitted **4.00 GiB** |
| H2 2nd exec, same lane, same tick | **0.41 GiB** | **4.00 GiB** |
| H3 3rd exec, cross-lane | 1.47 GiB | **4.00 GiB** |
| H4 8 lanes × 1 fresh, D ∈ {1.3, 2.0, 3.0} GiB | **2/8 admitted**, 6 refused `budget-exhausted` | **8/8 admitted, 4.00 GiB each** |
| H4 9th fresh | refused `budget-exhausted` | refused `budget-reservation-saturated` / `projection` |
| H5′ 8 lanes sampled @300 MiB, A′ = 7.4 GiB | admitted 3.33 GiB | **refused `budget-reservation-saturated` / `projection`** |
| H6 D = 3.0 GiB edge | 4.00 GiB | 4.00 GiB |

H5′ raw envelope at tip: `fleet_limit=4767413698 (4.44 GiB) fleet_reserved=4664066048 (4.34 GiB) fleet_measured=2516582400 (2.34 GiB) fleet_unmeasured=0 fleet_remaining=103347650 (0.10 GiB) floor=268435456 (0.25 GiB) budget_kind=projection` — matches design §3.3 row 6. Live records' `ceiling_bytes` unchanged by every admission. TIP-asserted failures: 0.

## 5. Envelope and reason split

- `ENVELOPE_KEYS`: **36** at tip vs **30** at base; the six truth keys (`ts`, `ts_iso`, `reservation_bytes`, `measured_bytes`, `admission_floor_bytes`, `budget_kind`) sit after `budget`, before `capability`, exact order; `EVENT_PAYLOAD_KEYS == ENVELOPE_KEYS + EVENT_ONLY_KEYS`.
- All four refusal shapes built through the real `RamGuard → prepare_spawn → build_refusal_envelope`: budget refusals carry `containment:"none"` + `rearm_threshold_bytes:0`; `containment-unavailable` is the only shape with `"unavailable"`; `budget_kind` = `measured` only with sampled records, `projection` when measured = 0; ts/ts_iso same instant.
- `budget-reservation-saturated` appended after `REASON_KILL_FAILED` (REASON_SET = 22), in `PRE_SPAWN_REFUSAL_REASONS`, not in the kill-lattice sets.

## 6. Non-vacuity by mutation

**Leak-fix tests** (leaks file + bash/proc tools tests + guard tests; baseline `15 failed, 179 passed, 10 skipped`, the 15 being darwin no-enforcer refusals): 9 of 11 one-site producer mutations killed — `release_grant` no-op (4 nodes), TTL reclaim disabled (2), bash lane release removed (1), bash register-raises arm (1), disabled-guard short-circuit (1), second `MemAvailable` read (1), `lane.reserved_bytes` not re-derived (4), register hand-off removed (1). **M5/M5b (proc lane `release_grant` calls) SURVIVED** → finding F2, closed by commit `ba095978e` (M5 → 2 nodes RED, M5b → 1 node RED; pristine green).

## 7. Packs (one worker each; PACKS.md row exists for all seven)

| Pack | Nodes | Result on darwin | Classification |
|---|---|---|---|
| `ram_guard_reservation_unit_test` | 26 → 30 | PASS rc=0 | — |
| `ram_guard_platform_gate_unit_test` | 25 | PASS rc=0 | — |
| `ram_guard_breachless_refusal_unit_test` | 4 | PASS rc=0 | — |
| `ram_guard_scope_real_test` | 2 | PASS rc=0, 2 skipped | real Linux containment leg not exercised |
| `ram_guard_budget_unit_test` | 12 | FAIL rc=1, 1F/11P | base-identical darwin red |
| `ram_guard_fix_cycle_unit_test` | 173 | FAIL rc=1, 10F/163P | 10/10 base-identical darwin reds |
| `ram_guard_kill_ordering_unit_test` | 12 | FAIL rc=1, 7F/5P | 7/7 base-identical darwin reds |

No tracked-file delta in any run. The three FAILing packs hard-fail on darwin rather than skip, and no active QUARANTINE row covers their reds.

## 8. Tier-1 scoped dual-side gate (base vs tip)

Declared set: D2 = 34 files (ram_guard glob + diff-modified test files + tools/router files referencing ram_guard, present at both revs); D1 = the two new reservation files. Slicing proof: BASE 767 nodes; TIP D2 796; TIP D1+D2 822. Legs serial, identical command, same interpreter, origin-fenced.

| Leg | Summary (verbatim) | Red nodes | sha256 (BARE-ID node-strict, `LC_ALL=C`) |
|---|---|---|---|
| BASE | `48 failed, 705 passed, 14 skipped, 1 warning in 31.52s` | 48 | `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` |
| TIP pre-fix | `49 failed, 759 passed, 14 skipped, 1 warning in 32.25s` | 49 | `7157dacd315f615454d65d631c85a1d8aa550c0a4bfa692dd886913253294cd5` |
| TIP-FIXED (`3d11e72b6`) | `48 failed, 760 passed, 14 skipped, 1 warning in 31.79s` | 48 | `27b95d20…` — **byte-identical to BASE** |
| TIP-FINAL (`ba095978e`) | `48 failed, 764 passed, 14 skipped, 1 warning in 112.65s (0:01:52)` (826 nodes) | 48 | `27b95d20…` — **byte-identical to BASE** (+4 passed = the four proc-lane nodes) |

`comm -23` (base-only) = ∅ on every comparison; `comm -13` (tip-only) = exactly one node pre-fix, ∅ after. Fingerprint +0/−1.

### Red-set adjudication (48 common reds — all base-identical by node id; verdict: pre-existing, not branch-caused)

| File | Nodes (file::test) | BASE | TIP | Class |
|---|---|---|---|---|
| `tests/test_api.py` (11) | create_instance_success · get_instance_not_found · get_instance_success · global_exception_handler · list_instances_filter_by_nonexistent_project_id · list_instances_filter_by_project_id · list_instances_no_project_id_filter · list_instances_project_id_with_status_filter · project_id_roundtrip · send_message_instance_not_found · send_message_success | F | F | stale mock/asyncio-loop drift; 6 covered by the 2026-10-19 Active row |
| `tests/tools/test_bash_ram_guard.py` (10) | TestEnsemble32Breachless::test_platform_refusal_emits_no_breach_observed · TestNegativePaths::test_a_non_linux_platform_guard_refuses_and_never_kills · TestNegativePaths::test_an_unreadable_proc_root_produces_no_false_breach · TestNoFalseAttribution::test_the_exit_code_shape_is_byte_identical_to_the_base_commit · TestNoFalseAttribution::test_the_ram_arm_adds_no_child_env_stamp · TestNoFalseAttribution::test_the_stderr_shape_is_byte_identical_to_the_base_commit · TestNoFalseAttribution::test_the_success_path_keeps_the_spawn_time_floor_semantics · TestNoFalseAttribution::test_the_under_limit_exit_kind_is_still_success · TestNoFalseAttribution::test_the_under_limit_output_is_byte_identical_to_the_base_commit · TestOwnershipStampForgery::test_the_env_overlay_cannot_forge_the_foreign_stamp | F | F | darwin: no memory enforcer → `containment-unavailable` |
| `tests/tools/test_proc_ram_guard.py` (5) | TestEnsemble32ProcClassifyParity::test_proc_absent_drives_lane_no_registration · ::test_proc_ok_drives_lane_registration · ::test_proc_unreadable_drives_lane_refusal · ::test_proc_unsupported_platform · TestSwitchOff::test_switch_off_no_extra_task_and_no_registration | F | F | darwin: no enforcer on `proc.exec` |
| `tests/unit/metrics/test_metrics_family_adjudication.py` (1) | TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files | F | F | stale-anchor pin (172 vs 171 offenders; see F3); Active row 2026-12-09 |
| `tests/unit/services/test_engine_diff_audit.py` (1) | TestEngineDiffAudit::test_daemon_diff_is_confined_to_ownership_map | F | F | stale-anchor pin (168 vs 167 offenders; see F3) |
| `test_ram_guard_budget.py` (1) | TestDurablePublisher::test_a_volatile_path_is_refused | F | F | darwin `/tmp` → `/private/tmp` |
| `test_ram_guard_channel_4e.py` (1) | test_the_publisher_still_refuses_a_volatile_path | F | F | darwin volatile path |
| `test_ram_guard_fix_cluster_g.py` (1) | test_the_fallback_refuses_a_volatile_path | F | F | darwin volatile path |
| `test_ram_guard_fix_cycle_c2.py` (2) | test_a_symlink_into_tmp_is_refused · test_the_capability_line_renders_the_platform_not_a_host_path | F | F | darwin volatile path; `'Darwin' == 'Linux'` |
| `test_ram_guard_fix_cycle_a.py` (3) | test_a_register_overwrite_returns_the_overwritten_grant · test_the_lane_pop_returns_the_grant · test_the_ledger_drains_to_zero_across_a_full_lifecycle | F | F | darwin (no enforcer → `mem_available_bytes=0`) |
| `test_ram_guard_fix_cycle_c1.py` (2) | test_under_service_containment_the_kill_reaches_the_enforcer · test_under_tracked_containment_the_ladder_still_runs | F | F | darwin containment |
| `test_ram_guard_fix_cycle_d.py` (1) | test_a_failed_kill_keeps_the_reservation | F | F | darwin |
| `test_ram_guard_kill_ordering.py` (7) | test_a_killed_execution_leaves_a_readable_event · test_a_successful_append_does_not_bump_the_failure_counter · test_the_durable_record_is_written_and_fsynced_before_the_kill · test_the_kill_still_happens_when_the_write_fails[no-appender] · [raises] · [returns-false] · test_the_record_is_metadata_only | F | F | darwin: breach never detected |
| `test_ram_guard_events.py` (1) | TestScheduleFailureClosesCoro::test_a_closed_loop_schedules_nothing_and_closes_the_coro | F | F | asyncio shape |
| `test_ram_guard_phase6.py` (1) | test_k5_off_touches_no_guard_registry_or_repository | F | F | darwin containment |
| **`tests/unit/routers/test_resources_ram_guard.py`** (1) | TestEndpointShape::test_the_b5_counters_are_the_pin_verbatim | **P** | **F** | **NET-NEW, branch-caused → F1, fixed in `3d11e72b6`** |

The two audit-confinement nodes were re-run on history-bearing throwaway clones: FAIL/FAIL at both revs (`2 failed, 48 passed` per whole-file leg) — the scratch red was only a mechanism artifact, no masked tip-only red.

### Developer claim "512 passed / 18 failed, the 18 darwin-environmental"

Not reproducible and not verifiable as stated. Under the design-doc glob (`tests/unit/services/test_ram_guard_*.py tests/unit/test_ram_guard_config.py`, the only scope that collects 547): BASE `492 collected → 20 failed, 470 passed, 2 skipped`; TIP-FIXED `547 collected → 20 failed, 525 passed, 2 skipped`; red digest byte-identical (`20c39decc9bb193d1751c22c2281983cf2985e3e7f92d201ef765a382db4854d`). No artifact or command for the 512/18/17 run exists in the repo. The invariant that matters holds — zero branch-caused reds in that scope — but the "zero branch-caused reds" statement is false for the branch as a whole (F1 lives outside that scope).

## 9. Tier-2 whole-tree dual-side (base vs `3d11e72b6`)

Recipe: `whole-tree-base-proven-diff` + `regression-ab-partition-run` + `sweep_digest_verdict.sh`. Scratch trees via `git archive`; ONE runner file (`run_leg.sh`, sha256 `dd814427…`) invoked by both legs; fence self-test 4/4 (A in-child poison → `FENCE BREACH` rc=1; B positive control → `CHILD-RAN`; C scrub → `POSTGRES_DB=[<unset>]`; D fence-only → `FENCE BREACH`).

**Collection.** base `46641/47890 tests collected (1249 deselected)`; tip `46696/47945 (1249 deselected)`. Pre-exclusions, each with its compensating pin: `tests/packs` (g7 `sys.exit` collection trap → packs run via registered scripts), `tests/e2e` (live `:8079` daemon cells → `e2e_workflows_ensure_test`), `tests/performance/test_message_api_cost.py` (→ `regression_performance`). TIP-only files: the two reservation test files; node delta +55; 0 base-only.

**Sizing.** Probe shard (2970 nodes, `-n auto`) 86 s ⇒ ≈2072 nodes/min; 17 file-boundary shards of ≈3000 nodes; 4 serial shards (shared-scratch-DB / PG-marked files); legs strictly sequential (base first).

**Accounting closure.** base Σ = 46641 = collected (Δ0); tip Σ = 46696 = collected (Δ0). Both legs complete.

Verbatim shard summaries (examples): base shard-002 `124 failed, 2737 passed, 109 skipped, 145 warnings in 92.04s`; tip shard-002 `132 failed, 2729 passed, 109 skipped, 146 warnings in 84.26s`; tip-only file leg `55 passed in 20.36s`.

**Digests (BARE-ID node-strict, every raw line resolved against the collected set).** base 866 ids, sha `f9521cd7…`; tip 876 ids, sha `c6af5b5f…`. `sweep_digest_verdict.sh`: `VERDICT [FORM=bareid]: NET-NEW = 12` (raw) → ladder input. (`comm`: base-only 2 / tip-only 12 / both 864.)

**3× adjudication of the diff nodes:**

| Set | Nodes | Isolated re-runs | Class |
|---|---|---|---|
| raw tip-only, pass in isolation | 9 | 3/3 PASS on TIP | chunk-context composition flake |
| raw tip-only, load-sensitive (`WedgedWriter` lock, memoir wall-clock, prompt-assent freshness) | 3 | tip 3F/2P · 3F/2P · 2F/13P vs base 3F/2P · 4F/1P · 2F/13P | flaky on both legs, byte-similar ratios |
| base-only (`TestDequeueAtomicClaim`, `test_hide_kb_instances`) | 2 | 3/3 PASS at BASE | composition-sensitive; QUARANTINE-documented families |

**Net-new after adjudication = ∅.** Composition probes: a same-tree re-run of the dense shard shifted its reds 133 → 135; the dominant dense-shard mechanism on both legs is `Task … attached to a different loop` (base 70 / tip 86) — load class, not branch logic.

**Budget — breach disclosed.** Wall ≈ 2h32m vs the 90-min advisory. Causes: the host's bash 3.2 lacks `mapfile` (runner dead passes; 4 base serial shards re-run after a runner patch), shard-016 xdist `INTERNALERROR` isolation on a self-poisoning test (`test_swallowed_exception_classifies_unavailable_not_legacy` — carried as a symmetric ERROR id in both digests), a tip-leg 1800 s outer timeout + resume, and a tip shard-000 re-run after a partial log overwrite. Coverage is complete; the breach is reporting hygiene.

**Not done:** the 852 stable pre-existing reds were not 3×-re-proven per side (diff-nodes-only doctrine; budget).

`ba095978e` adds four test-only nodes on top of `3d11e72b6`; the final-tip Tier-1 leg over 826 nodes gives `48 failed, 764 passed, 14 skipped` with the red digest byte-identical to base, and the registered pack runs 30/30. `a2b91363b` changes only the PACKS.md row annotation (no test node).

## 10. Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | 🟠 important | Stale exact-order B5 counter pin in `tests/unit/routers/test_resources_ram_guard.py` — the branch adds `ram_budget_inflight_reclaimed` (guard `:182`, bumped `:950`) and updated the guard's own pin but not the router's | **Fixed** `3d11e72b6` |
| F2 | 🟠 important (test gap) | Proc-lane `release_grant` calls (`proc_tools.py` registration-path helper and lane-exit site) observed by no test — both could be deleted with no red | **Fixed** `ba095978e` |
| F3 | 🟢 nice-to-have | The branch's edit to `daemon/services/ram_guard/__init__.py` adds exactly one new offender path to each stale audit pin (engine `BASE_SHA 8894f86a`, metrics `LANE_BASE 0b5624dc9`) with no one-line ownership row | Open — re-anchor both pins + add the row (separate test-debt item) |
| O1 | 🟠 follow-up (pre-existing) | On darwin `volatile_path_reason` accepts `/tmp/...` because `publisher.py` resolves the candidate path but not its tmp roots — a fail-open in the durable-publisher safety check. Byte-identical base↔tip; Linux unaffected | Not this lane's regression |
| O2 | 🟢 | `reasons.py:212` `__all__` exports `REASON_BUDGET_INCONSISTENT`, defined only in `budget.py` (latent; no importer) | Open |
| O3 | 🟢 | The `containment-unavailable` refusal carries `budget_kind: ""` (the admitted snapshot) — coherent, outside the closed refusal vocabulary | Open / by design |
| O4 | 🟢 doc | Design §3.3 "genuine shortage" row computes L from the fraction term only (≈2.58 GiB); the headroom term `A − D − R` = 1.8 GiB binds at A = 4.3 GiB | Doc nit |
| O5 | 🟢 test debt | Three ram_guard packs hard-fail on darwin (no skip gating); 41 of the 48 reds have no Active QUARANTINE row. Draft rows prepared, not written: `/tmp/ens-ramgate-gate-20261210/adj/draft_quarantine_rows.md` | Open |
| O6 | 🟢 | `ram_guard_budget/fix_cycle/breachless/platform_gate/scope_real` packs carry no in-script env fence (PACKS.md rows acknowledge "carriage is OWED"); `fix_cycle` header says Layer 2 = 120s but runs 180s | Open |
| O7 | 🟢 | `ram_guard_scope_real_test` is "NOT part of the ordinary gate" and can only be skipped by not invoking it; it was invoked here (clean skip on darwin) | Process note |

## 11. ensure.md status (scoped by blast radius)

- **Changed packs return PASS** — on darwin: 4 PASS; 3 FAIL solely on base-identical pre-existing reds (no regression); Linux GREEN stamps in PACKS.md are developer-reported and unverified here.
- **F821 gate**: 3 hits at tip, all pre-existing quoted forward-ref annotations in `daemon/api.py`; base had 4 — the branch fixed one. Zero new.
- **dev.sh `--timeout-graceful-shutdown 10`** (static): PASS — active line `dev.sh:159` (`… --no-access-log --timeout-graceful-shutdown 10`); `dev.sh` byte-identical base↔tip.
- **No dead code from the fix** (nice-to-have): PASS — exactly one def removed (`BudgetLedger.release`, replaced by `release_grant`); no module imports a `release` name from `ram_guard.budget`, and every remaining `.release(` call resolves to a live method (`guard.release`, the platform enforcer, or the decision subsystem's `CallBudget`).
- **`concurrency_atomic_unit_test`**: not dispatched (outside the change set's packs); its files fall inside the Tier-2 whole-tree run.
- Release-Gate E2E: not run (live daemon forbidden).

## 12. Not verified on this host

- Linux-only legs: cgroup/systemd containment, real kill ordering, breach detection, the agent-facing *admitted* envelope through `prepare_spawn` (`/proc/meminfo` enforcer absent → `containment-unavailable`). The refusal path through `prepare_spawn` was exercised for real.
- The developer's 18-node red list (no log exists).
- Tracked-file side effects: none observed — `install-audit.jsonl` in the worktree equals the committed blob (`c1b7fdc2…`) and all scratch trees stayed porcelain-clean.

## 13. Commands

Common pytest shape (every leg, `TO=/opt/homebrew/bin/timeout`, `$PY = <worktree>/.venv/bin/python`):

```
cd <tree> && ORIGIN_ROOT="$PWD" PYTHONPATH="$PWD:$LEGDIR" PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  $TO <cap> env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT \
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG \
  $PY -m pytest <args> -p origin_probe -p no:cacheprovider --timeout=120 --tb=short -q -rfE
```

Digest form: `grep -E '^(FAILED|ERROR) (tests|test)/' <log> | LC_ALL=C sort -u | sed -E 's/^(FAILED|ERROR) //; s/ - .*$//'`.

## 14. Worker instances

| Leg | Instance |
|---|---|
| recon | `f6e141a6-5260-4e7b-b804-6a0d67bccffd` |
| RED at base | `dfbc041d-e945-425b-bec3-485aa9c93350` |
| Tier-1 dual-side + fixes | `810740c9-8779-40a5-abb4-136bd8b942b8` |
| negative control | `378fc4b1-3cae-4e35-b834-7f40fd85dffd` |
| host-shape | `54b3939c-fc5c-46a8-9b08-b3373b78ec53` |
| envelope | `158fc625-fc53-4197-88a3-b5371e2eb08c` |
| packs | `33764f0a…` `9007c6a3…` `3ffa537b…` `ced2fc7b…` `7bda88ef…` `4ff981aa…` `2e63858c…` |
| leak-fix mutation | `300ad69a-3db9-49a5-be9c-7794b825f57c` |
| Tier-2 whole-tree | `665ef49f-e953-4c11-a9d1-f77b3a3aefb4` |
| adjudication | `f3c16f3b-da54-4bcf-8d92-a6d529d02307` |

Artifacts: `/tmp/ens-ramgate-gate-20261210/{recon,red,suite,neg,host,env,pack-*,leakmut,tier2,adj}/`.

---

## 15. Phase-3 addendum — final verification at `777f42d1e` (2026-12-11)

Subject: `777f42d1e6f75fd1421fa9705785019e20316277` (parent `2fab48eeab681b304fb084df5f9a2585bfe5de1f`), 14 files, +736/−44. Production: `ram_guard/{budget(+77),guard(+108),reasons(+4),snapshot(+18)}.py`, `daemon/tools/proc_tools.py(+26)`; plus five test files and the `tests/helpers/ram_guard_lane_doubles.py` helper.

**Tier-2 repeat decision: NOT repeated — supported by two independent arguments.**
1. **Mechanical trigger**: all 14 increment paths NO-MATCH against the six core-seam prefixes (`daemon/graph.py`, `manager.py`, `api.py`, `services/instance_messaging.py`, `services/task_processor.py`, `services/job_queue_service.py`). The increment cannot re-trigger Tier 2, and the production edits sit inside the Tier-1 blast radius.
2. **Residual dual-side run** over every out-of-set test file that references ram_guard/proc_tools/bash tokens (37 paths, 1,261 nodes): BASE-first then TIP-P3, identical shape — 37/37 files present at both revs (32 collecting modules = 1,261 nodes; 5 non-collecting), both legs `7 failed, 1254 passed, 20 deselected`, red digest sha256 `6b0a33fa4629fc33829fe20fb155e071e002e66f2e029862c3279d4d209dcc8e` on BOTH legs, `cmp` rc=0, `comm` both directions empty. The 7 reds are the documented base-identical families (three named verbatim in Active QUARANTINE rows). Combined with the earlier Tier-2: **≈2,098 nodes of dual-side execution, zero branch-caused failures.**

The changed-seam tokens (`ram_reservation_id|ram_tracking_id|_ram_lane_release`) occur in exactly three files — `test_proc_ram_guard.py`, `test_ram_guard_reservation_leaks.py` (both in D1+D2) and the `ram_guard_lane_doubles.py` helper; no out-of-set file pins a changed seam.

**Item results (all eight).**

| Item | Result |
|---|---|
| 1 Tier-1 | 837 nodes; `48 failed, 775 passed, 14 skipped, 1 warning in 35.45s`; digest `27b95d20…` byte-identical to base (`cmp` rc=0; `comm` both directions empty); +11 nodes (leaks +9, ledger +2) all green |
| 2 Reservation suites + pack | `41 passed`; pack `41 passed` + `RESULT: PASS` (Layer 2 intact at `:90`) |
| 3 Routers + named pins | routers `7 passed`; the 5 named pins (B5 + 4 proc-lane register shapes) `5 passed` |
| 4 Bash/proc lanes | `15 failed, 118 passed, 10 skipped` — exactly the 10 bash + 5 proc baseline set (sha256 `c8bfb26a…`, `comm` both ways empty) |
| 5 Negative control + F10 | S1a/S2 refuse `budget-exhausted`/`measured`; S3 admits 4 GiB; **F10**: explicit ceiling on L=0 now REFUSED (`budget-reservation-saturated`/`projection`); mutation (delete `or ceiling_i <= 0`) → `test_an_explicit_ceiling_on_a_starved_host_is_refused` RED (`assert True is False`, admitted with ceiling 0); restore → 3 passed, trees identical |
| 6 M1 | proc orphan-site gate reverted to `ram_tracking_id` → `TestTheProcLaneOrphanPathReleasesTheGrant::test_the_orphan_path_releases_the_never_registered_grant` RED (`assert 268435456 == 0`); pristine `1 passed` |
| 7 Host-shape | 8/8 lanes 4.00 GiB (D 1.3/2.0/3.0 GiB); 9th refused `budget-reservation-saturated`/`projection`; H5′ refused (fleet_reserved 4.34 GiB, remaining 0.10 GiB < floor 0.25 GiB); live records' ceilings unchanged |
| 8 Oscillator | `test_the_failure_counter_is_in_the_counter_set` 5/5 PASS isolated; absent from all 16 digest files (base, pre-fix, fixed, final, p3) |

**Findings after Phase 3:** F1 and F2 closed earlier; **F3: CLOSED by Phase 3** — one reviewed allowlist row per pin (`daemon/services/ram_guard/__init__.py`, each citing `831f746b6`/v0.32.49; the engine pin also gained the owner-hint row), anchors unchanged; history-clone offender sets now byte-equal base↔tip-P3 (engine 167 = 167, metrics 171 = 171; `comm` both directions empty). Both pins remain red only on the pre-existing stale-anchor bulk (unchanged, standing test debt). O1 (darwin volatile-path fail-open in `publisher.py`) pre-existing and untouched by Phase 3; O2–O7 unchanged.

**Verdict at `777f42d1e`: SHIP** — zero branch-caused failures on the declared radius, all new pins mutation-proven, whole-tree net-new remains ∅ (earlier Tier-2 plus the residual run above).
