# HANDOFF — pok-gate-evidence-layer-v03286 (wi-0efa2a2e, project 83da04de)

HANDOFF_PATH = .agents/shared/planning/sonic-team/pok-gate-evidence-layer-v03286/HANDOFF.md
Task tree: /home/nea/ensemble-src-wt-pok-gate-evidence-v03286 (branch `feature/pokgate-pack-redpath-v03286`; base `762069c9c` = origin/latest = `v0.32.85^{}`)
Release slot: **v0.32.86** (this round-2 fix attempt; TEST-ONLY — runtime unchanged). `v0.32.85` is already pushed + staged and is NEVER re-cut; `v0.32.83`/`v0.32.84` stay untouched. This lane performs NO promote, NO restart, NO live-install write.

## Files touched across modules

pokgate-pack-redpath (round-2 fix, slot 1; `module/pokgate-pack-redpath` @ `3bf5f6cd1`):
- test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh (+4/−2)

pokgate-release-bump-v03286 (slot 2, hand-applied because `scripts/bump_version.py` unconditionally runs `uv sync`):
- CHANGELOG.md, pyproject.toml, tests/test_api.py, uv.lock, daemon/__init__.py (**the `__version__` literal ONLY**)

Integration / release:
- .agents/shared/planning/sonic-team/pok-gate-evidence-layer-v03286/HANDOFF.md (this file)
- merge `cedd1e100` (module/pokgate-pack-redpath, --no-ff); round-2 diff `762069c9c..cedd1e100` = **1 file, +4/−2**; the test module and `daemon/**` are byte-identical to `762069c9c`
- round-2 bump commit follows this handoff on the same branch; the annotated tag `v0.32.86` sits on that bump commit (not on this handoff, not on the merge)

## What changed

1. **Fix of the reviewer's ONE blocking finding** (`test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh`): the phase-2 `timeout "" env … pytest … >"" 2>&1` is now wrapped in `set +e` … `RC=$?` … `set -e` (:145-151), matching the house idiom (`test/packs/bash_spawn_reaper_feature_test.sh:85-90`) and the script's own phase-1/self-test legs. Before the fix, `set -e` from :130 aborted the script at the timeout line on any RED run, so `RC=$?`, `cat ""`, the `RESULT: TIMEOUT` branch, the passed-count pin and `RESULT: FAIL (rc=…)` were unreachable and the log was lost to the cleanup trap.
2. **Non-blocking nit fixed in the same file**: `-p no:cacheprovider` added to the collect invocation (:113) and the phase-2 pytest invocation (:147), so no `.pytest_cache/` can appear in the tree (verified: none after a full GREEN run).
3. **RED-path proof at the new tip** (transient M-1 needle removal from `daemon/services/pok_gate.py`, restored byte-identically): the pack now prints the pytest log and the summary and exits nonzero — `6 failed, 14 passed` printed, then **`RESULT: FAIL (passed=14 != 20)`**, pack rc=1. Restored sha256 `813aa330182ece5a…` pre==post, `git status --porcelain` empty.
4. **GREEN at the new tip**: pack → `IMPORT GUARD: PASS` / `COLLECTION GATE: PASS (20 nodes)` / `20 passed` / `SELF-TEST: PASS (rc=2, collected=0)` / `RESULT: PASS (20 passed, rc=0)`, exit 0; `bash -n` clean.
5. **15-file gate set at the new tip**: **731 passed / 1 failed / 0 errors** (163 s) — the single failure is the pre-existing `tests/unit/tools/test_pok_gate_tool_unit.py::TestToolRegistration::test_pok_gate_answer_is_in_known_tool_names` (tool-count pin), which the tester already proved red on the v0.32.84 base tag.
6. **Mutant legs at the new tip**: M-1 via the RED-path pack run (6 failed, rc=1, restore equal); M-2 (`if finish_reason == "length" or both_empty:` → `if both_empty:`) → 1 failed, rc=1, restore sha `813aa330182ece5a…` equal, status clean. The rest of the mutant table is unchanged bytes: the test module and `daemon/**` diff zero lines vs `762069c9c`.
7. **No behaviour change** in the test module, the runtime, or `.agents/tester/PACKS.md` — the pack row's claims stay accurate (invocation, pins, scope unchanged).

## What is UNTESTED

