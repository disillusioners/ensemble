# Sonic Tester RESULTS — guideline-fail-closed-census-gate (census-gate)

**Verdict:** `verdict: pass`
**Task:** `sonic/guideline-fail-closed-census-gate` (phase 1, build only)
**Worktree under test:** `/home/nea/ensemble-src-wt-census-gate` @ `9cb1f04aa1d49c5eabb7d599a154a06dd08d266e` (branch tip, HEAD verified)
**Integration tip:** `8172fda0648c0b9754a5a89a634339bc78cbd360`
**Base:** `917c0bd520a6c880df36acf9b15cca76a8074b07`
**Diff range tested:** `917c0bd52..9cb1f04aa` — 3 files, +1165, 0 deletions
**Tester:** independent tester (fresh eyes); author numbers treated as claims until reproduced.

---

## 1. GREEN at the tip

```
cd /home/nea/ensemble-src-wt-census-gate && env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  timeout 300 /home/nea/ensemble-src/.venv/bin/pytest \
  tests/unit/test_guideline_fail_closed_census_gate_pins.py --tb=short -q -rs -p no:cacheprovider
```

→ **27 passed in 0.75 s** (6.70 s wall incl. interpreter start). **0 failed, 0 skipped, 0 xfailed, 0 deselected.**
`--collect-only -q` → **27 node ids collected, 1 file** (non-vacuous census).
`-v` run: all 27 node ids reported PASSED — no silent skip, no deselection.
Author claim reproduced: 27 GREEN.

## 2. RED-first (guideline absent) — reproduced

Disposable scratch worktree at `9cb1f04aa`; guideline `rm`'d.

→ **7 failed, 20 passed in 0.74 s**, pytest **exit 1** (assertion failure, NOT a collection error).
Failure message (exact, all 7 nodes):
`Failed: guideline absent: docs/guidelines/guideline-fail-closed-census-gate.md does not exist in this tree; the fail-closed census-gate pin register cannot be checked`

The 7 failures are exactly `TestGuidelinePinRegister` (3) + `TestRegisterMutationLegs` (4).
The 20 passes are exactly the machinery legs (`TestPinRegisterMachinery` 16 + `TestResolverMutationLegs` 4) —
the checker proves itself even with the document absent. **0 skipped.**
Author claim reproduced: 7F / 20P.

## 3. Mutation sensitivity — four INDEPENDENT perturbations (not the author's)

Author used `disk_sweep_fence.sh:1616 :: exit 3` → `:99999`. The tester used a **different pin and a
different file for each leg**, each in a disposable scratch tree, each restored byte-identically.

| leg | perturbation | result | diagnostic |
|---|---|---|---|
| (a) anchor, NON-shell file | `agents/ari/skill-set.yaml:7 :: consumers MUST gate on` → `… gate on the positive token` | **2 failed / 25 passed** | `agents/ari/skill-set.yaml:7 anchor not on that line (expected 'consumers MUST gate on the positive token')` |
| (b) beyond EOF, different pin+file | `scripts/maintenance/disk_inflight_detector.py:428` → `:99999` | **2 failed / 25 passed** | `scripts/maintenance/disk_inflight_detector.py:99999 beyond EOF (file has 3327 lines)` |
| (c) token pin | `.agents/tester/PACKS.md :: \`disk_sweep_fence_unit_test\`` → `…unit_testZ` | **2 failed / 25 passed** | `.agents/tester/PACKS.md: token '\`disk_sweep_fence_unit_testZ\`' not found in file` |
| (d) path pin | `agents/ari/skill-set.yaml:7` → `agents/ari/skill-set.yamlX:7` | **2 failed / 25 passed** | `missing file: agents/ari/skill-set.yamlX:7 :: consumers MUST gate on` |

Restore after all four legs: `sha256 95674c282a3cdd0bef0b759225907dd37c6ab861647886d9dc3541ee732a1c4f`
before == after, `cmp` clean, `git status --porcelain` empty, re-run **27 passed**.

## 4. Non-vacuity — floor is real, bogus pins rejected

