TEST: PASS

G4 mutation spot-checks (all reverted; tree clean after each):

m1 — daemon/services/system_schedules/registry.py member-#2 on_no_data "closed"→"open"
  BITES (3 failed):
    tests/unit/services/test_empress_love_schedule.py::TestMemberTwo::test_the_condition_is_the_council_binding
    tests/unit/services/test_empress_love_schedule.py::TestMemberTwo::test_the_condition_parses_with_the_real_parser
    tests/unit/services/test_empress_love_schedule.py::TestMetricGate::test_a_never_published_gauge_never_fires
  revert: git checkout -- ... ; status empty.

m2 — daemon/tools/upgrade_tools.py _empress_restart_flag_verdict force OFF refusal
  BITES in test_upgrade_restart_empress.py (10 failed):
    TestFlagGate::test_the_flag_replaces_the_provenance_verdict
    TestRails::test_the_global_rail_refuses_before_the_empress_subcap
    TestRails::test_the_empress_subcap_refuses_at_the_second_arm_in_6h
    TestRails::test_the_empress_subcap_refuses_at_the_third_arm_in_24h
    TestRails::test_a_promote_event_does_not_consume_the_restart_budget
    TestReceipt::test_the_pending_op_carries_the_basis
    TestReceipt::test_the_audit_row_carries_the_basis
    TestReceipt::test_the_journal_events_are_written
    TestReceipt::test_the_pending_wake_is_armed
    TestReceipt::test_the_execution_marker_carries_the_gate_passed_flag
  DOES-NOT-BITE: tests/unit/services/test_empress_love_context_block.py (0 failed) — the data-driven text pin is schema/source-level and is not sensitive to a runtime-only refusal mutation. Finding noted.
  revert clean.

m3 — daemon/manager.py disable single-flight guard (both followup + state-change) → always schedule
  BITES (2 failed):
    tests/unit/services/test_empress_love_schedule.py::TestSingleFlightReconcile::test_fifty_state_changes_schedule_one_reconcile
    tests/unit/services/test_empress_love_schedule.py::TestMidReconcileFlipFollowup::test_a_single_mid_reconcile_flip_schedules_one_followup
  revert clean.

m4 — daemon/services/settings_service.py .upper() on spec.env_var at os.environ.get site
  BITES (4 failed):
    tests/unit/services/test_empress_love_flag.py::TestLadder::test_env_true_is_on_from_the_env_tier
    tests/unit/services/test_empress_love_flag.py::TestLadder::test_upper_snake_alias_does_not_exist
    tests/unit/services/test_empress_love_flag.py::TestBootReverify::test_the_boot_resolve_bypasses_the_cache
    tests/unit/services/test_empress_love_flag.py::TestBootReverify::test_the_boot_fallback_uses_the_env_tier
  revert clean.

m5 — daemon/services/empress_love.py cached_flag_state() returns enabled=True on cold cache
  BITES (3 failed):
    tests/unit/services/test_empress_love_flag.py::TestCache::test_cold_cache_reads_cold_and_never_populates
    tests/unit/services/test_empress_love_schedule.py::TestMemberTwo::test_the_resolver_reads_the_flag_cache
    tests/unit/services/test_empress_love_schedule.py::TestSingleFlightReconcile::test_fifty_unreadable_consults_schedule_at_most_one_reconcile
  DOES-NOT-BITE: tests/unit/services/futurer_sweep/test_sweep_tick.py (0 failed) — its cold-cache pin checks source == "unreadable" only, not enabled. Finding noted.
  revert clean.

Final clean-state proof: git status --porcelain empty; git diff --stat empty.

G7 merge-readiness:
  git fetch origin: ok (auto gc)
  origin/latest = 713adbeae405ca54dbeee7fc6112a5e489d8b3a0 (expected 713adbeae405… ✓, no tip move)
  merge-base --is-ancestor origin/latest HEAD: FF-OK
  commits ahead: 47
  HEAD = cccfeb0096c5d7cc7a2d825bc7f2c06706529128 (matches)

G8 disk:
  df -h /home/nea: /dev/sda1 230G 193G 38G 84%
  du -sh worktree: 473M
  git worktree list: 72

Findings:
  - m2 expected context_block data-driven pin did NOT bite (runtime mutation not visible to schema/source-level pin).
  - m5 expected sweep_tick cold-cache/UNARMED pins did NOT bite (pin checks source only).
  No code defects found; change tests green on clean tree; merge-ready.
