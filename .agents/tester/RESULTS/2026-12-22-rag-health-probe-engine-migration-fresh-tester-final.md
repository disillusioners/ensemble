# Fresh-Tester FINAL RE-STRIKE — RAG Health Probe Engine Migration

**Date**: 2026-12-22
**Tester**: fresh tester instance (no prior involvement in the lane) — the F-01 fresh-tester gate, **third** strike (previous: `ae9ce51e6` PASS, `d7a5b21c8` PASS + F12 FAIL).
**Worktree**: `/home/nea/ensemble-src-wt-rag-health-probe-engine-migration` · branch `feature/rag-health-probe-engine-migration`
**FINAL TIP UNDER TEST**: `346f64cb99e50ae38f396f81bf778ad880a76651` — 14 commits on base `e877d238db9ee364bb9648ec357afbb6abe89371`, **28 files, +11196/−220**, **not pushed, no tag** (`origin/latest` has since moved to `b8967e2e`; the lane base is an ancestor)
**Commits since the previous tip** (`d7a5b21c8`): `1eb5a144e` (fix pass A — F12 / honest exit / F11 / the `--env-file` test), `f2531b745` (re-strike artefacts), `346f64cb9` (final pass B — N1/N2 / F2 / nits)

---

## VERDICT — FINAL RE-STRIKE at tip `346f64cb9`

**PASS.** All four legs executed and passed: the owed pack is GREEN (17/17), the static fences are 12/12 CONFIRMED, the harness's full LEG 1–9 run **exits 0** (F12 cured and proven in both directions), and the independent matrix reproduces **17/17** legs. **LEG 9 remains OPERATOR-GATED and NOT DISCHARGED** (0 invocations) — that is by design, not a gap in the lane. **No implementation defect was found in the lane's core logic.** One documentation finding remains open (F13).

| Leg | Scope | Status | Worker |
|---|---|---|---|
| 1 | **THE PACK** (owed, not run by the developer) | ✅ PASS — `RESULT: PASS`, rc 0, 6:52.70, **17/17 legs RED→GREEN**, `LEG8_STATUS=pass` 8/8 (`LEG8_REQUESTS=0`, `LEG8_STATE_WRITTEN=False`), gate **10 rules A=16/B=15**, fixture `5ffb297e…`, baseline **137 passed** + slicing proof (5 files), **I1E** RED→GREEN, **F11 proven FIXED**, tree clean | A |
| 2 | Static fences A–L | ✅ PASS — 12/12 CONFIRMED, 0 discrepancies | C1 |
| 3 | Harness FULL LEG 1–9 in ONE invocation + my F12 A/B replay + the exit-code ruling + N1/N2 runtime | ✅ PASS — **EXIT CODE 0**; LEG 1 38/38 · 2 4/4 · 3 8/8 · 4 9/9 · 5 6/6 · 6 4/4 · 7 27/27 · **8 8/8** · 9 NOT_PROVEN (**0 invocations**); `proof_complete=false`; **A/B replay proven in both directions**; exit ruling **AGREED**; N1 all sites + N2 pin green | B |
| 4 | 5-file pytest + enumerator gate + independent matrix (17 legs incl. my own I1E bite) | ✅ PASS — **137 passed / 0 skipped / 0 failed**; gate **10 rules GREEN, A=16/B=15**, fixture `5ffb297e…`; **17/17 legs independently RED→GREEN**; **M6b = the unlocked-write assertion**; **I1E offender JSON captured verbatim**; tree byte-clean | D |

---

## LEG 1 — THE PACK (PASS — the owed run)

`time timeout 900 env <fence> bash test/packs/rag_health_probe_engine_migration_unit_test.sh` → **`RESULT: PASS`, `PACK_RC=0`, 6:52.70** (387 s user, maxresident 914 MB). The developer's OOM-kill fear did not materialise; the restore trap stayed intact.