| probe | result |
|---|---|
| register gutted to **1** pin | **1 failed / 26 passed** — `ships only 1 real pins (floor 30); an empty/truncated register must FAIL, never pass vacuously` |
| register gutted to **0** pins | **5 failed / 22 passed** — `ships only 0 real pins (floor 30)` |
| register block deleted entirely | **7 failed / 20 passed** — `register block must appear EXACTLY once … found 0 begin marker(s) and 0 end marker(s)` |
| tester-authored independent probe (imports the shipped `parse_register`/`resolve_pins` and drives the real tree) | **PROBE PASS** — missing path / absolute path / `..` path / line beyond EOF / anchor-not-on-line / absent token each rejected; 8 malformed-pin grammar shapes each rejected; shipped register **59 pins, 0 parse errors, 0 unresolved**; `MIN_PINS = 30` |

## 5. Gate-verifiability — FINDING (not a failure of the control)

- `grep -c 'test_guideline_fail_closed_census_gate_pins' .agents/tester/PACKS.md` → **0**
- `grep -c 'guideline_fail_closed_census_gate_pins' .agents/tester/PACKS.md` → **0**
- `grep -rl 'test_guideline_fail_closed_census_gate_pins' test/packs/` (517 scripts) → **0**
- **Collected anyway** by the REGISTERED loose-glob pack **`regression_unit_loose_e_l`**
  (PACKS.md row 4423 → `test/packs/regression_unit_loose_e_l_test.sh` → glob `tests/unit/test_[e-l]*.py`;
  the file matches `test_g*.py`). `--collect-only` over that exact glob: **27 of 27** control nodes collected
  (2,411 nodes total for the partition).
