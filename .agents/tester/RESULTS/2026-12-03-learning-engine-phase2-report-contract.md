# Learning Engine — Phase 2 (report contract as data) Functional + Regression Verification (2026-12-03)

**Commission:** functional + regression test of Phase 2 — the report contract as data (eight-section spine, 4-tuple rule, closed false-dark label vocabulary with a refusing emitter, two mandated signals, seven-slot metric table + cut list, table-driven classifier, six-budget table, posture line, arbitration headline, coverage-floor rendering; **proposing and never acting, no attach — P5 owns it**). Spec: `.agents/shared/planning/learning-engine/phase2-plan.md` §10 (G2.1–G2.14). Fences: no live mutation, no secrets, no commits, no code edits (report-only), **no host-path literals in this document**.
**Tree:** `$WT` = the worktree on branch `feature/learning-engine` (derive: `git worktree list`). **HEAD `a6d80a8d60e2e9771c167aa7c8afc043f0c88886`**; Phase 2 is **UNCOMMITTED — 21 paths** (12 modules + 7 test files + 1 pack + the `PACKS.md` row). `$MAIN` = `$(dirname "$(git -C "$WT" rev-parse --git-common-dir)")` — read-only, never a cross-check source. Canonical interpreter: `ENSEMBLE_PYTEST_BIN="$MAIN/.venv/bin/python"`. Scratch: a `mktemp -d` dir per worker.
**Registered string (PACKS.md):** `cd $WT && timeout 300 env ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python bash test/packs/learning_engine_report_contract_unit_test.sh`.

## Verdict: **FAIL — the registered gate is RED on the tree as it stands; every gate mechanism passes on independent evidence**

