# TEST: PASS — tmp-first-level-unattended (class row `tmp-first-level-unattended`)

Independent test leg, sonic wave, on the FINAL surface.
Worktree `/home/nea/ensemble-src-wt-tmp-unattended`, branch `feature/tmp-first-level-unattended`.
Branch tip under test `273fd0fdf8e864c928c48bcd3c4e9e08bf9dbbda` (tree clean).
Code tip `60f010467ac6084b5ef0ac6efcaf850c25657e05`. Base `1aa79f9f435db5f333a7c809b504d511ded2c8df`.
venv `/home/nea/ensemble-src/.venv` (Python 3.13.15), `PYTHONPATH="$PWD"`, all legs run on the MERGED tree.

NOTE ON THIS FILE'S LOCATION: the canonical in-tree path
`.agents/tester/RESULTS/sonic-tmp-first-level-unattended-results.md` was NOT written,
because `.agents/tester/RESULTS/` is NOT git-ignored (3231 tracked siblings) — a file there
would appear as `??` in `git status --porcelain` and break the dispatch's gate (h)
("porcelain must be EMPTY"; the stage gate refuses a dirty tree), and this leg is forbidden
to commit/stage. This artifact therefore lives at `/tmp/sonic-tmp-first-level-unattended-results.md`.
To install it at the canonical path: `cp /tmp/sonic-tmp-first-level-unattended-results.md \
/home/nea/ensemble-src-wt-tmp-unattended/.agents/tester/RESULTS/sonic-tmp-first-level-unattended-results.md`

## Gate results (all on the merged tree)

| Gate | Command | Expect | Actual | Verdict |
|---|---|---|---|---|
| (a) DETERMINISM | HANDOFF §How-to-verify #2 recipe, 5 consecutive runs | 54 passed ×5, identical output | 54 passed ×5, rc=0, stderr 0 B each | PASS |
| (b) PACK | `bash tests/packs/tmp_unattended_sweep_unit_test.sh` | `PACK OK: tmp_unattended_sweep_unit_test`, 54 passed, rc=0 | identical, rc=0 | PASS |
| (c) PINS/PARITY | pytest test_disk_class_budget + test_resource_threshold_response_revision + test_disk_executor_family_declaration + test_packs_row_citations | green | 106 passed, rc=0 | PASS |
| (c) EPHEMERAL (claimed-green, verified independently) | pytest test_disk_class_ephemeral | green | 44 passed, rc=0 | PASS |
| (d) STAMP COVERAGE | `executor_family_verify_stamp_coverage "$PWD" "$REV"` | EMPTY, rc=0 | EMPTY, rc=0 | PASS |
| (d) W-2 PARITY | REV vs PIPELINE_SCRIPTS_FLOOR_COMMIT | byte-equal | `9ef06d6248d0bcc0a71b202c06a36693e3283102` == same | PASS |
| (d) ANCESTOR | `git merge-base --is-ancestor 9ef06d624 HEAD` | rc=0 | rc=0 | PASS |
| (e) NEGATIVE CONTROL | coverage at `1aa79f9f4` | MUST FAIL, names the member | rc=1, names `scripts/maintenance/disk_class_tmp_unattended.py` | PASS (gate bites) |
| (e) POSITIVE CONTROL | coverage at the real REV | rc=0, EMPTY | rc=0, EMPTY | PASS |
| (f) FENCE SENSITIVITY | synthetic root under /dev/shm | 5 verdicts | all 5 as specified | PASS |
| (g) LIVE DRY-RUN | instrument `--root /tmp`, df -B1 before/after | rc=0, stderr EMPTY, DF equal | rc=0, stderr 0 B, instrument DF pair equal | PASS |
| (h) TREE CLEAN | `git status --porcelain` | EMPTY | EMPTY (0 lines, also with `-uall`) | PASS |

