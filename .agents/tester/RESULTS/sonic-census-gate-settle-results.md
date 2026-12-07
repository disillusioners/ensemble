# Sonic Tester RESULTS — guideline-fail-closed-census-gate (census-gate) — SETTLING TEST of the RELEASED tree

**Verdict:** `TEST: PASS`
**Task:** `sonic/guideline-fail-closed-census-gate` — independent settling test of the RELEASED tree at `origin/latest = 47660daa446cc01911be272fb5a16fd3e6977df2`. The last independent pass was on `38596f4ac` with a 63-pin register; the released tree carries 66 pins (`EXPECTED_PIN_COUNT = 66`, `MIN_PINS = 66`) plus a base move to `69427d1ea` and the N1–N4 wording fixes. This run closes that gap.
**Tester:** independent tester (fresh eyes); every author number treated as a claim until reproduced by running it.
**Released commit:** `47660daa446cc01911be272fb5a16fd3e6977df2` (merge commit; parents `69427d1eab9632e832b3bc32bbd0a093184c65bd` true base + `70683fd816d82a611df3f664b0634ac1f9f58f1c`). `git ls-remote origin refs/heads/latest` = `47660daa4` (verified). `git merge-base` = `69427d1ea` (verified). Worktree was a single `git worktree add --detach` scratch tree at that sha, removed with plain `git worktree remove` at the end (no residue; `git worktree prune --dry-run` clean).
**Test file:** `tests/unit/test_guideline_fail_closed_census_gate_pins.py`
**Guideline:** `docs/guidelines/guideline-fail-closed-census-gate.md`
**PACKS row:** `guideline_fail_closed_census_gate_pins_unit_test` (PACKS.md line 11, block `sonic-guideline-census-gate-20261206`)
**Relationship to the committed records:** `.agents/tester/RESULTS/sonic-census-gate-results.md` (round 1, 27 nodes / 59 pins) and `.../sonic-census-gate-r2-results.md` (round 2, 29 nodes / 63 pins) were NOT edited. This file is the settling record (29 nodes / 66 pins).

---

## 1. GREEN at the released commit

Command:
```
cd /home/nea/ensemble-src-wt-sonic-settle && env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py --collect-only -q -p no:cacheprovider
```
→ **29 tests collected in 0.39 s**.
Command (run):
```
... pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py --tb=short -p no:cacheprovider
```
→ **collected 29 items / 29 passed / 0 failed / 0 skipped / 0 deselected / 0 errors**, wall **0.84 s**, exit 0. Author claim (29) reproduced at the released commit.

## 2. The registered invocation runs verbatim

The invocation was extracted PROGRAMMATICALLY from PACKS.md row 11 (via `/tmp/extract_invocation.py` + `/tmp/run_registered_pack.py`, which reads the row and executes the second cell verbatim after substituting `<worktree>`), not retyped. The bash tool's rogue-containment guard refuses a `bash -c "$(cat file)"` wrapper (documented residual), so the runner executes the extracted string via subprocess with the extracted text byte-identical to the registry.
→ **29 passed in 1.12 s**, exit 0. Invocation sha256 (extracted) = `8f0111290b1eb7d433e551cbe50c981b967220c899fc990eca9452aed35d24c9`. **A registered pack whose invocation does not run is not gate-verifiable — this one does run.**

## 3. RED-first at the released commit (guideline absent)

Disposable scratch worktree; the guideline moved aside with `mv` (not deleted from git).
→ **9 failed, 20 passed in 0.71 s**, exit 1 — an **assertion failure, NOT a collection error**. All 9 failing nodes (`TestGuidelinePinRegister` 4 + `TestRegisterMutationLegs` 5) fail LOUD with the identical message:
`Failed: guideline absent: docs/guidelines/guideline-fail-closed-census-gate.md does not exist in this tree; the fail-closed census-gate pin register cannot be checked`
The 20 machinery nodes stay GREEN. Guideline sha256 before = after = `2b24228703246c2982a587f6a4aeb2297746477607a7276a7439bbeb96a314c6`. Author claim (9F/20P) reproduced.

## 4. The exact-count control at 66