- **The registered pack's real verdict is `RESULT: FAIL (1 failures)`** (reproduced identically by five workers, twice by the pack worker under the re-run-once rule). The **one** failing leg is **containment (Leg 21)**: `changed paths since a6d80a8d6: 23` → **FOREIGN: `.agents/shared/planning/learning-engine/decisions.md` + `phase2-plan.md`** → `FAIL: a FOREIGN path was modified outside the declared change set`. Those two plan docs were edited by the **planning lane at 19:41:50/19:42:01Z** (inside the first run's window) and are outside the pack's declared 21-path set. This is the containment leg **doing its job** on a real undeclared edit — a true positive about the *tree*, not a Phase 2 code defect. **Unblock:** either add the two plan docs to the declared set (if they are Phase 2's) or commit/revert them, then re-run — all other legs are green.
- **Substance passes:** **14/14 gates PASS on independent evidence** (regex walks, three-posture diffs, classifier matrices, parsed-document arithmetic — not the test files' own fixtures); **144/144 nodes green** (count reproduced in-pack across two runs); **14/14 mutation legs RED on the mutated copy** with a **proof mechanism proven able to fail**; **no live mutation**; **regression deterministic net-new = ∅**; **host-path sweep 0**; both plan instruments PASS.
- **Must-fix before P5 attaches (non-blocking for the artifact's correctness on shipped data):** one **unlabelled vacuous assertion** (G2.3(b) alias-inheritance is unverified — a mutation that breaks inheritance stays green); three **nodes that pass with the implementation deleted**; `render()` **silently accepts a string for `proposed_actions` (exploded into characters)** and non-value-block section content; the **secret-free rule is name-based** for non-key-shaped values (a credential under a renamed key lands verbatim).

## Shipped-bytes fingerprint (every verdict tied to these)

| File | mtime (UTC) | size | sha256[:16] |
|---|---|---|---|
| `test/packs/learning_engine_report_contract_unit_test.sh` (1 127 lines) | 19:33:59 | 51 710 | `5e5f096a9b1ff5ae` |
| **12 modules** `daemon/services/learning_engine/` — `budgets b92ace81` · `classifier 09362895` · `classifier_table 5416e6dd` · `coverage_floor 12211fbc` · `headline 77ad7beb` · `label_emitter 9be580be` · `labels 5b43cea8` · `metric_slots 34ade866` · `posture c51f1f50` · `report_schema b843861d` · `signals 61fcee35` · `value_shape 99206352` | 18:16–18:40 | — | — |
| **7 test files** `tests/unit/services/learning_engine/` — `test_classifier ebb7e10b` (27) · `test_classifier_table 603309e2` (9) · `test_report_contract_labels 0dd347b7` (25) · `test_report_contract_plan_audit c92a22a6` (13) · `test_report_contract_schema fe07a7e0` (25) · `test_report_contract_signals f2d45c30` (17) · `test_report_contract_tables c1b65467` (28) | — | — | — (sum **144**) |
| `.agents/tester/PACKS.md` / `QUARANTINE.md` | 19:28:13 / 2026-12-02 | — | `5fb3be9ba4fa97f9` / `4ae0372a21b57ee4` |
| Phase-1 files (pack `0db16992…`, test `be28f520…`) | 17:12:43 / 16:54:51 | — | unchanged |

HEAD `a6d80a8d6…` — identical before/after every run. The only fingerprint mover across the session was the gitignored `data/logs/ensemble.log` (the external boot-recovery writer) and, at 19:41–19:42Z, the two plan docs (the containment finding).

## Per-gate verdicts (independent evidence — p2-gates worker; each gate's covering nodes run + a check not using the test file's fixtures)

| Gate | Verdict | Key independent evidence |
|---|---|---|
| G2.1 | **PASS** | regex walk of the rendered JSON: **36 4-tuple blocks · 0 bare numeric leaves · 0 empty methods**; 4 sections render `UNMEASURABLE(the section's owner supplied no content to this render)` **in place** |
| G2.2 | **PASS** | dormant/shadow/live differ **only** in `own_posture`/`source_per_signal`; `door_state` identical across all three **and byte-identical to D5.12 (273 == 273 chars, no normalisation)**; "the door is dark"/"503 is unreachable" absent |
| G2.3 | **PASS (letter)** / 🟠 | `population_counts()` = **19 names · 13 rows · 14 canonical · 7 defined · 7 emittable**; 9 columns, `defined` not a column; alias rows inherit (all True); FD row false; emitter set == defined set; `"S4-ish"` → `UnregisteredLabelError: LABEL_UNREGISTERED(S4-ish)`. 🟠 the **inheritance clause (b) is unverified** — see §4 |
| G2.4 | **PASS** | no receipt → `UNKNOWN` (missing `('receipt',)`) for **every** carrier incl. skills; empty table → `UNKNOWN` for every input |
| G2.5 | **PASS** | each field removal → `UNKNOWN` naming the field, attempted=A, **no fall-through**; no usage table → `D-BY-PROOF`; usable+not-yet-computed → `D-UNKNOWN` (distinguishable True) |
| G2.6 | **PASS** | 6 budget rows, 3 observability classes, exactly **2** pre-admission drops; `SEARCH-RESULT cap — not a delivery cap`; **0 cut-set-ish keys** (recursive scan); conclusion sentence present |
| G2.7 | **PASS** / 🟠 | leaking payload → `SecretInPayloadError`; clean payload → name + `sha256[:12]` only. 🟠 name-based for non-key-shaped values — see §4 |
| G2.8 | **PASS (disclosed vacuity)** | 7 slots × 4 fields; **7 marked rows** (census over marked rows — a prose-injected marker is NOT counted, removing one row's marker → 2 nodes RED); CUT-LIST columns present, **0 rows shipped**, 0 populated; "M1–M7" absent |
| G2.9 | **PASS** | 5 buckets A–E each carrying the byte-exact TESTS marker (5 → 4 when one is removed → RED); 0 usable rows; empty predicate ⇒ no classification |
| G2.10 | **PASS** | STALENESS 2 legs `{LIVE, DARK}`; OFF ⇒ `DARK` + `UNMEASURABLE(dark leg — pok_gate.semantic_enforcement is OFF)`; no "never verified"; five capture-admission columns; `pok_family_full` named; 7-row ledger → **3 judged writes** |
| G2.11 | **PASS** | `headline` is the **first** top-level key; 4 carriers; allowlist; no-content-hash proof; ambiguity disclaimer; `ambiguity_ref: "arbitration-gap"` on the artifact's own number |
| G2.12 | **PASS** | `CATALOG_FAMILY_VERDICTS == 29`, `REGISTERED_FAMILIES == 19`; `limits.metrics_enabled` default False; migrations **144 == 144** .sql; migrations/models diff empty; job_metrics pin green (**7/7 pins**) |
| G2.13 | **PASS** | parsed from both documents: P2 §3 = 6 rows, §11.1 = 10 mappings, §11.2 = 16; **10 + 16 = 26**, no overlap, no drop; P5 §3 = 27 rows (26 + the `D5.26` split), the ten are `relocated to P2` stubs, the sixteen agree. ⚠️ the plan-set id **census cannot certify this** — the ten are `POINTER_IDS`, exempt from its cross-phase duplicate detector (`0` two-phase bodies as shipped → `10` without the exemption) |
| G2.14 | **PASS** | 0.89 < 0.90 → **every** incident `UNKNOWN-BY-COVERAGE(value=0.89, floor=0.9, method=…)`; "not injected" absent; cannot-derive → `UNKNOWN`; aggregates stay 4-tuples; **denominator 100 beside the floor** |

## 1. The registered pack (verbatim string, PINNED on pack + modules + tests)

`RESULT: FAIL (1 failures)` · rc 1 · 56–67 s · **Leg 1: 144 nodes, count reproduced across two in-pack runs** · Leg 2 farm build untouched + 14 targeted nodes green on the pristine farm · Leg 3 G2.12 pins (`migration delta=0 repository-model delta=0`, 144 .sql) · Leg 4 marker censuses byte-exact · Leg 5 labelled deviations (informational) · Leg 6 `PASS: G2.8: both synthetic-row validators FIRE` · **15 mutation legs (14 + the g2_13 bespoke) all PASS, each RED on the mutated/plan copy** · Leg 20 honest partial scan + **Leg 24 full-output scan** (`sha256[:12] = eb7dcf05fb20`, sentinel-gated, INCONCLUSIVE→FAIL) · **Leg 21 containment FAIL** (the two plan docs) · Leg 22 registration PASS · Leg 23 bare self-check `rc=2 fatal_lines=1 leg_lines=0`.

**G2.8 NOTE (verbatim):** `NOTE: vacuous on shipped data — exercised on synthetic rows (G2.8: 'every cut row carries its evidence' and 'every populated row carries provisional_from' are vacuous on the shipped table)` with `VAC_CUT_LIST_SHIPPED_ROWS: 0`, `VAC_SLOTS_SHIPPED_POPULATED: 0`, `VAC_CUT_VALIDATOR_FIRES: True`, `VAC_PROVISIONAL_FROM_VALIDATOR_FIRES: True`. **Judgement: HONEST LABELLED LIMIT** — both clauses named, the reason stated, the two zero counts printed, and the NOTE is **self-policing** (the pack *fails* if the shipped data ever becomes non-empty); the rules are asserted on synthetic rows in both pytest and Leg 6. 🟢 presentational gap: the `RESULT:` line surfaces SKIP counts but **not NOTE counts**.

## 2. The mutation-proof mechanism — REAL and able to fail

- Farm = a real copy of the package + symlinks + a stub `daemon/services/__init__.py`; plugin `-p prove_plugin` asserts `module.__file__` (realpath) is under the farm and writes `MUTATED_COPY_PROOF: OK` to a **file** (immune to pytest's capture); the leg **fails if the proof is absent** (`:479-484`); two independent RED gates (`rc == 1` **and** an `N failed` summary); every mutator asserts its anchor.
- **(a) plugin removed → all 14 legs FAIL "proof absent"** · **(b) `__file__` check neutralized → legs pass trivially** (proving the realpath check is load-bearing) and **farm pointed at the unmutated worktree → the plugin refuses on all 14** (`MUTATED_COPY_PROOF: FAIL` + the WT path) · **(c) real run → 14/14 farm-named proofs.**
- Import-mode probe: the farm wins `sys.path[0]` twice (cwd + rootdir), both modules resolve under the farm, the mutated body is the one in memory, **the WT's `tests/conftest.py` is never imported**; the naive-`PYTHONPATH` control **GREEN-passes on the unmutated WT module** — the exact silent pass the machinery prevents (the Phase 1 lesson, reproduced).
- **g2_13 (attr proof on a plan COPY): HONEST** — every string naming the subject says "plan COPY"; the `attr` proven is the plan-audit module's `PLAN_DIR` under `$PLAN_COPY`. 🟢 cosmetic: in attr mode the line labelled `MUTATED_COPY_FILE:` names the unmutated *test module* — rename to `PROOF_TARGET_MODULE:`.
- Leg → gate map: 14 legs / 13 families (G2.12 = static pins by declared exception, covered by Leg 3 + Leg 21), **no duplicates** (10 distinct modules + 1 plan copy).

## 3. Direct pytest + the hollow-assertion hunt

**198/198 green** (144 Phase 2 + 54 Phase 1); AST **195 ASSERTING / 3 HOLLOW / 0 by-helper**; 0 `assert True`. **Delete-the-implementation** (three neuter passes on a rootdir-shaped copy with a `daemon*`-purging `-p` plugin + `__file__` proof): **118/121/122 nodes RED**; survivors in the Phase 2 files = 23 → **3 hollow + 6 vacuous-under-deletion + 14 real (independent source)**.

- **Pass with the implementation deleted (3):** `test_g2_3_c_the_closed_set_assertion_passes` (`label_emitter.assert_closed_set()`), `test_g2_1_a_value_block_inside_a_list_is_accepted` (`assert_value_shape({...})`), `test_g2_7_a_credential_name_may_carry_a_sha_prefix` (`assert_secret_free({...})`) — "must-not-raise" positive controls: they detect a spurious raise but **not a deleted/stubbed SUT**. Add an assertion on the return value (or a paired negative).
- 🟠 **Unlabelled vacuity — G2.3(b) alias inheritance is unverified:** `test_g2_3_b_an_alias_row_inherits_its_targets_flag` asserts `entry["defined"] == target_row["defined"]`, but all five alias rows carry their target's **real** definition text, so the self-computed flag equals the inherited one; mutating `derive_rows` so alias rows compute their **own** flag leaves the node **GREEN** and **no node anywhere** detects it. Fix: assert on a synthetic table where the alias's own cells are non-placeholder while the target's are placeholders (the derivations then diverge).
- **6 vacuous-under-deletion** ("artifact carries no bare number / no secret / never says …" pass on an *empty* render) — real in-tree, degenerate if `render()` returns nothing; harden with a non-empty precondition.
- **The implementer's two fixes are GENUINE (mutation-verified):** the `job_metrics` block-shape pin now reads the real `MaintenanceService.job_metrics()` (extra field → RED); the G2.13 partition now **parses** §11.1/§11.2 (`D5.1`→`D9.9` in the plan copy → RED).
- Other lenses PASS: marker census over marked rows (prose not counted; one-row removal → RED); count derivation is **derived** (hard-coding → RED); 123 constant-truth asserts real. 🟢 two redundant tautological companion lines (`test_report_contract_tables.py:52`, `test_report_contract_schema.py:108`) covered elsewhere; 🟢 Phase 1's `test_valid_row_passes_positive_control` stays green with the validator stubbed.

## 4. Adversarial results

| Case | Result |
|---|---|
| `render(posture="wrong-posture")` | `PostureError: own_posture must be one of ['dormant','shadow','live']` ✅ |
| section content = list with a bare number | `ValueShapeError: bare number at $.sections[0].content[0] — every numeric field is rendered as (value, method, coverage, timestamp)` ✅ |
| **section content = a bare string** | **silently rendered verbatim** 🟠 (non-value-block content accepted) |
| **`proposed_actions = "not-a-list"`** | **silently exploded into characters** `["n","o","t","-",…]` 🟠 |
| wrong-typed `sections` / `staleness` / `capture_admission` | raw `ValueError`/`TypeError` ("dictionary update sequence…", "'int' object is not iterable") 🟢 (not a domain error; argument not named) |
| `python -m daemon.services.learning_engine.report_schema` | **exit 0, no output, no artifact** 🟢 (no CLI by design — a silent-success trap) |
| refusing emitter: unregistered label | **raises** `UnregisteredLabelError` (`LABEL_UNREGISTERED(the door is dark)`) · **counts** (`refusals == 1`, logged before the raise) · **renders** (`{"refused": "LABEL_UNREGISTERED(…)"}`) ✅; alias→canonical mapping lives in `labels.DERIVED_ROWS` (aliases are *not* emittable); FD-1..7 `defined=False`, not emittable, absent from every emitter ✅ |
| three postures + D5.12 | only `own_posture` differs; `door_state` **byte-identical** to the plan text ✅ |
| classifier matrix | **9/9 field removals → `UNKNOWN` naming the field, no fall-through**; empty table → `UNKNOWN` everywhere; `D-BY-PROOF` vs `D-UNKNOWN` distinguishable; **tiebreak = declared row order, deterministic, documented** ✅ |
| G2.7 writer | **fires on 5 shapes** (credential-named value, SYSTEM_ENCRYPTION_KEY, nested sk-string, sk-string in an error message, absolute host path); legal `sha256[:12]` passes ✅ |
| **G2.7 — credential under a RENAMED key** (`encryption_material`) | **not refused — lands verbatim** 🟠 (rule is name-based outside key shapes) |
| **Leg 24 full-scope** | scope = the pack's **whole stdout+stderr in one file**, sentinel-gated; **catches 3/3 planted keys** (nested JSON / trailing line / inside an error message) ✅; does not scan `leg1b.out`/`baseline.out` 🟢 |
| G2.10 / G2.11 / G2.14 probes | all as specified (see the gate table) ✅ |
| residue / partial artifacts | none possible — the 12 modules contain **no file or network primitive at all**; `render()` returns a dict ✅ |

## 5. Regression (ensure.md Tier 1, dual-side) — **PINNED**

| leg | collect-only | errors | declared | executed | slicing proof | leg wall |
|---|---|---|---|---|---|---|
| HEAD ($WT + uncommitted Phase 2) | **6930** (7 deselected) | **0** | 6930 | 1043+1472+1472+1472+1471 = **6930** | **declared == executed ✓** | 375 s |
| BASE (`git archive a6d80a8d6`) | 6786 | 0 | 6786 | 1043+1436+1436+1436+1435 = **6786** | **declared == executed ✓** | 387 s |

Δ = **+144 = exactly the Phase 2 nodes** (absent at BASE by construction, verified). Gate ≈ **24 min ≤ 30-min cap**; no shard timed out. NODE-IDS-ONLY digests reproduce the previous gates byte-for-byte (BASE `ede3204f…` stable across gates 3–6). **`comm -13` = EMPTY**; `comm -23` = 6 (gitless-export artifacts); `comm -12` = 31. **Adjudication:** 26 pre-existing (hard) · 5 pre-existing (load-sensitive, green isolated both legs) · 6 export artifacts · **0 net-new**. **None of the 144 Phase 2 nodes is red.**
**F6:** `a6d80a8d6..HEAD` empty; working-tree-vs-HEAD → **3 `M`, all inside `.agents/`** → **0 `M` outside `.agents/`**; the 20 Phase 2 paths outside `.agents/` are untracked additions — exactly the declared set, zero foreign. **Import proof:** the 12 modules are imported by **no** runtime file outside the package (binaries included).

**The cross-lane `LANE_BASE` item (measured, pin untouched):** the tool-usage lane's confinement pin (`tests/unit/metrics/test_metrics_family_adjudication.py:74`, `LANE_BASE=0b5624dc9…`) currently shows **117 offenders, 10 of them `learning_engine`** (Phase 1's committed files); `git ls-files --others --exclude-standard -- daemon/` = **12** → **projected post-commit offender count 129 (22 `learning_engine` paths)**. The pin file and `QUARANTINE.md` are **unmodified** by this change set; row 161 is still **documentary with no deselect**. **Adjudicated pre-existing-cross-lane** (identically red on both legs, so it does not redden the gate); the re-point/allowlist is that lane's.

## 6. No-live-mutation (12 new modules)

- **Structural:** across the 12, **2 raw hits — both one data constant** (`budgets.py:61` `PRE_ADMISSION_DROPS` + its read). **Zero** file/network/SQL/env-write primitives. **Phase 2 has no report writer** — `render()` is in-memory (*"P5's writer calls this function and writes what it returns"*); the package's only artifact writer remains Phase 1's `cli.py` under the caller's `--output`.
- **Import graph:** stdlib + intra-package siblings only; **no engine/settings/pok/runtime import**; no `@router`/`add_tool`/`CONTINUITY_JOBS`/`MANAGED_KEYS`/`settings:write` registration; the secret-scrub walks the payload, never the env; the posture line is injected.
- **Audit hook (7 probes: 144-node suite · 198-node whole dir · render · CLI · refusing emitter · three postures · `import daemon.api` control · baseline):** **`socket.connect 0 · sqlite3.connect 0 · urllib 0`**, non-scratch writes **only `/dev/null`**.
- **Snapshots IDENTICAL** (HEAD, porcelain, `git diff`, 34 fingerprint entries, 23 uncommitted files, Phase-1 artifacts, live install, daemon state, systemd units). WT log growth (+3,170 B at 19:50:24) = the pack's pytest start importing the daemon via `tests/conftest.py` — daemon-side, **not** the Phase 2 modules.
- **Live DB: could not be snapshotted** (no db tools; live writes unattributable) → structural + hook evidence only. Phase 2 adds **no SQL**.

## 7. Host-path sweep (21 files + rendered outputs)

POSIX home roots (all three variants) · `~/` · the host-IP prefix · absolute-venv · literal scratch paths · 32+ hex (non-sha256) → **0 each**. 7 classified non-path hits: `ensemble_prod` ×1 (prose, `posture.py:78`), `SYSTEM_ENCRYPTION_KEY` ×3 (name only), `sk-` ×3 (detector regex + two `"sk-"+"FAKE"*6` fixtures). **The implementer's "0 host-path hits" claim holds.**

## 8. Plan instruments + PACKS.md row

Both instruments **PASS with zero delta vs Phase 1** (pointer 42/42/0; census 78/517/335, dup 0, fused 9/0, orphans 0) — the relocation moved the ten ids' *homes*, not the id set. ⚠️ **The census cannot certify G2.13** (`POINTER_IDS` exemption; one-sided pairing check) — G2.13 is enforced by `test_report_contract_plan_audit.py` (13 nodes green) and the pack's plan-copy leg. **PACKS.md row claim-vs-actual:** **144 = 27+9+25+13+25+17+28 reproduced**, 14 legs/13 families, every named check present; the status cell read **"🟡 DEVELOPER-LANE REGISTRATION — tester verdict pending"** — replaced by this verdict. 🟡 plan-text inconsistencies the pack labels (Leg 5): D2.1 "Four" vs five riding blocks; D2.4 six-field STALENESS vs a seventh `reason` key; D2.12's seven classes for six budgets; "G2.4 for every carrier" deviates for no-usage-table carriers (D-BY-PROOF, labelled).

## 9. Defect register (none fixed by the tester — report-only)

**Blocking the registered gate (environmental, not code):** the containment leg is RED because `decisions.md` + `phase2-plan.md` were modified outside the declared change set — declare them or commit/revert, then re-run (every other leg is green).

**Important (fix before P5 attaches)**
- 🟠 **G2.3(b) alias inheritance is unverified** — `test_g2_3_b_an_alias_row_inherits_its_targets_flag` is a tautology on shipped data (self-computed flag == inherited flag); a mutation that breaks inheritance stays GREEN. **Unlabelled** vacuity (the G2.8 class, without G2.8's label).
- 🟠 **3 nodes pass with the implementation deleted** (must-not-raise positive controls): `test_g2_3_c_the_closed_set_assertion_passes`, `test_g2_1_a_value_block_inside_a_list_is_accepted`, `test_g2_7_a_credential_name_may_carry_a_sha_prefix`.
- 🟠 `render()` **silently explodes a string `proposed_actions` into characters** and accepts a bare string as section content (no shape refusal).
- 🟠 **secret-free is name-based outside key shapes** — a credential value under a renamed key lands in the artifact verbatim (G2.7's letter is met; the spirit is not).
- 🟠 **6 vacuous-under-deletion assertions** (pass on an empty render) — add a non-empty precondition.

**Nice-to-have**
the `RESULT:` line surfaces SKIP counts but **not NOTE counts** (a vacuous pass can be missed by a verdict-only reader) · wrong-typed `render()` inputs raise raw exceptions that do not name the argument · `python -m …report_schema` exits 0 silently · Leg 24 does not scan `leg1b.out`/`baseline.out` · the G2.8/G2.9 mutation legs mutate marker constants only (the two validators have pytest negative coverage but no pack leg) · two redundant tautological companion lines · attr-mode `MUTATED_COPY_FILE:` names the unmutated test module (rename to `PROOF_TARGET_MODULE:`) · the symlink-farm hazard (a mutant can write through a symlink — contained in /tmp, WT pristine; the pack's containment leg is the control) · Phase 1's `test_valid_row_passes_positive_control` cannot detect a deleted validator.

## 10. Documentation updated
- [x] `RESULTS/2026-12-03-learning-engine-phase2-report-contract.md` (this file — sanitized: no host-path literals)
- [x] `PACKS.md` — `learning_engine_report_contract_unit_test` status cell: tester verdict recorded (was "tester verdict pending")
- [ ] `rules/ensure.md` — unchanged (user-maintained) · `QUARANTINE.md` — unchanged (the LANE_BASE row still needs a real deselect; it is the tool-usage lane's) · `LESSONS/` — Phase 1's four entries stand; the Phase 2 lesson (a proof mechanism that can silently pass; label your vacuities) is in this file's §2–§3

## 11. Workers (9; every run fingerprint-pinned, $WT read-only throughout)

le-pack-run `7d7aa9aa` (test-pack-execution) · le-direct-pytest `9b1e00aa` · le-ac6-mutation `717af82c` (proof mechanism) · le-adv-cli `28719c6b` · le-ac1-5 `2fb4ef13` (re-hunt + G2.8 judgement) · le-regression `f3d30854` · le-no-mutation `273afd51` · le-ac6-13 `dd8c06c3` (per-gate + host-path sweep) · le-instruments `48e55672`. Worker anomaly: `d66a0ff7` (gate on a moving tree — the containment finding).
---

# FINAL VERDICT RUN — 2026-12-03 21:05–22:20Z (post-fix bytes)

**Verdict: PASS** — both registered strings green on fingerprint-pinned bytes; the developer's eight claimed fixes verified (seven fully, item 4 with the ruling-C nuance); carry-forward 🟠 ×3, none commit-blocking by the severity scale used throughout this audit (the leader may rule otherwise — see §11).

## 0. Fingerprint tested (sha256[:16], void-if-moved — 9 workers, all PINNED, 0 mismatches before/after)

HEAD `a6d80a8d6` · porcelain 24 lines (`a0ba050b50fe01fa`) · pack `b7b4daa6204c3975` (20:32:40Z) · 12 modules (all 20:24:46Z): `budgets a0e5bbeeb6890602` · `classifier c3ecd56c1e679b15` · `classifier_table ed55eb090d5ba648` · `coverage_floor 13321fa9cb564a2c` · `headline c2a525ca8967b7a9` · `label_emitter 84d1f1459ba392ad` · `labels 932581705b9a99ab` · `metric_slots 3e9c4c72507cf26d` · `posture 5538b61233e13736` · `report_schema 0002cca49b132372` · `signals a8c76c4ea2d271f8` · `value_shape d9a0a84a4d1cdf82` · tests: `labels 6f3bbf5674fff2bf` · `plan_audit c92a22a6483cc53a` · `schema b5fda19cd23621d1` · `signals f2d45c308bb8926b` · `tables c1b65467f3e02af8` (+ `test_classifier ebb7e10b75146cb9` · `test_classifier_table 603309e28aec1b5d`, collected by the pack's 7-file set) · `PACKS.md 4a846fe40a3a725e` (20:29:07Z) · `QUARANTINE.md 4ae0372a21b57ee4` (unchanged since 2026-12-02).

Pre-launch check: the fix pass landed 20:24–20:33Z (before the coder completed at 20:39:12Z); **0 movers after 20:39:12Z**. Every hash differs from the FAIL-run fingerprint by design (the acknowledged fix pass) — reported, not silently re-fingerprinted. Only mover during the wave: the gitignored runtime log, written by the tester's own full-suite regression leg (cwd-relative handler) — not a live mutation.

## 1. Registered gate — PASS on both strings (7 independent runs)

| string (PACKS.md) | result | rc | wall | nodes | mutation legs | containment |
|---|---|---|---|---|---|---|
| L6250 (developer FIX PASS row, verbatim) | `RESULT: PASS` ×6 independent runs | 0 | 64–78 s | 173 collected / 173 passed / 0 failed / 0 skipped / 0 deselected, count reproduced in-pack ×2 | **17/17 RED** on the mutated (or plan) copy, exactly 1 node each | 24 changed = 24 declared, every path declared; teeth self-test PASS |
| L6245 (tester-era row, verbatim) | `RESULT: PASS` | 0 | 70.5 s | 173/173 | 17/17 | 24 = 24 |

Pack summary line: 40 PASS / 0 FAIL / 0 SKIP / 7 NOTE. Bare invocation (no `ENSEMBLE_PYTEST_BIN`): 2 lines, **exit 2** in 0.03 s — `FATAL: no pytest interpreter — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python or install <wt>/.venv` — **zero leg markers**. Leg 23 self-check: `rc=2 fatal_lines=1 leg_lines=0`. Leg 25: `python -m …report_schema` rc 2, one usage line, no traceback.

Collected set (authoritative, 7 files / 173 nodes): `test_report_contract_schema.py` 54 · `test_report_contract_tables.py` 28 · `test_classifier.py` 27 · `test_report_contract_labels.py` 25 · `test_report_contract_signals.py` 17 · `test_report_contract_plan_audit.py` 13 · `test_classifier_table.py` 9 (+29 ids vs the 144-node map: 18 new functions incl. the 12-way parametrized `test_the_pure_data_modules_exit_2_under_main[…]`; 0 removed).

## 2. The eight claimed fixes — verification

| # | claim | result | evidence |
|---|---|---|---|
| 1 | name-based secret rule → VALUE-SHAPE | **✅ verified** | 4 placements (top-level / list element / nested 2 dicts / tuple) × 6 shapes (GitHub · GitLab · Slack · AWS · JWT · generic ≥32 mixed-case+digit) = **24/24 REFUSED**; every error carries path + shape class + `sha256[:12]`; programmatic check: the planted value appears in **no** message. Legal passers not refused (sha256[:12] hex · UUID · snake_case · short word); name-based refusals still fire (`api_key`, `SYSTEM_ENCRYPTION_KEY` with a value). `mutation_g2_7_valueshape` (value-shape loop off, name scan kept) → **RED** `DID NOT RAISE SecretInPayloadError`. |
| 2 | `render()` silent accepts → `RenderShapeError` | **✅ verified** | 12/12 wrong shapes → one-line `RenderShapeError`/`PostureError` naming the param (`proposed_actions` str/int/non-mapping element/bytes; `sections`/`staleness`/`capture_admission`/`labels_block`/`riding_block_content`/`source_per_signal` not mappings; bare-string section content); exact `UNMEASURABLE(<reason>)` still ACCEPTED; no raw `ValueError`/`TypeError`. `mutation_g2_1_render_shape` → **RED**. |
| 3 | G2.3(b) tautology → real | **✅ verified** | Node carries three failable proofs (shipped-table equality · target emptied ⇒ alias flag False · alias cells emptied ⇒ stays True); `labels.derive_rows` on synthetic tables shows both directions (+ the FAIL rule fires when an alias keeps real prose under an undefined target); the re-hunt's independent `MUT-A2` (alias self-computes) → **RED**; `mutation_g2_3b_inherit` → **RED**. |
| 4 | three must-not-raise nodes → positive + paired negatives; delete-implementation RED ×3 | **✅ verified, with the ruling-C nuance** | All three now assert on the SUT's OUTPUT with in-node paired negatives. `assert_value_shape` → no-op stub ⇒ **3 RED**; `assert_secret_free` → no-op stub ⇒ **3 RED** (`DID NOT RAISE`). `assert_closed_set` → no-op stub leaves the node **GREEN** (RED only when the attribute is deleted → `AttributeError`): inherent to ruling C — the helper is a real 4-check function and the node's teeth are output-level by design (stub + widened emitter ⇒ **RED** at the set-equality assertion). Reported as-is, not as "RED ×3". |
| 5 | six empty-render assertions → populated fixture | **✅ verified ×6 (original defect closed); one weak-lens residual** | All six sites carry `assert len(artifact["sections"]) == 8` + `assert sum(1 for _ in _value_blocks(artifact)) > 0` immediately before the universal assertion; the fixture is a **real render** (`_populated_sections()` carries genuine 4-tuples). The direct-pytest worker's "2 of 6" stubbed only `_populated_artifact()`; four sites call `rs.render(sections=_populated_sections())` directly, so its stub never reached them — source reading wins. Residual (weak lens): those four universal negatives survive a structure-preserving stub of the legs they scan — inherent to "never X" assertions; 🟢. |
| 6 | containment with teeth over 24 declared paths | **✅ verified in an independent clone** | see §3 |
| 7 | bare invocation | **✅ verified** | see §1 |
| 8 | `python -m` on all 12 modules | **✅ verified 12/12** | each: exit 2, exactly one stderr line (`usage: import daemon.services.learning_engine — a pure data module, not a script`), no traceback, no artifact written (cwd 0 → 0); plus the 12 parametrized nodes inside the pytest leg. The pack's Leg 25 is a one-module subprocess spot check. |

## 3. The two proofs run by the tester's workers (not the developer's verifier)

**Containment teeth — independent `git clone --no-hardlinks --local` under a temp dir (never a worktree of the shared repo; the 24 declared paths replicated; clone status = 24 lines; pack sha identical):**
- baseline → `RESULT: PASS`, containment `24 changed paths`, every path declared.
- foreign edit to `daemon/manager.py`, **uncommitted** → `changed paths … 25` · `FOREIGN paths (outside the declared change set): daemon/manager.py` · `FAIL: containment: a FOREIGN path was modified outside the declared change set` · **exit 1**.
- the **same edit committed** in the clone → **NAMED + FAIL, exit 1** (teeth over the committed diff as well as the working tree).
- **non-ancestor** (clone at `5543b572c`; `a6d80a8d6` not an ancestor) → `containment: NOT APPLICABLE — lane base a6d80a8d6 is not an ancestor of HEAD` · `SKIP: … the containment check did NOT run` · `SKIP: G2.12: the diff-based static pins did NOT run` · `RESULT: PASS (with 2 SKIPPED leg(s) — … a skipped leg is NOT a green containment check)`. Never a silent green.
- declared set: 5 exact-path names (the pack, `PACKS.md`, the two plan instruments, this RESULTS file) + the 19 code files matched **directory-qualified** (`daemon/services/learning_engine/<one of 12>`, `tests/unit/services/learning_engine/<one of 7>`); no glob, no exclusion; everything else falls to the FOREIGN branch. WT untouched (porcelain + 20 fingerprints identical).

**Value-shape rename refusals — 4 × 6 matrix, all 24 REFUSED, value never echoed** (one error per shape: `$.encryption_material matches the github-token-shape rule (value sha256[:12]=998c0b504749) — the report carries names and sha256[:12] prefixes only`, and likewise gitlab / slack / aws / jwt / `carries an opaque token (a 36-character mixed-case run, value sha256[:12]=…)`; `value echoed in message: False` for every cell).

**Mutation-proof mechanism for the 3 new legs:** each mutator asserts its anchor (`SystemExit` if absent); plugin removed → **17/17 FAIL "proof absent"**; farm → unmutated → plugin **refuses** on all 16 module legs (`MUTATED_COPY_PROOF: FAIL`), `g2_13` correctly still passes (attr proof on the plan COPY). Real run: 17 farm/plan-named proof lines + 17 PASS lines, exactly 1 node RED each. Leg → gate map: 17 legs, 13 families, no duplicates (shared modules pair on different functions/nodes); G2.12 is the declared static-pin exception.

## 4. Direct pytest + hollow-assertion hunts (two independent)

`173 passed in 2.6 s`, rc 0 (pack form: 2.3 s). AST audit: HOLLOW 0 (re-hunt; the direct worker counts 1 HOLLOW = the same BY-HELPER positive control `test_g2_7_the_legitimate_artifact_shapes_pass_the_shape_scan`, whose paired negative lives in the sibling node `schema:338`); `assert True` 0 · self-comparison 0 · constant-truth 0. Full three-pass neuter over 173: 31 survivors = 25 REAL independent-source (11 plan-audit · 12 `python -m` guards · context_messages / pok_service / METRIC_SLOTS readers) + 6 vacuous-class (4 universal negatives under a structure-preserving stub · the positive control · the closed-set node under a no-op stub). Censuses: prose-injected marker not counted; one-row marker removal → RED; hard-coded population count → RED. G2.8 NOTE honest + self-policing (both synthetic validators FIRE; `VAC_CUT_LIST_SHIPPED_ROWS 0`, `VAC_SLOTS_SHIPPED_POPULATED 0`). Ruling C honestly stated inline in the test (`labels:251`).

## 5. Per-gate G2.1–G2.14 — 14/14 PASS on independent evidence

G2.1 0 bare numbers / 0 empty methods / `UNMEASURABLE` in place 4/4 / `RenderShapeError` 2/2 · G2.2 cross-posture leaf diff = `own_posture` only, `door_state` byte-identical to D5.12 · G2.3 19/13/14/7/7, FD not emittable, alias flag follows its target · G2.4 5/5 carriers → UNKNOWN naming `receipt`; D-BY-PROOF without receipt; matches the amended D2.11 (quoted in both plan docs) · G2.5 9/9 · G2.6 0 cut-set keys · G2.7 6/6 renamed shapes + credential-named + host-path shape, value never echoed · G2.8 7 rows, prose not counted · G2.9 5 marked buckets · G2.10 DARK + reason, 3 judged writes · G2.11 headline first, 4 carriers, 48/48 `ambiguity_ref` · G2.12 29/19/False, migrations 144 == 144, pinned node passes · G2.13 **26 = 10 + 16** (disjoint; D5.26 the split outside the partition) with the ruling-D NOTE · G2.14 `UNKNOWN-BY-COVERAGE(0.89, 0.9)`, denominator beside the floor. Count note: a default-render walk yields 48 value-blocks (fixture-dependent); no cell pins 36.

## 6. Plan instruments + registration claim-vs-actual

Census pack `RESULT: PASS` (`PASS=12 FAIL=0`: 78 tables / 517 rows / 335 ids / dup 0 / fused 9+0 / orphans 0; pairing verdict PASS; sweep 0 unmarked) · pointer pack `RESULT: PASS` (`PASS=9 FAIL=0`, 42/42 hold) — **zero delta** vs the recorded baseline. `POINTER_IDS` = 10 (`plan_set_id_census.py:45-46`, applied `:260`/`:338`); the G2.13 LABELLED-LIMIT NOTE is in the gate pack (`:900`).

L6250 (developer row) — every number verified: 173 ✅ · 17 legs ✅ · 24 declared ✅ · bare self-check ✅ · `python -m` ✅ · secret scans ✅ · value-shape + `RenderShapeError` in source ✅; its `RESULT: PASS` / 17 RED / wall were execution-verified by six independent runs (64–78 s). L6245 (tester-era row) — stale numbers (144 / 14 / 21) with no supersede marker; its pin anchor names a byte-state of an untracked file that is no longer retained; superseded by this run (tie-line added in PACKS.md).

## 7. Reproducibility

Node count reproduced across two in-pack runs in every registered run; 7 independent registered runs agree on RESULT, node counts, leg verdicts, containment count; scoped regression digests: HEAD D1+D2 `052b03215f8dc359`, BASE D2 `5854b7c1a3999aeb`.

## 8. No-live-mutation — CONFIRMED

Structural: 12 modules × every primitive class (file-write / os remove-rename-mkdir / subprocess / socket / urllib / http / sqlite / psycopg / sqlalchemy / shutil / tempfile / Path) = **0**; the 12 `__main__` guards = stderr + `sys.exit(2)`, zero writes; `value_shape.py` pure (`hashlib`, `re`). Import graph: stdlib + intra-package only; 0 daemon-runtime imports; 0 runtime files reference `learning_engine`; no registration wiring; package `__all__` still Phase-1 only. Audit hook over the 173 nodes: **connect 0 · sqlite3 0 · urllib 0 · os.system 0**; 7 write events, all under the temp root + pytest's `.lock` + the **disclosed `/dev/null` exemption** (`_pytest/logging.py:675`, stack-proven); 528 mutation events → 527 pytest-tmp, 1 temp, **0 tree / 0 PG**; the 2 subprocesses are read-only `git` (G2.12's own census). Leg 25 under a per-child hook: 12 children × {socket 0, sqlite3 0, urllib 0, subprocess 0}; one temp file per child attributed to tiktoken's cache-dir probe via the package `__init__` pull-in (not the guard, not the 12 modules); no download. Snapshots: porcelain + fingerprints identical; local PG socket/datadir unchanged; **live DB is remote — not snapshottable by the tester; stated**. F6 pattern over the Phase-2 diff ranges and the 12 modules: 0 hits; tracked diff = 3 files, all under `.agents/`; 0 tracked edits under `daemon/`.

## 9. Host-path sweep (24 declared paths)

21 owned → **0** path hits (the single raw hit is the `~/` category label inside this file's own sweep line) · 2 plan docs → 3 hits, **all pre-existing at base** (`git diff a6d80a8d6` added lines carry 0; `decisions.md` 0 added / 2 at base, `phase2-plan.md` 0 added / 1 at base — ruling B) · `PACKS.md`'s 15 hits belong to other lanes' rows; the two Phase-2 rows carry 0. Secret shapes: 0 live (7 raw = FAKE fixtures / pytest identifiers; the 20 code files carry fixtures only as split literals).

## 10. Regression (Tier-1) — net-new reds attributable to Phase 2 = ∅

Scoped blast-radius legs (the house recipe; declared == executed): HEAD D1+D2 = **330 collected / 330 executed**, 328 pass / 2 fail; BASE D2 = 157 / 157, 149 pass / 8 fail. **D1 (the 7 lane files) = 173/173 green.** Net-new by mechanism: ONE (`test_source_gc_repository.py::…test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level`) — RED on HEAD / GREEN on BASE, **unreachable by the Phase-2 diff** on two independent grounds (its diff is commit-vs-commit over frontend paths, 0 of which are in the 24; uncommitted files are invisible to it); the BASE-green is the gitless-export artifact (the same file shows 7 reds at BASE) → pre-existing / cross-lane branch-tip condition (POK `source-gc-drift-guards-branch-tip-sensitive`). The LANE_BASE pin is identically red on both legs. 113 common reds (routers ×73, services ×20, metrics ×7, …) pre-existing; 11 BASE-only = export artifacts. G2.12 static pins **7/7** measured against the bytes. Pre-existing base-red noted: `test_maintenance_idle_starvation.py::…test_bounded_jobs_are_un_gated` (10 vs 11; 0 diff across both ranges) — cross-lane.

Full-suite legs (`tests/unit`, literal): **31 298 nodes ≈ 100 min serial — both legs TIMEOUT at the 1 800 s cap** after 23 % executed (HEAD 112 F / 2 E; BASE 122 F / 2 E / 41 skip, load-exposed for 12.5 min). The 227 `learning_engine` nodes sat inside the executed prefix: **all 173 Phase-2 nodes executed, 0 red**. The complete verdict rests on the scoped legs (§ above), per the Tier-1 rule ("a scoped dual-side FAILED-list diff over the declared blast radius").

**LANE_BASE (the tool-usage lane's pin — theirs, untouched):** 118 offenders today (10 = the Phase-1 `learning_engine` paths; prior wave 117 — the +1 is cross-lane drift) → **projected 130 (22 `learning_engine` paths) after the Phase-2 commit**; QUARANTINE row 161 stays documentary, no deselect; identically red on both legs → pre-existing-cross-lane.

## 11. Findings (carry-forward; none fixed — no edits authorised)

🟠 **P2-F1 (important, must-fix before P5):** the generic opaque-token rule (≥32 chars, mixed-case + digit) **over-refuses legitimate long camelCase / base64-ish strings** — it scans every string value; a real render carrying such a value would be refused (fail-closed; the shipped artifact is unaffected). Narrow to non-identifier runs or whitelist identifier-shaped strings.
🟠 **Rulings A–D are not written into the plan docs** — only E and the three deviation rulings landed in `decisions.md` / `phase2-plan.md`; A–D live in the gate pack, `PACKS.md` and the test source. B and C verified true at tree level. Plan-set follow-up for the planner (the plan set is fenced to the tester).
🟠 **PACKS.md L6245 (tester-era row) was stale** — 144 / 14 / 21 with no supersede marker and a dangling pin anchor; tie-line added by this run. Stale elsewhere: block header still "tester verdict pending", "144 nodes" in the block preamble, the pack's own header comment "14 legs in all".
🟢 L6250's outer `timeout 120` equals its claimed wall ceiling — zero margin (measured 64–78 s); claim ≤ 90 s or wrap at 180. Its fence omits `-u ENSEMBLE_CONFIG`.
🟢 Four universal-negative assertions survive a structure-preserving leg stub (inherent); the positive control's paired negative lives in a sibling node (pairing by convention).
🟢 NOTE count not surfaced in the `RESULT:` line; no mutation leg for the two G2.8 validators; two non-load-bearing tautological companion lines (`tables:52`, `schema:179`).
🟢 `python -m` usage line names the package, not the invoked module; the generic-rule digest is of the whole string while the length describes the run; the package `__init__` pulls in the daemon runtime before the guard fires (harmless — no contact, no writes).
🟢 Process: this wave's regression dispatch named `pytest tests/unit` literally (31 298 nodes) — two 30-min TIMEOUTs burned ~60 min for a 23 % prefix; the house Tier-1 recipe is the scoped blast-radius legs. The full-suite legs also ran without `PYTHONDONTWRITEBYTECODE=1`, writing gitignored `.pyc` + the cwd-relative runtime log into the worktree (no fingerprinted byte moved). Both are tester-dispatch lessons, recorded in LESSONS/.

## 12. Open questions carried upward

- **LANE_BASE notification:** the tool-usage lane's pin goes 118 → 130 offenders (22 `learning_engine` paths) when Phase 2 commits; re-point/allowlist is their call — who notifies them? (Identically red on both legs, so it does not redden this gate.)
- **Concurrent same-task runs in one worktree:** two verdict legs ran unserialized here (gitignored byte-cache writes interleaved). Should same-task commissions take a worktree lease? Leader policy; the tester now adds `PYTHONDONTWRITEBYTECODE=1` to every pytest fence regardless.

Instance IDs (this wave): pack `7d7aa9aa` · direct `9b1e00aa` · adversarial `28719c6b` · teeth/proof `717af82c` · re-hunt `2fb4ef13` · regression `d791d2ba` · no-mutation `0b739ca9` · gates+sweep `b2a69491` · instruments `216b0239`. Anomalies filed by workers: `d3f1b482` (concurrent sibling run), `cd48791f` (pre-existing base-red node). Earlier: `d34a1167` (manager shutdown blocked the first dispatch attempt).

## 13. Tester-side lessons (folded here from LESSONS/ to keep the declared change set at 24 — relocate after commit)


### 1. Never name `pytest tests/unit` as a regression leg — the Tier-1 recipe is the scoped blast-radius legs
- What happened: the regression dispatch named the literal `tests/unit` command with a 1 800 s cap. The suite now collects **31 298 nodes (~100 min serial)**; both legs TIMEOUT at the cap after 23 %, burning ~60 min for a prefix.
- The house rule (ensure.md Tier 1): "a scoped dual-side FAILED-list diff over the declared blast radius" via the `blast-radius-leg` recipe. A full-suite run is not a pack and must never be dispatched whole.
- Fix applied to practice: regression dispatches name D1 (lane-owned files) + D2 (mechanism-reacting pins) explicitly; a full-suite prefix is never the verdict basis.

### 2. `PYTHONDONTWRITEBYTECODE=1` belongs in EVERY pytest fence — not only the registered string
- The full-suite legs ran without it: ~140 gitignored `__pycache__/*.pyc` dirs plus the cwd-relative daemon log (`data/logs/ensemble.log`, `RotatingFileHandler` with a CWD-relative path) were written into the worktree by the run itself. No fingerprinted byte moved, but snapshot sub-checks read NOT-IDENTICAL and sibling workers filed "concurrent lane" anomalies against my own worker.
- Standing fence now: per-variable `env -u` scrub + `HOME=<mktemp>` + `PYTHONDONTWRITEBYTECODE=1` + `-p no:cacheprovider` on every pytest invocation, registered or ad hoc.

### 3. Mutation targets: stub the wiring the site ACTUALLY calls
- A worker stubbed `_populated_artifact() → {}` to prove "six populated-fixture assertions go RED" and got 2/6 — four of the six sites call `rs.render(sections=_populated_sections())` directly. The wrong-target stub produced a false "still vacuous".
- Rule: before stubbing population wiring, grep each site for the exact helper it consumes; a targeted neuter must touch every consumer or be reported as partial by construction.

### 4. Ruling-C class: an output-level invariant node cannot redden under a no-op helper — verify by divergence
- `assert_closed_set` is a real 4-check function; the positive node asserts set-equality outputs that hold regardless of the helper's verdict. Stub → GREEN is correct behaviour, not hollowness. The right proof: stub + widen the emitter ⇒ the output assertion goes RED; or delete the attribute ⇒ `AttributeError`.
- Report the strong form (behavioural RED) and the weak form (deletion RED) separately; never collapse them into "RED ×N".

### 5. Value-shape secret rules: the generic opaque-token rule over-refuses (P2-F1)
- ≥32 chars, mixed-case + digit, applied to every string value, also catches legitimate long camelCase identifiers and base64-ish ids. Fail-closed is the right direction for "secret-free by construction", but a legitimate report render would be refused. Narrow to non-identifier runs or whitelist identifier-shaped strings. Filed as 🟠 must-fix before P5.

### 6. Containment teeth must be proven in an independent clone, both committed and uncommitted
- The pack's own teeth self-test is a scratch-list proof. The decisive proof: `git clone --no-hardlinks --local` under a temp dir (never a worktree of the shared repo), replicate the uncommitted change set, inject a foreign edit — uncommitted AND committed — each must be NAMED + FAIL; the non-ancestor case must print NOT APPLICABLE + SKIP and the verdict line must say a skip is not a green check. Worked first time; keep it as the standard containment proof.

### 7. Post-compaction instance IDs: verify before reuse
- Four worker IDs reconstructed after a context compaction had the right 8-char prefixes but invented UUID tails; `send_message` returned "not found". `subtree_status` gives prefixes only and `get_instance_info` does not resolve them — spawning fresh workers with self-contained messages was the clean path (the messages carry the full preamble for exactly this reason).

### 8. Manager shutdown windows refuse new messages while reads still work
- A promote-restart window made every `send_message` fail with "Manager is shutting down" while `list_instances`/reads answered. One retry, then file the anomaly and deliver an honest INTERIM (verdict unchanged, nothing measured) — the auto-resume hands the prepared wave back after the restart.
