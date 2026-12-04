# Learning Engine — Phase 3 (cost lane) — tester verification report

**Status: IN PROGRESS (wave running 2026-12-04 ~04:26Z →).** This file is the evidence pointer cited by the Phase 3 registration row in `.agents/tester/PACKS.md`. The final verdict section is appended when the wave closes.

⚠️ **This path is NOT yet in the Phase 3 pack's DECLARED_CHANGE_SET** (35 paths, `test/packs/learning_engine_cost_unit_test.sh:1293-1330`) — it is a FOREIGN path for the containment leg until the developer extends the declared set by exact name (Phase 2 precedent: 21→24). Same for the three planning instruments. **Declared-set extension is the developer's to make; the tester cannot repair it by editing PACKS.md.**

## Fingerprint tested (sha256[:16], void-if-moved — pre-launch, tester-computed 2026-12-04T04:26:08Z)

HEAD `07ca3dc40` · branch `feature/learning-engine` · porcelain **32** lines at pre-launch (`ee0def82bf5a89a7`) → **35** at 04:40Z (three planning instruments moved by an external lane at 04:32:47Z / 04:34:20Z; the CODE under test is byte-identical).

pack `test/packs/learning_engine_cost_unit_test.sh` `3366ae8bdf8cc8ad` (1545 lines, mode 755, 03:46:53Z) · ledger `models.py 68a64c1d6279561c` (127 L, 03:19:55Z) · `repository.py d2751b1e49e27459` · `__init__.py f17894e14feb267f` · LE modules `m1_sink b1b5646cc73c35a9` (538 L) · `lane_rollup 352a7e42bb6399ff` · `m1_schema 7572e1acc752f26c` · `threshold c7ab39e3edc5568f` · wiring `learning_engine_cost 29579421c7cf6900` · `adjudication 53afa7f2e882665b` · `wiring/__init__ 68df6ea0e7287500` · `roster 788595019141b08b` · `engine/metrics adaeb6029baa3474` · `settings_service 60f36d41cc8a5641` · `skill_search_service 6d379025fd29baeb` · `symptom_repair_engine 2ef96f41968ff313` · daemon `api daf500a737aa5854` · `compaction f3616b79438ea238` · `config bde43d6b078eb445` · `graph e05e5f58a2a1117c` · `manager 07e68e939754bf2f` · migration `20261203_224715_create_llm_token_ledger.sql ed5eed6504735d79` · new tests `test_cost_publish 44d6aeb0bab93199` · `test_lane_rollup a5ca190a57081849` · `test_m1_hot_path 74c1ad16f5c414b0` · `test_m1_ledger e4e6a274130b088c` · `test_m1_shutdown cd8ea1cb1bf7bb13` · `test_m1_sink c229fc552d85938d` · `test_m1_sites 3999eb7566a92712` · `test_threshold 21d423991b615599` · modified tests `test_metrics_family_adjudication e3dafe6e57b6b4c7` · `test_metrics_query_provider 31266bdf21f5429a` · `test_report_contract_plan_audit 4d4c9b462dd85b65` · `test_settings_resolution e4c25067cab88b7e` · tester docs `PACKS.md` (tester-edited this wave) · `QUARANTINE.md 4ae0372a21b57ee4`.

## Tester-owned actions completed this wave (both registration tasks)

1. **Pack registered** — new self-contained comment-delimited block appended at the end of `.agents/tester/PACKS.md` (house model: the Phase 2 block): `<!-- learning-engine-cost-pack-registration-20261204-begin/-end -->`, a `## LEARNING ENGINE — PHASE 3 COST GATE PACK (2026-12-04; lane feature/learning-engine @ 07ca3dc40)` heading, four `>` paragraphs (what it registers · fence state · measurements are dated · tester-lane registration), the 5-column table (`| Pack / leg | Invocation | Scope | Last run | Status |`) and the row `| \`learning_engine_cost_unit_test\` (NEW 2026-12-04) |` carrying the registered string **verbatim**, the scope/leg/leg-count census, the fences, and the evidence pointer to this file. The pack's own registration leg matches `grep -q "learning_engine_cost_unit_test"` — an unregistered pack was an unenforced gate.
2. **Dated tie-line on Phase 2's row** — appended at the **cell end of the L6250 (current-registration) row's Status cell**, one paragraph, **verbatim** as ruled, no new row, no edit to the tester-era L6245 verdict cell, and **no edit to Phase 2's pack** (Phase 2 is closed; a tie-line is a record, not an instrument change).

---

# P5 — RE-VERIFICATION ON THE CURRENT BYTES (2026-12-04 06:39–07:08Z)

The developer's agent landed a new revision mid-wave (the 04:26Z fingerprint went stale for the drainer surface), so this section re-verifies the **current** bytes. The 04:26Z-wave findings that did not touch the moved files still stand; the drainer-surface findings are re-measured here.

## 0. Fingerprint (current bytes, sha256[:16])

