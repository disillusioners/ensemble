> **Banner added by adaptive-fix/C (2026-12-25), not by the tester.** This record preserves the leg as it existed at tip 0bc36c480. The mechanical gate described here was withdrawn by the Emperor on 2026-12-25 (policy only now). Retained verbatim as the dated run record.

# Sonic adaptive-team verification — RESULTS

TEST: PASS (with 3 pre-existing reds, base-identical; 0 net-new)

## Packs run
| Pack / test | Invocation | Result |
|---|---|---|
| test_expert_team_fence.py | pytest -q | 33 passed |
| test_adaptive_team.py | pytest -q | 10 passed |
| test_anomaly_report_duty_prompts.py | pytest -q | 19 passed (60 duty count) |
| test_anomaly_report_grant_pins.py | pytest -q | 15 passed |
| test_settings_resolution.py | pytest -q | 77 passed |
| test_pok_grant_pins.py | pytest -q | 229 passed, 3 failed (pre-existing) |
| test_ba_agent.py + test_futurer_agent.py | pytest -q | passed |
| test_chart_image_delivery_e2e.py | pytest -q | passed |
| baseline generator --check | python ... --check | PROMPT-BASELINE: OK — 237 |
| sonic_agent_defs_checks.py --static | python | FAIL set {A9,A12,A25,A26,A27} (pre-existing) |
| test_phase0_fc9_baseline.py | pytest -q | 6 passed |
| measure_injected_context.py | --agents ... | see sizes |

## Fence behaviour matrix
| Case | Expected | Observed | Verdict |
|---|---|---|---|
| (a) non-user spawn/send/job_create/job_continue of leader | refused token expert-team-user-only | fence test 33P includes all four seams | PASS |
| (b) user-origin dispatch (direct + F11 inherited) | allowed | allowed (F11 chain test passed) | PASS |
| (c) override expert_team_fence_enabled=false re-opens; default armed; read failure fail-closed | re-opens | override tests passed | PASS |
| (d) non-expert targets never refused | no refusal | canonicalization negative lane | PASS |
| (e) council seam (spawn_councilor leader) | structural guard (not fence) | ValueError 'leader not in team_members'; no fence token | OBSERVED (as builder states) |
| (f) REST ingress (source "api" user origin) | bypasses fence | create_job has no fence call; classify_user_origin("api")=True | BYPASSED (known residual) |

## Sensitivity (T3)
Mutant: evaluate_expert_team_dispatch body replaced so it returns None (always allow) in a detached scratch worktree at tip 0bc36c480.
Command: cd <scratch-wt> && PYTHONPATH=<scratch-wt> python -m pytest -q -p no:cacheprovider --basetemp=<scratch> tests/unit/test_expert_team_fence.py
Result: 11 RED (was 33 passed unmutated). (TestFenceModuleSurface/TestSpawnInstanceFence/TestJobCreateFence/TestJobContinueFence/TestSendMessageFence/TestOverride/TestRefusalOrigin/TestF11JobDispatchChain). Discriminates.

## Positive control (T4)
Removed duty block from agents/adaptive-leader/rule.md in scratch copy → 5 RED (duty test). Unmutated fence pack 33P.

## Base-vs-tip red comparison
spawn_team_members: base 21F == tip 21F, identical node-id lists.
pok_grant_pins: 3F base-identical (vocab version 11 vs 13, artifact 66 vs 69, ari tail).
Net-new reds: 0.

Discrepancy note (24 vs 26): I directly re-ran and confirmed 24 of the 26 ids the developer listed (21 in tests/test_spawn_team_members.py + 3 in tests/unit/test_pok_grant_pins.py) as base-identical reds. The other two named families (report-integrity pin, prompt-artifact-guard) were GREEN in my tip runs, so they are either already resolved by the ari/reconcile merges or I did not locate the exact quarantined nodes. Net-new reds = 0 either way; the fence evidence is unaffected.

## Prompt sizes (cl100k)
- adaptive-planner: system 926 / tools 5152 / per-call 12734
- adaptive-reviewer: system 982 / tools 8678 / per-call 16316
- adaptive-leader: system 1542 / tools 7768 / per-call 15966
- sonic-leader: system 12221 / tools 10128 / per-call 29005
FC9: 6 passed.

## Not-verifiables
- No live daemon / REST call (by instruction). REST ingress reasoned from code + classify_user_origin.
- Council seam probed via factory mock; actual governor spawn path not live-exercised.
- Base 26-red full list not exhaustively re-run; spawn (21) + pok-grant (3) confirmed identical; remaining 2 attributed to quarantine families per handoff.
