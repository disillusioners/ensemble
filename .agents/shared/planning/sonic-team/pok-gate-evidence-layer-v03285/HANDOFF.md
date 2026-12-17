# HANDOFF — pok-gate-evidence-layer-v03285 (wi-0efa2a2e, project 83da04de)

HANDOFF_PATH = .agents/shared/planning/sonic-team/pok-gate-evidence-layer-v03285/HANDOFF.md
Task tree: /home/nea/ensemble-src-wt-pok-gate-evidence-v03285 (branch `feature/pok-gate-evidence-layer-v03285`; base `a30b8da03` = origin/latest = `v0.32.84^{}`)
Release slot: **v0.32.85** (this commission; TEST-ONLY — runtime unchanged). `v0.32.83` stays SUPERSEDED-DEFECTIVE and `v0.32.84` stays failed-verification: neither is re-cut, neither is promoted. This lane performs NO promote, NO restart, NO live-install write.

## Files touched across modules

pokgate-test-portability (slot 1; `module/pokgate-test-portability` @ `c4e7f44e2`):
- tests/unit/test_pok_gate_embedded_stream_migration.py (+32/−16)

pokgate-pack-registration (slot 2; `module/pokgate-pack-registration` @ `4e9a52011`):
- test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh (NEW, 207 lines, mode 100755)
- .agents/tester/PACKS.md (ONE new prepend block, +10 lines; no other row touched)

pokgate-release-bump-v03285 (slot 3, wave 2 — hand-applied because `scripts/bump_version.py` unconditionally runs `uv sync`):
- CHANGELOG.md, pyproject.toml, tests/test_api.py, uv.lock, daemon/__init__.py (**the `__version__` literal ONLY**)

Integration / release:
- .agents/shared/planning/sonic-team/pok-gate-evidence-layer-v03285/HANDOFF.md (this file)
- merges `3f0b57792` (slot 1) + `f5e7d7c9f` (slot 2); integration tip `f5e7d7c9f`; diff range `a30b8da03..f5e7d7c9f` = 3 files, +249/−16, **zero files under `daemon/**`**

## What changed