HEAD `07ca3dc40` · porcelain **37** in default mode (**39** with `--untracked-files=all`, which expands the untracked ledger dir to its 3 files — the pack's containment leg uses the `all` form; a mode-dependent count is a live misread hazard).

**Moved since 04:26Z** (the developer's revision): pack `a40f3b40bdccb6bf` (1671 lines, 06:16:08Z; was `3366ae8bdf8cc8ad`, 1545) · `daemon/services/learning_engine/m1_sink.py` `3b61ebc3471b35f0` (641 lines, 06:36:46Z; was `b1b5646cc73c35a9`, 538) · `tests/unit/services/learning_engine/test_m1_shutdown.py` `5c0eaa7c8f78545e` (457 lines, 06:31:49Z; was `cd8ea1cb1bf7bb13`, 324) · `tests/unit/services/learning_engine/test_m1_sites.py` `ea1b426da6f3c8ec` (404 lines, 06:24:06Z; was `3999eb7566a92712`, 384).

Unchanged: `lane_rollup.py 352a7e42bb6399ff` · `m1_schema.py 7572e1acc752f26c` · `threshold.py c7ab39e3edc5568f` · `learning_engine_cost.py 29579421c7cf6900` · `llm_token_ledger/{models.py 68a64c1d6279561c, repository.py d2751b1e49e27459}` · `test_m1_sink.py c229fc552d85938d` · `test_m1_ledger.py e4e6a274130b088c` · `test_m1_hot_path.py 74c1ad16f5c414b0` · `test_cost_publish.py 44d6aeb0bab93199` · `test_lane_rollup.py a5ca190a57081849` · `test_threshold.py 21d423991b615599`.

## 1. THE MASKED-INVARIANT BREAK ATTEMPT — the fix bites (current bytes)

Method: five real copies (`cp -a`, never hardlinks) of `daemon/` + `tests/` + `pyproject.toml` under a mktemp root; the copy bound into `sys.modules` by an early `-p` plugin asserting `daemon.__file__` is under the copy **and** that the mutation marker is present in the imported source (a naive `PYTHONPATH` shadow proves nothing — the pack's own Leg 3 control proves that).

**The planted loss** (inside the sink's own final-flush path — one buffered row silently discarded, never counted) **+ a spurious `unknown_site` count of 1**, sized 1 = 1 so the pre-fix formula would balance.

| copy | construction | result |
|---|---|---|
| **A** | fixed invariant | **RED** — `AssertionError: rows lost without a counted event: enqueued=21 landed=20 dropped=0 counters={'rows_enqueued': 21, 'rows_written': 20, 'unknown_site': 1}` / `assert 21 == (20 + 0)` — the loss cannot hide |
| **B** | pre-fix folded formula (drop term = policy ∪ extras; no extras-at-zero line) | **GREEN** — `21 == 20 + 1` ⇒ **the masking is demonstrated**, not asserted |
| **C** | production `drop_total()` re-folded to include the extras | the **primary** invariant goes GREEN (21 == 20+1); only the **extras-at-zero** line catches it (`a leg must not count an extra-label drop`) ⇒ the hardening is **two-layered** |

## 2. The developer's own B1.1 test — plants BOTH sides, and asserts the invariant fails

`test_leg_lost_row_plus_spurious_extra_raises` (`test_m1_shutdown.py:314-357`): plants a lost row (a post-hoc row delete: landed 10 → 9, no drop counter bumped) **and** a spurious `sink_error` = 1, then `with pytest.raises(AssertionError): assert 10 == landed + dropped` with `dropped = m1_sink.drop_total()` (production). **Passes** on the pristine bytes (the whole shutdown file green, 11 passed).

**Scope limits (findings, not defects):** (i) its loss is planted **outside the sink's code path** — a post-hoc DB delete, not the final flush discarding a buffered row; it proves the **formula's arithmetic**, not that the sink's own loss path is detected (copy A proves that path bites, but nothing in the repo asserts it); (ii) it does **not** demonstrate the GREEN (masking) side — its own comment concedes it; the control exists only outside the repo; (iii) it drives the private `m1_sink._count(...)` rather than a real `unknown_site` call.

## 3. My "no mutation leg" finding — MATERIALLY CORRECTED

Measured, not assumed: a production re-fold **does** go RED — exactly **one** node, `test_leg_lost_row_plus_spurious_extra_raises`, via the pack's authoritative Leg 1 scope (the whole shutdown file is in scope) ⇒ the pack as a whole would report `RESULT: FAIL`. The invariant is therefore **not** unguarded. The greps that carried the original finding: `extras|sink_error` → **0** in the pack; `drop_total` → **0** in the pack; `unknown_site` appears 6× but only as the count target of `mutate_g3_2_unknown_site` (the opposite direction); none of the 15 mutators touches `drop_total()`.

**Re-scoped finding (actionable):** the **mutation-leg layer** (15 legs) has no dedicated leg for the re-fold — the regression is guarded only by the **unit-test layer**, breaking the house pattern where every other hardening in this pack has its own mutation leg. Suggested: `mutate_g3_2_refold_extras` (rewrite `drop_total()` to include `sink_error`/`unknown_site`) with target node `test_leg_lost_row_plus_spurious_extra_raises` — the mutation is applied and proven RED.

## 4. The three G3.2 shutdown legs (current bytes, driven in-process)

(a) flush lands = pre-stop depth + in-flight: depth 20 + 1 in-flight → batches [1, 20] → **landed 21**, `drop_total=0`, GREEN · (b) forced repository failure → `enqueued=5, db_error=5, landed=0`, GREEN · (c) deliberately stuck drainer → elapsed **5.00 s**, `drainer_dead=1`, landed 5, enqueued 6, GREEN · (d) a shutdown that loses rows without a counted event → **RED** on the first assertion (`enqueued=21 landed=20 dropped=0`).

**Extras-at-zero coverage: 3 of 11 shutdown tests.** `_assert_invariant` (the only carrier) is called in exactly the three G3.2 legs; the three pre-existing extras-blind shutdown tests are unchanged; the revision added **four more** extras-blind window tests (window1 late-queue, window2 dead-drainer, window3 batch-accounting, window4 late-arrival). Extras-blind tests cannot mask (the drop term excludes the extras by construction) but do not assert extras-at-zero either.

## 5. The pack on the current pack bytes — **RESULT: PASS**

`PASS=38 FAIL=0 SKIP=0` · rc 0 · wall **269 s** of the 300 s cap (~30 s margin) · **191 nodes** (Leg 1 authoritative scope: 9 paths), run twice, counts agree · per-gate G3.1=9, G3.2=15, G3.3=5, G3.4=3, G3.5=7, G3.6=2, G3.7=5, G3.8=3, G3.9=8, G3.10=1 · **15/15 mutation legs RED** on the mutated copy (each with its `MUTATED_COPY_FILE`) · Leg 2 farm baseline: the escape probe was **REFUSED** (`mutator rc=3`, "FARM GUARD: REFUSING to write outside the farm root") and the worktree's `m1_sink.py` sha is byte-identical before/after · Leg 3 naive-`PYTHONPATH` control: `MUTATED_COPY_PROOF: FAIL` → wrong import resolution detected · **Leg 29 containment: 39 changed paths, declared set now names 39 explicitly, FOREIGN list EMPTY — PASS**, teeth proven (injected `budgets.py` NAMED + FAIL) → the declared-set gap (G1) is **closed by the developer**: the three planning instruments and the tester RESULTS path are now inside the declared set · **Leg 30 registration PASS** · Leg 31 bare invocation `rc=2 fatal_lines=1 leg_lines=0` · Leg 32 secret-free scan PASS (no secret in any captured file).

Cosmetic/informational: pack leg numbering is non-contiguous (13 → 29), so "leg count" is ambiguous (32 headers vs 38 PASS assertions) · the pack leaves gitignored `__pycache__` in the worktree (porcelain unaffected).

## 6. Tier-2 whole-tree leg

See §7 below (the whole-tree leg is the one remaining item; the scoped Tier-1 result stands as evidence: D1 = the 8 Phase 3 test files, 127/127 green; D2 = 26 mechanism-reacting files, 778 nodes; net-new attributable to Phase 3 = ∅; the single net-new node is a frontend-UI drift pin — committed-span basis plus gitless-BASE artefact — unreachable by the Phase-3 diff).

## 7. Scratch hygiene — the shard-runner gap (front-door finding from Ari, 2026-12-04 ~08:00Z) and its fix

**Finding (verified by the tester at the entry point):** the Phase 3 **pack** pins `--basetemp="$TMPM/pytest"` under a per-run `mktemp -d` root at all six `-m pytest` sites (measured `ROOTS_BEFORE == ROOTS_AFTER`), but the **Tier-2 whole-tree shard runner** (`run_leg.sh`, invoked fresh per shard by the sequential loop `run_all_shards.sh`) invoked pytest **without `--basetemp`** — so every shard session (and its xdist workers) created a new numbered root under the shared `/tmp/pytest-of-nea/pytest-N`, where pytest's retention keeps only 3 while the host held 16–29. The host sat at ~7.6 GiB free of 230 GiB (97%); it had been at 213 MB earlier tonight. Neither Tier-2 recipe body (`whole-tree-base-proven-diff`, `regression-ab-partition-run`) nor the Tier-1 `blast-radius-leg` body mentions `basetemp` — the gap is at the **recipe entry point**, not only in the ad-hoc runner. **Mechanism:** with `--basetemp` set, pytest never calls `make_numbered_dir_with_cleanup`, which is the only code that creates those roots.

**Fix applied (runner, no tree impact):** a worker patched `run_leg.sh` atomically (write-to-temp + `mv`, `bash -n` checked) to pass `--basetemp="$S/pytest"` — the run's own `mktemp -d` root — on every remaining shard of both legs; verified on the next shard (no new numbered root; the basetemp lives under the run root). The running loop script and the live processes were not touched. Roots created inside our run window and not referenced by any live process were removed; other lanes' roots were left to the disk-cleanup lane.

**Durable rule (POK `pytest-01-per-session-basetemp`):** every pytest entry point — packs, Tier-1/2 shard runners, slicing proofs, flaky re-runs — passes `--basetemp` under a per-run `mktemp -d` root killed by an EXIT trap; **never a constant in `pytest.ini`/`pyproject.toml` `addopts`** (xdist workers and concurrent shards/runs would share one directory — a collision and cross-run contamination hazard that also defeats the per-session cleanup); verify the `pytest-of-<user>` root-count delta is 0 across the run.

**Deferred to right after the Phase 3 commit (ready to apply verbatim):** the three recipe bodies are **tracked** files, so editing them now would add three FOREIGN paths and redden the Phase 3 containment leg. Append to `.agents/tester/skills/{blast-radius-leg/blast-radius-leg.md, whole-tree-base-proven-diff/whole-tree-base-proven-diff.md, regression-ab-partition-run/regression-ab-partition-run.md}`:

> **Scratch hygiene — pytest run roots (MANDATORY for every pytest invocation in this recipe).** With `--basetemp` unset, pytest calls `make_numbered_dir_with_cleanup` and creates a numbered root under the shared `/tmp/pytest-of-<user>/` on EVERY session (xdist workers add sessions); retention keeps 3, so on a shared host the roots accumulate across lanes and consume the disk. Create ONE per-run root (`TMPM="$(mktemp -d)"`; `trap 'rm -rf "$TMPM"' EXIT` in the driver) and pass `--basetemp="$TMPM/pytest"` on EVERY `-m pytest` command line — shards, legs, the slicing proof, the flaky-isolation re-runs. pytest clears the basetemp at session start, so sequential shards may share `$TMPM/pytest`; never share a basetemp across CONCURRENT runs. NEVER pin `basetemp` to a constant in `pytest.ini` / `pyproject.toml` `addopts` or any fixed path. Verify: snapshot the numbered-root count before and after the leg — DELTA must be 0.

### 7.1 Entry-point audit (Ari's corrected question, answered from evidence — 2026-12-04 08:56Z)

**Question:** which pytest entry points in this lane reach pytest WITHOUT `--basetemp`?

**Answer — three classes, one of them my own root cause:**

| entry point | pinned? | evidence |
|---|---|---|
| Phase 3 pack `learning_engine_cost_unit_test.sh` | **yes — 6/6 blocks** | block-verified twice this wave (`--basetemp="$PYTEST_BASETEMP"`, `PYTEST_BASETEMP="$TMPM/pytest"`, EXIT-trapped) |
| Tier-2 runner `run_leg.sh` / `isolate.sh` | **yes since 07:56:02Z** | `--basetemp=<run-root>/pytest` / `<run-root>/pytest_iso`; verified: zero numbered roots from shards head_11→head_13, base_00→base_01 |
| Tier-2 runner **before** the patch (head_00–head_10, probes, collection) | **no** | `run_leg.sh` had no `--basetemp` until the atomic swap; those shards minted the last roots this runner created |
| **Phase 2 pack `learning_engine_report_contract_unit_test.sh`** | **NO — 5 `-m pytest` sites, 0 pinned** | a committed, closed instrument that predates the hygiene fix; each run is ~19 unpinned sessions. Ran today for the tie-line verification. Not edited (Phase 2 is closed) — belongs to the same follow-up that owns its containment/G2.12 instrument-scope items |
| **Every direct `python -m pytest` my verification workers run on /tmp copies** — mutation proofs, break attempts, leg reproductions, delete-the-implementation, 3× flaky isolation, the Tier-1 scoped legs | **NO** | the root cause is **my dispatch template**: its fence listed the per-variable `env -u` scrub, `HOME=<mktemp>`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider` — and never a basetemp. Dozens of sessions across the Phase 2 and Phase 3 waves were unpinned |

**Standing-fence correction (effective now):** every dispatch adds `export PYTEST_ADDOPTS="--basetemp=$SCRATCH/pytest"` with `$SCRATCH="$(mktemp -d)"` and `trap 'rm -rf "$SCRATCH"' EXIT` in the worker's driver — pytest honours `PYTEST_ADDOPTS`, xdist workers inherit it, and because `$SCRATCH` is per-worker it stays per-session (never an ini constant).

**Attribution of the numbered roots present at 08:56Z (16 roots, ~15 GB):** `pytest-15760` (1.5 GB, 12-03 21:53:10) and `pytest-15769` (12-03 22:10:41) are **this lane's** — they match the Phase 2 wave's two full-suite `tests/unit` legs' end times to the second. The 12-03 08:01 batch and the 00:03/00:54/01:48 roots fall in other work (the last three coincide with the developer's Phase 3 editing window). The 08:53–08:55Z roots (17140–17142) were minted **while every shard was pinned** — candidates are this lane's ad-hoc flaky-isolation runs (the Tier-2 worker has been told to pin them and to state exactly what it ran outside the runner) or the metrics/tool-usage lane's unpinned `test_metrics_family_adjudication.py` runs (two were live at 08:11; **none live at 08:56**).

## 8. TIER-2 whole-tree dual-side leg (mandated by the core-seam rule) — COMPLETE, 76.7 min of the 90-min advisory

Recipe loaded from the deterministic path (`whole-tree-base-proven-diff` as authority, plus `regression-ab-partition-run`, `failed-digest-equality-gate`, `ab-base-leg-provisioning-artifacts`, and the house comparator `sweep_digest_verdict.sh`). Shard plan: 12 file-boundary shards (round-robin by node count) + 1 serial `no_xdist` shard; `-n auto` within a leg; exclusions with named compensating pins (`tests/packs` g7 trap · the import-time-HTTP e2e module · `test_message_api_cost.py` → `regression_performance` · the compaction `[12]` node → `compaction_tier_a_byte_identity_unit_test`, after proving it kills the whole session under `timeout_method="thread"`). **Reconciled counts:** the dispatched "31,298 nodes" is the BASE `tests/unit` count; the true whole-tree is **43,511 HEAD / 43,369 BASE**.

**Rate projection:** probe 1,400 nodes → 17.2 nodes/s → projected 98 min (an advisory breach, correctly not a stop); shard-0 re-projection (3,605 nodes, 126 s) → 28.6 nodes/s → projected 63.5 min → no breach; actual **76.7 min** (HEAD main 2,149 s + serial 37 s; BASE main 2,373 s + serial 41 s) on a host load of 9–18 on 16 cores.

**Closures (counts from the `.out` summary lines, never `progress.tsv`):** HEAD **43,510 declared = 43,510 executed** (42,589 passed · 548 failed · 24 errors · 343 skipped · 6 xfail — closure exact); BASE **43,365 + 3 BASE-only = 43,368 of 43,369** (42,358 · 571 · 24 · 406 · 6; the 3 BASE-only ids all pass). Shard-mapping integrity: identical file sets per shard except the six holding Phase-3's new test files; no rc=124.

**FAILED digests (form-tagged, never cross-compared):** BARE-ID 570 HEAD / 593 BASE unique (dedupe delta 0; per-shard id-line vs summary deltas reconciled — xdist re-prints failures and ERROR lines count separately); GREP-FULL 641 / 666 with the 71/73 daemon-log lines excluded from BARE-ID. **comm: 23 net-new · 46 fixed · 547 both** in both forms (comparator-verified by digest equality after the worker corrected an inverted `comm` label).

**Net-new by mechanism — all 23:** **1 attributable to Phase 3**, 2 gitless-BASE artefacts (git-based pins behave vacuously in a non-repo export: the metrics-router source pin and the frontend-UI drift pin — both red at `07ca3dc40` too, Phase 3 touches 0 frontend files), 3 pre-existing reds surfacing as a different subset of a flaky family, 2 flaky, **15 parallel-shard composition artefacts** (incl. Phase-3's own `test_m1_shutdown::test_leg_lost_row_plus_spurious_extra_raises`, which is 3/3 green in isolation and 11/11 as a whole file under `-n 4`).

**The one Phase-3-attributable net-new:** `tests/unit/services/test_husk_recovery_diff_gates.py::test_ac_c12_engine_tree_has_no_hunk_versus_the_lane_base` — a **hard zero-hunk cross-lane gate** (`git diff --stat <base> -- daemon/services/engine/` must be EMPTY, no allowlist, no exemption) broken by the **T3.9 stale-comment correction**: `daemon/services/engine/metrics.py` 4+/1−, **docstring only** (`"P6 owns the family ceremony"` → the corrected P3 wording). Proved both ways: the same diff is **empty at `07ca3dc40` (green)** and **non-empty with the working tree (red)**. **No behavioural change** — a real confinement-gate violation with zero runtime effect. This is an **instrument-scope conflict between T3.9 (which required that exact correction) and AC-C12 (which forbids any hunk in the engine tree)** — the gate's owner must either allow comment-only hunks / declare the sanctioned edit, or the plan must move the correction. Same class as the Phase 2 tie-line: a committed gate whose predicate the lane's sanctioned work breaks.

**Watch-list — all checked, none net-new:** the 11 sink call sites green; the import-time registration **verified live** (16 pull-adapter families at HEAD vs 15 at BASE, `learning_engine_cost` only at HEAD — independent confirmation that the adapter is registered at import); the census re-baselines correct (the BASE pins are the 3 BASE-only ids and pass; the HEAD counterparts are green); the Phase-2 G2.12 cross-phase rewrite lands in **fixed** (HEAD-green/BASE-red = instrument artefact, as predicted); the boot DDL and the 27th managed key produce no net-new red.

**Already-red foreign gates (cannot discriminate):** the tool-usage confinement pin (129 offenders of 205 pin-visible paths = **4 Phase-3-tracked + 125 pre-existing cross-lane**) and the four metrics-query scope-cage count pins all sit in `both`.

**Hygiene accounting (this worker's own):** pinned — `isolate.sh` (138 invocations) and post-addendum probes; unpinned before the swap — two `--collect-only`, four compaction probes, two probe legs (07:02–07:18), and its own direct calls (three `test_m1_shutdown` at 08:07:54, the `-n 4` file run 08:09:12, three BASE diff-confinement runs 08:11:00). Its **single provable numbered root is `pytest-17146`** (an intentional unpinned control at 09:00:51Z used to prove the minting mechanism); `17140–17145` are not its own (a sibling `prove_plugin` harness was live with a pinned basetemp under a mktemp root). `$S` removed (494 MB); a 29-line digest manifest preserved outside it. `$WT` never mutated: HEAD `07ca3dc40`, tracked-modified identical pre/post, porcelain 37, the untracked `wait/` copy that appeared at 09:02:54Z came from a sibling lane and was gone by the final check.

**Deviation (stated):** the 547 shared pre-existing reds were not re-run 3× on both legs (out of budget); the mandated diff-node isolation (the 23 net-new, both legs, 46 rows) was run instead.

## 9. Final confirmation run (10:44Z) — PASS on the bytes executed; VOID for the current pack

A final run against the pack revision `300c9db160064589` (1799 lines) executed the registered string verbatim: **RESULT: PASS**, rc 0, wall **278 s**, **191 nodes** (reproducible across the pack's two runs), **PASS=40 FAIL=0 SKIP=0** — every leg green (Leg 1 pytest 191 ×2 · Leg 2 farm baseline + escape probe · Leg 3 naive-`PYTHONPATH` control · Legs 4–13 = one per gate G3.1–G3.10 · **Legs 14–28 = 18 mutation legs, each RED with exactly 1 node on the mutated copy** · Leg 29 containment 39 = 39 declared, FOREIGN empty, teeth proven · Leg 30 registration · Leg 31 bare `rc=2 fatal_lines=1 leg_lines=0` · Leg 32 secret-free over 678 captured files).

**The refold finding is now closed at the mutation layer.** The new leg `mutation_b1_2_refold_extras` (gate **B1.2**) mutates `m1_sink.drop_total()` from `sum(_counters.get(label, 0) for label in DROP_LABELS)` to `… for label in (*DROP_LABELS, SINK_ERROR_LABEL, UNKNOWN_SITE_LABEL)` — i.e. it re-folds the two DECLARED EXTRAS into the drop term — and targets `test_m1_shutdown.py::test_leg_lost_row_plus_spurious_extra_raises`: `PASS: mutation_b1_2_refold_extras (B1.2): 1 node(s) went RED on the MUTATED copy (rc=1)`. The hardening now has a dedicated mutation leg, exactly as recommended. A second new leg (`mutation_w8_completeness_pin`) also landed.

**VOID for the current bytes — the mover is the lane's own edit script.** During the run the pack changed identity twice: `300c9db160064589` (1799 L) → `6bba381509eccca5` (by 10:18) → **`177a0319dad52695` (1754 L, by 10:44)**. The mover is `/tmp/le-fix/apply_fix.py`, a script whose `TARGET` is the pack path and whose farm-isolation / `copy_tree` / `FARM_REAL_TARGETS` patches are present in the current bytes; it writes the pack directly. All **16 code/test files stayed byte-identical** (HEAD `07ca3dc40`, porcelain structure unchanged) — only the instrument moved. The PASS above therefore certifies `300c9db1`, **not** the pack now on disk (`177a0319`), which has not been executed.

**Two process notes for the lane:**
1. **A gate cannot certify a pack that is being rewritten underneath it** — the pack IS the instrument; an edit script that writes it while a gate runs makes the run VOID by construction. The developer's fix script should write to a temp copy and swap atomically (as the tester-lane's own runner patch did), or the gate must be re-run after any pack edit.
2. `tests/unit/services/learning_engine/test_threshold.py` is now `a1f7147a9c872fad` (my 06:39 fingerprint said `21d423991b615599` — stale; the file moved earlier, and did not move during the run). The verdict's scope is the byte set it names.

**Verdict scope, stated plainly:** this report certifies the bytes it fingerprinted (`pack a40f3b40` at §5, and `pack 300c9db1` at §9 with the same result), plus the code set that did not move across the wave (`m1_sink 3b61ebc3`, `test_m1_shutdown 5c0eaa7c`, `test_m1_sites ea1b426d`, the other 12 unchanged). The lane is still iterating; the **commit gate is the enforcement** for whatever is finally committed, and it must run on the frozen committed bytes.

---

# 10. CERTIFICATION — 2026-12-04 13:34–14:10Z — PASS

**Certified revision `9a15b9c7d281c07898b4d73892c23b414760ce6ca66d89b4d2a7ab074a6e58a7` (1769 lines), run from the frozen canonical copy, sha verified against the sidecar, tree frozen (dir 555 + file 444).**

## 10.1 Identity and freeze (tester-verified 13:03:25Z, 13:43:33Z, 13:56:32Z)
Out-of-tree canonical (mode 444) == its `.sha256` sidecar (mode 444) == the tester's frozen copy (`cmp` byte-identical) == the in-tree pack (byte-identical, mode 444); `test/packs/` mode 555 (the compositional freeze: the directory closes the `os.replace` hole, the file closes the `>` hole; `chattr +i` is unavailable on this host). Identity held across every sampling window from 12:59:25Z to 14:04:35Z — the first time in this phase the instrument kept one identity. The revision series for the record: `9a15b9c7` (1769, verified green) → `2cfbc7ce` (1803, defective: 17 backgrounded legs, 5 bare waits) → `13631e40` (1774, gone) → `be21cb36` (1812, stale) → `b2e585d8` (1873, defective again) → **`9a15b9c7` (rolled back 12:59:25Z, certified)**.

The freeze probe `test/packs/.freeze-probe` (a 9-byte artifact of proving the directory freeze) was a 49th changed path at 13:31–13:43Z; by 13:56:32Z it was **gone from disk** (not excluded: `git check-ignore` reports NOT IGNORED and `.git/info/exclude` carries no rule) and the union measured **48** again.

## 10.2 The run (worker `le-pack-run`, 13:34:25–13:41:49Z) — `RESULT: PASS`
Run from a **certification clone** (the pack derives `PROJECT_DIR` from its own location, lines 27–28) whose tree was replicated to the worktree's uncommitted state: HEAD `07ca3dc40`, the 48 changed paths copied in, the frozen pack placed at the clone's `test/packs/` path (sha in the clone `9a15b9c7…`), all 10 pinned code hashes matching (`models 68a64c1d`, `m1_sink 3b61ebc3`, `m1_schema 7572e1ac`, `threshold c7ab39e3`, `lane_rollup 352a7e42`, `settings_service 4675cbd5`, `config f70bac70`, `api 2938c874`, `adjudication 53afa7f2`, `learning_engine_cost 29579421`).
`PACK_RC=0 · RESULT: PASS · PASS=40 FAIL=0 SKIP=0 · wall 254 s` of the 600 s cap (the developer's 226–241 s + 13 s on this host) · **191 nodes on BOTH runs** (count reproduces) · **17/17 mutation legs RED** on the mutated copy, each exactly 1 node, each with `MUTATED_COPY_PROOF: OK` — incl. `mutation_b1_2_refold_extras` (B1.2) and `mutation_w8_completeness_pin` (W8) · Leg 2's **escape probe REFUSED** (`FARM GUARD: REFUSING to write outside the farm root`, worktree sha unchanged) · Leg 3 naive-`PYTHONPATH` control detected · G3.1–G3.10 green · **containment 48 changed = 48 declared, FOREIGN EMPTY**, teeth: `daemon/services/learning_engine/budgets.py` **NAMED and FAILED** · registration PASS · bare `rc=2 fatal_lines=1 leg_lines=0` · secret scan clean over 133 captured files · **ROOTS 12 → 12, DELTA 0** · zero SKIPs; the only NOTEs are the two G3.7 pre-existing-foreign-red lines. The worktree pack was **never written** (sha and mtime unchanged at the start and end readings).

## 10.3 The blocking items (worker `le-ac6-mutation`, 13:39–14:04Z)
**Static counter-safety scan of the frozen pack:** one `FAIL` accumulator tested once at the end (`exit 1` iff non-zero); **17 `run_mutation_leg` calls, all sequential** (0 backgrounded, 0 `xargs -P`, 0 `coproc`, 0 bare `wait`); every `pass`/`fail` inside `run_mutation_leg` (7 sites) and Legs 4–13 (11 `run_nodes` sites consuming `$?` directly) executes **in the main shell**; the only `tee` is the capture at line 72, never on a verdict path; every `|| true` guards a count, not a verdict, and each count feeds a fail-closed check; a SKIP never suppresses FAIL; **zero LOSSY verdict sites**. Leg 1's two backgrounded runs are consumed by `wait "$LEG1_PID"; LEG1_RC=$?` / `wait "$LEG1_PID2"; LEG1B_RC=$?` — an idiom that cannot lose the child's status — and both variables are tested (`rc != 0` → fail; count mismatch or `nodes=none` → fail).

**Leg-1 counter-safety DEMONSTRATION (fault injection on the frozen bytes, scratch clone):**
| fault | pack verdict |
|---|---|
| (A) genuine failing test added to the Leg-1 scope | `FAIL: Leg 1: the Phase-3 scope is RED (rc=1 nodes=191)` · `FAIL: … count did NOT reproduce` · **`RESULT: FAIL (3 failures)`, exit 1** |
| (B) first scope run KILLED (`exit 124`, no output) | `FAIL: … RED (rc=124 nodes=none)` · `FAIL: … count did NOT reproduce (none vs 191)` · **`RESULT: FAIL (3 failures)`, exit 1** |
| (C) count drift (second run truncated to 8 of 9 paths) | `FAIL: … count did NOT reproduce (191 vs 133)` · **`RESULT: FAIL (2 failures)`, exit 1** |
| CONTROL (unmodified frozen pack) | **`RESULT: PASS`, exit 0, 191/191** |
**A failure inside Leg 1's backgrounded scope run turns the pack RED — the parent cannot miss it.**

**Recount status on this revision: ABSENT** — `for _leg in` 0 · `.verdict` 0 · `runlog` 0. The runlog-recount the planner found exists only on revisions `2cfbc7ce` (1803) and `b2e585d8` (1873), where it was load-bearing and carried the invisible-leg hole; on the certified bytes the legs are sequential, so a leg cannot lose its verdict by construction. The partial-runlog / inherited-runlog question is **N/A here**.

## 10.4 The rest of the verification list
- **B1.2 isolation (worker `p3-nomut`)**: mutation applied to a /tmp copy (copy-proof + marker guard) → **exactly 1 RED** — `test_leg_lost_row_plus_spurious_extra_raises` (`DID NOT RAISE AssertionError`); legs a/b/c **GREEN**; control 11/11. Production `drop_total()` sums `DROP_LABELS` only (`m1_sink.py:163-174`); `DROP_LABELS = (buffer_full, db_error, drainer_dead)`.
- **Dormancy**: AST census over 876 production files — `arm` / `configure_repository` / `resolve_arming` call sites **0 / 0 / 0**; the arming env key appears in 0 source files outside `m1_sink.py`; guard `_armed = False` (`:132`) → `if not _armed: return` (`:508`). The sink is permanently dark until P5 calls `arm(resolve_arming(...))`.
- **Residue / wait**: the four Phase-3 mutation strings 0 under `daemon/`; `MUTATED` in the learning-engine surface 0; `wait/` absent; stray `wait` 0 (only the 2 `wait "$LEG1_PID"` barriers).
- **Hygiene sweep (48 paths)**: production files 0 path/secret hits; plan-doc hits pre-existing at base; FAKE fixtures named; **new third-party dependencies 0**. Hook over the 191-node scope: `socket.connect 0 · urllib 0 · os.system 0`; `sqlite3.connect 108` fully classified (64 basetemp + 44 in-memory); **0** worktree/live/PG writes; snapshots identical.
- **Scoped regression (worker `p5-tier2`, Tier-1 blast-radius, 324 s of the 30-min cap)**: slicing exact (HEAD 832 = 832; BASE 690 = 690); the killer `[12]` node deselected symmetrically with its pin; **comm: 2 net-new · 9 fixed · 8 both → exactly 1 Phase-3-attributable** — `test_ac_c12_engine_tree_has_no_hunk_versus_the_lane_base` (engine-tree diff empty at `07ca3dc40`, non-empty at HEAD from the comment-only T3.9 edit, 4+/1−); the second net-new is a gitless-BASE artefact over pre-existing frontend drift; the 9 fixed are gitless span pins + the predicted G2.12 instrument artefacts; 3× isolation FFF/PPP (deterministic). **Foreign-lane pin**: 129 offenders of 205 pin-visible paths = **4 Phase-3-tracked + 125 pre-existing + 0 Phase-3-new**; "197" = 205 − 8 untracked Phase-3 daemon paths; identically red on both legs; **not weakened** (the 236-line diff touches none of the confinement constants, `LANE_BASE`, `WIRING_ROOT`, or the pin body) → pre-existing-cross-lane; QUARANTINE row 161 documentary (its "currently GREEN" note is stale for this tree).

## 10.5 Carry-forward (none commit-blocking by the tester's severity scale — the leader rules)
🟠 **AC-C12 vs T3.9**: a hard zero-hunk cross-lane gate broken by the comment-only T3.9 correction — the gate's owner must allow comment-only hunks or declare the sanctioned edit (same class as the Phase 2 tie-line). 🟠 **Promote-gate conditions**: the boot-time DDL in `daemon/manager.py` writes schema on whatever engine is configured (live included); the PULL adapter is registered at import (one live-DB connection per metrics tick when the knob is on). 🟠 extras-at-zero covers 3 of 11 shutdown tests; B1.1's loss is planted outside the sink's own path (the sink-level proof exists only in this report's copy-A evidence). 🟢 the sweep regex's hyphen blind spot (`sk-FAKE-…` unflagged); the arming env key inert until P5; the Phase 2 pack's 5 unpinned `-m pytest` sites (Phase 2 follow-up); the recipe-body basetemp text deferred until after the commit (tracked files); `m1_sink.py` is 641 lines (re-anchor line refs).

## 10.6 Attribution (the leader asked)
No worker in the tester's subtree wrote the worktree pack at any point in this phase: every dispatch forbade it; the only pack-copy edits were on `/tmp` copies for mutation proofs and fault injection; the frozen copies live under `/tmp/pack-freeze*`; the only tester-attributable lines in any pack revision are the two declared paths naming the tester's files (`.agents/tester/PACKS.md`, this RESULTS file), written into the pack by whoever wrote the pack. The writer that produced the defective revisions was a lane's tool call under the live daemon (the leader's trace) — outside the tester's subtree.

**Verdict: PASS — certified revision `9a15b9c7d281c07898b4d73892c23b414760ce6ca66d89b4d2a7ab074a6e58a7`, run from the frozen canonical copy, sha verified against the sidecar, tree frozen (dir 555 + file 444). No commit; no writes to `test/packs/`.**

---

# 11. VERDICT WITHDRAWN (2026-12-04 14:15Z) — review rejection (four blockers; a fifth was withdrawn on review — see §12), the evidence held for the next revision

The PASS in section 10 was measured on `9a15b9c7…` and is **withdrawn as a verdict** (retained as evidence). The review rejected five blockers; two are in the code, and the developer is moving `m1_sink.py` now — which voids any verdict on the current pins. The freeze over `test/packs/` remains in force until the developer lifts it.

## 11.1 Blocker evidence gathered against the current pins (read-only; nothing run, nothing written)

**B1 — one label over (CONFIRMED statically).** `m1_sink.py` (pin `3b61ebc3`):
- `:503-506` — `if _stopped:` → `# Window 4: a late arrival is COUNTED (under drainer_dead)` → `_count("drainer_dead", 1)` → **return**.
- `:529` — `_count("rows_enqueued")` sits on the normal path and is **unreachable** from the `_stopped` branch.
- `drainer_dead` ∈ `DROP_LABELS` (a **policy** label, declared as ROWS) and `drop_total()` sums `DROP_LABELS` (`:163-174`). So a post-stop **call** adds +1 to the drop term while `enqueued` and `landed` stay 0 ⇒ a genuinely lost row is offset by one late-arrival call (`10 == 9 + 1` GREEN).
This closes the loop with the tester's own copy-C evidence: a **re-folded** `drop_total()` makes the primary invariant GREEN and only the **extras-at-zero** line catches it — and a **policy-label** fold (`drainer_dead`) is not an "extra", so nothing catches it.

**Join bound decorative (CONFIRMED statically).** `test_m1_shutdown.py` (pin `5c0eaa7c`): `assert elapsed < 12.0` at `:151` and `:237` (with `>= 1.0` at `:238`); **no** `JOIN_TIMEOUT` reference in the test. The configured `JOIN_TIMEOUT_S = 5.0` is not asserted, so a 5.0 → 10.0 change would stay green. (The observed `elapsed = 5.00` in the stuck-drainer leg is the configured default, not an assertion.)

**No verdict artifact survives (CORROBORATED by the tester's own runs).** The pack's `trap cleanup EXIT` deletes `$TMPM` on success as well; every wave this phase had to capture logs **outside** the temp root to read them (the pack's own temp root is gone by the time the report is written). A run that destroys its evidence cannot be re-audited.

**Secret-scan gap (CONFIRMED statically).** Pack line `1729`: `find "$TMPM" -type f -not -path "*/farm/*" -not -path "*/farm-*/*"` — the **farm clones are excluded** from the scan list by construction, so a secret in a farm copy is never scanned.

**W8 census vacuity — NOT CONFIRMED by this read (review to name the node).** `test_cost_publish.py::TestTheCompletenessPin::test_every_served_site_is_declared_and_the_cross_product_is_fully_served` asserts `missing == ()`; an **empty** `served_sites()` would make `missing` the full 11-site declaration, so that node would fail, not pass. The helper's **empty-declaration** case is "nothing expected" **by contract** (`:472-475`). Either the review's vacuity node is a different one, or the path is one this read did not cover — the node id is needed to verify it on the new revision.

## 11.2 Corrections to the record
- **The 11:56:48Z run was NOT the deadlock.** That attribution (which came from the leader's side and was propagated) is refuted by `/tmp/pack-v1-run1.log`: the run died after Leg 13, before any mutation leg, on bytes with **zero bare waits**, at `rc=124` from the 300 s cap expiring mid-run. **The tester's isolated control stands as the evidence for the deadlock class** (bare `wait` + `tee` substitution → rc=124; `wait "$PID"` → rc=0); the attribution does not.
- Nothing in this report's files asserts the 11:56 attribution; section 10.1's sentence is the isolated-control inference ("the pack is expected to hang at line 1413"), not a claim about that run.

## 11.3 What the tester found in the in-flight pass, kept for the next revision
1. **The masked-invariant break attempt (04:26Z bytes)** — a lost row **inside the sink's final flush** + a spurious `unknown_site` (1 = 1) ⇒ the FIXED invariant RED (`21 != 20 + 0`); the reconstructed PRE-FIX folded formula GREEN (`21 == 20 + 1`). The masking is demonstrated and closed for the **extra** labels.
2. **The three shutdown legs** — flush lands = pre-stop depth + in-flight; forced repository failure ⇒ `db_error` = 5; stuck drainer ⇒ 5.00 s ⇒ `drainer_dead` = 1; a loss with no counted event ⇒ RED on the first assertion.
3. **Extras-at-zero covers 3 of 11 shutdown tests** (the revision added four more extras-blind window tests); **B1.1's loss is planted outside the sink's own path** (post-hoc DB delete) — the sink-level loss proof exists only in the tester's copy-A evidence.
4. **Revision series and defects**: `2cfbc7ce` (1803) and `b2e585d8` (1873) each carried **17–19 backgrounded legs** (a failing leg's `pass`/`fail` increment lost to a subshell) and **5 bare `wait`s** under `exec > >(tee …)` (deadlock class, isolated control); `b2e585d8`'s `.verdict`-file replay was counter-safe for a **missing** verdict but its bare waits would deadlock it. `9a15b9c7` (1769) had neither: 17 sequential legs, 0 bare waits, and **no recount loop** (0/0/0).
5. **Leg-1 counter-safety — PROVEN on the frozen bytes** (three faults ⇒ three REDs, exit 1; control PASS 40/0/0, 191/191): the parent consumes `wait "$PID"` into `LEG1_RC`/`LEG1B_RC` and cannot miss a non-zero RC, a zero-output run, or a count drift. This proof is **mechanical** and will re-run unchanged on the new revision.
6. **B1.2 isolation** — exactly 1 RED (the B1 node), legs a/b/c green, control 11/11 — on `9a15b9c7`.
7. **Dormancy 0/0/0**; residue 0; `wait/` absent; stray `wait` 0; sweep clean except the regex's hyphen blind spot; the arming env key inert until P5.
8. **Regression** — net-new attributable to Phase 3 = **1** (AC-C12, the comment-only T3.9 edit); the foreign tool-usage pin = 4 Phase-3-tracked + 125 pre-existing of 205 pin-visible, identically red on both legs, not weakened.

---

# 12. BLOCKING 5 WITHDRAWN — W8 IS SOUND; the mechanism correction, recorded on both sides (2026-12-04 15:00Z)

**The blocking count is FOUR, not five.** The reviewer's withdrawal is accepted in full: *"my citation named the right node at the right line, and then described the pre-fix body … The defect I described was real and has already been closed. I reported a fixed defect as a live blocker."*

## 12.1 The reviewer's node is guarded — the bytes
`tests/unit/services/learning_engine/test_m1_sites.py::test_every_site_names_a_label_from_the_closed_vocabulary` (`:161`):
```
171      calls = list(_all_sink_calls())
172      assert calls, "the census is hollow — no sink calls found"
174      assert len(calls) == 11, [(p.name, c["site"]) for p, c in calls]
175      for _, call in calls:
176          assert call["site"] in SITE_LABELS, call
```
The docstring (`:164-169`) names its own revert proof ("make `_all_sink_calls` return `[]` ⇒ this leg REDs at the hollow-census guard"). The guard is **both** non-empty (`:172`) and **exact-count** (`:174`) — a hollow census cannot pass. The pack's W8 mutation leg targets **exactly this node** (`test/packs/learning_engine_cost_unit_test.sh:1503-1504` → `$LE_DIR/test_m1_sites.py::test_every_site_names_a_label_from_the_closed_vocabulary`), so the leg is pinned to the guarded node, and the W1 run measured it RED with 1 node. **W8 IS SOUND.**

## 12.2 The correction — recorded, and it has TWO errors, one of them mine
**Mine (accepted in full):** the tester's §11.1 counter-citation was aimed at the wrong node and mis-mapped its own line arithmetic. It cited a `missing == ()` completeness pin and an "empty declaration ⇒ nothing expected" clause at `:472-475`. Measured: `test_cost_publish.py` is **628** lines and does contain `assert missing == ()` at `:445/:446` and `:499` — but the empty-declaration clause sits at **`:497-500`**, not `:472-475` (a relative→absolute mis-map from a `sed -n '426,500p'` window). The conclusion (not vacuous) was right; the cited mechanism was not the node under review. **Recorded as the class this phase keeps catching: a claim that reaches the right answer by a path that is not in the bytes.**
**The relayed counter-citation (corrected here, on the same standard):** the reviewer's answer — `grep -n "missing\|served_sites\|completeness"` over `test_m1_sites.py` returns nothing, the file is 416 lines, `:472-475` is out of range, "there is no `missing == ()` completeness pin in this file" — is **accurate for `test_m1_sites.py`** (416 lines, 0 hits: verified) but was aimed at the file the reviewer's own blocker cited, **not** at the file the tester's counter-citation named (`test_cost_publish.py`, 628 lines, 25 hits for that grep). The two citations crossed files. The net record is unaffected: **the reviewer's blocker was withdrawn, W8 is sound, and the authoritative guard for the node that was blocked is `test_m1_sites.py:172` + `:174`.**
Both corrections are recorded; neither is laundered into a false statement in either direction.

## 12.3 The four standing blockers (the pre-commitment stands)
1. **`m1_sink.py:503-507`** — a post-stop late arrival is counted under `drainer_dead`, a **policy** label inside `DROP_LABELS`, summed by `drop_total()`, while `rows_enqueued` (`:529`) is never incremented ⇒ a **CALL** offsets a lost **ROW** (`10 == 9 + 1` GREEN).
2. **`test_m1_shutdown.py:151/237`** — the 5 s join bound is unpinned (`assert elapsed < 12.0`; no `JOIN_TIMEOUT` reference).
3. **No completed run / no `RESULT:` on record** — `trap cleanup EXIT` destroys the temp root (and its evidence) on success as well as on failure.
4. **`9a15b9c7:1729`** — the farm clones are excluded from the secret scan by construction (`-not -path "*/farm/*" -not -path "*/farm-*/*"`).

## 12.4 B1's verification, pre-committed to the new revision (adopted by the reviewer)
- **B1.2** — re-fold the two EXTRAS into the drop term ⇒ the extras-at-zero line **REDS**.
- **B1.3 (NEW)** — re-fold **`drainer_dead`** — a **policy** label — into the drop term ⇒ **something MUST RED.** B1.2 is blind to a fold through a policy label; if B1.3 leaves the pack green, the guard reproduces the blindness it was written to cure.
- **The behavioural falsifier** — a **silent lost row** (no counted event) **plus one post-stop late arrival**, sized 1 = 1 ⇒ the invariant **MUST FAIL**. With `late_arrival` excluded from the drop term: `enqueued=1, landed=0, drops=0` ⇒ `1 == 0` ⇒ **RED**. Wrongly folded into `drainer_dead`: `drops=1` ⇒ `1 == 1` ⇒ **GREEN** — the GREEN case is the defect, and the tester must produce the RED.
- **Plus the standing method:** the sha named in the verdict · Leg-1's three-fault counter-safety demonstration (A failure / B killed / C count-drift ⇒ RED, exit 1; control PASS 191/191) · the post-wait recount classified as load-bearing / redundant / dead on the new revision (absent on `9a15b9c7`: 0 recount loops / 0 `.verdict` / 0 runlog).

**Hold in force: no run, no writes to `test/packs/`, no verdict until the developer's new revision is frozen and its sha is named.**

---

# 13. MID-FLIGHT OBSERVATION (2026-12-04 15:01–15:05Z) — read-only; NOT a certification

**The freeze was lifted and the developer's fixes are landing.** No run was made, nothing was written to `test/packs/`. The canonical copy + sidecar still hold the OLD certified revision `9a15b9c7` (mode 444, mtime 13:00:03Z). The in-tree pack is now a **new, writable** revision.

## 13.1 What moved (named, uncertified)
| artifact | pin before | pin now | mtime | lines |
|---|---|---|---|---|
| `test/packs/learning_engine_cost_unit_test.sh` | `9a15b9c7` (444, dir 555) | **`d8f76762`** (644, dir 755) | 14:40:00Z | 1910 (was 1769) |
| `daemon/services/learning_engine/m1_sink.py` | `3b61ebc3` | **`4780da77`** | 14:45:47Z | — |
| `tests/unit/services/learning_engine/test_m1_shutdown.py` | `5c0eaa7c` | **`f45d001c`** | 14:42:02Z | — |

## 13.2 The landed fixes, read in the bytes (static)
**B1 — the CALL is out of the ROW sum.** `m1_sink.py:38-40` — `late_arrival` is now the **THIRD declared extra** alongside `sink_error` / `unknown_site`: *"a call that reaches the sink after it stopped … is dropped and counted … a CALL, never a row"*; `:170-180` — `drop_total()` sums **`DROP_LABELS` only**, and the three extras are **deliberately excluded**; `:514-518` — the post-stop path counts under `late_arrival` and *"never be counted under `drainer_dead` (a POLICY label …)"*; `:544` — `rows_enqueued` remains on the normal path only.
**The leader's two requirements are both implemented at the code/unit layer:**
- *asserted at zero, by name* — `test_m1_shutdown.py:101` — `assert counts.get("late_arrival", 0) == 0` (the extras set at `:77` now carries `late_arrival`, and `:88` states it is asserted SEPARATELY by name);
- *excluded from `drop_total()`* — `test_m1_shutdown.py:559` — `test_late_arrival_is_a_call_extra_never_a_policy_label`, pinning the label partition with a **named revert proof** ("add `late_arrival` to `DROP_LABELS` … ⇒ RED"); `:500` — `test_window4_late_arrival_counted_not_resurrected` asserts the late arrival is counted under `late_arrival` (+1), so a regression to `drainer_dead` REDs that node.
**Join bound — now pinned to the constant.** `test_m1_shutdown.py:260` — `assert elapsed < m1_sink.JOIN_TIMEOUT_S + 2.0`; `:267` — `assert m1_sink.QUIESCE_TIMEOUT_S + m1_sink.JOIN_TIMEOUT_S == 6.0` ⇒ a 5.0 → 10.0 mutation REDs (11.0 ≠ 6.0), as the review required. (A second `assert elapsed < 12.0` remains at `:165` — to be classified on the frozen revision.)
**Blocker 3 — the RESULT artifact now survives.** The pack's EXIT trap retains the run log before removing the temp root (`:91` `cp -f "$PACK_LOG" "$RUNLOG_DIR/.retain.$$.tmp"`), checks the `PACK_RUNLOG_SENTINEL_$$` marker (`:84`), and re-emits `RESULT: PASS` / `RESULT: FAIL ($FAIL failures)` from the retained copy when the summary was not reached (`:121-129`). Static only — to be certified by observing the retained artifact after a real run.
**Blocker 4 — the farm clones are now scanned.** `:1827` — `find "$TMPM" -type f | sort | grep -vF "$KEYFILE"`: the `-not -path "*/farm/*" -not -path "*/farm-*/*"` exclusions are **gone**.

## 13.3 The gap that remains (the reviewer's B1.3)
**The pack's mutation-leg layer has no policy-label re-fold leg.** `grep -n 'drainer_dead'` over the new pack → **0 hits**; the leg roster is still the same **17** names (`mutation_b1_2_refold_extras` present, no B1.3). The reviewer's requirement — *"the fix must be verified by a mutation that re-folds a POLICY LABEL (`drainer_dead`) into the drop term, not only the extras"* — is therefore **not yet met in the instrument**, and the unit-level partition test is not a substitute for the pack leg.
**Ordering:** the pack (14:40:00Z) **predates** both code fixes (shutdown test 14:42:02Z, `m1_sink.py` 14:45:47Z) — it cannot yet exercise the fixed code.

## 13.4 The certification method for the new revision (unchanged, pre-committed)
sha named in the verdict · Leg-1's three-fault counter-safety demonstration (A failure / B killed / C count-drift ⇒ RED, exit 1; control PASS 191/191) · the post-wait recount classified as load-bearing / redundant / dead · **B1.2** (re-fold the extras ⇒ the extras-at-zero line REDs) · **B1.3** (re-fold `drainer_dead` — a POLICY label — into the drop term ⇒ **something MUST RED**; green ⇒ that IS the defect) · the behavioural falsifier (a **silent lost row** + one post-stop late arrival, 1 = 1 ⇒ **MUST FAIL**: excluded ⇒ `enqueued=1 landed=0 drops=0` ⇒ `1 == 0` RED; wrongly folded ⇒ `drops=1` ⇒ `1 == 1` GREEN) · the retained-artifact check (a `RESULT:` line must exist after the run) · the farm scan must actually cover the farms.

**Status: HOLD. The tree is mid-flight; there is no frozen certification target yet.**

---

# 14. CERTIFICATION — 2026-12-04 15:46–17:25Z — **PASS**

## 14.0 The verdict
**Certified revision `c64470ebd7aba70e8c746fafbba77ef02b9b02c42f92f7d264e66bf88cd3a7a1` (1965 lines) — run from a certification clone, sha verified against the sidecar, tree frozen (dir 555 / file 444). PASS.**
Four workers, all PINNED, void-if-moved: the pack sha and the 11 code pins were identical before and after every lane; **no mover**.

## 14.1 Identity gate (tester, 15:46:06Z)
- in-tree ≡ canonical ≡ sidecar → **one unique hash** = `c64470eb…`; 1965 lines; in-tree mode 444, `test/packs/` mode 555; mtime **15:14:20Z**.
- **Ordering** — the pack is newer than every code file it judges: `m1_sink.py` 15:07:58Z (`4780da77`), `test_m1_shutdown.py` 15:07:14Z (`53021d4c`), `test_m1_sites.py` 14:42:29Z (`15ee0cb1`), `m1_schema.py` 14:36:25Z (`b0e5f98a`). The pack judged the code it was built for.
- The canonical copy + sidecar still hold the same revision; the previous certified revision (`9a15b9c7…`) is superseded.
- Code pins carried by every lane: `m1_sink 4780da77` · `m1_schema b0e5f98a` · `threshold c7ab39e3` · `lane_rollup 352a7e42` · `llm_token_ledger/models 68a64c1d` · `settings_service 4675cbd5` · `config f70bac70` · `api 2938c874` · `wiring/learning_engine_cost 29579421` · `test_m1_shutdown 53021d4c` · `test_m1_sites 15ee0cb1`.

## 14.2 The certification run (lane W1) — `RESULT: PASS`
`RESULT: PASS` · `PASS=42 FAIL=0 SKIP=0` · **rc 0** · **277 s** of the 600 s cap · from a certification clone (detached `07ca3dc40`, **48/48** changed paths byte-identical, all 11 pins matching before→after).
- **Leg 1: 193 nodes on BOTH runs** — "the node count REPRODUCES — 193 nodes on BOTH runs".
- **19/19 mutation legs RED** on the mutated copy, each with `MUTATED_COPY_PROOF: OK` — including the two new ones: **B1.3** `assert 0 == (0 + 1)` with `{'drainer_dead': 1, 'rows_enqueued': 1, 'rows_written': 1}` (the failure is the **SUM**, not a label assertion) and **B2** `assert (1.0 + 10.0) == 6.0` / `AssertionError: (1.0, 10.0)`.
- **Containment: 48 changed = 48 declared**, real FOREIGN list **empty**; the teeth line **NAMED `daemon/services/learning_engine/budgets.py` and FAILED**; the B4 needle was **DETECTED and NAMED**.
- Registration PASS · bare invocation `rc=2`, **one** FATAL remedy line, **zero** legs · secret-free scan PASS over the pack's full captured output.
- **Blocker 4 closed (the farm scan):** the `*/farm/*` exclusions are **gone** — the scan covers **682** captured files, of which **548** are farm paths.
- **Blocker 3 closed (the retained artifact):** the EXIT trap retains the run log — filename `c64470eb-20261204T163453Z-rc0.log` (**the sha is in the filename**), 63,975 B, **exactly one** `RESULT:` line = `RESULT: PASS`, matching the run's verdict. Three retained logs now carry this sha (the developer's 15:19:30Z, a sibling lane's 16:26:03Z, the certification's 16:34:53Z) — the artifact and the bytes are one object.
- **The worktree pack was never written** — sha, mtime 15:14:20, mode 444 and the directory's 555 identical before and after.
- **ROOTS — the pack's contribution 0.** All six pytest sites pin `--basetemp` under the pack's own trap-removed temp root; the run window created **no** root in the shared pytest root directory. The three roots that appeared during the window (`pytest-17261/17262/17263`) hold **sibling-lane node names only** (`rogue-port-claims`, `test_adopt_belt_*`, `test_active_room_*`) and **zero** learning-engine nodes — a concurrent lane, **not** a leak.
- Residue: no `wait/` directory, no `__pycache__`, the clone's `m1_sink.py` pristine; the two `MUTATED` hits under `daemon/` are pre-existing docstring prose byte-identical in the worktree.

## 14.3 Leg-1 counter-safety — proven by fault injection (lane W2, Part A)
| run | fault (diff) | Leg-1 lines | verdict |
|---|---|---|---|
| CONTROL | — | run 1 `rc=0 nodes=193`, run 2 `rc=0 nodes=193` | **`RESULT: PASS`, exit 0, `PASS=42 FAIL=0 SKIP=0`** |
| A | failing module appended to the scope (3 lines) | `RED (rc=1 nodes=193)` + count did NOT reproduce | **`FAIL (3 failures)`, exit 1** |
| B | first scope run → `exit 124` (7 lines) | `RED (rc=124 nodes=none)` + `none vs 193` | **`FAIL (3 failures)`, exit 1** |
| C | second scope run → 8 of 9 paths (4 lines) | `GREEN` then `count did NOT reproduce (193 vs 135)` | **`FAIL (2 failures)`, exit 1** |
**No injected fault left the pack green.** The parent consumes `wait "$LEG1_PID"; LEG1_RC=$?` and `wait "$LEG1_PID2"; LEG1B_RC=$?` and tests rc, node-count presence and count equality — a non-zero rc, a zero-output run and a drift each route to `fail`.

**Static scan (Part B): zero LOSSY sites.** 0 backgrounded `run_mutation_leg` (all **19** sequential), 0 `xargs -P`, 0 `coproc`, 0 bare `wait` (the only two backgrounded subshells are Leg 1's scope runs); every verdict site — 6 inside `run_mutation_leg`, 11 `run_nodes` consumers — is in the **main shell** with `X_RC=$?` and no pipeline on a verdict path; every `|| true` guards a **count** that feeds a fail-closed check; a SKIP never suppresses FAIL; the pack omits `set -e` by design, so there is no errexit region to disable.

## 14.4 The post-wait / exit-time recount — **LOAD-BEARING, and proven safe** (lane W2, Part C)
The recount (pack `:121-133`) re-derives the verdict into the retained log when the capture was severed before the summary. It is **not** redundant (the main flow's check has already run) and **not** dead (it is the only source of a verdict in a severed log).
| case | injected | outcome |
|---|---|---|
| kill mid-run (SIGTERM after Leg 1, before the mutation legs) | 8-line diff | the retained **partial** log carries **0** `RESULT:` lines and **0** `PASS=` lines — `SUMMARY_REACHED` was never set, so the recovery branch is **skipped** and **no verdict is invented**: absence, never a false green |
| a `FAIL:` line + severed capture | 7-line diff | the replay reconstructs `PASS=41 FAIL=2 SKIP=0` → **`RESULT: FAIL (2 failures)`**; `grep -c '^RESULT: PASS'` = **0** (the deciding line is `if [ "$FAIL" -eq 0 ]`) |
| empty / missing runlog | 8-line diff | `[ -s "$PACK_LOG" ]` fails → **`PACK_RUNLOG_RETAIN: FAILED (rc=1) — the captured run log is missing or empty`**; **no artifact is created**, the replay never runs, and no PASS is emitted anywhere |

## 14.5 B1 falsification (lane W3) — the RED was produced
- **B1.2 (extras re-fold)** — the pack's own mutator verbatim (`drop_total()` sums `DROP_LABELS` **plus** the two extras), diff non-empty, copy-proof OK → **exactly 1 RED** (`test_leg_lost_row_plus_spurious_extra_raises`: "DID NOT RAISE"); the three B1 legs a/b/c stay **green** (the fold is invisible to them, by design); the control is green — the whole file **13 passed** (the two B1 nodes were added after the "11" was counted: 13/13 whole file, 11/11 on the non-B1 subset).
- **B1.3 (policy-label re-fold)** — `_count(LATE_ARRIVAL_LABEL)` → `_count("drainer_dead", 1)`, diff non-empty, copy-proof OK → **RED**: `test_window4_late_arrival_counted_not_resurrected` fails on `assert after.get("late_arrival", 0) == before_late + 1` with `AssertionError: {'drainer_dead': 1, 'rows_enqueued': 1, 'rows_written': 1}` / `assert 0 == (0 + 1)`. The whole file on the mutated copy: **2 failed, 11 passed** — the second RED is `test_a_silent_lost_row_beside_a_late_arrival_is_not_masked` ("DID NOT RAISE"). **Gate-map note:** `test_late_arrival_is_a_call_extra_never_a_policy_label` stays **green** under the fold — it is a label-partition pin (`LATE_ARRIVAL_LABEL not in DROP_LABELS`) and does **not** discriminate a policy-label fold; only the behavioural node does. The pack's B1.3 leg targets the behavioural node, which is why it bites.
- **The behavioural falsifier — the RED the leader required, produced.** Scenario S at the sink level (1 row enqueued → sink stopped → the final flush drops the row **silently**, no `_count` of any kind → **one** post-stop late arrival, size 1 = 1), built with two independent seams so the result does not depend on one monkeypatch shape:
  - **on the fixed code** → `AssertionError: rows lost without a counted event: enqueued=1 landed=0 dropped=0 counters={'rows_enqueued': 1, 'late_arrival': 1}` · **`assert 1 == (0 + 0)`** → **RED**; the companion node is green: `late_arrival == 1` and `rows_enqueued == 1` (the CALL counted once, the ROW not double-counted).
  - **on the B1.3-mutated copy** → the same scenario gives `drop_total() = 1` ⇒ `1 == 0 + 1` **HOLDS — the loss is MASKED**; the node that still catches it is `test_window4_late_arrival_counted_not_resurrected` (the count assertion at `:544` fires first; the SUM assertion at `:550` would also be violated but is never reached).
  - Measured directly, independent of pytest: FIXED `rows_enqueued=1 · rows_written=1 · landed=0 · drop_total()=0 · late_arrival=1 · drainer_dead=0` ⇒ `1 == 0 + 0` **VIOLATED (loss visible)**; MUTATED `… drop_total()=1 · late_arrival=0 · drainer_dead=1` ⇒ `1 == 0 + 1` **HOLDS (loss masked)**.
- **Dormancy 0/0/0** — AST census over **837** production files (tests excluded; `def`s are not calls): `arm` / `configure_repository` / `resolve_arming` call sites = **0 / 0 / 0**. The sink is dark until P5 calls `arm(resolve_arming(...))`.
- **Containment teeth in an independent clone** — the pack's Leg-29 block extracted **verbatim** (diff against the pack empty) and run against a separate clone: baseline **48/48**, FOREIGN empty, rc 0; a planted uncommitted comment edit in `budgets.py` ⇒ **49 changed, FOREIGN names `daemon/services/learning_engine/budgets.py`, FAIL, rc=1**; restored ⇒ 48/48 again.

## 14.6 Regression scope (lane W4) — Tier-1 blast radius, real-git BASE
BASE = **merge-base `4bf02c122a`** (`git merge-base feature/learning-engine origin/latest`; no gitless fallback). HEAD leg = detached `07ca3dc40` + 48/48 overlay; BASE leg clean. 7 shards, `-n 4 --dist=loadfile`, **160.2 s** (HEAD) / **40.1 s** (BASE), 0× rc=124; `--basetemp` pinned on all 21 invocations.
- **Slicing exact:** HEAD **565 collected = 565 executed** (563 pass / 2 fail) across 20 scoped files; BASE **194 = 194** (193 / 1) across 4 files (the 16 `learning_engine/` files do not exist at BASE); common 191.
- **NET-NEW attributable to Phase 3 = 1** — `test_ac_c12_engine_tree_has_no_hunk_versus_the_lane_base`: `git diff --stat <base> -- daemon/services/engine/` must be empty; at HEAD it reads `daemon/services/engine/metrics.py | 5 ++++-` (4+/1−) ⇒ "AC-C12 violated — engine core has hunks". Attribution: the **comment-only T3.9 edit**, uncommitted and therefore inside the 48-path set (the committed diff for that file is empty); green at BASE.
- **head-only-red = 0** — every new-in-lane test is green at HEAD, including all four fix-round files (`test_m1_shutdown` 13, `test_m1_sites` 17, `test_m1_sink` 17, plus threshold/lane_rollup/cost_publish/ledger/hot_path). **The fix round introduced no regression.**
- **FIXED = 0.** **BOTH = 1** — the foreign tool-usage pin.
- **The foreign pin, adjudicated:** HEAD **129** / BASE **103** offenders, BASE-only 0 ⇒ the 103 are a strict pre-existing subset; HEAD-only 26 = 22 branch-committed `learning_engine/*` modules + 4 standing-set daemon files; the 9 **untracked** Phase-3 daemon paths are invisible to the pin's diff-based census (8 outside `WIRING_ROOT`) — reproducing the earlier `205 − 8` reconciliation exactly (HEAD 205 / BASE 179 pin-visible changed daemon paths). `LANE_BASE`, `WIRING_ROOT`, `ALLOWED_DAEMON_DIFF` + the recorded pre-existing set and the census note all sit **outside** the diff hunks and **zero +/- lines carry those tokens**; the +170/−9 is a documented re-baseline (catalog 29→30, binding subset 19/29→20/30, F24 625→636, +11 `learning_engine_cost` family tests) — test content, not confinement ⇒ **pre-existing-cross-lane, not weakened**.
- **3× isolation:** AC-C12 **FFF** at HEAD / **PPP** at BASE; the foreign pin **FFF/FFF** — deterministic, no flaky suspect.
- **Roots:** before 12 → after 11; the delta is sibling churn (4 roots removed by another lane, 3 added by another lane, all with sibling node names, **zero** from the scoped set); the lane's own contribution **0**.

## 14.7 The one finding — the pack's Leg-1 count check is LOAD-SENSITIVE (anomaly `c4735c81`)
A full-pack run in a clone at **16:36:14Z** returned **rc=1, PASS=41 FAIL=1**: Leg 1 run 1 `rc=0 nodes=193`, run 2 `rc=1 nodes=192` ⇒ "the node count did NOT reproduce (193 vs 192)", the missing node being `test_a_silent_lost_row_beside_a_late_arrival_is_not_masked` — the **new B1 behavioural node** — which failed in one of the two parallel scope runs while a sibling lane ran the same Phase-3 scope concurrently (load ≈4.6 on 16 CPUs). The **same bytes** produced `PASS=42` on three other full runs (the developer's 15:19:30Z, the certification run 16:30–16:34Z, the W2 control). **Not reproduced** in 30 solo iterations, 12 parallel scope runs (6 × the pack's exact Leg-1 shape) or ~290 instrumented iterations of the node's exact sequence under 6–14 CPU burners — `stop_seconds` max 0.047, so the quiesce/join budget mechanism is **excluded**.
**Adjudication.** (1) The failure direction is **spurious RED — the safe direction**: the pack refuses to certify rather than certifying a broken scope. (2) The node **cannot be quarantined**: it is the B1 gate's own load-bearing detector (the pack's `mutation_b1_3_policy_label_refold` leg REDs exactly this node), so quarantining it would blind the gate — the pack's own teeth, working on the tester's residue. (3) The fix belongs in the node's determinism (or in a tolerance policy for Leg 1's count check), and is **REQUIRED before the pack is trusted as a CI gate on a shared, concurrently loaded host**. (4) The gate's value is demonstrated: W2's fault injection proves a genuine failure inside the scope turns the pack RED; this flake is the mirror image (a spurious red), and it was surfaced by the gate rather than hidden by it.

## 14.8 Warnings carried from the lanes, with dispositions
1. **The registered invocation was LESS-FENCED than the run that was certified.** The row's invocation carried only `ENSEMBLE_PYTEST_BIN`; the certified run additionally set `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `PYTHONDONTWRITEBYTECODE=1` and a **per-name** `env -u` scrub of twelve variables (mirroring the pack's own `PGSCRUB`). **Disposition: the row is amended to the certified fence** (nothing dropped; safe direction).
2. **GNU `env` parses `-u` options only BEFORE `VAR=val` assignments** — `env -u POSTGRES_DB VAR=x cmd` works, `env VAR=x -u POSTGRES_DB cmd` does not. A mis-ordered fence silently loses the scrub. (Also: `${PIPESTATUS[0]}` is bash-only and the tool shell is `/bin/sh`.) A lane's first two runner attempts mis-fired *before* the pack started — no execution, no residue.
3. **pytest 9.0.2 `-q --collect-only` prints per-file COUNTS, not node ids** — `grep -c '::'` returns 0 and would certify a **vacuous scope**. Counts must be taken from the per-file `--collect-only` totals or from the harvested junitxml node ids, never from a `::` grep.
4. **The base convention differs from the earlier gitless whole-tree leg.** The merge-base (real git) is the sounder convention and is adopted; the earlier leg's "2 net-new / 9 fixed" were gitless artefacts and are **not comparable**. Under either convention Phase 3 contributes exactly one net-new node, so no reconciliation leg is warranted for a scoped verdict.
5. **The scope boundary of the scoped regression** — source touches whose guard tests sit outside the scoped slice (`daemon/{api,compaction,config,graph,manager}.py` and the metrics/skill/symptom services) are covered by the whole-tree leg, not by this slice. The fix round's blast radius is fully inside the slice (the four moved files are `m1_sink`, `m1_schema`, `test_m1_shutdown`, `test_m1_sites`), and the other touched daemon files predate the earlier whole-tree leg that covered their guards.
6. **The "killer node"** (the compaction `[12]` node) is unrecoverable by full id (the earlier runner harvested it); its file is byte-identical across legs and contributes zero nodes to either scoped leg, so the symmetric exclusion is vacuous by construction — and the file-level `--deselect` was still passed on both legs, with the registered pack as the compensating pin.
7. **POK writes were refused** for the new operational nuggets (the `pytest` family is at its 3-member cap; the write gate returned `truncated` twice). Both nuggets are carried here instead: the **roots attribution** rule (measure an instrument's own contribution across its own window, not the directory total) and the **Leg-1 load-sensitivity** finding.

## 14.9 What this verdict does NOT cover (carry-forward, unchanged from §10.5 plus the new items)
🟠 **REQUIRED:** the Leg-1 load-sensitivity (§14.7) — the node's determinism or a tolerance policy for the count check.
🟠 The **AC-C12 vs T3.9** conflict (a hard zero-hunk cross-lane gate broken by a comment-only sanctioned edit) — the gate's owner must allow comment-only hunks or declare the edit.
🟠 **Promote-gate conditions**: the boot-time DDL in `daemon/manager.py` writes schema on whatever engine is configured (live included); the PULL adapter is registered at import (one live-DB connection per metrics tick when the knob is on).
🟠 The B1.1 loss is planted outside the sink's own path (the sink-level loss proof is the §14.5 falsifier).
🟢 The sweep regex's hyphen blind spot; the arming env key inert until P5 calls `arm()`; the Phase 2 pack's unpinned pytest sites (Phase 2 follow-up); `test_m1_shutdown.py` now collects 13 nodes (the "11" figure is stale).

## 14.10 Attribution
No worker in the tester's subtree wrote the worktree's `test/packs/` at any point — the pack's sha, mtime, mode and the directory mode were identical before and after every lane; the worktree stayed at `07ca3dc40` with 48 changed paths; **no commit was made**. All mutations and fault injections ran on `/tmp` copies with the diff-vs-original proof. The lanes' own scratch residue was caught by the pack's containment teeth and removed (reported by the lane that produced it).