- **Ceremony, verbatim:** `MUTATION CEREMONY: all 17 legs turned RED when planted and GREEN when restored` · `MUTATION_FAILURES=0`.
- **17 legs, unchanged set:** M1, M1b, M5, I1b, M2, M2b, M2c, M6, M6b, CORRUPT_PENDING_SINCE, DANGLING_MARKER, M3, M4, I1c, I1C_SIBLING, **I1E**, I1D. Targets: `maintenance.py` ×6, `health_probe_ownership.py` ×4, `health_probe.py` ×4, `rag_health_job.py` ×2, `manager.py` ×1.
- **LEG 8 (the harness leg driven by the pack): `LEG8_STATUS=pass`, all 8 checks `[ok]`** — exit 0 · `skipped=true` · `reason=owner_lease` · `check=none` · **`requests=0`** · **NO state write** · no lock file taken · no notification captured; `LEG8_REQUESTS=0`, `LEG8_STATE_WRITTEN=False`.
- **LEG 9 note, verbatim:** *"stays OPERATOR-GATED and is NOT discharged by this pack — THE GATE MUST NEVER CLOSE ON LEG 1–8 ALONE."*
- **Baseline + slicing proof:** `137 passed in 48.27s`; `--- slicing proof OK (5 files collected) ---`, 137 collected; per-file nodes `test_rag_health_probe.py` 52 · `test_rag_health_probe_env.py` **12** · `test_rag_health_probe_ownership.py` 26 · `test_maintenance_fast_tick.py` 16 · `test_rag_health_job.py` **31**.
- **Enumerator gate:** 10 rules GREEN — `i1_a_rows`, `i1_a_row_count`, `i1_a_name_set`, `i1_b_rows`, `i1_b_row_count`, `i1_registration_files`, `i1_policy_tables`, `i1_files_scanned`, `i1_ctor_defaults`, `i1_unresolved_clause`; **A = 16, B = 15**; `i1_a_rows.compared_fields` **includes `check_interval_seconds`** (the reviewer's B2 blind spot, closed in the instrument and observed live); fixture sha256 `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c` ✓.
- **I1E RED, verbatim:** `i1_a_rows: RED — A row drift: 1 compared field(s) differ` / `"offenders": [ { "baseline": "none", "current": "60", "field": "check_interval_seconds", "key": "malloc_trim" } ]` / `"rule": "i1_a_rows", "status": "RED"` → `MUTATION I1E: GREEN after the restore — the gate is proven`.
- **F11 PROVEN FIXED (with my fence deliberately unpinned):** the before/after `git status --porcelain --ignored --untracked-files=all` diff is **EMPTY** (`BEFORE_LINES=1237` → `AFTER_LINES=1237`, `DIFF_RC=0`); `.pytest-scratch/` and `.pytest_cache/` are **absent** in-tree; no `.packbak`. The pack's own cure, verified in source: `:171 PYTEST_SCRATCH_ROOT="$(mktemp -d …)"` (a fresh dir OUTSIDE the worktree) · `:173 export ENSEMBLE_PYTEST_SCRATCH_ROOT="$PYTEST_SCRATCH_ROOT"` · `:214` re-pinned on the pytest invocation · `:219 -p no:cacheprovider` · `:481 trap 'restore_all; cleanup_scratch' EXIT INT TERM` · `:474-480 cleanup_scratch` (refuses any path outside `/tmp`). Confirmed removed: `ls -d /tmp/rag-health-probe-pytest-*` → none.
- **Post-run tree (a)–(e):** only the two pre-existing untracked `.agents/approver/*` files · `git diff --stat` EMPTY · `find . -name '*.packbak'` EMPTY · HEAD still `346f64cb9…` · `git diff --name-only` EMPTY. No cleanup was needed and none was performed.

**Observation (not a defect):** the pack's declared scratch root `/tmp/rag-health-probe-engine-migration-pack` (364 KB of per-leg RED/GREEN logs) is **non-volatile by design** and outlives the run — `/tmp` residue, outside the worktree, not a fence violation.

---

## LEG 2 — STATIC FENCES (PASS — 12/12 CONFIRMED)

| Item | Verdict | Evidence |
|---|---|---|
| A Tip identity | CONFIRMED | `346f64cb99e50ae38f396f81bf778ad880a76651`, 14 commits, `28 files changed, 11196 insertions(+), 220 deletions(-)`, 0 tags at HEAD, no upstream tracking |
| B Boot gate zero-diff | CONFIRMED | diff on `daemon/rag/config.py` + `daemon/api.py` + `daemon/rag/__init__.py` → EMPTY; `api.py:1251-1253` `RAGRequiredError` → `raise SystemExit(1)`; `config.py:215-222` the `required` branch RAISES before `disable_rag()`; `disable_rag(` appears exactly twice tree-wide (the def `:91` and the not-required call `:222`) ⇒ **no degrade path** |
| C Shared loader byte-identical | CONFIRMED | `load_state` sha256 `de8a025c…` at base == tip (AST-extracted from both blobs); `pending_notice: str` (`:195`), `pending_since: int` (`:207`), `pending_clear_deferred: str` (`:221`) — no float |
| D H1 one shared implementation | CONFIRMED | the six hoisted symbols at `health_probe_ownership.py:388-407`; **one implementation body each** — the leg-local `def`s are 3-line delegating wrappers (`rag_health_job.py:86-98` → `ownership.*`; runner `:468-480` → `_load_ownership().*` behind the same-tree guard `:443-463`); constants re-bound by reference |
| E All 9 save sites in `state_lock` | CONFIRMED | runner `:609,:611,:663` in the `:582` block, `:878,:883` via `_clear_delivered_pending_locked` called at `:846` inside `:844`; daemon leg `:342,:362,:418` in the `:311` block, `:566` in the `:539` block — **9/9 INSIDE** |
| **F N1 — clear sites require `acquired is True`** | **CONFIRMED** | `rag_health_job.py:330,:335,:341` + re-lock `:540 if reacquired is not True:`; runner `:607` + `:844/:845`; PRIMARY gates remain `acquired is False` (peer-skip `:312`, `:583`); `state_lock` yields `None` on a degraded lock (`:327-344`, `:363`) ⇒ a degraded lock **REFUSES the clear and leaves the marker** while the cycle runs |
| **G N2 pin exists** | **CONFIRMED** | `test_n2_degraded_lock_refuses_the_clear_but_cycle_runs` (`test_rag_health_job.py:812`) — `@contextmanager def _degraded_lock(...): yield None`; asserts the cycle runs (`:845`), **no marker stamped** (`:846-849`), `pending_notice == "alert"` (`:851-853`) |
| **H F12 cure in source** | **CONFIRMED** | `leg8_dir = ctx.tmp / "leg8"` (`:2087-2093`); exactly 8 assertions (`:2158-2198`), the 7th targeting LEG 8's own directory with the note *"a lock file there could only come from LEG 8 itself"*; `state_lock`'s **body unchanged** (annotation only: `Iterator[bool]` → `Iterator[bool | None]`), `health_probe.py` absent from the fix-pass diff |
| **I Exit-code ruling in source** | **CONFIRMED** | `proof_complete` = safety_ok AND all legs `pass` AND no leg `not_proven` (`:2476-2480`); exit = `EXIT_OK` iff `fail == 0 and harness_complete` (`:2606-2609`), where `harness_complete` = safety ok AND no harness-owned `fail`/`not_proven`, **excluding `operator_gated` legs** (`:2465-2468`, `:2485-2487`) ⇒ LEG 9's `not_proven` is **exit-neutral**, a `not_proven` on LEG 1–8 is **non-zero**, `proof_complete` stays **false**; WARNING printed to stdout AND stderr (`:2536-2541`) |
| J `--env-file` test | CONFIRMED (+precision) | 12 test functions; **2 real-subprocess** bare-invocation tests (`:151` → `subprocess.run([sys.executable, str(RUNNER)], …)` `:178-185`, asserts `returncode == 2`, `"--env-file"` and `"required"` in stderr; `:191` asserts *"the following arguments are required: --env-file"*). **Precision:** the FILE pre-existed at base with 10 tests; the in-lane delta is **+2 = exactly the two subprocess tests** — "genuinely did not exist" is true of those two tests |
| K Fixture byte-identical | CONFIRMED | working tree == committed blob == `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c` |
| L LEG 9 = 0 invocations | CONFIRMED | LEG 9's body (`:2212-2256`) has **no runner invocation** (only `status="not_proven"` + `operator_gated=True` + two notes); `--capture-only` on EVERY invocation (`:59-63`, `:2040-2046`); delivery capture early-return (`rag_health_delivery.py:1618-1637`); prod-room refusal requires `RAG_HEALTH_ALLOW_PROD_ROOM=1` (`:1526-1536`) and **no test/rig/pack/harness file sets it** (tree-wide: only the delivery module's own refusal + this tester's RESULTS prose) |

**F2 — CLOSED (verified directly in the contract by the tester):** all four sites now read **≈180–240 s** *"(lease checked before the pid test)"* — `:881` (§9.4 item 5), `:936` (§10), `:1044` (A3), `:1084` (A12) — and the normative rule at `:717` is unchanged, so prose and rule agree.

**F13 — NEW (documentation, minor): the design of record does not record three decisions the fix pass made** — the **LEG 8 own-tmp-subdir isolation** (§9.1 row 8 still describes LEG 8 only as "stand-down: fresh heartbeat / live pid / corrupt sidecar / held lock"), the **harness exit-code ruling**, and the **N1 degraded-lock clear refusal**. They live in code and commit messages only; a fresh reader of the contract cannot learn the exit semantics or the isolation requirement from it. Recommend folding them into §5.4 / §9.4 / §5.3.

---

## LEG 4 — 5-FILE PYTEST + ENUMERATOR GATE + INDEPENDENT MUTATION MATRIX (PASS)

**5-file pytest:** **137 passed / 0 skipped / 0 failed** (47.51 s, rc 0). Per file: `test_maintenance_fast_tick.py` 16 · `test_rag_health_job.py` 31 · `test_rag_health_probe_ownership.py` 26 · `test_rag_health_probe.py` 52 · `test_rag_health_probe_env.py` 12. **Zero skips anywhere** (a skip would have been the defect signal).

**Enumerator gate:** rc 0, **10 rules GREEN** (`i1_a_rows`, `i1_a_row_count`, `i1_a_name_set`, `i1_b_rows`, `i1_b_row_count`, `i1_registration_files`, `i1_policy_tables`, `i1_files_scanned`, `i1_ctor_defaults`, `i1_unresolved_clause`), **A = 16, B = 15**, fixture sha256 `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c`.

**Independent mutation matrix — 17/17 legs, each RED with a named assertion, restored, GREEN, tree clean:**

| Leg | RED — assertion |
|---|---|
| M1 | `test_maintenance_fast_tick.py:174` — "the fast lane must tick on its own (>=3 calls in 0.4s); got 0" |
| M1b | `:221` — "the main loop MUST NOT run a fast-cadence job … invoked it 1 time(s)" |
| M5 | `:385` — CancelledError escaped `stop()` (maintenance.py:898) |
| I1b | `:321` — "the moved body diverged from the frozen baseline at statement 3" |
| M2 | `test_rag_health_probe_ownership.py:229` — "a fresh daemon heartbeat must stand the peer down" |
| M2b | `:279` — "the peer holding the lock must make the second acquisition report False" |
| M2c | `:319` — "the lease reader is FAIL-OPEN — a corrupt sidecar must NOT read as an owner" (4 of 5 parametrizations; the 5th — a valid `owner != "daemon"` payload — parses fine and fails the owner check, so it never reaches the parse branch) |
| M6 | `test_rag_health_job.py:309` — "the delivered pending must be cleared" (`assert 'alert' == ''`) |
| **M6b** | **`:510` — "a pending cleared WITHOUT the lock would race the peer …" (`assert '' == 'alert'`)** — the **unlocked-write** assertion; the marker assertion never fires ⇒ **not** a worthless mutation (confirmed at all three tips) |
| CORRUPT_PENDING_SINCE | `:640` — "a corrupt pending_since must load as the INT default 0" |
| DANGLING_MARKER | `:580` — "a DANGLING marker must not suppress the delivery (a bounded duplicate is the correct failure mode)" |
| M3(a) | `health_probe.py:402` — `NameError: name 'limit' is not defined` (the 1418b5bf2 shape) |
| M3(b) | `test_rag_health_probe.py:211` — `assert 999 == 120` (the `== 120` pin half) |
| M3(c) | `:218` — `assert 513 == (13 + 120)` (the length half) |
| M4 | `:162` — the raw secret leaks (`'abcdef0123456789' contained here`) |
| I1c (gate) | enumerator exit 1 — `i1_a_rows` RED ("A row drift: 1 compared field(s) differ") + `i1_policy_tables` RED → restore → 10/10 GREEN |
| I1C_SIBLING (gate) | exit 1 — offender `{"baseline":"24.0","current":"48.0","field":"max_staleness_hours","key":"checkpoint_cleanup"}` + `i1_policy_tables` RED → 10/10 GREEN |
| **I1E (gate, MY OWN BITE)** | exit 1 — `i1_a_rows` RED, offender verbatim `[{"baseline": "none", "current": "60", "field": "check_interval_seconds", "key": "malloc_trim"}]`, the other 9 rules GREEN → restore → 10/10 GREEN. Planted **line-count-preserving** so the evidence is exactly one field, not a spurious `line`-field drift |
| I1D (gate) | exit 1 — `i1_a_row_count` RED (17 != 16), `i1_a_name_set` RED (`unexpected: rogue_probe`), `i1_registration_files` RED → `rm` → 10/10 GREEN |

**Cheap confirmations:** ownership file **26 passed / 0 skipped**; metrics adjudication **7 failed / 41 passed** (both groups pre-existing at base — the VOCABULARY_VERSION 13-vs-11 drift and the stale-sha confinement guard; the lane's own contribution is 3 of the guard's 296 offenders).

**Worker discipline (disclosed, worth recording):** the DANGLING_MARKER leg's FIRST attempt — disabling `clear_stale_marker` — was a **worthless mutation for that selector**: the test stayed GREEN because the post-delivery clear path also wipes the marker. The sharp RED required the presence-only mutation (`pending_awaits_clear` → `return True`). Reported transparently instead of being quietly swapped — the same discipline applied to M6b.

**Final state:** only the 3 pre-existing/concurrent untracked files · `git diff --stat` EMPTY · no `.packbak` · HEAD unchanged.

---

## FINDINGS — disposition across the three gates

| # | Finding | Disposition at `346f64cb9` |
|---|---|---|
| F1 | Empty `--state-file` silently fell back to `default_state_path()` | ✅ CLOSED — the runner rejects it at parse time (`parser.error` → exit 2); the daemon leg's fallback is the documented shared resolution |
| F2 | "≤60 s takeover" prose unreachable (the rule checks `age < lease` first ⇒ ≈180–240 s) | ✅ **CLOSED** — all four contract sites now say ≈180–240 s "(lease checked before the pid test)" (`:881`, `:936`, `:1044`, `:1084`) against the unchanged rule (`:717`) |
| F3 | Lease knobs named as env vars but hard-coded | 🟡 OPEN (low) — design-doc naming gap; the runbook does not document them as tunable |
| F4 | Sidecar filename documented nowhere | 🟡 OPEN (low) — code derives `rag-health-state.owner.json` via `with_suffix` |
| F5 | Dead-pid + fresh-ts untested | ✅ CLOSED — pin added and green |
| F6 | Missing ≡ corrupt receipt reason | 🟡 OPEN by design (both are `lease_unreadable`) |
| F7 | Pack baseline covered 3 of 5 lane test files | ✅ CLOSED — `UNIT_FILES` = 5 files; the slicing proof requires each to contribute ≥1 node |
| F8 | Runner `--env-file` live-path default | 🟡 OPEN (low, pre-existing) — the harness always passes one explicitly |
| F9 | Pack unregistered in PACKS.md | ✅ CLOSED (registered by the tester) |
| F10 | 7th metric-file red attribution | ✅ CLOSED — pre-existing (stale-sha guard, red at base too); base red is 7/48, not 6/48 |
| F11 | Pack left gitignored in-tree pytest residue | ✅ **CLOSED** — the pack pins `ENSEMBLE_PYTEST_SCRATCH_ROOT` to a mktemp dir OUTSIDE the worktree (`:171/:173/:214`, `-p no:cacheprovider` `:219`) and its trap removes it (`:481`, `:474-480`); proven by an EMPTY before/after `--ignored` diff with the tester's fence deliberately unpinned |
| F12 | LEG 8's lock-file assertion order-dependent ⇒ the harness's full pass exited 1 | ✅ **CLOSED** — LEG 8 gets its own tmp subdir (`ctx.tmp/leg8`, `:2087-2093`); the full LEG 1–9 run now **exits 0**; the A/B replay proves the cure is not a weakening (parent-level lock ⇒ 8/8 PASS; own-subdir lock ⇒ 7/8 FAIL on exactly "the cycle ended at the LEASE"); `state_lock`'s body unchanged (annotation only) |
| F13 | NEW — the design of record omits the LEG 8 isolation, the exit-code ruling and the N1 refusal | 🟠 **OPEN (minor, documentation)** |
| Reviewer B2 | The enumerator was BLIND to `check_interval_seconds` | ✅ CLOSED — the 10th compared field + the I1E bite (`i1_a_rows` RED naming `malloc_trim`, `none`→`60`), reproduced independently twice |
| Tidier #1/#2/#3 | M6b RED reason; pack 3-of-5 files; never-skipping `skipif` gates | ✅ ALL CLOSED |
| Reviewer's "fail-open state_lock" | the degraded (`None`) lock did not refuse the clear | ✅ **CLOSED (N1)** — every clear site requires `acquired is True` (`rag_health_job.py:330/:335/:341`, re-lock `:540`; runner `:607/:845`), the primary gates stay `acquired is False` (peer-skip), and **N2** pins it (a `None`-yielding fake lock ⇒ cycle runs, no marker stamped, `pending_notice` stays `"alert"`) — 1 passed |

**No implementation defect was found in the lane's core logic at this tip.**

---

## THE EXIT-CODE RULING — the tester's answer (the developer invited overrule)

**AGREE.** Verified in source: exit 0 iff `summary["fail"] == 0 and harness_complete`, where `harness_complete = safety_audit["ok"] and not harness_failed and not harness_not_proven` over the **non-operator-gated** legs; LEG 9 sets `operator_gated=True`, so its `not_proven` is excluded from the exit decision while `proof_complete` (which requires *all* legs `pass` and *no* leg `not_proven`) stays **false**; the WARNING is printed to stdout **and** stderr, including *"This does NOT change the exit code."* Empirically: LEG 9 `not_proven` with exit **0**, and `proof_complete=false` observed in the receipt.

**The alternative I considered and withdrew**: a distinct exit code for "incomplete-but-not-failed", so a bare exit-code check could never read an incomplete proof as a pass. It loses because it makes the full run **permanently** non-zero while the real send is an operator obligation — destroying the harness's ability to signal "the lane's dischargeable evidence is green". The distinction belongs in the receipt (`proof_complete`/`harness_complete`) and in the stderr block, and the **pack** remains the strict layer that hard-fails a not-proven LEG 8. **Residual risk (recorded):** a consumer that checks only `$?` cannot distinguish "complete" from "incomplete-but-not-failed" — such a consumer must read `proof_complete`, which is the commission's own rule ("never close on LEG 1–8 alone") enforced where it belongs.

---

## GAPS — what I could NOT verify, and why (final)

1. **LEG 9 — the real send (TEST room + the operator's ari-seat DM): OPERATOR-GATED, NEVER EXECUTED.** LEG 9's body has **no runner invocation** (0 invocations, `operator_gated=True`, `cycles: []`); executing the deployed path would post to the PRODUCTION room and write the PRODUCTION `notify_audit` ledger. `proof_complete` is permanently false ⇒ the gate cannot close on LEG 1–8 alone. Needs §9.5 step 2 (advance the checkout / repoint `ExecStart`), a test room, and the dev DB.
2. **Leg A's daemon halves** (live heartbeat, takeover after a real daemon stop, `notify_audit` budget, the metrics door, the 5-metric family) — need a live daemon or the operator; fenced out.
3. **ensure.md Core `concurrency_atomic_unit_test` + the `dev.sh` grep** — outside the commission's scope; the lane touches the job lifecycle ⇒ **recommended pre-promote follow-up**.
4. **Live systemd `${VAR}` expansion** — reasoned from the unit artifact, not exercised (no unit installed; installing/enabling/starting is fenced out).
5. **The M3(c) `endswith` half** was never observed as an independent RED — shadowed by the length assert at `:218` (pytest stops at the first failed assert).
6. **A live demonstration that a `not_proven` on LEG 1–8 ⇒ exit 1** was reasoned from the code path, not synthesised (it would have required mutating harness state); the `fail` case was corroborated empirically at the previous tip.
7. **LEG 1's check count** is **38/38**, not the "39/39" in the dispatch — 19 `leg.check(` call-sites at both tips, no LEG 1 checks added in the range; what "39" counted could not be reconstructed.
8. **The baseline is 137**, not the "~129" in the dispatch — the final pass added the N2 fake-lock pins and the two `--env-file` subprocess tests. Anyone gating on a number should pin 137.
9. **The base-leg re-measurement of the 7 metrics reds** was not re-run against base; attribution rests on the empty diff vs base + the footprint argument (only 3 of the guard's 296 offenders are the lane's).
10. **Concurrent-lane interference**: the fresh reviewer read this tip concurrently; its gitignored `.pytest-scratch` sessions and RESULTS file appear in the worktree. **Process note**, not a code finding — the tracked tree was byte-clean before and after every run.
11. **RAM**: the negative fleet budget refused bash repeatedly across this gate (twice for the matrix, four times for the pack worker, six-plus for the static worker). Every refusal was retried per protocol; **no leg was ultimately skipped**.

---

## OVERALL STATUS

**PASS at tip `346f64cb99e50ae38f396f81bf778ad880a76651`** — the owed pack GREEN (17/17), the harness's full LEG 1–9 run **exit 0** (F12 cured, proven both ways), the static fences 12/12, the independent matrix 17/17, the enumerator 10/10 with A=16/B=15 and the fixture byte-identical at `5ffb297e…`, the 5-file corpus **137 passed / 0 skipped**. **LEG 9 remains OPERATOR-GATED / NOT DISCHARGED by design.** No implementation defect in the lane's core logic; one documentation finding open (**F13**) plus four carried low-severity ones (F3, F4, F6, F8).

**Artifacts**: this file · `RESULTS/2026-12-22-rag-health-probe-engine-migration-fresh-tester-restrike.md` (the `d7a5b21c8` gate, which recorded the F12 FAIL) · `RESULTS/2026-12-22-rag-health-probe-engine-migration-fresh-tester-gate.md` (the `ae9ce51e6` gate) · `LESSONS/2026-12-22-rag-probe-gate-fences.md` · `PACKS.md` (pack registered with its coverage boundary and the `.packbak` restore caveat). Tester docs left uncommitted so the tested tip stays `346f64cb9`.

