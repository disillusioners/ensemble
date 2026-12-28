# sonic tester RESULTS — house-reliability-pack (FIX ROUND 2)

**TEST: PASS**

- Commission: house-reliability-pack FIX ROUND 2 (BLOCKING B1 + S1–S3 + N1–N3 + DOCS)
- Task id: `house-reliability-pack`
- Integration worktree: `/home/nea/ensemble-src-wt-house-reliability`
- HEAD under test: `5cb4f08394c13049c6fa4e0a217282250b3e8967` (== `origin/latest`), clean
- Base (previous landed tip): `026d518ed6df9192909f2d03d2fa6054a188f310` (an ancestor — verified)
- Handoff: `.agents/shared/planning/sonic-team/house-reliability-pack/HANDOFF.md`
- Tester: sonic-tester (fresh lane, no per-module report trusted — the merged tree is the surface)
- Date: 2026-12-28

---

## 1 · REGRESSION on the merged tip

| set | passed | failed | pre-existing-proof |
|---|---|---|---|
| the handoff's 10-file pytest set (A+B+C/D + `test_stage_tree_lifecycle_docs.py`) | **357** | **1** | the 1 red is `tests/unit/test_stage_tree_lifecycle_docs.py::test_prompt_artifact_baseline_row_pins_the_current_ari_tools_note_bytes` — **base-identical**: the same node in a `git archive` of the BASE tree fails with the identical assertion (`agents/ari/tools_note.md is baseline row 60, expected row 44`) |
| `bash tests/packs/release_retention_eviction_pack.sh` | **PASS=73** | **0** | n/a (green) |
| `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` | **OK — 253 versioned artifact(s)** | 0 | n/a |
| WIDENED blast-radius set (11 files touching the changed surfaces, not named in the handoff) | 811 | 5 | all 5 **base-identical** (same node ids fail identically in the BASE tree) — see §1.1 |
| `tests/unit/test_release_retention_gated_eviction.py` (BASE tree, for the node-count delta) | 20 | 0 | base = 20 nodes, merged = 24 nodes (+4) |

Measured wall clock: 297.10 s for the 10-file set (handoff claim: 292.26 s). Counts reconcile EXACTLY with the developer's claims (357 passed / 1 failed; pack 73/0; baseline 253).

### 1.1 · The widened set's 5 reds — ALL pre-existing (base-executed proof)

Base tree (`git archive 026d518ed | tar -x -C <mktemp>`), same node ids:

```
FAILED tests/unit/test_disk_executor_family_declaration.py::test_every_maintenance_file_declared
FAILED tests/unit/test_ari_tools_note_budget.py::test_baseline_row_position_is_stable
FAILED tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic::test_baseline_row_count_exact
FAILED tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes
FAILED tests/unit/test_frontend_lane_agents_fence.py::TestLeg2LanePinNoAgentsPath::test_lane_diff_touches_no_agents_path
5 failed in 1.24s        # ← BASE
5 failed, 811 passed in 93.61s   # ← MERGED  (identical node set)
```

The handoff's own Known risks name the `test_ari_tools_note_budget.py` row pin (anomaly `d86c883a`) as a SECOND copy of the stale ari pin — confirmed present at base. The other four are environment/lane-scope reds that also fail at base.

---

## 2 · B1 (BLOCKING) — SENSITIVITY

### 2.1 · OLD-RED (the merged test vs the BASE script)

`RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=/tmp/sonic-hrp/base/scripts/maintenance/retire_stage_trees.sh` (a `git archive` of `026d518ed`, with the sibling `disk_reclaim_eligibility.py` alongside so the canonical import resolves).

```
tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_legacy_tree_with_no_claim_row   FAILED
tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_claim_row_that_lacks_the_release_fields   FAILED
tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_stale_claim_row                FAILED
tests/unit/test_stage_tree_s2o3_leg.py::test_close_reconciles_a_receipted_active_row_as_not_overdue   FAILED
tests/unit/test_stage_tree_s2o3_leg.py::test_close_receipt_s2_o2_needs_an_owner_bearing_row_on_a_dead_lane   PASSED
tests/unit/test_stage_tree_s2o3_leg.py::test_dry_run_line_names_a_dash_when_no_leg_was_established   PASSED
→ 4 failed, 2 passed
```

