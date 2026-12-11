# Sonic tester — instance-recency-truth (v0.32.54) audit

Verdict: TEST: PASS

Base: fc1a077fcfca937db9f96cf3cba80337c3953254
Tip:  d48ce5c1bebd13ccdb9262a3727dfbafd70adcac

## 1. Gate artifact audit (.agents/tester/RESULTS/2026-12-11-instance-recency-truth-gate.md)
- D2-only digest 27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660 recorded for BASE fc1a077fcf == the v0.32.49 artifact's BASE leg digest (2026-12-11-ram-gate-darwin-redset-at-fc1a077fc.md §220/§256). No comparability failure.
- Union digest 532a00d19bffe895bcb87c1907fb132a6e2267fb731d0caedf7e760d719d62f9 both legs; comm -13 / comm -23 EMPTY both constructions (per artifact's recorded commands). Mechanism delta zero (artifact §3).
- Discrepancy found: the artifact + PACKS.md row claim instance_recency_truth_unit_test = 16 nodes; the script's actual collect = 29 nodes. Handoff states 29. Registration/claim defect, not a code failure.

## 2. AST-equality bridge (gated tip c5cb3b44b -> shipped tip d48ce5c1b)
All 5 files MATCH recorded hashes (docstrings dropped, ast.dump(include_attributes=False), sha256):
- budget.py        5c5ef265... MATCH
- errors.py        840c4158... MATCH
- guard.py         f82f6c71... MATCH
- instance_read.py 0d185f94... MATCH
- repository.py    a72ea0f7... MATCH
=> gate at c5cb3b44b still covers shipped tip.

## 3. Cover set + pack runs
Registered packs covering touched files:
- instance_recency_truth_unit_test (NEW) -> tests/unit/test_instance_list_recency_truth.py: 29 passed, rc=0 (PACKS.md row undercounts as 16)
- ram_guard_truth_unit_test (NEW) -> spawn truth + reconcile fence: 20 passed, rc=0
- instances_activity_unit_test -> instance_read.py / repository.py / test_api.py: 28 failed (known base-identical family; repository.py 10/10 green)
- ram_guard_budget_unit_test -> budget.py: 11 passed + 1 known red (darwin volatile path)
- ram_guard_runtime_unit -> guard.py/errors.py: 121 passed + 1 known red (budget-reservation-saturated)
- ram_guard_kill_ordering_unit_test -> counter keys: 5 passed + 7 known reds
- test_api.py (via instances_activity scope): 11 failed (known stale-census family)
No registered pack names daemon/services/instance_lifecycle.py or daemon/manager.py directly — SAYING SO (gap).

## 4. Red->green + negative controls
- A: unknown order refused (TestA5), pinned-first (TestA3), activity discriminating (TestP3), flat-path default byte-identical (TestP1/TestA1) — present and green (29/29).
- B: effective recency moves during turn (TestB1), idle does not move (TestB2 negative control) — present and green.
- C: ts_iso ISO-8601 ending Z at top level; budget_kind in closed vocab; admitted => projection — spawn truth tests present and green (20/20).
- B1-fc1: latch + counter + heartbeat; three COUNTER_KEYS pins moved in ONE commit ac2fb47d6 (verified via git show --stat: guard.py + 3 test files in same commit).

## 5. Ledger arithmetic (followups.md)
- Medium 13 / Low 18 / tester residuals 2 = 33 bullets (counted). Split: 3 FIXED / 1 PARTIALLY CLOSED / 29 DEFERRED (header). grep -c "v0.32.5" = 0. L6 open half named: errors.py:289.

## 6. Budget breaches
None. All commands under 600s.

## Unverified
- Full union digest 532a00d1 not independently reproduced (did not re-run all 18 packs; ran the touched-file cover set + two new packs).
- instance_lifecycle.py / manager.py have no registered pack (gap).
- PACKS.md row count for instance_recency_truth_unit_test is stale (16 vs 29 actual).
