# SONIC v0.33.16 comparator-guard-cut — re-verify results (fresh leg)

TEST: PASS

## Packs / suites run
- `tests/unit/tools/test_upgrade_tools.py` @ tag `ac08df3c58fee19d83034cc16decb01214c64125` (importlib mode): **277 passed, 3 failed** (57.04s). Failing node ids (all pre-existing, reproduced on base `645525fb`):
  - `tests/unit/tools/test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks`
  - `tests/unit/tools/test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms`
  - `tests/unit/tools/test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`
- `tests/test_api.py::test_health_check`: **1 passed** (5.63s).
- `TestVersionSortKeyVPrefix` unmutated: **10 passed** (1.48s).
- New mutant (guard reverted `isdecimal()` -> `isdigit()`): **1 failed, 9 passed** (1.89s); failing node: `test_key_v_prefix_fail_closed_on_non_decimal_segment` with `ValueError: invalid literal for int() with base 10: '²'` at `daemon/tools/upgrade_tools.py:2389`.
- v-stripping mutant (in-memory, v-tags back to lexical rank): **4 failed, 6 passed** (2.08s); failing nodes: `test_key_v_prefix_chain_the_broken_case`, `test_key_v_prefix_strips_only_the_v_not_the_major`, `test_key_non_numeric_fallback_lexical_within_rank`, `test_call_site_max_picks_newest_house_tag`.
- Base worktree `645525fb`: **276 passed, 3 failed** (same three node ids).

## Mutant restore proof
- New mutant worktree file hash before: `72c2f23c8c0587e4335be9a46a242422f64ec35fcaaa95fa7c2c9e7c13bafc75`
- After restore: `72c2f23c8c0587e4335be9a46a242422f64ec35fcaaa95fa7c2c9e7c13bafc75`
- `cmp` with unmutated tag tree: IDENTICAL; `git status`/`git diff HEAD` empty.

## Pre-existing red attribution
- Location-independent: `TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks` (fails inside and outside a git repo).
- Location-dependent: `TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms` and `TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible` (fail when scratch dir is inside a git worktree; pass with `--basetemp` outside).

## F1 empirical
- `v0.33.²` -> `(0, (), 'v0.33.²')`, no raise.
- `0.33.²` -> `ValueError` (named residual, verified).
- House chain max == `v0.33.16`; all listed ordering assertions passed; every return path returned a 3-tuple `(int, tuple, str)`, including `""`, `"v"`, `"V0.33.13"`, `"v01.2.3"`, `"v0.33.²"`.

## Release vehicle
- Four version sites all `0.33.16`.
- `PIPELINE_SCRIPTS_FLOOR_COMMIT` == `PIPELINE_SCRIPTS_REV` == `f4f9a50a8e83cb8edd53828ad6ed4cbff028528e`; ancestor check rc=0; `v0.33.16^{commit}^1` == same sha.
- Migration delta: 0 files.
- Staged manifest: version `v0.33.16`, binary_version `0.33.16`, staged_at `2027-01-01T21:23:12Z`, source_commit `ac08df3c58fee19d83034cc16decb01214c64125`, rollback_safe `true`, binary_sha256 `9cc55e3f0e011c3c1cac5417bd63949b1ece2f8d8af5c0f7a2ea83a99b498d84`.
- Release copy and stage-tree dist copy sha256 both equal manifest binary sha256.
- `releases/current` -> `v0.33.7` (unchanged).
- Protected staged releases unchanged: v0.33.8 `0a943cb77ef92862`/174611013/5592, v0.33.9 `c72133fc48d47b18`/174588928/5592, v0.33.11 `a6f6e4833ab0d348`/174581255/5592, v0.33.13 `6ee53ffa6674f7b3`/174603345/5592, v0.33.15 `910a5659bb9d26ad`/174604027/5592.
- Remote tags: `v0.33.16` object `e61167010a000bba7bbeebb7a8176b801c4198ee` and peel `ac08df3c58fee19d83034cc16decb01214c64125`; no `v0.33.14` tag.
- Reviewer results artifact sha256 `dd81d6e1525be9ac9c7d88faa4c6aab58561bc032af523335eb646f17852b469` (canonical and tag tree identical).

## Not verifiable / not checked
- End-to-end upgrade-arm path through `system_upgrade` with real v-prefixed staged releases (no harness).
- Plain branch exotic-digit crash (`0.33.²`) remains by design (named residual).
- Full repository suite not run (only module suite + health check).
- No separate "build sidecar" file was located; provenance is carried in manifest `stage_provenance.be` and matches stage dist/release copy.
- Existing `sonic_v03315_comparator_version_sort_key_test` pack is version-specific to v0.33.15 and was not run; no new v0.33.16 pack was registered.