The B1 assertion on the BASE script (the hole, verbatim):

```
E  AssertionError: (0, 'wt-stage-close: path=/tmp/.../wt-stage-v9.9.6-legacy version=v9.9.6 … '
E                   'build-identity=UNPROVEN ownership-leg=S2-O2\n'
E                   'registry: before=3 after=2\n', '')
E  assert 0 == 4
```

⇒ the base CLOSED the rowless legacy tree **rc=0** and printed `ownership-leg=S2-O2` — a claim row that does not exist — and removed it (`registry: before=3 after=2`). **The B1 hole is REAL on the base.**

(S1 and S2 are old-RED on the base too: the base printed `wt-stage-kv-overdue: … reason=kv-retire-overdue` despite `--kv-receipt`, and it CLOSED both the lacks-release and the stale claim rows rc=0.)

### 2.2 · NEW-GREEN on the merged tip

The same 4 nodes on the merged tip: **GREEN** (they are inside the 357-passed set; the pack's LEG 1 re-runs 9 of them explicitly → `9 passed in 7.70s`).

### 2.3 · Mutants on SCRATCH copies of the merged tree

| mutant | mutation | result |
|---|---|---|
| **M-B1a** | `close_ownership_leg_token` unconditional again (drop the `established` check + the DEAD-LANE/`owner_rows` condition → `return "S2-O2"`) | **2 failed, 2 passed** — RED: `test_close_receipt_s2_o2_needs_an_owner_bearing_row_on_a_dead_lane`, `test_dry_run_line_names_a_dash_when_no_leg_was_established` (`assert 'S2-O2' == '-'`) — **exactly the two `-`-pin tests, as claimed** |
| **M-B1b** | drop the `NOT_OWNED` close refusal | **1 failed** — RED: `test_close_refuses_a_legacy_tree_with_no_claim_row` → the close reaches the leg resolution and refuses `guard=S2 reason=ownership-leg-undetermined` instead of `no-claim-row` — **exactly as claimed** |

### 2.4 · POSITIVE CONTROL (the refusal must not have broken the legitimate path)

An INDEPENDENT harness (`/tmp/sonic-hrp/pos_control.py`, now the pack's LEG 2) — its own throwaway repo, its own census, the developer's fixtures NOT reused:

| case | merged tip | BASE script |
|---|---|---|
| **PC-1** a properly CLAIMED tree (`release_version=9.9.6`, `stage_tag=v9.9.6`, `head_sha` = the tree's HEAD, owner TERMINAL, COMPLETE census) | **rc=0**, receipt `ownership-leg=S2-O2`, tree REMOVED | rc=0, `ownership-leg=S2-O2`, tree removed (identical) |
| **PC-2** the S2-O3 creator-gone shape (INCOMPLETE census) | **rc=0**, receipt `ownership-leg=S2-O3(owner=inst-cre,registry=<path>)`, tree REMOVED | rc=0, same token (identical) |
| **PC-3** the B1 shape (NO owner-bearing census row) | **rc=4**, `wt-stage-refuse: path=<tree> guard=S2 reason=no-claim-row`, tree **STILL ON DISK** | **rc=0**, `ownership-leg=S2-O2`, tree **REMOVED** ← the hole |

⇒ the legitimate path is byte-for-byte preserved across the fix; only the unauthorised path changed.

---

## 3 · S1 / S2 / S3 — SENSITIVITY

| mutant | mutation | result | claimed |
|---|---|---|---|
| **M-S1** | drop the receipted-key reconciliation (re-use the stale read) | **1 failed** — RED: `test_close_reconciles_a_receipted_active_row_as_not_overdue` (`wt-stage-kv-overdue:` present) | RED ✓ |
| **M-S2** | drop the claim-row field check | **2 failed** — RED: `test_close_refuses_a_claim_row_that_lacks_the_release_fields`, `test_close_refuses_a_stale_claim_row` (the close proceeds rc=0 and REMOVES the tree) | RED ✓ |
| **S3 M2** | pid-stat rc-2 → rc-1 (both pid-stat sub-guards) | **4 failed, 20 passed** — RED: `test_staging_unreadable_pid_identity_refused[empty-tail|no-tail|non-numeric]` + `test_staging_garbage_pid_stat_refusal_follows_the_pid_stat_not_the_root` | 4 failed ✓ |
| S3 M2a (extra, mine) | the START-TICKS sub-guard only → rc-1 | 3 failed, 21 passed (the `empty-tail` shape still refuses) | — |
| **S3 M3** | btime rc-2 → rc-1 | **3 failed, 21 passed** — RED: `test_staging_btime_less_root_refuses_the_same_garbage_pid_stat` + `test_staging_unprovable_proc_root_refused[empty-root|stat-without-btime]` | 3 failed ✓ |
| **S3 M1** | the brief's literal `return 2` → `return 0` | **24 passed — STAYS GREEN** | GREEN ✓ |

### 3.1 · The M1 adjudication (evidence, not a verdict on the code)

The effect is **defended in depth, and the defence is the CALLER's**, not the mutant's:

```
lib                                     dir          journal row
MERGED                                  HELD         retention_refuse reason=pid-identity-unreadable
M1 (pid-stat rc-2 → rc-0)               HELD         retention_refuse reason=pid-identity-unreadable   ← IDENTICAL
M2 (pid-stat rc-2 → rc-1)               REAPED       retention_staging_reap reason=stale-staging-assembly  ← the hole
M3 (btime rc-2 → rc-1, btime-less root) REAPED       retention_staging_reap reason=stale-staging-assembly  ← the hole
```

- The probe of the primitive itself: merged `rc=2`; M1 `rc=0` with EMPTY stdout; M2 `rc=1`; M3 `rc=2` (btime guard first).
- The caller's SHOULD-5 numeric guard (`lib.sh`: `case "$_hrp_pstart" in ''|*[!0-9]*) HOLD …`) catches M1's empty value and holds with the SAME journal reason token. The ONLY observable difference is the warn wording (`start time UNREADABLE` vs `start epoch UNREADABLE (value='')`).
- `_retention_pid_start_epoch` has exactly **ONE** production caller (`scripts/upgrade/lib.sh:14239`, the numeric-guard site) — a repo-wide grep finds no second consumer, so no caller inherits M1's degraded rc contract today.
- What M1 DOES break: the function's DOCUMENTED contract (`rc 2 = the start time is UNREADABLE/UNPARSEABLE — the caller must NOT treat the pid as proven-recycled`). Under M1 a future second caller that trusts rc alone would read "success" from an empty stdout. That is a latent trap in the contract, not a behavioural hole in today's code — the reviewer's call, with the evidence above.

---

## 4 · BASELINE + VOCABULARY (D, E)

- `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` → **`PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256`** (rc=0).
- `git diff 026d518ed..5cb4f0839 -- agents/.prompt-artifacts.sha256` → **exactly 3 changed rows**: `agents/adaptive-developer/workflow.md` (e5eef5a→72d9ce5), `agents/giter/workflow.md` (357862c→7739d9f), `agents/sonic-developer/workflow.md` (74990db→9eb03b4) — identical to the handoff's re-stamp evidence.
- `grep -rn "no creation receipt AND no claim row" agents/` → **nothing** (rc=1). The only repo-wide hit is the HANDOFF itself quoting the recipe.
- `grep -n "THREE LEGS" daemon/services/disk_watchdog/stage_tree_leg.py` → **nothing** (rc=1). Repo-wide `grep -rn "THREE LEGS" daemon/` → 0 hits.
- N1 prose verified by reading `daemon/services/disk_watchdog/stage_tree_leg.py:353-366` ("S2 OWNERSHIP — ONE AUTHORITY PER TREE (the executor reads ONE ownership leg per tree, never two)") and the three `agents/*/workflow.md` files — the reconciled sentence is present in all three.
- N2/N3 OLD-RED proved on the base script: the candidate line printed the raw `s2o3-creator-gone` (N2) and the unresolved-id action printed the SELECT+UPDATE concatenation (N3) — both nodes are RED against the base script, GREEN on the merged tip.

---

## 5 · NOT VERIFIABLE BY THIS HARNESS (volunteered)

- **No live DB census.** Every census is a JSON file; no `shared_meta_kv` partition read, no live `shared_context_metadata` row.
- **No real `repair_log` receipt.** `--kv-receipt` was driven with a SYNTHETIC token (`repair-log-88`); the real receipt is the maintenancer seat's `repair_log` row.
- **No live systemd user journal** (the S2-O1 creation receipt) — now an OPERATOR check, not executor code; the executor never reads the journal.
- **No real `git worktree remove` against a LIVE stage tree.** Every removal was a synthetic throwaway worktree under pytest's `tmp_path`; the live `ensemble-src-wt-*` family was never touched (the suite's own escape guard is active).
- **No live daemon / no restart / no promote / no stage.** The M1 drain-gate seam was NOT re-exercised (not in this round's diff); only its unit pins ran.
- **No real `/proc`** — every retention run used `ENSEMBLE_RETENTION_PROC_ROOT` (a test seam); the real `/proc` path was not exercised.
- **No live `retention_evict`** against the real 33-release install (fenced).
- **The `--apply` whole-class path was verified by CODE READING, not execution.** The removal decision reads `fresh["verdict"]` + the occupancy gate and does NOT call `close_ownership_leg_token`; only the dry-run candidate LINE's `ownership-leg=` display changed (N2). A live `--apply` was not run.
- **The reconciled S2 prose (N1/DOCS) is not pinned by any test** (the handoff's own Known risk) — the greps + the read-back are the only evidence.
- **A dirty-tree close was not exercised** (the house `git worktree remove` refusal path on a dirty tree).

---

## 6 · ARTIFACTS PRODUCED BY THIS LANE

- `test/packs/stage_tree_close_authority_sonic_test.sh` (NEW, sonic) — LEG 1 = the 9 close-authority pytest nodes; LEG 2 = the independent positive control (PC-1/PC-2/PC-3). Last run: **`RESULT: PASS=2 FAIL=0`**.
- `.agents/tester/PACKS.md` — exactly ONE row added (with the house marker pair) for the pack above.
- The **code under test is byte-identical to HEAD**: `git diff HEAD -- scripts/ daemon/ agents/ tests/ docs/` is EMPTY. The worktree carries ONLY the two tester artifacts above (`git status`: ` M .agents/tester/PACKS.md`, `?? test/packs/stage_tree_close_authority_sonic_test.sh`).
- Scratch (left in place, never `rm -rf`): `/tmp/sonic-hrp/` — `base/`, `merged/`, `mut-b1a/`, `mut-b1b/`, `mut-s1/`, `mut-s2/`, `mut-s3-m1/`, `mut-s3-m2/`, `mut-s3-m2a/`, `mut-s3-m3/`, `pos_control.py`, `m1_probe.sh`, `m3_probe.sh`, `apply_mutant.py`, `apply_s3_mutant.py`.

## 7 · VERDICT

**TEST: PASS** — 357 passed / 1 failed (pre-existing, base-identical) on the handoff's 10-file set; the pack 73/0; the baseline 253 OK; every claimed mutant RED (M-B1a, M-B1b, M-S1, M-S2, S3-M2, S3-M3) reproduced in scratch copies; M1 reproduced GREEN with its in-depth defence evidenced end-to-end; the positive control proves the legitimate close path is unchanged.