### (a) determinism digests
Raw stdout sha256 per run (they differ ONLY in the pytest duration token):
run1 321c97db130cc8dffc4ff435b7ed3e3fb48b945518866626527e114949a24d24 (54 passed in 6.80s)
run2 9a883bb70788819c03586d4ed7f8bcf072b5876296b973e35cb88b2bd5e59ff4 (54 passed in 6.72s)
run3 9c46e10e0a6b47f6133702475ed66189089a6b64ed26ec42adf72bd207adb83d (54 passed in 6.71s)
run4 eee25a18953103f99005b0014a0abe04648903e619448603a0b82af0aab10753 (54 passed in 6.90s)
run5 307dbe545eabf9a8d15341a5847ed414108446d6ae599389b909038924f0453e (54 passed in 6.86s)
Timing-normalized (duration token stripped) — 1 DISTINCT digest across all 5:
b00969eeb04bd107de99f10cc10339703b8cc9a102270e8fb2184894e26c0b49
`diff run1 run2` = exactly one line (the `in 6.80s` vs `in 6.72s` duration).

### (f) fence sensitivity — verdict lines verbatim (synthetic root /dev/shm/sonic-fence-$, not /tmp)
    SKIP reason=not-old-enough /dev/shm/sonic-fence-$/fresh_dir
    BLOCK reason=git-repo-may-be-investigation /dev/shm/sonic-fence-$/git_dir
    RETIRE /dev/shm/sonic-fence-$/old_plain_dir age=864000 bytes=5
    HOLDS count=0                                  (holds dir holding ONLY README.md -> inert)
    ... second run with a REAL marker file ...
    BLOCK reason=held-by-name /dev/shm/sonic-fence-$/held_dir
    HOLDS count=1
