# Lesson — Tier-2 gate on `tool-pairing-empty-id` @ f8e02205d: what the fix leg + OFF legs taught (2026-12-18)

Report: `RESULTS/2026-12-18-tool-pairing-empty-id-gate.md`. Evidence: `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/{fix-leg,mutation,off-legs}/`.

## 1. A committed node list under `.agents/shared/planning/` fails the repo's env-flag hygiene pin
- The lane committed `research/base-collected-nodes.txt` (5.4 MB) as P0 evidence. `tests/unit/test_no_env_flag_remnants.py` greps tracked planning text for retired env-flag names; the list carries the pin's own parametrized ids (`[…CHECKPOINT_BLOB_PRUNE_DESTRUCTIVE]`) → 2 deterministic net-new reds → the whole gate FAILs on a docs artifact. Rule: collected node lists / shard maps are regenerable evidence — keep them in `.ephemeral/` (or scratch), never in tracked planning dirs (POK `evidence-pin-01-node-list-trips-env-flag-pin`).

## 2. pytest glues newline-less LOG lines onto the next FAILED line — canonicalize digests before `comm`
- 9 of the Phase A base entries (and 8 fix entries) read `…::test_x` + `message_processing_errors: could not import …`. Passing such ids to pytest aborts the session at collection (rc=4, "no tests ran"), and raw `comm` reports false net-new/fixed pairs (100/103 vs the true 83/86). Rule: prefix-map every digest entry against the collected node-id set before comparing or re-running (POK `digestglue-01-canonicalize-vs-collected`).

## 3. A gitless base export turns git-shelling pins into false net-new reds
- Pins that shell `git diff <sha>..HEAD` were vacuously green in the Phase A export (no `.git`) and red at HEAD in the worktree; `git diff <sha>..<base>` shows the same drift, so they are pre-existing. Rule: when the corpus contains git-dependent pins, the base side must be a detached worktree (T-3) or the pins must be in the pre-exclusion registry with named compensating pins (POK `base-leg-03-gitless-export-vacuous-git-pins`). The metrics pin is already QUARANTINED for exactly this; the frontend-drift pin is a sibling.

## 4. The fleet RAM guard can kill the proc driver mid-leg — design for resume, not for bisection
- 05:48Z: the driver's cgroup was OOM-killed (NPAR 4→2); shard_005 SIGTERM rc=143 (→ NPAR 1). The recipe's per-node bisection of a 3,289-node shard costs ~3.3 h at ~33 s per pytest start-up — abandoned for a whole-shard re-run on a second runner; `progress.tsv` showed `CLAIMED` rows until reconciled from the `.out/.rc/.dur` files. Rule: a resumable driver (skip rows already in `progress.tsv`), whole-shard re-run at lower NPAR on death, and a ledger the runner actually writes (POK `tier2leg-02-ram-guard-kills-driver-midleg`).

## 5. T-8 cost is dominated by pytest start-up — batch-first ladders for the "fixed" set
- 83 net-new nodes × 3 isolated runs ≈ 2.3 h (≈33 s per run: the daemon import dominates). For the 103 fixed nodes a batch-first ladder (all ids in ONE process, 3×; isolate only reds) took minutes. Rule: isolate individually only where a RED verdict is possible; batch the sets expected to be green.

## 6. Composition-dependent reds are real — compare like composition, and never read ∅==∅ as a verdict
- `test_s1_symptom_reproduction_w1_disabled` is red only when shard_000's files span both halves (cross-half; prime suspect `…_v2.py`), green alone and in the 9-file corpus on both legs. The 9-file T-16 corpus is therefore ∅==∅ at base and HEAD (222==222 collected) — non-vacuous only by counts. Rule: when the corpus layer is empty, add a composition-matched layer (the same shard list, same NPAR, both sides) so the D50 attribution has a non-empty diff set to explain; adjudicate every diff node 3× on its own side.

## 7. "Ungated" must be probed on the path that reaches the gate
- The F29 harvest WARN is ungated as a code path, but a MATCHED body is typed (`ToolPairingInvalidError`) and routed to W2 before the harvest branch — a matched-body probe wrongly suggests "gated". An UNMATCHED tool-ish body shows the WARN present with SW2 OFF and ON. Rule: probe the gate on inputs that actually reach it.

## 8. Two renamed classifier tests carry no SW2 pin
- `test_2013_invalid_params_typed_pairing_invalid` / `test_invalid_params_2013_typed_not_usage_limit` assert ON behaviour; under ambient `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=0` they go RED (2 failed / 375 passed over the 11 stay-green files). Rule (test-plan §5.3): switch-dependent tests monkeypatch the cached getter; ambient env is not a test input.

## 9. Evidence under `.agents/tester/RESULTS/evidence/` is ephemeral-routed
- The split moved the Phase A evidence to `.ephemeral/tester/RESULTS/evidence/…` (git-guarded pathspec). Write evidence there directly; dated `.md` reports, LESSONS and PACKS.md stay durable under `.agents/tester/`.

## Worked vs wasted
- Worked (re-gate @ `604420fc0`): a docs-only 4-file delta needs no whole-tree re-run — re-run the changed test file, the formerly-red file, and the whole population of tests that READ the changed inputs (184 `.agents/shared/planning` readers in one `-n 2` invocation, 17 min), refresh the digest by replacing only those files' lines, and require canonical `comm -13` == the adjudicated set exactly. Carry-over is proved by the 4-file diff, not argued.
- Worked: base shards ∩ HEAD + head-only extra shards (node ids line up 1:1; removed/renamed = exactly 2); NODE-ID-ONLY comparison form; canonicalization before comm; batch-first fixed ladder; composition-matched T-16 (ii); unmatched-body harvest probe; evidence repair of the mutation leg before acceptance (24 missing diffs caught by reading the files, not the report).
- Wasted: the per-node bisection (1,297 quarantined leaves, ~1 h) before switching to a whole-shard re-run; ~40 min of `budget-reservation-saturated` polling refusals; the first mutation pass's evidence gaps (re-done in ~15 min).
- Wasted: one PACKS.md application lost to a worker's post-run restore racing my write (detected by re-reading the file; re-applied and verified persisted) — re-read after writing when workers are still finishing.
