# Learning Engine — Phase 1 Functional + Regression Verification (2026-12-03)

**Commission:** functional + regression test of Phase 1 of the Self-Audit Engine (dark-switch registry + surface census), deferred by the developer to the tester. Spec: `.agents/shared/planning/learning-engine/phase1-plan.md` §12 (AC1–AC13). Fences: no live mutation, no secrets, no commits, no plan/code edits (report-only), **no host-path literals in this document**.
**Tree:** `$WT` = the worktree on branch `feature/learning-engine` (derive: `git worktree list`). **HEAD = `5543b572c8c569bd93d83a05f0c805a1ae07798f`** — Phase 1 is **committed at the tip**; the residual fixes sit on top as **12 uncommitted working-tree modifications** (the 4 artifacts, 5 package modules, the pack, the test file, `PACKS.md`). Base `4bf02c122a901333321b704fd7abe1b8ebcfac0b`. `$MAIN` = the main checkout = `$(dirname "$(git -C "$WT" rev-parse --git-common-dir)")` — read-only, never a cross-check source. Canonical interpreter: `ENSEMBLE_PYTEST_BIN="$MAIN/.venv/bin/python"`; install-dir equivalent `Path.home()/"agents-ensemble"/".venv"/"bin"/"python"`. Live install: `~/agents-ensemble`. Scratch: a `mktemp -d` dir per worker.
**Scope decision:** change = 9 new library files (+`freshness.py`) + test file + pack + artifacts + the audit instruments → ensure.md **Tier 1** (blast-radius dual-side leg); Tier 2 not triggered (no core seam touched). Regression set = lane tests + `tests/unit/services/` + AC11 pins + `LANE_BASE`-referencing files.

## Verdict: **PASS** — all eight residual items verified; no blocking defect

Every item I previously raised is either **fixed and pinned** or **explicitly labelled as an inherent limit**; nothing is overclaimed. Re-verified on the shipped bytes: registered pack **54/54, exit 0**; bare invocation **exit 2, one remedy line, zero legs**; direct pytest **54/54**, **0 hollow**; **regression net-new = ∅** with **no lane node red**; **no live mutation**; artifacts **reproducible** and **tamper-detecting**; **both plan instruments PASS**; **all seven CLI failure paths clean**; the **AC11 containment check proven non-vacuous under two adversarial simulations**.

