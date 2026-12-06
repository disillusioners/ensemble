# Sonic Tester RESULTS — guideline-fail-closed-census-gate (census-gate) — RE-TEST round 2

**Verdict:** `verdict: pass`
**Task:** `sonic/guideline-fail-closed-census-gate` — re-test after re-dispatch (round 2: exact-count control + delete-any-pin leg + PACKS gate registration).
**Worktree under test:** `/home/nea/ensemble-src-wt-census-gate` @ `38596f4ac252bc5c231b715d11d1b0c3e26db60f` (HEAD verified by `git rev-parse HEAD`; tree clean).
**Base:** `7f2aaf960c41d6cd0fc3c9a05d8340c78f29c759` (the commission's re-verified true base; on `origin/latest` history).
**Diff range tested:** `7f2aaf960..38596f4ac` — 5 files, +1476/−0.
**Tester:** independent tester, fresh eyes. Every author number was treated as a claim until reproduced by running it.
**Relationship to the committed record:** `.agents/tester/RESULTS/sonic-census-gate-results.md` is the ROUND-1 record (27 nodes / 59 pins). It was **NOT edited**. This file is the round-2 record (29 nodes / 63 pins).

---

## 1. GREEN at the tip

```
cd /home/nea/ensemble-src-wt-census-gate && env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 /home/nea/ensemble-src/.venv/bin/pytest \
  tests/unit/test_guideline_fail_closed_census_gate_pins.py -v -p no:cacheprovider
```

→ **collected 29 items / 29 passed / 0 failed / 0 skipped / 0 deselected**, in-pytest wall **1.00 s**, exit 0.
All 29 node ids reported `PASSED` individually (no silent skip, no deselection). Author claim (29) reproduced.

## 2. THE REGISTERED INVOCATION ACTUALLY WORKS

The invocation was **extracted programmatically from the PACKS.md row** (not retyped), then run verbatim:

```
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT \
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 \
  /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py \
  --tb=short -q -p no:cacheprovider
```

→ **29 passed in 0.79 s**, exit 0. **A registered pack whose invocation does not run is not gate-verifiable — this one does run.**
Registration present: `.agents/tester/PACKS.md` block `sonic-guideline-census-gate-20261206-begin/-end` at line 1, row `guideline_fail_closed_census_gate_pins_unit_test`. (No `test/packs/*.sh` script exists for this suite; the row carries the inline invocation — the same house shape as `disk_sweep_fence_unit_test`.)

## 3. RED-first (guideline absent)

Disposable scratch worktree at `38596f4ac`; the guideline moved aside.

→ **9 failed, 20 passed in 0.92 s**, exit 1 — an **assertion failure, NOT a collection error**.
All 9 failing nodes (`TestGuidelinePinRegister` 4 + `TestRegisterMutationLegs` 5) fail LOUD with the identical message:
`Failed: guideline absent: docs/guidelines/guideline-fail-closed-census-gate.md does not exist in this tree; the fail-closed census-gate pin register cannot be checked`
The 20 machinery nodes stay GREEN — the checker proves it can fail with the document gone. Author claim (9F/20P) reproduced.

## 4. EXACT-COUNT CONTROL (the new, load-bearing control)

The register parses to **63 pins = 55 line + 6 existence + 2 token**, across **13 distinct paths**, **0 duplicate pin values**, 0 parse errors. `EXPECTED_PIN_COUNT = 63`, `MIN_PINS = 63`, both asserted with `==` / `>=`.

| leg | perturbation | result | diagnostic |
|---|---|---|---|
| 4a DELETE one pin | removed `disk_sweep_fence.sh:36 :: FAIL-CLOSED` from the register | **3 failed / 26 passed**, exit 1 | `ships 62 pins; the register's shipped count is EXACTLY 63` + `ships only 62 real pins (floor 63)` |
| 4b ADD one pin | appended existence pin `docs/guidelines/README.md` (the file EXISTS, so the count control is isolated) | **2 failed / 27 passed**, exit 1 | `ships 64 pins; the register's shipped count is EXACTLY 63` |
| 4c M5 COVERAGE | **each of the 63 real pins deleted one at a time, 63 separate suite runs** | **63 / 63 deletions went RED (3 failed / 26 passed each); 0 stayed GREEN** | every deletion trips the exact-count control and the floor |

**4c is a real-tree exhaustive probe, not a sample**: a driver removed pin *N* from the register, ran the whole suite, and restored, for *N* = 1…63. sha256 before `222c44b9bae7d819deaf4e6eb6e35cb7211d06f3fcca117bcf563ddfc9f7682c` == sha256 after. **M5 covers all 63 — it is not a partial loop.**
The `==` control therefore trips in **BOTH** directions (delete ⇒ RED, add ⇒ RED).

## 5. MUTATION SENSITIVITY — NEW perturbation classes

Already used by the author and/or the round-1 tester: line-beyond-EOF (`:99999`), anchor-altered, path-renamed, token-absent, and the adjacent line-shift (`:1418`→`:1417`). The classes below are **new**.

| class | perturbation | result | diagnostic |
|---|---|---|---|
| **N1 — non-adjacent line re-point, non-shell file** | `scripts/maintenance/disk_inflight_detector.py:428 :: \`\`measurement: "ok"\`\`` → `:2932` (a valid, NON-adjacent line of the same file that does not carry the anchor) | **2 failed / 27 passed**, exit 1 | `1 of 63 pinned locations stopped resolving:` / `scripts/maintenance/disk_inflight_detector.py:2932 anchor not on that line (expected '\`\`measurement: "ok"\`\`')` — **names the broken pin** |
| **N2 — path escape via symlink** | symlink `scripts/maintenance/_probe_escape_link -> /etc/passwd` created in-tree; pin #01 swapped for an existence pin on it (count held at 63 so the path control is isolated) | **2 failed / 27 passed**, exit 1 | `invalid path (escapes the repo root): scripts/maintenance/_probe_escape_link` |
| **N3 — existence pin → wrong-but-EXISTING file** | `agents/maintenancer/skills-template/lane-disk-sweep.md` → `docs/guidelines/README.md` (both exist; count held at 63) | **29 passed** — stayed GREEN | *(see Finding C below)* |

Restore after each leg: sha256 `222c44b9bae7d819deaf4e6eb6e35cb7211d06f3fcca117bcf563ddfc9f7682c` == before, `git status --porcelain` empty, re-run **29 passed**.

**N2 is a code path NO shipped test exercises.** The six shipped `test_bogus_*` nodes cover `..` and absolute paths; the `resolve()`/`relative_to()` branch of `_path_violation` (a symlink inside the repo pointing out of it) is reachable, fires, and is reported by name. It is now proven live rather than merely read.

## 6. NON-VACUITY

| probe | result |
|---|---|
| the six bogus-pin rejections, run **by node name** (`TestPinRegisterMachinery`) | **6/6 PASS** — `test_bogus_nonexistent_path_is_rejected`, `test_bogus_dotdot_path_is_rejected`, `test_bogus_absolute_path_is_rejected`, `test_bogus_line_beyond_eof_is_rejected`, `test_bogus_anchor_not_on_that_line_is_rejected`, `test_bogus_token_not_in_file_is_rejected` — each asserts the resolver DOES reject |
| register **gutted to 0 pins** (markers kept) | **7 failed / 22 passed**, exit 1 — `ships only 0 real pins (floor 63)` |
| **register block deleted entirely** | **9 failed / 20 passed**, exit 1 — `register block must appear EXACTLY once … found 0 begin marker(s) and 0 end marker(s)` |

An empty or gutted register cannot read green.

## 7. THE COMMITTED GATE RECORD (read-only; NOT edited)

`.agents/tester/RESULTS/sonic-census-gate-results.md` (154 lines) **is the ROUND-1 record**. It self-identifies the tree it tested by **sha, not by date**:

- **Worktree under test:** `9cb1f04aa1d49c5eabb7d599a154a06dd08d266e` (branch tip, HEAD verified) — **no date anywhere in the file** (grep for `YYYY-MM-DD` / `HH:MMZ` → 0 hits).
- **Integration tip:** `8172fda0648c0b9754a5a89a634339bc78cbd360`; **Base:** `917c0bd52…`; **Diff range tested:** `917c0bd52..9cb1f04aa` — 3 files, +1165.
- Its numbers are round-1: **27 nodes** (§1), **59 pins / floor 30** (§4), and §5 records `grep -c 'guideline_fail_closed_census_gate_pins' .agents/tester/PACKS.md → 0` — i.e. **"Gate registration is OPEN"** (its open-risk #1), which is now **false at the tip**.
- The tip under test is round-2: **29 nodes / 63 pins / floor 63 / a PACKS.md row exists**.
- Integrity: `git show HEAD:.agents/tester/RESULTS/sonic-census-gate-results.md | sha256sum` = `937964a1399d3a42e53e9e0fcd4f3a9ae4915b9cb7c08cff67cb80f3bcc1f901` — **byte-identical to the sha the HANDOFF claims**; not a byte edited.

**Is the round-1/round-2 difference disclosed where a reader would meet it?**

- **In the HANDOFF — YES, explicitly** (`.agents/shared/planning/sonic-team/guideline-fail-closed-census-gate/HANDOFF.md`): *"The tester's gate record reflects the ROUND-1 tree (`9cb1f04aa`: 27 nodes, 59 pins). It is committed VERBATIM by instruction (item H) — its numbers are NOT the round-2 numbers. The round-2 numbers are in this handoff and in the PACKS row (29 nodes, 63 pins, tip `a5f7496f6`)."*
- **Inside the committed record itself — NO.** No banner, no "superseded" marker, no round-2 cross-reference, no date. A reader who opens `RESULTS/sonic-census-gate-results.md` directly (a gate reader scanning `RESULTS/`) sees a `verdict: pass` record for a tree 3 commits behind the tip, and an open-risk item that has since been closed.
- **In the PACKS row — NO.** The row cites the round-2 state (29 nodes, 63 pins, tip `a5f7496f6`) and never references the record.
- ⇒ **Finding A (minor, documentation):** the round-1 record is disclosed only on the reviewer's surface (the HANDOFF), not on the surface of the artefact itself. Closing it needs either an in-file banner or a round-2 record that supersedes it — **this file is that round-2 record**, but it is not cross-linked from the round-1 one (which was not to be edited).

## 8. PRE-EXISTING REDS — re-measured

`latest`'s fence fix **is** in this tree (base `7f2aaf960` = `merge(feature): land disk-sweep-followups into latest`, an ancestor of HEAD). Both legs were run in the **same** scratch tree at the **same** tip, so the env var is the only difference.

| leg | invocation | result |
|---|---|---|
| fence **WITH** scratch root | the `disk_sweep_fence_unit_test` PACKS row invocation, verbatim | **83 passed in 43.30 s**, exit 0 — matches the row's 83/83 claim |
| fence **WITHOUT** scratch root | same command minus `ENSEMBLE_PYTEST_SCRATCH_ROOT` | **21 failed / 62 passed in 35.27 s**, exit 1 — the worktree artefact reproduces exactly; `.pytest-scratch` (31 MB) materialised inside the tree (removed afterwards) |

The 21 failing node ids are an **exact set-match** with the round-1 record's list (`test_plain_scratch_approved`, `test_unreadable_repo_fail_closed`, `test_census_not_membership_source`, `test_stdin_invocation_from_git_object`, `test_b1_case1_false_positive_guard`, `test_b1_case1r_prefix_of_registered`, `test_discovery_timeout_*` ×5, `test_b1_symlinked_root_is_resolved`, `test_b5_trailing_slash_root_still_refused`, `test_m1_discovery_timeout_ceiling_env`, `test_d3_empty_census_is_the_no_census_case`, `test_d4_receipt_records_census_and_repo_sources`, `test_m1_ancestor_of_registered_worktree_is_refused`, `test_m2_kv_census_form_yields_paths`, `test_minor2_*` ×2, `test_minor4_receipt_carries_candidates_file_digest_and_timestamp`).

**S7 degraded red — still the host-disk-threshold node, still pre-existing:**
`tests/unit/test_disk_inflight_detector_degraded_measurement.py` → **1 failed / 18 passed in 2.01 s**; the single red is `test_the_disk_fields_never_read_a_degraded_payload_clean`, message `S7: the extra key carries a real number < 90 in this env, so the naive consumer concludes 'disk is fine'` — the test's premise (host disk < 90 %) is violated by the host, which is at **96 %**. Environmental, not code.

**Attribution is now by byte-identity, not only by base↔tip:** `git diff --stat 7f2aaf960..38596f4ac -- scripts/ daemon/ agents/ config/ tests/unit/` lists **only the new census-gate test file** — the whole neighbouring disk surface (test files AND the scripts they exercise) is byte-identical base→tip, so any red there is pre-existing **by construction**.

**Neither suite is in the quarantine ledger** (`grep -c disk_sweep_fence .agents/tester/QUARANTINE.md` → 0; `grep -c degraded_measurement …` → 0) — same as the round-1 record. Attribution rests on the byte-identity proof, not on a ledger entry.

## 9. NO RUNTIME CHANGE

`git diff --name-only 7f2aaf960..38596f4ac` → exactly 5 files:
`.agents/shared/planning/sonic-team/guideline-fail-closed-census-gate/HANDOFF.md` (+127), `.agents/tester/PACKS.md` (+13), `.agents/tester/RESULTS/sonic-census-gate-results.md` (+154), `docs/guidelines/guideline-fail-closed-census-gate.md` (+463), `tests/unit/test_guideline_fail_closed_census_gate_pins.py` (+719). **No source, no skill, no config, no daemon, no `test/packs/`.** `agents/maintenancer/skills-template/lane-disk-sweep.md` NOT touched (owned by job `2d66d40b`).

## 10. COLLATERAL — neighbouring disk suites at the tip

8 files (`test_disk_class_budget`, `test_disk_executor_family_declaration`, `test_disk_inflight_census_caller_contract`, `test_disk_inflight_detector`, `test_disk_reclaim_eligibility`, `test_disk_reclaim_regressions`, `test_disk_velocity`, `test_run_disk_inflight_detector_wrapper`):

→ **1 failed / 441 passed / 1 skipped in 22.59 s** — **identical** to the round-1 tip measurement (1 failed / 441 passed / 1 skipped).
- the 1 red = `test_disk_executor_family_declaration.py::test_every_maintenance_file_declared` (known executor-family omission);
- the 1 skip = `test_run_disk_inflight_detector_wrapper.py:452` — `opt-in DB leg: set ENSEMBLE_DETECTOR_E2E_DB_URL + ENSEMBLE_DETECTOR_E2E_DB_NAME to run (default run reaches no DB)`.

**No NEW failures.**

---

## 11. Forward-looking — the recorded base is no longer the remote tip

`origin/latest` has **since moved** from the recorded base `7f2aaf960` to **`69427d1eab`** (13 commits: the preflight-gate F1 bridge + a version bump; touches `daemon/manager.py`, `daemon/tools/instance.py`, `daemon/services/sonic_preflight.py`, `.agents/tester/PACKS.md`, …). `git merge-base --is-ancestor 69427d1eab HEAD` → **not an ancestor**: the branch does not yet contain the new remote tip, so a rebase/merge will be needed before it lands.

**Read-only forward check (no checkout, zero disk cost):** `git merge-tree --write-tree HEAD origin/latest` → tree `447e0528…`, **no conflicts**. In that merged tree:
- the census-gate PACKS.md block is present **together with** the upstream preflight-gate content (65 preflight lines) — the two block additions do **not** collide;
- the census-gate guideline and test files are present;
- **the register still resolves GREEN against the merged tree**: 63 pins parsed, 0 errors, 13 paths all readable, **0 resolve problems**, and **both** `.agents/tester/PACKS.md` token pins (`\`disk_sweep_fence_unit_test\``, `\`disk_inflight_degraded_measurement_negative_control\``) are still present in the merged PACKS.md.

⇒ The control has not rotted against the tree this branch will land on.

---

## Findings (none is a failure of the change)

- **A (minor, documentation).** The committed round-1 gate record has **no date and no in-file supersession banner**; its open-risk "gate registration is OPEN" is stale at the tip. The round-1/round-2 difference is disclosed in the HANDOFF only — not in the record, not in the PACKS row. A gate reader scanning `RESULTS/` would read a pass record for a 3-commit-older tree. (The round-1 record was not edited, per instruction.)
- **B (minor, documentation).** The committed record identifies its tree by sha + integration tip + base + range, but carries **no date** — a record whose tip later moves is hard to age from its face.
- **C (informational — the control's boundary, not a break).** Existence pins assert **existence only**: re-pointing one at a *different but existing* file leaves the suite GREEN (29 passed). The suite never claims more — its contract is "RED when ANY pinned file:line/anchor/token stops **resolving**", and a re-pointed existence pin does resolve. The semantic-drift exposure is therefore concentrated in the **6 existence pins**; the 55 line pins (anchor-on-that-line) and 2 token pins carry content identity.
- **D (cosmetic).** The M5 leg's delete-loop failure message is misleading in the ADD direction: against a 64-pin register it reports *"left the EXACT-count control GREEN — that pin is dead weight"* when the real cause is a **surplus** pin. The leg is correctly RED; only the wording mis-attributes.
- **E (environment, pre-existing).** Host disk is at **96 % (9.9 G free)**; the S7 red's premise (disk < 90 %) is violated by the host, not by the change. Reported, not remediated. The tester's own scratch worktree (one, removed immediately) and the 31 MB `.pytest-scratch` artefact were the only footprint added; free space returned to its starting value.
- **F (attribution).** Neither pre-existing red family is ledgered in `QUARANTINE.md`; attribution rests on the base→tip byte-identity of the whole neighbouring surface plus the same-tree env-var A/B for the fence artefact.

## Unverified / open risks (explicit)

1. **NOT RUN — the full `tests/unit` sweep.** Blast radius = one guideline, one test file, one PACKS block, one results file; the neighbouring disk family was covered instead (8 suites + the degraded suite + the fence suite). A full-tree sweep was not executed and is not claimed.
2. **NOT RUN — any live-daemon boot, livez/readyz, or the Release Gate.** The change is documentation + one unit test + a registry row; no version bump, no daemon path touched. Not applicable and not claimed.
3. **NOT RUN — the registered pack under the expert tester's own gate harness** (only its PACKS.md invocation was executed, verbatim). Whether the gate machinery itself admits the row is not proven here.
4. **NOT RUN — the round-2 base leg as a separate checkout.** Attribution of the pre-existing reds rests on base→tip **byte-identity** of `scripts/ daemon/ agents/ config/ tests/unit/` (proved by `git diff --stat`) rather than on executing the base tree. The only file that differs in `tests/unit/` is the new census-gate test, which is not consumed by the neighbouring suites.
5. **NOT VERIFIED — that the M5 loop's per-pin coverage holds for a register containing two IDENTICAL pin values.** The M5 delete-filter is value-based (`p != dropped`), so a duplicate-valued pair would drop two pins at once. This register has **0 duplicate pin values** (proved), so the concern does not arise here; it is a latent property of the leg, not a defect in this register.
6. **OPEN — the branch does not contain `origin/latest` (`69427d1eab`).** The merge is clean (§11) and the register survives it, but the rebase itself was NOT performed and NOT re-verified at the re-based tree.
7. **OPEN — `PACKS.md` was not edited** (out of scope by instruction). This re-test produced **no new pack** (the pack already exists and is registered), so no new `test/packs/` script and no new registry row were created. The existing `guideline_fail_closed_census_gate_pins_unit_test` row is unchanged and verified runnable.

## House-rule compliance / safety

Real worktree **read-only for the code under test**: every mutation happened in ONE disposable scratch worktree (`/home/nea/ensemble-src-wt-census-gate-scratch`, detached at `38596f4ac`), removed with **plain `git worktree remove` (no `--force`), rc=0**; path confirmed GONE; `git worktree list` shows no residue. **No** push, commit to the feature branch, merge, tag, stage, or promote; **no** `git stash`; **no** branch created (`git branch --list` shows no scratch/probe branch of this tester's). `PACKS.md` NOT edited. `agents/maintenancer/skills-template/lane-disk-sweep.md` NOT touched. Per-variable env scrub (`env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG` — the glob form was never used); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly; `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. **Never ran a bare `env`.** Every pack invocation `timeout`-wrapped (300 s inner). The 63-iteration exhaustive probe ran as a background process with its own 600 s auto-kill. The only artefact left in the host was this file.