Released constants verified: `EXPECTED_PIN_COUNT = 66` (test line 101), `MIN_PINS = 66` (test line 108), both asserted with `==` / `>=`.
- **4a DELETE one pin** — removed `scripts/maintenance/disk_sweep_fence.sh:1421 :: # candidates=%s` from the register → **3 failed / 26 passed**, exit 1. Diagnostics: `ships only 65 real pins (floor 66)` and `ships 65 pins; the register's shipped count is EXACTLY 66`. sha256 restored = `2b242287…`.
- **4b ADD one pin** (duplicate resolving pin) → **2 failed / 27 passed**, exit 1. Diagnostic: `ships 67 pins; … EXACTLY 66`; the floor stays GREEN. sha256 restored.
- **4b′ ADD one distinct resolving pin** (existence pin for `scripts/maintenance/disk_inflight_detector.py`) → same: **2 failed / 27 passed**, `ships 67 pins; … EXACTLY 66`. sha256 restored.
- **4c M5 EXHAUSTIVE** — each of the 66 real pins deleted one at a time, 66 separate suite runs → **66 / 66 deletions went RED** (3 failed / 26 passed each); 0 stayed GREEN. Diagnostic on every iteration: `ships 65 pins; the register's shipped count is EXACTLY 66`. Guideline sha256 before == after = `2b242287…`. Author claim (66/66) reproduced at the released commit (previously measured only at `d22e8d72e`).

## 5. The pin register resolves against the released tree

Independent resolution audit using the released test module's own parser/resolver:
- parse errors: 0; pins parsed: 66
- `EXPECTED_PIN_COUNT = 66`, count == EXPECTED: True
- `MIN_PINS = 66`, count >= MIN: True
- breakdown: **58 line + 6 existence + 2 token = 66** (matches the HANDOFF and the PACKS row)
- distinct paths: 13
- duplicate-VALUED pins: **0** (the M5 filter is value-based, so a duplicate pair would drop two at once — none exist)
- UNRESOLVED pins: **0**

## 6. A new mutation class (not among the already-used set)

New classes, each perturbing an in-memory/physical copy and proving RED names the broken pin, then restored byte-identically:
- **N1 — UNREADABLE TARGET FILE** (chmod 000 on `scripts/maintenance/disk_sweep_fence.sh`) → **4 failed / 25 passed**. Diagnostic: `unreadable ([Errno 13] Permission denied: '…') file: scripts/maintenance/disk_sweep_fence.sh:785 :: [ ! -r "$CANDIDATES_FILE" ]` (32 of 66 pinned locations stopped resolving). Restored → 29 passed. Mode restored to 0755.
- **N2 — PINNED PATH RE-POINTED TO AN EXISTING DIRECTORY** (`scripts/maintenance`) → **2 failed / 27 passed**. Diagnostic: `1 of 66 pinned locations stopped resolving`. Restored → 29 passed.
- **N3 — SECOND COMPLETE REGISTER BLOCK** (exactly-once rule on the real register; the author only ever proved it on the synthetic fixture) → **9 failed / 20 passed**. Diagnostic: `pin register in docs/guidelines/… does not parse cleanly: register block must appear EXACTLY once as a '<!-- pin-register: begin -->' … '<!-- pin-register: end -->' pair; found 2 begin marker(s) and 2 end marker(s)`. Restored → 29 passed.
- **Residual N4 — PIN LINE PLACED OUTSIDE THE REGISTER BLOCK** is silently ignored (29 passed). The register's delimiters are load-bearing; a stray pin line outside the block is invisible to the control. Documented as a LOW residual, not a failure — the register IS the delimited block by design. A pin outside the block is not counted and cannot rot silently *inside* the register, but it also cannot be verified — worth flagging to the author.

## 7. Pre-existing reds (environmental, NOT introduced by this release)