**One item needs routing (not a Phase 1 defect, but caused by Phase 1's commit):** committing the package made the **tool-usage/metrics lane's** `LANE_BASE` confinement pin red with **10 new offenders — exactly this lane's own committed files** (the pin could not see them while they were untracked). The pin file is untouched; the owning lane must extend its allowlist / grant a deselect / re-point. Details in §9.

## Shipped-bytes fingerprint (the bytes every verdict is tied to)

| File | mtime (UTC) | size | sha256[:16] |
|---|---|---|---|
| `test/packs/learning_engine_registry_unit_test.sh` | 17:12:43 | 21 228 | `0db1699222f0f0d5` |
| `tests/unit/services/learning_engine/test_registry_schema.py` (54 nodes) | 16:54:51 | 34 161 | `be28f520d952ff00` |
| `daemon/services/learning_engine/census.py` | 16:52:29 | 14 609 | `5c92d57ecc37d667` |
| `daemon/services/learning_engine/cli.py` | 16:52:51 | 7 736 | `5afeb5cf8f4d4216` |
| `daemon/services/learning_engine/freshness.py` | 16:52:18 | 8 581 | `2e183d7a05237acc` |
| `daemon/services/learning_engine/accuracy.py` | 16:52:51 | 5 341 | `8b9d94534e48811f` |
| `daemon/services/learning_engine/read_methods.py` | 16:52:07 | 16 435 | `d77c953803595df7` |
| `daemon/services/learning_engine/schema.py` / `alias.py` / `metrics.py` / `__init__.py` / `__main__.py` | 15:47:09 / 14:11:18 / 13:55:24 / 10:52:47 / 10:54:07 | — | `5ccdee97d2d096c0` / `c18fd6e746cbb199` / `f951e51d97c48203` / `874553ec7185087c` / `79ee6f134c5c5193` |
| `artifacts/registry.json` / `census.json` / `self_audit.json` / `seed_diff.md` | 16:53:59 | — | `ceadb643143fc9ac` / `c1bed3fce5155d09` / `b68ce28e3f1ca5f8` / `7cba6df6e1a25147` |
| `.agents/tester/PACKS.md` / `QUARANTINE.md` | 17:18:44 / 2026-12-02 | — | `f4c17cf13e4b9e8d` / `4ae0372a21b57ee4` |
| `scripts/audit/README.md` + the two instruments | 14:00:21 | — | `0762af2e19f6ee29` + `067f047f…` / `b2fb6442…` |

`git status --porcelain=v1 | sort | sha256sum` = `922a21cab44e66cc…` — identical before/after every run. Artifacts postdate every artifact-producing code file (latest 16:52:51) ⇒ the freshness leg's `IDENTICAL` is a live claim, not a formality.

## Per-AC verdicts

| AC | Verdict | Evidence |
|---|---|---|
| AC1 | **PASS** | 8 rows × 24 columns; `read_site` **and** `declared_at` file:line on every row; no equal method ids; ids ∈ R1–R8; shape probes: invalid `read_site` → REJECTED (`row t: read_site must be file:line…`), invalid `declared_at` → REJECTED, valid file:line → ACCEPTED, `read_site=""` + `not_verified` → ACCEPTED |
| AC2 | **PASS** | prefix-drop → `UnknownManagedKeyError`; `switches_off_count` unchanged by an unknown row (1 / 1 / 2); `.get()`-silent-absent regression → `test_prefix_dropped_key` RED ("DID NOT RAISE") + pack leg 8(e) RED |
| AC3 | **PASS** | 3-row registry → 0.5 (1/2) + gateless 1; artifact agrees |
| AC4 | **PASS (letter)** / 🟡 | census counts 4-tuples; bare-int → RED; the four self-audit counters are now 4-tuples with per-counter coverage (`instances_total {8, "row-count", "registry rows"}` · `verified_at_read_site {5, …, "rows with verification_state=verified-at-read-site"}` · `inferred_only {0, …}` · `not_verified {3, …}`) and the five registry metrics are 4-tuples; 🟡 D1.11's literal "every count" is still **PARTIAL**: 18 bare leaves remain — 12 in the scoped `d1_5_identity` block and 6 in `census.source_status.*.rows` |
| AC5 | **PASS** | `8 == 5+0+3`; scoped identity 1+1=2; full decomposition 5+2+1+0=8; `dangling_alias_findings: []`; the **blind class stays closed** — a fabricated stale `daemon.api.*` **and** a stale `daemon.services.*` both emit findings (`job_id` + stale path + candidates) while the live paths do not; `retyped_from_the_seed` / `refuted_mechanisms` publish **"not yet adjudicated …"** |
| AC6 | **PASS** | 0 `task_schedule_list` hits; literal SELECT `census.py:210`; **table-read path**: 12 surfaces / `total_surfaces {value:12, state:"measured"}` / `by_kind.schedule 12`; agent-scoped listing 4 → **12 > 4** asserted on the table-read path |
| AC7 | **PASS** | per-kind shapes; wrong shapes → False; legacy pair → 1 surface with both ids; **2 job rows → 1 fire** (`by_kind.job_queue_fire=1`); CLI `--strict` fatal (one line → exit 2, no residue) |
| AC8 | **PASS** | full 8-cell truth table; both UNKNOWN cells → `unknown`; `stopped` only at (legacy off, spec not registered, flag readable); armed/recurring/dead = 1/1/1 separately; relabel-stopped RED |
| AC9 | **PASS** | four disagreements with method labels; v2 carried unresolved; `candidate_agent_ids: []` + `candidate_reason: "not yet adjudicated"` — the code comment states the rule (*"an id LIST holds ids only — the 'unknown' sentinel lives in `candidate_reason`, never inside the list"*) and a structured sweep finds **no list containing an "unknown" element anywhere** in the artifacts |
| AC10 | **PASS (disclosure)** | `seed_diff.md` carries **`## Re-type history`** — *"…declared UNADJUDICATED in P1 … this diff reports the OBSERVED subtype per instance and claims no re-type verdict"* — mirrored in `self_audit.retyped_from_the_seed`; the "Subtype changes (none)" line is **true, not a mask** (all 8 computed subtypes match the seed baseline). 🟡 the per-row re-types are still given as one example, not enumerated |
| AC11 | **PASS — pre-existing exception** | 58 ✅ · 26 ✅ · 1 ✅ · the metrics pin **47 ✅ / 1 ❌** (base-inherited + the cross-lane effect in §9); migration delta 0; the **containment leg** is verified (§6) |
| AC12 | **PASS** | one raw hit = the read-only SELECT; pack leg 3 |
| AC13 | **PASS** | rc 0 in `$WT`; the discriminating negative on `$MAIN` → rc 1; pack leg 4 |

## 1. Pack — both invocation forms

| Run | Result |
|---|---|
| **Registered (verbatim from PACKS.md)** | **RESULT: PASS** · rc 0 · 57.6 s · **54 collected / 54 passed / 0 failed / 0 skipped / 0 deselected** (4.94 s) · legs 1–9 green · mutation legs **(a)–(i)** all RED |
| **Bare** | **exit 2** · 0.03 s · **exactly ONE remedy line** · **zero leg markers** · **no `python3` fallback survives** (only the two comments saying so) + a deps guard (exit 2 if the interpreter lacks pytest/sqlalchemy) |

## 2. Direct pytest

**54 passed**, rc 0, 10.47 s wall (4.79 s in-pytest), 0 skipped/deselected/errors/warnings. **Hollow-node audit: ASSERTING 54 / HOLLOW 0 / BY-HELPER 0** (139 asserts, 10 `pytest.raises`, **0 `assert True`**, 0 `pass`, 0 skip/xfail). Node delta across the fix rounds: 36 → 54.

## 3. The seven CLI failure paths (fresh non-existent `--output` per case)

| Path | Exit | stdout | stderr | output dir | Message |
|---|---|---|---|---|---|
| fixture-not-found · directory · malformed JSON · oversize>10 MB · wrong-typed `census` · `--strict` shape finding | **2** each | 1 line each | **0 B** | **absent** | `ERROR: fixture not found: …` · `… is a directory: …` · `… is not valid JSON: …` · `… exceeds 10 MB cap` · `fixture 'census' must be a JSON object` · `census strict mode: shape findings under strict mode: [{…5…}]` |
| **missing `census` key** (new) | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture must contain a 'census' object` — covered by `test_cli_rejects_fixture_without_census_key` |

Corrupt-row ×9: REJECTED-LOUD with `row <instance_id>: <reason>` (control `ALL_OK`). Wrong-shape ×5: detected, control green. CWD anchoring: 8 rows, 0 diffs; a decoy `agents/` tree in the cwd is ignored.

## 4. Freshness — both tamper cases + the labelled limit

- **Case 1 (version-only edit) → DETECTED, exit 1.** The digest now covers **version ‖ NUL ‖ payload** (`freshness.py:131-134`): `TAMPER DETECTED: install row digest mismatch (recorded 07934cc1bb1f, actual f2f2d950a81a)` → `DIFFERS: registry.json:TAMPER`.
- **Case 2 (payload + recomputed digest) → `IDENTICAL`, exit 0 — and the guarantee is printed**, in the **code comment** (`freshness.py:17-21`), the **runtime output** (`:208-210`) and the **pack's leg 6**: *"guarantee = SELF-CONSISTENCY (the artifact matches its own recorded digest); NOT authenticity — the strict path, which re-reads the live install, is the authenticity check"*. The inherent limit is **disclosed, not overclaimed**.
- Reproducibility: two regenerations from independent scratch trees (different TZ, separate fake HOMEs) → `registry.json` + `seed_diff.md` byte-identical; the rest timestamps-only (16 paths); WT-vs-fresh = 16 timestamp + 12 normalized + **0 unexpected**; comparator **IDENTICAL** on all three pairs.

## 5. The census read path — five distinguishable states, pinned by mutation

`populated` (12 surfaces · `total_surfaces {value:12, state:"measured"}` · `by_kind.schedule 12`) · `empty` · `read_failed` (incl. a real `connect()` failure) · `missing_table` (distinct from `read_failed`) · `no_engine` (`not_measured`) — **no silent zeros**. The append block is driven by **`rec["attempted"] and sched_rows`**, never by key presence. Mutants on the 54-node suite: neutered append → RED (4) · failure relabelled "ok" → RED (2) · empty→populated → RED (2) · fire-multiplier double-count → RED (1).
**Honest scope, stated in the pack and in two test comments:** the "append in both branches" mutant is **absorbed by the `(source_kind, source_id)` dedup** and is therefore **not a mutation of observable behaviour** — no node pins it, and none *can*; leg (i) says so explicitly rather than overclaiming.

## 6. AC11 containment — verified non-vacuous under two adversarial simulations

The leg runs **`git diff --name-only 4bf02c122a9` with NO pathspec** against an explicit **DECLARED** set (package · tests · the pack · plan dir · `PACKS.md` · `scripts/audit/README.md` · **the two instruments by name** · the two instrument packs · `LESSONS/*` · `RESULTS/*`); anything else is FOREIGN, named, and fails. WT run: **41 changed paths · foreign set empty · migration delta 0 · containment PASS** (independently reproduced). With Phase 1 committed the tracked diff now sees the package — stronger than the old untracked enumeration, which the pack dropped.
- **Simulation (a) — foreign edit** (an independent `/tmp` clone; the WT was never touched): a comment committed to `daemon/manager.py` → **42 changed paths** → `AC11: FOREIGN paths (outside the declared change set):` → **`daemon/manager.py`** → `FAIL: AC11: a FOREIGN path was modified outside the declared change set` → **`RESULT: FAIL (1 failures)`, exit 1**.
- **Simulation (b) — non-ancestor** (same clone, detached at the main checkout's `bf4bfde6e720`; `merge-base --is-ancestor` → rc 1): → **`AC11: NOT APPLICABLE — lane base … is not an ancestor of HEAD; branch-hygiene containment cannot be asserted on this tree`** → **`SKIP: … the containment check did NOT run`** → **`RESULT: PASS (with 1 SKIPPED leg(s) … a skipped leg is NOT a green containment check)`** — never a silent green.

## 7. No-live-mutation

- **Structural:** write surface = **1 `mkdir` + 4 `write_text`** into the caller's `--output`, the mkdir gated behind **all** validation (`cli.py:160`); the only SQL is the literal SELECT (engine caller-supplied only); the alias check **parses** `daemon/api.py` (never imports it); zero hits in `freshness/schema/accuracy/metrics`; the missing-`census`-key rejection is before any mkdir/write. **New primitives: NONE.**
- **Audit hook (8 probes: 54-node suite · CLI · `--strict` failure · missing-`census` rejection · comparator · alias loader · `import daemon.api` control · baseline):** **`socket.connect 0 · sqlite3.connect 0 · urllib 0`**, non-scratch writes **only `/dev/null`**; both rejection paths leave no output dir.
- **Empirical before/after:** WT, `git diff`, 16/16 fingerprint entries, the 12 uncommitted residual files, 4 artifacts, live install (`v0.32.10`, both artifact JSONs sha+mtime), `.env`/`data/`/`instances.db`/4 systemd units, WT log — **all IDENTICAL**.
- **Not snapshotted (stated):** the live Postgres DB (no db tools / registered connection; live daemon writes make deltas unattributable) → structural + audit-hook evidence only.
- The WT runtime log keeps growing from an **external boot-recovery writer** (daemon-side, gitignored) — attribute by content, never by growth.

## 8. Regression (ensure.md Tier 1, dual-side) — **PINNED**

| leg | collect-only | errors | declared | executed | slicing proof | leg wall |
|---|---|---|---|---|---|---|
| HEAD (shipped bytes) | **6786** (7 deselected) | **0** | 6786 | 1043+1436+1436+1436+1435 = **6786** | **declared == executed ✓** | 365 s |
| BASE (`git archive` of the committed tip) | 6784 | 0 | 6784 | 1041+1436+1436+1436+1435 = **6784** | **declared == executed ✓** | 386 s |

Δ = **+2** (the lane suite is now dual-side comparable because Phase 1 is committed). Whole gate ≈ **21 min ≤ the 30-min Tier-1 cap**; no shard timed out. Digests: BASE NODE-IDS-ONLY `ede3204f…` **stable across gates 3–5**; HEAD `ae639aa8…` stable across gates 4–5. **`comm -13` = EMPTY**; `comm -23` = 6 (gitless-export artifacts); `comm -12` = 31.
**Adjudication:** 26 pre-existing (hard — identical node id in the BASE leg, byte-identical inputs) · 5 pre-existing (load-sensitive — green in isolation on both legs) · 6 BASE-only export artifacts · **0 net-new**. **`grep -c learning_engine` over the HEAD red set = 0** — none of the 54 lane nodes is red.
**F6:** range `4bf02c122a..HEAD` → **zero `M` outside `.agents/`**; range *working tree vs HEAD* → **7 `M` outside `.agents/`**, all of them the lane's **own declared source files** (5 package modules + pack + test) — the earlier doc-only `scripts/audit/README.md` hunk is **committed**, so my previous F6 note is **resolved**.
**Import proof:** `learning_engine` appears in **0** runtime files outside the package (binaries included) and **0** test files outside its own directory ⇒ the package remains **un-imported**.

## 9. Plan instruments + the one item needing routing

`plan_pointer_check.py` → rc 0, **42 total / 42 hold / 0 FAIL**; `plan_set_id_census.py` → rc 0, **VERDICT: PASS** (78 tables / 517 id_rows / 335 distinct / dup 0 · fused 9/0 · orphans 0 · pairing PASS · violations 0 · sweep 0); stdout byte-identical to the previous pass. The README's C18 correction is **committed** (`git status -- scripts/audit/README.md` → empty).

🔴 **ROUTING ITEM — a cross-lane effect of Phase 1's own commit.** The tool-usage/metrics lane's `LANE_BASE` confinement pin (`test_metrics_family_adjudication.py:74`, `LANE_BASE=0b5624dc9…`) is now red with **10 offenders that are exactly this lane's newly committed package files** — while the package was untracked the pin could not see them. Drift arithmetic: 193 paths drifted → **117 offenders**, of which **10 are `learning_engine`** (the other 107 are base-inherited). The pin file is **untouched** (0 `M` under `tests/unit/metrics/`), its QUARANTINE row is **documentary with no deselect**, and the pack's Leg 9 runs only `::TestTheAdjudicationTable` — so the pack is green while the whole-file run is red. **Whoever owns that pin must extend its allowlist / grant a deselect / re-point.** I did not touch another lane's pin.

## 10. Residual register (none blocking)

🟡 D1.11's literal "every count is a 4-tuple" — 18 bare leaves (12 in the scoped `d1_5_identity` block, 6 in `census.source_status.*.rows`) · 🟡 the seed's per-row re-types are disclosed but not enumerated in the diff · 🟡 `candidate_agent_ids` is honest but **empty** (the tree contains plausible candidates) · 🟡 the freshness inherent hole (payload + recomputed digest) is **inherent** and now **labelled** in code, runtime output and the pack · 🟢 the CLI fixture contract now **requires** a `"census"` key — a contract change for any external caller · 🟢 the oversize cap is verified above 10 MB only · 🟢 the append-path no-double-count is unpinnable (dedup-absorbed) and **disclosed as such**.

## 11. Documentation updated
- [x] `RESULTS/2026-12-03-learning-engine-phase1-functional-regression.md` (this file — sanitized: no host-path literals)
- [x] `LESSONS/2026-12-03-env-fence-ensemble-auth-vars.md` · `LESSONS/2026-12-03-moving-target-fingerprint.md` · `LESSONS/2026-12-03-learning-engine-phase1-findings.md` · `LESSONS/2026-12-03-venv-editable-install-cwd-trap.md`
- [x] `PACKS.md` — `learning_engine_registry_unit_test` status cell (shipped-byte fingerprint + both invocation forms + the tester verdict)
- [ ] `rules/ensure.md` — unchanged (user-maintained) · `QUARANTINE.md` — unchanged (the LANE_BASE row still needs a real deselect — §9) · `MOCK_TESTS.md` — no change

## 12. Workers (10 + 18 re-verification passes; every run fingerprint-pinned, WT read-only throughout)

le-pack-run `7d7aa9aa` (test-pack-execution) · le-direct-pytest `9b1e00aa` · le-adv-cli `28719c6b` · le-repro `893ac2ed` · le-ac6-mutation `717af82c` · le-regression `f3d30854` · le-ac1-5 `2fb4ef13` · le-ac6-13 `dd8c06c3` · le-instruments `48e55672` · le-no-mutation `273afd51`. Worker anomalies: `083e51d3` (WT log writer — pre-fix `daemon.api` import, since fixed) · `8a6722f9` (the daemon bash guard refusing a long inline pack invocation) · `aa5c7154` → closed by follow-up `10e0a3a1` (the freshness normalization holes, now labelled).
