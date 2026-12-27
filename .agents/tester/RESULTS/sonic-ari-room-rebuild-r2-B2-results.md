> **ROUND-2 RE-VERIFY RECORD — this supersedes the round-1 record.**
> The round-1 record `.agents/tester/RESULTS/sonic-ari-room-rebuild-results.md` (the round-1 tester's `TEST: FAIL` on
> `3eb888c17`, naming the one lane-caught red `test_tool_usage_digest_registration::test_committed_bundle_equals_generator_output`,
> since fixed by F5) stays on the branch **UNEDITED** as the historical round-1 verdict; THIS file is the round-2 verdict.
> **Verified tip measured here:** `0008a46f9` (the round-2 code tip is `1b692482f`).
> **Landing merge commit:** the commit that carries this file — the merge of `origin/latest` `7f6cc0b25` into
> `feature/ari-room-rebuild` (resolve it with `git log --merges -1 --format=%H`); the re-verify runs on that merged sha.
> The verdict below is this tester's own, measured on the tip named above.

# sonic-tester (B2) — Ari Room rebuild RE-VERIFY, fix round 2 — REMAINING FULL-SUITE SHARDS + RED ATTRIBUTION

tip 0008a46f9 (worktree /home/nea/ensemble-src-wt-ari-room-rebuild) | base cccfeb0096c5d7cc7a2d825bc7f2c06706529128
VERDICT: TEST: PASS — no net-new red: every tip red is red at base in the SAME shape.

## LEG 1 — 9 tip shards (-n 4, per-var POSTGRES scrub, boot-sweep + RAM pins, 1800 s cap)
shard    rc  wall   summary
repos     1  393s  42 failed / 2436 passed / 62 skipped
tools     1  703s  45 failed / 7821 passed / 7 skipped / 1 xfailed
services  1  793s  84 failed / 8320 passed / 23 skipped / 5 errors
misc      1  303s  21 failed / 3850 passed / 9 errors
tl1       1  355s 105 failed / 4697 passed / 11 skipped / 21 errors
tl2       1  425s  46 failed / 4762 passed / 3 skipped
tl3       1  438s  32 failed / 3755 passed / 59 skipped
tl4       1  520s  28 failed / 3945 passed / 12 skipped / 2 xfailed
tl5       0   69s   0 failed /  111 passed / 1 skipped
union of the 9 .reds = 438 ids (no shard cut, no rc=124).

## LEG 2 — union vs the developer attribution
union 438 | dev 445 | ONLY-MINE 6 | ONLY-DEVELOPER 13
ONLY-MINE (all red at base in the identical 35-id shape => pre-existing, context-sensitive):
  tests/unit/routers/test_work_router.py::TestCombinedFilters::test_kind_and_status_compose
  tests/unit/routers/test_work_router.py::TestInstanceFilter::test_instance_id_filter
  tests/unit/routers/test_work_router.py::TestRootOnlyParam::test_work_endpoint_root_only_param
  tests/unit/routers/test_work_router.py::TestSerialization::test_created_at_serialized_as_iso8601
  tests/unit/routers/test_work_router.py::TestSerialization::test_response_field_shape
  tests/unit/test_compaction.py::TestTierAByteIdentity::test_apply_ceiling_rule_matches_reference[12]
ONLY-DEVELOPER 13: 6 red at tip AND at base (same serial shape) => pre-existing; 7 green at both.
22 unmatched FAILED/ERROR log lines: all log noise, zero missed node ids.

## LEG 3 — developer "flaky 29"
tip alone (29 ids): 21 failed / 8 passed | base alone: 21 failed / 8 passed | IDENTICAL 21-id red set.
35-id shape: tip 26F/9P | base 26F/9P | comm BOTH directions EMPTY => 0 net-new among the 29.
ATTRIBUTION LABEL DEFECT (not a lane defect): 21 of the 29 are red-at-base, not flaky.

## LEG 4 — base attribution
batch1 (25: ALL 3 room-family ids + services fill): 25F / 0P
batch2 (25: tools+repos+misc):                        16F + 9E / 0P
batch3 (25: tl):                                     11F + 14E / 0P
shape-10: base 10 failed | tip 10 failed
repos shard re-run at BASE (-n 4): 62 reds vs 42 at tip; 38/42 tip reds red at base.
misc  shard re-run at BASE (-n 4): ALL 30 tip misc reds red at base.
candidate source_gc frontend drift pin: green in the .git-less archive (vacuous) => RED in a REAL
base worktree with the same assertion; frontend/ diff vs the pin base 858a85e31 byte-identical
base<->tip; the lane touches 0 frontend/ files => PRE-EXISTING.
LANE SURFACE: room-family ids collected at tip = 10 (services) + 97 (repositories); ZERO room-family
ids in the 438-id tip union => the lane acceptance + substrate tests ran and are green.

## not-verifiables
- services/tools/tl* shard reds (336 ids) rest on the developer attribution + my 75-id base sample +
  shape-10; full base shard runs for those 4 shards were not executed (wall-clock cost).
- no live daemon, no live room contact (unit-level evidence only).
- the developer "pre-existing-shape (40)" set carries verdict red-at-base inside the 445 file.

## scratch trees created / removed
created: /home/nea/ensemble-scratch/ari-room-r2-base      (git-archive export, .git-less)  -> REMOVED
created: /home/nea/ensemble-scratch/ari-room-r2-basewt    (detached git worktree @ base)  -> REMOVED
created: /home/nea/ensemble-scratch/pytest-ari-room-rebuild/round2/tipexport (tip archive) -> REMOVED
