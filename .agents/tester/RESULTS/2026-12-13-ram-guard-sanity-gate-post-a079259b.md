# Sanity gate — lane `fix/ram-guard-fleet-reservation` — landing `a079259b` (FINAL file §26)

- **This is a SANITY GATE, NOT A RE-GATE.** It does not re-establish "frozen 41 measured, 0 unmeasured, 20 reds"; it does not re-run the 41, Leg B's 23 mutants, Leg C's n-legab demo, or Leg A's tip measurement. Leg E remains DECLARED, NOT RE-MEASURED.
- **Sanity gate on:** `a079259be2eeb97167e74b53b9eb2ae1437f7823` (tree `097756168316115a45cf35e031e7b30379cfec1b`)
- **Base merged:** `d9f740f1dc8651ef2a32495604d68ff01c3e4893`
- **Relative to:** gated commit `b68039b0ef52c4a82131bfe3aaf9196f5041f08f` (tree `683281d0…`) — a named post-gate documentation delta.
- **Executor:** giter (git owner). **Adjudication:** tester (T0 definition §26).

## T0 — mechanical proofs (0 admissions)

1. Landing `a079259b`, tree `09775616`; parents `b68039b0e` (gated) + `d9f740f1` (exact base merged).
2. Enumerated sets: lane `56de0a817..fd6bfa120` = **29** paths; fence fix `fc11e0ae..d9f740f1` = **8**; landing-added `b68039b0e..a079259b` = **10**. Every pairwise intersection: lane∩fence **0**; lane∩landing-added **0**; fence∩landing-added 8 (subset relation, expected). The spec's literal `8990fffde..<landing>` yields 40 and contains the lane's own 29 — it runs through the lane's merge; the merge-aware composition set is `b68039b0e..a079259b` (10 paths, intersection 0 with the lane).
3. 14-path per-path blob check, landing vs gated: **0 mismatches**; recipe `git diff 56de0a817 fd6bfa120 -- <14 paths> | sha256sum` = **`8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a`**.
4. Audit-literal pre-check (report only): `daemon/services/live_view_interactive_service.py` **NOT** in `EXPECTED_DAEMON_PATHS`; `daemon/tools/view_write.py` **NOT** in it. Expected to enlarge the already-red audit's message — **not a new red id**.
5. Landing worktree porcelain: **0**.

## T1 + T2 — one admission, one exec, no checkout, no materialisation

`tests/test_api.py` + the fence fix's three test files, enumerated from `git diff --name-only fc11e0ae..d9f740f1 -- tests/`: `tests/unit/tools/test_live_view_qa_tool.py`, `tests/unit/tools/test_view_write_interactive_fence.py`, `tests/unit/tools/test_view_write_tool.py`.

Result: **185 collected / 11 failed / 174 passed** in 190.7 s.
- The 11 failures are **all `tests/test_api.py`** and are the **baseline reds** (same node ids; no new red id): test_create_instance_success, test_project_id_roundtrip, test_list_instances_no_project_id_filter, test_list_instances_filter_by_project_id, test_list_instances_filter_by_nonexistent_project_id, test_list_instances_project_id_with_status_filter, test_get_instance_success, test_get_instance_not_found, test_send_message_success, test_send_message_instance_not_found, test_global_exception_handler.
- `test_api.py`: **36/36 green**; the three fence test files: **138/138 green**.

## Scope of this result

The red-set claim here is scoped to `tests/test_api.py` + the fence fix's three test files. If anyone later calls this a re-gate, that is a different claim and needs a different run.