Proof of non-introduction: `git diff --stat 69427d1ea..47660daa4 -- tests/unit/test_disk_sweep_fence.py scripts/maintenance/ agents/maintenancer/ tests/unit/test_disk_inflight_detector_degraded_measurement.py` is **EMPTY** — the fence suite, the detector, and the degraded-measurement suite are byte-identical between the true base and the released commit. Any red there is provably not from this release.
- **(a) Fence suite WITH `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"`** (the registered run mode) → **83 passed in 33.43 s** (expect 83/83).
- **(b) Fence suite WITHOUT the scratch root** (everything else identical) → **21 failed, 62 passed in 37.90 s** (expect 21F/62P — the worktree artefact). The 21 failures are the scratch-root refusal (basetemp pinned inside the tree).
- **(c) Degraded S7 node** `test_the_disk_fields_never_read_a_degraded_payload_clean` → **1 failed, 18 passed** (expect the degraded S7 red). Host disk at the time of the run = **91%** (≥ the node's 90% assumption); diagnostic: `S7: the extra key carries a real number < 90 in this env, so the naive consumer concludes 'disk is fine'` with `disk_pct_measured: 90.1`. Environment-coupled (nest anomaly `e3e6c157`), not this commission's.

## 8. Collateral — neighbouring disk suites at the released commit

No NEW failures beyond the known environmental set:
- `tests/unit/test_disk_inflight_detector.py` → **148 passed in 14.38 s**
- `tests/unit/test_disk_inflight_census_caller_contract.py` → **11 passed in 0.41 s**
- `tests/unit/test_disk_inflight_detector_degraded_measurement.py` → **1 failed (S7, environmental), 18 passed in 1.83 s**
- `tests/unit/test_worktree_reclaim_skill_pin.py` (adjacent registered pack) → **6 passed in 0.64 s**
- `tests/unit/test_guideline_fail_closed_census_gate_pins.py` (the subject) → **29 passed in 0.77 s**

## 9. No runtime change

`git diff --name-only 69427d1ea..47660daa4` shows exactly the **6 files** (no source, no skill, no config, no `test/packs/`):
1. `.agents/shared/planning/sonic-team/guideline-fail-closed-census-gate/HANDOFF.md`
2. `.agents/tester/PACKS.md`
3. `.agents/tester/RESULTS/sonic-census-gate-r2-results.md`
4. `.agents/tester/RESULTS/sonic-census-gate-results.md`
5. `docs/guidelines/guideline-fail-closed-census-gate.md`
6. `tests/unit/test_guideline_fail_closed_census_gate_pins.py`
All are additions (+1654/−0). `numstat`: 98 + 12 + 174 + 154 + 492 + 724 = 1654 insertions, 0 deletions. No `test/packs/` script exists for this pack — it is registered by inline invocation, the house shape also used by `disk_sweep_fence_unit_test`; the brief's "no test/packs/" expectation is satisfied and the released tree was not modified by this tester.

## 10. Credential screen (⛔ section) — UNRUN (open risk)

The three sha256 digests were NOT supplied during this run, so the byte-exact scan of the 6 released files (added lines only, per POK `push-01-screen-added-lines-not-tree`) was NOT executed. The instrument is BUILT and PROVEN in both directions and is ready to run the moment the digests arrive:
- `/tmp/credential_screen.py` — scans a corpus for any byte window whose sha256 equals a target digest; reports file + line + sha256 prefix (never the value); complete over lengths 4..160.
- Known-positive control PROVEN: a planted 30-char literal was detected (`HIT file=controlfile line=1 sha256_prefix=15038affca92 len=30`).
- Negative control PROVEN: an absent digest produced zero hits (only the planted one hit).
- The corpus (`/tmp/screen-corpus/`, 6 files, 64,509 bytes) is the ADDED LINES of the release diff — for this release that equals the full content of the 4 new files plus the 12 added lines of PACKS.md.
- The dev literal (`screen-01-a-name-cannot-be-screened`) is EXCLUDED by measurement (it is also the dev database's NAME; 577 tracked files / 2,108 occurrences at origin/latest); it is handled by rotation, not scanning, per POK `screen-01`. It is NOT treated as a hit and the scan is NOT widened for it.
- Anomaly `credential-01-digest-prefix-oracle` is honored: only sha256 prefixes are reported, never values.

**Status: OPEN RISK.** An unrun probe is an open risk, not a pass. If the digests arrive, run: `python3 /tmp/credential_screen.py --digest <hex>:<label> … --file <path>:<label> …` over the 6 released files and report any hit as file + line + sha256 prefix.

## 11. Anomalies reported

- `report_anomaly` (id `a4fb764d-3232-4cb1-859f-dd29d92c3d41`): the released PACKS.md block's prose paragraph (line 4) still carries the round-2 63-pin register text (`EXPECTED_PIN_COUNT = 63`, `MIN_PINS = 63`) while the row (line 11) and the released test constants (lines 101/108) are 66, and the paragraph's own `58 + 6 + 2 = 66` pin breakdown contradicts its `63` label. Severity: minor. The control is unaffected; the gate-relevant row and constants agree at 66. Suspected cause: the round-3 re-stamp changed only 3 lines of the block (heading, one note, row) and did not reach the prose paragraph.

## 12. Environment

- Disk: 25,985,789,952 bytes free at the start of the run (≥ 5 GiB floor); 24,867,258,368 bytes free at the end. No `cp -r` / `git clone` was used; isolation was a single `git worktree add --detach`.
- No bare `env`; per-variable scrub used throughout (`-u POSTGRES_DB -u POSTGRES_HOST …`).
- `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly in every run.
- `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` used in every run that touched the fence.
- Host disk at 91% (≥ the S7 node's 90% assumption) — the cause of the single environmental red.

---

## Verdict block

```
TEST: PASS
```

All 10 of the brief's required probes that could be run were run and passed; the one that could not be run (the credential screen, ⛔) is reported as an open risk, not as a pass — see §10. The single environmental red (S7, host disk ≥ 90%) is pre-existing and not introduced by this release (§7, §8). The released register is honest: 66 pins, 0 unresolved, 0 duplicate-valued, exact-count control proven in both directions over all 66 pins.