- The **v0.32.86 tag tree** is verified lightly after tagging (pack + module). The 15-file gate set and the mutant legs were measured on the merged tip, whose test/runtime bytes are identical to the tag (the bump adds only the 5 version files).
- The `RESULT: TIMEOUT` (rc=124) branch and the `rc!=0` with 20-passed branch were not hit by this run; they are reachable by construction after the `set +e`/`set -e` wrap (the wrap guarantees `RC=$?` is captured; a partial-failure run reports the passed-count pin first by design — see Known risks).
- The full repo suite is NOT run here (the tester lane owns it).
- The pre-existing red `test_pok_gate_answer_is_in_known_tool_names` is not fixed (runtime fence) and is red on both the base and the new tip.
- The `.agents/tester/PACKS.md` row's historical `Last run`/`Status` cells (they record the v0.32.85 base-RED registration observation) are not re-stamped; the row's invocation, pins and scope are still exact and unchanged.
- Live LLM behaviour untouched (the module is network-free `httpx.MockTransport`).
- No promote / restart / live-install write; the protected `stage-v0.32.85` tree and its claim row are left untouched.

## Known risks

- **Branch ordering in the RED path**: the passed-count pin fires before the `rc!=0` branch, so a partial-failure run reports `RESULT: FAIL (passed=N != 20)` rather than `RESULT: FAIL (rc=1, N passed before failure)`. Both exit nonzero and both print the pytest log tail; a full failure (0 passed) still hits the passed-count/no-summary branch.
- **Mutant legs patch the tree `daemon` actually imports** (derived path); the pack's realpath import guard is the mitigation and a wrong-tree run would be a fake GREEN.
- **Hand-applied bump** (`bump_version.py` runs `uv sync`, forbidden); `uv.lock`'s `ensemble` entry edited in place, not regenerated.
- **Floor pair not advanced** (`PIPELINE_SCRIPTS_FLOOR_COMMIT`/`PIPELINE_SCRIPTS_REV` = `873d088e9…`): no `scripts/upgrade` change; the stage gates still pass (ancestor of the built tree + stamp == floor).
- **Disk headroom gate 12 GiB** on a 94%-full root: the `df -B1 /` read is taken immediately before staging; verification trees and scratch venvs are closed before the stage.
- **Fleet RAM-guard saturation**: transient `budget-reservation-saturated` exec refusals (anomaly `8d1993b2`); retried to success.

## How to verify

```bash
# from a FRESH tree at the v0.32.86 tag — never the dev tree, never the task worktree
cd <tag-tree> && PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__)"   # must resolve INSIDE the tree
bash -n test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh
timeout 300 bash test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh
# expect: IMPORT GUARD: PASS / COLLECTION GATE: PASS (20 nodes) / 20 passed / SELF-TEST: PASS / RESULT: PASS (20 passed, rc=0)
PYTHONPATH=$PWD .venv/bin/python -m pytest tests/unit/test_pok_gate_embedded_stream_migration.py tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/test_pok_gate_prompt_mutations_scratch.py tests/unit/test_snapshot_embedded_stream_migration.py tests/unit/test_snapshot_search_service.py tests/unit/test_snapshot_embedding_service.py tests/unit/test_embedded_llm_stream.py tests/unit/test_llm_stream_watchdog.py tests/unit/test_skill_embedded_stream_migration.py tests/unit/test_response_validation.py tests/unit/test_llm_error_classifier.py tests/unit/test_llm_failover_v2.py tests/unit/test_empty_response_guard.py tests/unit/test_malformed_llm_response_guard.py -q -p no:cacheprovider
# expect: 731 passed / 1 failed (pre-existing tool-count pin) / 0 errors
```

**Promote command for the Emperor** (the ceremony lane owns it; this lane does NOT promote):
`ENSEMBLE_UPGRADE_LIVE=1 VERSION=v0.32.86 bash scripts/upgrade/promote.sh live --f2-verified-closed` — run on the install host against the staged slot; `VERSION=<v>` must be an environment assignment BEFORE `bash` (a positional word after the target token exits 78).

## Bash-raises used

none

## Complexity self-assessment

low — round-2 fix attempt: one file (+4/−2) in the pack script, addressing ONE blocking finding (set -e wrap), plus the 5-file hand bump. No runtime, no test-module change. No override, no handover raised.
