# Sonic Ari-Room-Rebuild Results

TEST: FAIL

## Packs (LEG 1)
- ari_room_rebuild_a_substrate_context_unit_test.sh: RESULT: PASS (139 passed, 177.97s)
- ari_room_rebuild_b_delivery_tools_unit_test.sh: RESULT: PASS (168 passed, 1 deselected, 163.53s)
- ari_room_rebuild_c_consumer_integration_unit_test.sh: RESULT: PASS (243 passed, 219.42s)

## Room family (LEG 2)
- run_family.sh verify: 5 failed / 1312 passed / 2 skipped (71 files, 324.75s)
- set-diff verify.reds vs base.reds: empty (net-new 0 within lane base)
- vs commission base-red-set.txt: seal-map red IN commission; 4 others NOT in commission
  - all 4 proven RED at base sha cccfeb0096c5d7cc7a2d825bc7f2c06706529128 (pre-existing):
    - test_context_module_split::test_context_messages_is_under_three_thousand_lines (RED at base)
    - test_proactive_compaction_ns_trap_fix::...cle_guard_lineno_pin_secondary (RED at base)
    - test_proactive_compaction_ns_trap_fix::...empty_replacement_lineno_pin_secondary (RED at base)
    - test_instance_auto_join::test_spawn_site_enumeration (RED at base)

## Sensitivity (LEG 3) — all mutants went RED
- M1 (default channel rendered in block): removed if is_default_channel(room): continue in joined_room_context.py:2294 → RED test_the_default_channel_is_not_rendered_in_the_block
- M3 (unread counts own posts): removed author_iid guard in repository.py nudge scan → RED test_the_nudge_unread_ignores_the_members_own_post (+ max_seq)
- M11 (feature-switch verb refusal removed): _feature_disabled_refusal always None in tools/room.py → RED test_every_verb_refuses_feature_disabled_while_off (+ 4 more)
- M12 (seam routing removed): route_post call replaced with empty in room_delivery.py → RED test_seam_routes_a_tagged_live_seat_through_the_lane_machinery + integration leg
- Unlisted (ARI_ROOM_JOIN_AGENT_IDS emptied in models.py) → RED (broad; grant/seat/inventory tests)

## Full unit suite (LEG 4)
- Shards: services (84f/5e), tools (46), repos+routers (47), misc (30), toplevel x5
- Union tip reds: 447 node ids
- Set-diff vs base (run at cccfeb): 35 candidate net-new; 28 pass in isolated parallel run (ordering artifacts); 6 pass individually; 1 deterministic net-new red:
  - tests/unit/tools/test_tool_usage_digest_registration.py::test_committed_bundle_equals_generator_output
    (green at base, red at tip; drift: "payload key categories" — allowlist bundle stale after room_join tool registration)
- Net-new reds (deterministic): 1

## Positive control (LEG 5)
- Unmutated tip: 70 passed on the mutant-killer test set (silence + substrate + feature_disabled + seam + integration)

## Acceptance item (LEG 6)
- test_ari_room_rebuild_integration.py: 10 passed
  - (a) silence: test_the_default_channel_is_silent_for_the_seated_ari; @tag interrupts: test_an_at_tag_in_the_default_channel_still_interrupts_the_seat
  - (b) sweep wake: test_the_sweep_delivery_wakes_the_tagged_live_ari (outcome.routed=True; manager records enqueue)
  - (c) legacy append_message with tagged_members exercised in test_room_delivery (pack B) without raising

## Hygiene (LEG 7)
- Throwaway worktrees removed (wt-mut, wt-base/ari-room-base); scratch dirs removed
- df /home/nea: 85% → 86%

## not-verifiables
- PostgreSQL unexercised (no PG on host); NULL-safe SQL shapes SQLite-proven only
- Full-suite 6 parallel-order flakes + 28 full-suite-ordering artifacts not individually deterministic regressions
- Live daemon / graph task not exercised

## Verdict
TEST: FAIL (1 deterministic net-new red: test_tool_usage_digest_registration.py::test_committed_bundle_equals_generator_output)
