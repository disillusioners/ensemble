# RESULTS — sonic verification leg: stage-tree-compact-tag-version-parse

Branch `fix/stage-tree-compact-tag-version-parse` @ `38bcf79d25fb0d426b0243bd7328ef1a33980026`,
worktree `/home/nea/ensemble-src-wt-compact-tag-parse`, diff base `d9985fb48` (pinned; the four
in-scope files are byte-identical between `b1d965075` and `d9985fb48` — verified empty diff).
All runs with `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`, timeout-wrapped.

VERDICT: PASS.

## Pack runs (exact counts)

| suite | result |
|---|---|
| tests/unit/test_worktree_retire.py (85 collected) | 84 passed, 1 skipped |
| tests/unit/test_retire_stage_trees.py (119 collected) | 119 passed |
| daemon consumers test_stage_tree_leg.py + test_leg_parity_and_cap.py + test_drain_safe_census.py (tests/unit/services/disk_watchdog/) + tests/unit/scripts/maintenance/test_staged_payload_janitors.py | 56 passed |
| **gate total (two files + consumers + janitors)** | **259 passed, 1 skipped** — matches the handoff |
| neighbouring six-suite set (executor-family retention elements, truthful close receipt pins, stage-tree S2O3 leg, disk executor family declaration, stage-tree lifecycle docs, resource-threshold response revision) | **167 passed** — matches the handoff |
| dispatch minimum three suites individually | janitors 17, disk-executor-family-declaration 38, stage-disk-headroom-gate 42 (97 total) |

The 1 skip is the PRE-EXISTING opt-in read-only canary
(`tests/unit/test_worktree_retire.py:2392`, `WORKTREE_RETIRE_REAL_CANARY=1` gate) — unrelated
to this change; no new skips.

## Sensitivity demonstration (RED/GREEN proven, all mutations restored)

- **Phase A — tip `.py` swapped for the BASE buggy parse** (base `d9985fb48` file content, inode
  preserved): 5 RED — `test_compact_stage_tag_parses_to_its_dotted_tuple`,
  `test_unexpandable_compact_width_fails_closed`, `test_compact_tag_is_no_longer_kept_as_in_pipeline`,
  `test_dotted_and_compact_equivalents_classify_identically`,
  `test_shell_and_python_instruments_normalize_identically`; 6 correctly-green (dotted-path +
  shell-side tests). Failure line: `assert (32143,) == (0, 32, 143)`. Restored (sha256 match).
- **Positive control**: 11/11 GREEN at the tip after restore.
- **Phase B — `.sh` `normalize_version_core` mutated to the buggy dot-split**: 4 RED —
  `test_shell_embedded_parse_expands_compact_tag`,
  `test_shell_embedded_parse_fails_closed_on_unexpandable_width`,
  `test_shell_version_newer_reads_compact_as_older`, + the agreement test; 7 correctly-green.
  Restored (sha256 match). **The cross-instrument agreement test fails in BOTH directions — it is
  real.** Positive control 2: 11/11 GREEN.
- End state: `git status --porcelain` EMPTY, `git diff` empty, both file sha256s equal the
  pre-mutation tip values (`5a99ba5b…` / `f26e3550…`).

## Before/after — the FIVE REAL TREES (real functions at base `d9985fb48` and tip, both instruments)

| tree name | tag | base parse | tip parse | keep-role base → tip | version_gt(current,tag) base→tip |
|---|---|---|---|---|---|
| ensemble-src-wt-stage-v032143 | v032143 | (32143,) | (0,32,143) | in-pipeline → None | False → True |
| ensemble-src-wt-stage-v032144 | v032144 | (32144,) | (0,32,144) | in-pipeline → None | False → True |
| ensemble-src-wt-stage-v032145 | v032145 | (32145,) | (0,32,145) | in-pipeline → None | False → True |
| ensemble-src-wt-stage-v032146-dwr | v032146 | (32146,) | (0,32,146) | in-pipeline → None | False → True |
| ensemble-src-wt-stage-v032147-dwr | v032147 | (32147,) | (0,32,147) | in-pipeline → None | False → True |

current = `v0.33.7` from the LIVE census path `/home/nea/agents-ensemble/releases/state.json`
→ (0,33,7); rollback `v0.33.6` → (0,33,6). Shell instrument agrees on every row.

## Safety property + fail-closed

- `/home/nea/ensemble-src-wt-stage-v0.33.7`: keep role `current` at base AND tip (a KEEP role —
  the eq-current check precedes the gt check; measured with live current/rollback, never None).
- Newer dotted `v0.33.11` → (0,33,11), reads newer, kept `in-pipeline` (`.py`), `version_newer`
  True (`.sh`). The fix loosens ONLY the five pinned trees.
- Ambiguous widths `v1 v32 v0338 v03214 v0321434` → `None` at the tip in BOTH instruments
  (base parsed them `(1,) (32,) (338,) (3214,) (321434,)`); `version_newer` returns `None` in
  both argument positions — never True. An unparseable stage candidate is `V_BLOCK` /
  `stage-version-unparseable` (`worktree_retire.py:1504`) BEFORE any comparison; unparseable
  current → `V_BLOCK` `stage-current-unproven` (`:1535`).
- Dotted no-regression: `v0.32.143`→(0,32,143), `v0.33.7`→(0,33,7), `v0.33`→(0,33); bare
  `032143`→(0,32,143) in the `.py` (bare path). Cross-instrument agreement: 23/23 TAG-SHAPED
  inputs (dotted, compact, `-dwr`/`+build5` suffixes, malformed) agree; the only disagreements
  are bare non-tag inputs (`032143`, `0.33.7`) where the `.sh` front-end requires the `v` prefix
  and REFUSES → None — documented by-design front-end divergence, fail-closed direction.
- `.sh` embedded python: `bash -n` OK; NO cross-file import (grep count 0); the new m2 tests and
  an independent /tmp harness both exec the embedded functions STANDALONE from base AND tip `.sh`
  (AST-extract + explicit namespace) — the self-containment contract holds.

## Fence compliance

No merge/push/tag/stage/promote; no worktree removed or closed; no env/DB/KV write; no
retire/close executed against any live tree; only directory-listing reads on the seven named
paths; temporary mutations restored and proven clean (above).

## NOT-VERIFIED (volunteered)

1. NO end-to-end retire/close pass over the five real trees (fence forbids) — the classification
   change is proven at the function level only.
2. No compact-named git TAG exists in this repo today; the `.sh` reads tags via
   `git describe --tags --exact-match`, so its compact branch is function-level-proven only.
3. The LIVE INSTALLED executor (`/home/nea/agents-ensemble/current/scripts/maintenance/…`,
   release v0.33.7) still carries the buggy parse — unchanged by this branch; the live tree set
   is untouched.
4. `worktree_retire.py`'s `--execute`/remove path was not run (untouched by the diff).
5. In the LIVE census the `v0.33.7` tree's keep role may read `current`/`staged` depending on the
   live staged-tag set; measured with ctx {current, rollback} — a KEEP role either way.
6. The handoff's daemon-consumer paths are abbreviated (`tests/unit/test_stage_tree_leg.py`);
   the files actually live under `tests/unit/services/disk_watchdog/` — counts verified at the
   real paths.
7. Sensitivity was demonstrated on the 11 new tests + the agreement test; the neighbouring
   suites were not re-run under a mutated parse.
