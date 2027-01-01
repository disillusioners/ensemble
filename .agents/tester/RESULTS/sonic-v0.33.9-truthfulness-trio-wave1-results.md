# Sonic tester results — v0.33.9 truthfulness trio

Verdict: TEST: PASS

Interpreter proof: /home/nea/ensemble-src/.venv/bin/python; daemon.__file__ = /tmp/wt-sonic-tip/daemon/__init__.py

Worktree under test: /tmp/wt-sonic-tip detached at cf248c528 (base c55cf0ef0). Live install untouched.

## 1. Pre-invariant RED legs
- ① d291cc65a^ executor override: 5 failed / 2 passed
  Command: RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=/tmp/sonic-override/retire_stage_trees.sh ... pytest tests/unit/test_truthful_close_receipt_pins.py
  Result: FAILED P1,P2,P3,P5x2; 5 failed, 2 passed.
- ② 6d4156c1^ checkout + copied pin: 2 failed / 7 passed
  Result: FAILED managed/env doc pins; 2 failed, 7 passed.
- ③ base c55cf0ef0 + copied pin: 18 failed / 16 passed
  Result: 18 failed, 16 passed.

## 2. Mutation proof (representative invariants)
- Removed `("kv-leg", kv_verification)` from tip script -> P5 RED.
- `"ownership_leg": None` in close record -> P1 RED.
- `"build_identity": "MUTANT"` in close record -> P2 RED.
- Managed/env tier order inverted (`if True`) -> 2 RED (managed wins + cwd walk).
- Probe refused->timeout -> refused test RED.
- Probe timeout->refused (URLError + direct TimeoutError) -> timeout test RED.
- Probe HTTPError->timeout -> HTTP-error tests RED.
All source restored byte-identically (sha256 verified).

## 3. Net-new reds
Integrated sweep: 6 failed, 1268 passed.
The 6 are exactly the base reds:
- test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
- test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms
- test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible
- disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp
- disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading
- disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading
All 6 reproduced red at base c55cf0ef0; no new red node.

## 4. Pack
Pack: test/packs/stage_tree_close_authority_sonic_test.sh
Pre-exists and is registered in .agents/tester/PACKS.md at line 7222 in both base and tip (no PACKS.md diff in c55cf0ef0..cf248c528).
Base run: RESULT: PASS=2 FAIL=0
Tip run: RESULT: PASS=2 FAIL=0

## 5. Fixture safety
Escape guard in test_truthful_close_receipt_pins.py refuses /home/nea/ensemble-src, /home/nea/agents-ensemble, and /home/nea/ensemble-src-wt-* sibling paths; allows tmp paths (verified by direct call).
test_disk_watchdog_stage_tree_repo_tier.py uses synthetic repos under tmp_path only.
Probe tests use ephemeral 127.0.0.1 ports / local stubs; no live daemon or install path.

## 6/7. Named runs
- 3 new pin files: 7 + 9 + 34 = 50 passed.
- TestReadPairParity: 1 passed.
- Neighbours (stage_tree_s2o3_leg, stage_tree_leg, retire_stage_trees): 166 passed.
- Integrated sweep: 6 failed, 1268 passed.