Proof of inertness is BEHAVIOURAL, not just the counter: in the README-only run the
`held_dir` was RETIREd (the README's `path:` line asserted nothing); in the real-marker
run the same path was BLOCK reason=held-by-name.

### (g) live dry-run — verbatim
    SUMMARY retire=0 block=202 skip=205 non_directories=13883
    block_reason[dot-dir]=9 / [systemd-private]=8 / [snap-private-tmp]=1 / [hsperfdata]=1
    block_reason[registered-worktree]=5 / [registered-worktree-ancestor]=1
    block_reason[git-repo-may-be-investigation]=163 / [nested-git]=11 / [secret-bearing-content]=3
    skip_reason[not-old-enough]=205
    GIT_REPOS count=168 bytes=21812761604
    HOLDS count=0
    REGISTERED_WORKTREES_UNDER_TMP count=6
    DF_BEFORE /dev/sda1 246918062080 167709962240 79191322624 68% /
    DF_AFTER  /dev/sda1 246918062080 167709962240 79191322624 68% /
    (dry-run: no changes; DF_AFTER == DF_BEFORE)
rc=0, stderr 0 bytes, 0 RETIRE lines (QUIET RUN as expected — /tmp was swept tonight).
Shell `df -B1 /tmp`: BEFORE used=167695536128, AFTER used=167709978624 (ambient host writes
during the run; the instrument's own DF pair is byte-equal — it wrote nothing).
No evidence dir was created in the tree (dry-run writes the manifest only under --apply).
Tree porcelain after the run: EMPTY.

### Extra legs (selection widened — the executor-family list grew, so the payload suite is in blast radius)
- `bash tests/test_executor_family_payload.sh` -> **130 passed, 0 failed, ALL PASS** (rc=0).
  The quarantine ledger's OLD base red on this vehicle (`boot_smoke.sh` /
  `pointer-alias-repair.sh` missing from the family list) is GREEN at this tree — both are now
  declared NON_SHIPPED siblings. No attribution needed; nothing to quarantine.
- Family-list parity INDEPENDENT of the test: `executor_family_paths()` (shell) vs
  `EXECUTOR_FAMILY_PATHS` (python) = 31 members each, EXACT same order;
  `disk_class_tmp_unattended.py` at index 20 in both, directly after `disk_class_ephemeral.py`;
  `worktree_retire.py` at index 27 in both (root cause of the two historically-red nodes).
- `--apply` removal path on a SYNTHETIC root (never /tmp, never user data):
  rc=0; the RETIRE candidate was REMOVED; `git-repo-may-be-investigation`, `held-by-name`,
  `secret-bearing-content` and `nested-git` candidates ALL SURVIVED; `not-old-enough`
  survived; `manifest.json` written (schema `tmp-sweep-manifest-v1`, one row per candidate).
  Source order confirms MANIFEST-BEFORE-REMOVE (write_manifest line 834, removal loop line 839).
- `--apply --archive-dir` on a synthetic root: rc=0, the candidate was MOVED into the archive dir.
- `--apply` interlocks: without `--confirm-tmp-sweep` -> rc=2
  ("refused: --apply requires --confirm-tmp-sweep"); against a non-/tmp root without
  `--allow-non-tmp-root` -> rc=2 ("refused: --apply against non-/tmp root requires
  --allow-non-tmp-root"). Both refusals left the fixtures intact.
- Version slot (P5 risk): local tags newest = v0.32.49; `git ls-remote --tags origin` newest =
  v0.32.49 -> v0.32.50 free on BOTH at test time; tree version = 0.32.50. The sibling-lane
  race on the slot is still open until the P8 tag cut.

## NOT VERIFIABLES (named, not silent)

1. **ACTUATION (highest residual risk).** The class is declared but nothing in-repo SELECTS
   it: `BUDGET_TABLE`/`CLASS_KEYS` are read only by the per-class modules and the packaging
   lists. The live schedule row `disk-threshold-maintenance-90` (a DB row OUTSIDE this repo)
   is the actuator and must gain the class key `tmp-first-level-unattended`. I cannot verify
   that from the repo — the front door must apply it, or the class is declared-but-inert.
2. **`--apply` against the REAL /tmp** — deliberately never run (dispatch: no --apply on /tmp).
   The removal path was exercised only on synthetic roots.
3. **The live `auto` occupancy census's INCOMPLETE branch** on real /tmp was not deliberately
   provoked; the live run reported `block_reason[in-use]=1` (one candidate) but I did not
   attribute it to a specific process.
4. **Steady-state behaviour over days** and **the `.git` population trend** (168 dirs /
   21,812,761,604 B) — single-snapshot observations only; the "never again holds 3 days of
   accumulation" claim is a DESIGN claim, not an observed one.
5. **The 32 inbound origin/latest v0.32.46-49 commits' own suites** were not re-run (taken as
   released). Seam checks only: family-list parity, stamp coverage, payload suite, PACKS.md
   citations — all green.
6. **`--archive-dir` is exercised only on a synthetic root** (manifest-only path is the tested one
   in the live tree; the archive path was exercised only by my extra leg).
7. **Runtime selection of the class by any in-repo selector** — none exists (see 1).
8. **The v0.32.50 tag slot race** cannot be closed from here: it is free NOW, but the sibling
   lane `fb72ee0b` can take it before the P8 cut.
9. **RESULTS-file convention deviation**: see the header note (in-tree path not written, to
   keep the tree clean for the stage gate).
10. **Environment**: four transient `ram_limit_exceeded` / `budget-reservation-saturated`
    refusals from the bash/proc execution surfaces (fleet-level contention, nothing armed);
    every leg was re-run after the budget freed. No gate result rests on a refused command.

## VERDICT

TEST: PASS — all 12 dispatched gates green, with the mandatory negative control (stamp
coverage at `1aa79f9f4` -> rc=1, naming `scripts/maintenance/disk_class_tmp_unattended.py`)
and positive control (real REV -> rc=0, EMPTY) both proven, fence sensitivity proven on a
synthetic root, and a live /tmp dry-run that was quiet (retire=0), wrote nothing, and left the
worktree clean.
