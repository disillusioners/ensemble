# sonic re-verify RESULTS — feature/empress-lovely-care-rename (tip 5a9b59cd5a53868e005167e15e6a3166a167e5da, base 1c43437ef595267db6518e6ebeef3eea31b93c86)

TEST: PASS — net-new reds (tip failures − base failures) = EMPTY.

## Packs run (ONE invocation each, timeout-wrapped, ENSEMBLE_SELF_ENV=dev, PYTHONPATH=<wt>, per-variable env scrub via the pack)
- BASE `test/packs/empress_love_unit_test.sh` @ /home/nea/ensemble-src-wt-elc-tester-base — RESULT: FAIL (rc=1) — 8 failed / 891 passed / 1 skipped (154.42s)
- TIP  `test/packs/empress_lovely_care_unit_test.sh` @ delivered wt — RESULT: FAIL (rc=1) — 7 failed / 893 passed / 1 skipped (129.04s)

## Base failure set (8)
- tests/unit/tools/test_upgrade_journal.py::TestExecutorSpawn::test_real_spawn_env_and_process_group_independence  ← BASE-ONLY (pre-existing; NOT in the registered known-7; GONE at tip)
- tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant
- tests/unit/metrics/test_metrics_family_adjudication.py::TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files
- tests/unit/metrics/test_metrics_family_adjudication.py::TestTheBudget::test_each_family_stays_inside_its_declared_band
- tests/unit/metrics/test_metrics_family_adjudication.py::TestThePlanningProjectionIsNeverEnforced::test_the_f21_release_vocabulary_is_bounded
- tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space
- tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom
- tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_measured_total_is_646_under_the_cap

## Tip failure set (7) = the registered KNOWN BASE REDS exactly
= the base set minus TestExecutorSpawn::test_real_spawn_env_and_process_group_independence.

## Net-new reds = tip − base = EMPTY (required EMPTY ✓)
Registry cross-check: the registered "KNOWN BASE REDS = 7" is accurate AT THE TIP; AT THIS BASE the measured set is 8 (the extra pre-existing red is the TestExecutorSpawn leg above).

## Mutation sensitivity (PROVEN — mutant planted in the OLD-TIP scratch, never the delivered tree)
- mutant: daemon/services/settings_service.py:1774 `raw_env = os.environ.get(spec.env_var) if spec.env_var else None` → `... if os.environ.get(spec.env_var) is not None else os.environ.get("Empress_Love") ...` (an Empress_Love alias added to the resolver's env tier; resolver file is IDENTICAL between 4fcc56214 and 5a9b59cd5)
- observed RED: `tests/unit/services/test_empress_lovely_care_flag.py:271: AssertionError: FlagState(enabled=True, source='env', detail='resolved')` — 1 failed in 1.19s
- restore: byte-identical (cmp), old-scratch status clean before the close

## Positive control (PROVEN)
- control leg run: `test_the_old_env_var_names_arm_nothing` at the tip, unmutated → `1 passed in 0.89s` (rc=0)
- observed values from the real resolver (temp-SQLite, in-process): old names only → FlagState(enabled=False, source='default', detail='resolved'); Empress_Lovely_Care=true → FlagState(enabled=True, source='env', detail='resolved')

## Receipts
- stale scratch closed: wt-close path=/home/nea/ensemble-src-wt-elc-tester-tip tip=4fcc562149d72de5fdbf4ba67b5f70dba12247b1 rc=0 (plain `git worktree remove`, NO --force)
- delivered worktree `git status --porcelain` after the run: EMPTY
- base scratch reused (not re-created); its scratch-adapted pack copy (one-line import-proof path re-pin, reported) was removed after the run
- exec refusals: 3× bash ram_limit_exceeded / budget-exhausted (fleet) at 09:29:56Z, 09:30:05Z, 09:30:20Z — INFRA, retried, not counted as failures

## Harness adaptations (disclosed)
1. The base pack's import proof greps for `/home/nea/ensemble-src-wt-empress-love` — a developer worktree that no longer exists on this host — so the pack as written cannot run in ANY scratch checkout. A copy was run with ONLY that path re-pinned to the tree under test (line 25); every other byte identical.
2. The counter-mutation was planted at the OLD-TIP scratch (the dispatch's sanctioned fallback) because the resolver and the target test file are byte-identical between 4fcc56214 and 5a9b59cd5.