1. **The 20-node evidence module is portable again.** `tests/unit/test_pok_gate_embedded_stream_migration.py` hardcoded the DELETED dev worktree `/home/nea/ensemble-src-wt-els-pokgate-fix1` (subprocess cwd at :788, `PYTHONPATH` at :793, `_POK_GATE_PATH` at :800) and opened that path UNGUARDED at MODULE scope (:876), so every other checkout died at COLLECTION with `FileNotFoundError` — all 20 defs dead, including in the staged release tree. Now: `_POK_GATE_PATH = pathlib.Path(pok_gate.__file__).resolve()`, `_REPO_ROOT = _POK_GATE_PATH.parents[2]`, `_run_pytest` derives cwd + `PYTHONPATH` at runtime (argv and the `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES="0"` env override unchanged), and the source read moved into a FUNCTION-scoped `pok_gate_source` fixture. Zero absolute literals remain (`grep ensemble-src-wt` = empty).
2. **Behaviour preserved, node-for-node.** AST node-ID diff base vs new = **20/20 identical, same order**; both M-1/M-2 needles byte-identical and still present in `daemon/services/pok_gate.py`; the transient patch → RED → restore → sha256-verify mechanism is unchanged.
3. **The module is gate-verifiable now.** At `a30b8da03` it had NO `.agents/tester/PACKS.md` row and NO pack script (git grep: only the prior handoff named it), so a dead collection never went RED in the gate. New pack `sonic_pok_gate_embedded_stream_migration_unit_test` (fail-loud interpreter, per-variable DB scrub, explicit `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, realpath import guard, mktemp scratch, dual-layer timeout) pins EXACTLY 20 collected / 20 passed and carries a self-test leg proving a defect-class module (module-scope unguarded `open()`) goes RED (`rc=2, collected=0`).
4. **Measured in FRESH trees, never the dev tree.**
   - Negative control, raw tag `v0.32.84` (detached tree + its own venv): `pytest <module>` → exit 2, `ERROR … - FileNotFoundErr…`, `Interrupted: 1 error during collection`; `--collect-only --continue-on-collection-errors` → **no tests collected, 1 error**; AST def count = **20 uncollectable nodes**; 15-file gate set → **711 passed / 1 failed / 1 error** — reproduces the fresh tester's measurement exactly.
   - Merged tip `f5e7d7c9f` (fresh detached tree + its own venv): pack → `IMPORT GUARD: PASS`, `COLLECTION GATE: PASS (20 nodes)`, `20 passed`, `SELF-TEST: PASS (rc=2, collected=0)`, `RESULT: PASS (20 passed, rc=0)`; 15-file gate set → **731 passed / 1 failed / 0 errors** — the 20-node gap is closed (711 + 20 = 731).
5. **Mutant legs re-run on the merged tip; every one RED, then byte-identical restore** (sha256 pre == post, `git status --porcelain` empty after each):

| leg | source mutated | RED evidence | restore sha (pre == post) |
|---|---|---|---|
| M-1 remove `check_truncation=False` | `daemon/services/pok_gate.py` | 2 failed (both length legs), rc=1 | `813aa330182ece5a…` |
| M-2 classify length as unparsable | `daemon/services/pok_gate.py` | 1 failed (escalation pin), rc=1 | `813aa330182ece5a…` |
| drop-the-header | `daemon/services/embedded_llm_stream.py` | 2 failed / 18 passed (wire leg + in-suite leg), rc=1 | `087bac09f22b6605…` |
| never-logs | `daemon/services/embedded_llm_stream.py` | 8 failed / 45 passed (`TestObservability`), rc=1 | `087bac09f22b6605…` |
| never-cancels | `daemon/services/embedded_llm_stream.py` | 4 failed / 49 passed (`TestCapCancellation` + C1), rc=1 | `087bac09f22b6605…` |

6. **Runtime unchanged.** No `daemon/**` logic was modified; the only `daemon/**` byte in the release is the `__version__` literal in the bump commit.

## What is UNTESTED

- The **v0.32.85 tag tree** is verified lightly after tagging (pack + module + the 15-file gate set). The five mutant legs were measured on a fresh tree at the MERGED tip, whose test/runtime bytes are identical — the bump adds only the 5 version files.
- The full repo suite is NOT run here (the tester lane owns it); the 15-file gate set is this lane's measured surface.
- The pre-existing red `test_pok_gate_answer_is_in_known_tool_names` (272-vs-281 tool-count pin, `tests/unit/tools/test_pok_gate_tool_unit.py`) is **not fixed** (runtime fence) and is red on BOTH the tag and the merged tip — the same single failure the prior lane and the fresh tester both measured.
- Live LLM behaviour: untouched by this lane (the module is network-free `httpx.MockTransport`; no live call).
- The PACKS.md row's `Last run` / `Status` cells still record the base-registration observation (`RESULT: FAIL` at `a30b8da03`, RED by design); the merged-tip GREEN numbers live in this handoff rather than a re-stamped row (house practice: historical evidence cells stay as observed; the 20/20 pin was confirmed, so no pin move was required).
- No promote / restart / live-install write (commission fence) — the promote command is recorded below for the Emperor.

## Known risks

- **Mutant legs patch the tree `daemon` actually imports.** With the derived path, a wrong-tree interpreter would land the transient patch on THAT tree (restored byte-identically in the `finally`). The pack's realpath import guard is the mitigation; a wrong-tree run is also a fake GREEN.
- **Hand-applied bump.** `scripts/bump_version.py` unconditionally runs `uv sync` (forbidden here), so the 5-file bump is applied by hand, mirroring `a30b8da03` exactly; `uv.lock`'s `ensemble` entry is edited in place, not regenerated.
- **Floor pair not advanced.** `PIPELINE_SCRIPTS_FLOOR_COMMIT` / `PIPELINE_SCRIPTS_REV` stay `873d088e9…`: this release touches no `scripts/upgrade`, and the stage gate only needs the floor to be an ancestor of the built tree and equal to the stamp (both still true — the same values v0.32.84 staged with).
- **Disk.** The stage headroom gate is 12 GiB on a 94%-full root; verification trees and scratch venvs are closed/deleted before the `df` read. If the gate refuses, nothing is staged (reported, never forced).
- **Fleet RAM-guard saturation** (21–23 other-lane holders) refused several exec admissions during this lane (anomaly `8d1993b2`, filed by a coder); every retry succeeded and no result was taken from a refused call.
- The module's 4 subprocess pytest runs add ~30–60 s to the file (pack wall ≈ 55 s).

## How to verify

```bash
# from a FRESH tree at the v0.32.85 tag — never the dev tree, never the task worktree
cd <tag-tree> && PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__)"   # must resolve INSIDE the tree
timeout 300 bash test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh
# expect: IMPORT GUARD: PASS / COLLECTION GATE: PASS (20 nodes) / 20 passed / SELF-TEST: PASS / RESULT: PASS (20 passed, rc=0)
PYTHONPATH=$PWD .venv/bin/python -m pytest tests/unit/test_pok_gate_embedded_stream_migration.py tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/test_pok_gate_prompt_mutations_scratch.py tests/unit/test_snapshot_embedded_stream_migration.py tests/unit/test_snapshot_search_service.py tests/unit/test_snapshot_embedding_service.py tests/unit/test_embedded_llm_stream.py tests/unit/test_llm_stream_watchdog.py tests/unit/test_skill_embedded_stream_migration.py tests/unit/test_response_validation.py tests/unit/test_llm_error_classifier.py tests/unit/test_llm_failover_v2.py tests/unit/test_empty_response_guard.py tests/unit/test_malformed_llm_response_guard.py -q -p no:cacheprovider
# expect: 731 passed / 1 failed (the pre-existing tool-count pin) / 0 errors
```

**Promote command for the Emperor** (the ceremony lane owns it; this lane does NOT promote):
`ENSEMBLE_UPGRADE_LIVE=1 VERSION=v0.32.85 bash scripts/upgrade/promote.sh live --f2-verified-closed` — run on the install host against the staged slot. `VERSION=<v>` must be an environment assignment BEFORE `bash` (a positional word after the target token exits 78).

## Bash-raises used

none

## Complexity self-assessment

medium — the same verdict as the §2.5 assessment at plan-open; no override, no handover raised. The change itself is shallow (one test module's path derivation plus a pack registration; runtime untouched; disjoint partitions), but the evidence choreography (tag-checkout negative control, five mutant legs, the 15-file gate set in two trees) and the 12 GiB stage gate against a 94%-full root make the integration/release phase non-trivial.