- **FINDING:** the control is covered ONLY by an alphabetical loose glob. Per PACKS.md line 561
  ("A dir-glob is NOT a registration: it names no node set, pins no census, carries no invocation,
  and leaves the gate with no admission record") this is not a registration. The 27-node census, the
  invocation, and the RED record exist in no registry row.
  **Row that would close it** (leader's call — PACKS.md NOT edited by the tester):
  `guideline_fail_closed_census_gate_pins_unit_test` | invocation = §1's command |
  scope `tests/unit/test_guideline_fail_closed_census_gate_pins.py` (27 nodes).
  (The author proposed exactly this name in HANDOFF "How to verify" step 8; precedent:
  `test_ari_pm_terminology_pins.py` is likewise ungated.)

## 6. Pre-existing reds — control run at base 917c0bd52

| suite | base `917c0bd52` | tip `9cb1f04aa` | verdict |
|---|---|---|---|
| `tests/unit/test_disk_sweep_fence.py` | **21 failed / 62 passed** (43.41 s) | **21 failed / 62 passed** (35.55 s) | identical failure SET (node-id diff empty) ⇒ **pre-existing, not introduced** |
| `tests/unit/test_disk_inflight_detector_degraded_measurement.py` | **1 failed / 18 passed** (2.02 s) | **1 failed / 18 passed** (1.69 s) | identical node ⇒ **pre-existing** |

Failing nodes (both trees): the S7 node `test_the_disk_fields_never_read_a_degraded_payload_clean`
(host disk reads **95.2 %** here vs the test's `< 90 %` assumption) and the 21 fence nodes
(`test_plain_scratch_approved`, `test_unreadable_repo_fail_closed`, `test_census_not_membership_source`,
`test_stdin_invocation_from_git_object`, `test_b1_case1_false_positive_guard`,
`test_b1_case1r_prefix_of_registered`, `test_discovery_timeout_*` ×5, `test_b1_symlinked_root_is_resolved`,
`test_b5_trailing_slash_root_still_refused`, `test_m1_discovery_timeout_ceiling_env`,
`test_d3_empty_census_is_the_no_census_case`, `test_d4_receipt_records_census_and_repo_sources`,
`test_m1_ancestor_of_registered_worktree_is_refused`, `test_m2_kv_census_form_yields_paths`,
`test_minor2_*` ×2, `test_minor4_receipt_carries_candidates_file_digest_and_timestamp`).
Neither suite is listed in `.agents/tester/QUARANTINE.md`; both are attributed as PRE-EXISTING
(HANDOFF anomalies `235952d4`, `e3e6c157`). **No count delta base→tip ⇒ no regression.**

## 7. No runtime change

`git diff --name-only 917c0bd52..9cb1f04aa` → exactly 3 files:
`.agents/shared/planning/sonic-team/guideline-fail-closed-census-gate/HANDOFF.md`,
`docs/guidelines/guideline-fail-closed-census-gate.md` (NEW, +418),
`tests/unit/test_guideline_fail_closed_census_gate_pins.py` (NEW, +643).
`git diff --summary` → 3 × `create mode 100644`; no mode/rename/symlink change.
Paths matching `agents/|daemon/|scripts/|config/|plugins/|tests/packs/`: **none**.
Guideline carries **no** `vX.Y.Z` token (`grep -nE 'v[0-9]+\.[0-9]+\.[0-9]+'` → empty); `**Status:** draft`,
`**Audience:** both`, `**Feature:**` names the base sha (no release). `agents/maintenancer/…/lane-disk-sweep.md`
NOT touched (owned by job `2d66d40b`).

## 8. Collateral — neighbouring disk suites at the tip

8 files (`test_disk_class_budget`, `test_disk_executor_family_declaration`,
`test_disk_inflight_census_caller_contract`, `test_disk_inflight_detector`, `test_disk_reclaim_eligibility`,
`test_disk_reclaim_regressions`, `test_disk_velocity`, `test_run_disk_inflight_detector_wrapper`):
base **1 failed / 441 passed / 1 skipped** (21.53 s) ≡ tip **1 failed / 441 passed / 1 skipped** (21.06 s),
identical failure set. The 1 red = `test_disk_executor_family_declaration.py::test_every_maintenance_file_declared`
(known executor-family omission). The 1 skip = `test_run_disk_inflight_detector_wrapper.py:452`
(opt-in DB leg — needs `ENSEMBLE_DETECTOR_E2E_DB_URL`/`_NAME`; DB not reached). **No new failures.**

## 9. Forward-looking (beyond the brief) — the control still GREEN on the MERGE TARGET

`origin/latest` has moved: `git ls-remote origin refs/heads/latest` → **7f2aaf960** (9 commits past the
commission's base 917c0bd52). Of the 13 pinned files, 11 are unchanged base→latest; the two that changed
were checked: `agents/giter/skills-template/worktree-reclaim.md` (the detector-citation re-pin) still carries
the anchor at **line 462**, and both pinned PACKS.md pack-name tokens are still present.
**Proof, not argument:** the control copied onto an `origin/latest` (7f2aaf960) scratch tree → **27 passed in 0.95 s**.
The register has NOT rotted against the tree this commission will merge into.

## 10. House-rule compliance / safety

Real worktree read-only for the change under test: all mutation work happened in disposable scratch
worktrees (`/tmp/sonic-tester-cg/scratch-{tip,base,latest}`), each removed with **plain
`git worktree remove` (no `--force`), rc=0 ×3**. No push, no commit, no merge, no tag/stage/promote, no
`git stash`. `agents/maintenancer/skills-template/lane-disk-sweep.md` untouched. Per-variable env scrub
(`env -u POSTGRES_*` glob form avoided — it is a silent no-op); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`
pinned explicitly; `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. Never ran a bare `env`.
Every pack invocation `timeout`-wrapped (300 s inner / 400–550 s command-level), dual-layer per house rule.

## Unverified / open risks (explicit)

1. **Gate registration is OPEN.** The control has no PACKS.md row; it rides a loose alphabetical glob only
   (§5). A leader row is needed before the gate can admit it with a census.
2. **QUARANTINE ledger does not carry the two pre-existing reds** — attribution rests on the base↔tip
   identity proof, not on a quarantine entry.
3. **Not run:** the full `tests/unit` tree sweep (blast radius is docs + one test file; the neighbouring
   disk family was covered instead). No live-daemon boot / no release gate — this is a documentation-only,
   no-version-bump, phase-1 build.
4. The host disk moved 94.7 % → 95.2 % during this run (the tester's own scratch checkouts); the S7 red
   threshold is 90 %, so it was red before and after — the number is reported, not attributed to the change.
