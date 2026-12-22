# sonic-btcost-r2 verification results

Verdict: TEST: PASS (MUST-HAVES P1-P6 all green; P7 partial)

## P1 round-2 gate (39 files)
Command: pytest <39 files> -q -rfE --tb=short ...
Observed: 1311 passed, 39 warnings, 0 failed, rc 0 (193.64s)
HANDOFF expected 1315 for this command; actual 1311. The 4 extra (shed-order) live in a separate file (see P3).

## P2 net-new reds
Carried-red files run on BASE 76fdca5d5 and TIP ed632a6a4:
  base: 34 failed; tip: 33 failed. comm diff: in tip not in base = 0 (net-new). in base not in tip = 1 (tools_note.md2, resolved by M2 compression). Each carried red proven pre-existing on base (2+11+2+1+17+1 = 34).

## P3 KV seam
tests/integration/test_shared_meta_kv_seam_e2e.py: 3 passed (6.63s)
tests/integration/test_shared_meta_kv_e2e.py (stub): collected 0, rc 5
tests/unit/test_kv_render_shed_order.py: 4 passed

## P4 receipts
measure_injected_context.py per-call cl100k: ari 58622, leader 45623, sonic-leader 28213, developer 36546, worker 34289, tester 47117, explorer 15521, sonic-coder 16815 (all match). Only delta vs committed receipt: context:history 682->684 chars (same 191 cl100k). D3 behaviour-identical: PROVEN.

## P5 figure
Reconstructed round-1 list (35 files): 1194 passed (not 1198). Round-2 gate = 1194 + 117 (4 new pin files) = 1311. + 4 shed-order = 1315.

## P6 gates
prompt baseline: OK 217; sha256sum non-OK: 0; migrations diff: 0 lines; PACKS.md has shared_meta_kv_seam_e2e_test row; pack script: FAIL with exactly 1 - gaia: line, 0 ari lines; test_api -k test_health_check: 1 passed, 46 deselected; lowest-priority grep: 1 hit (negative assertion only).

## P7 full gate
(a) non-unit chunk: 79 failed, 5260 passed, 48 skipped, 5 xfailed, 41 errors, 1 internal worker crash; receipt /home/nea/.ens-scratch/p7-receipts/p7a.log
(b) two crashing files serially: 98 passed; receipt inline (98 passed in 7.68s)
(c) tests/unit serial: stopped at ~2% (consistent with developer's report); receipt partial /home/nea/.ens-scratch/p7-receipts/p7c.log

## Sensitivity
Mutated daemon/loader.py _kb_block_allowed to invert the gate; tests/unit/test_category_gate.py -> 2 failed (test_holder_gets_block_byte_identical, test_non_holder_gets_no_block); restored; 23 passed. Positive control: seam e2e 3 passed + holder KB-block assertion green.

## Drift noted
origin/latest moved during verification: ed632a6a4 -> 28f0034c (two doc/receipt-only commits: e5a8dccc9, 28f0034c). Verification performed against code at ed632a6a4 (now ancestor); additional commits are doc-only and do not alter verified surfaces. v0.32.119 peeled (a2dbea300) != origin/latest (28f0034c): identity invariant not satisfied by any current tag (no staged vehicle yet), consistent with HANDOFF.
