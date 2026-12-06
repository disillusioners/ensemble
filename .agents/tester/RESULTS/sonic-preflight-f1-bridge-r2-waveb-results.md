# Sonic pre-flight **preflight-gate F1** bridge — WAVE-B (SETTLING) TESTER RESULTS

**TEST: PASS**

> **NAMING (binding).** The F1 named here is the **preflight-gate** event-loop stall (the sonic
> pre-flight gate's SYNC network I/O on the event loop). It is **NOT** the otl-r2 F1 (argv0 matching /
> explicit selectors / PPID tree-root collapse — **CLOSED**, shipped in v0.32.33/.34). No bare "F1"
> is used for either event.

## 0. The FRAME tested

| Item | Value |
|---|---|
| Tree under test | `/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r2` @ **`549ce117939f8f1a27cf598016727b6e76c9ef75`** (branch `sonic/preflight-f1-bridge-r2`, clean, read-only) |
| Diff range | **`917c0bd520a6c880df36acf9b15cca76a8074b07..549ce117939f8f1a27cf598016727b6e76c9ef75`** — 30 files, +2590 / −72 |
| HANDOFF-v2 | `.agents/shared/planning/sonic-team/sonic-preflight-f1-bridge/HANDOFF.md` (92 lines, read FIRST) |
| Commission | `sonic-preflight-f1-bridge` · wave B = the **SETTLING** wave |
| Tester | fresh sonic-tester, wave B — independent of the developer's lane and of the wave-A tester |
| Interpreter | canonical venv `/home/nea/ensemble-src/.venv/bin/python` (CPython 3.13.15) |
| Fences | per-variable `POSTGRES_*` scrub (**never** the glob form `env -u POSTGRES_*`), `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **pinned explicitly**, `PYTHONDONTWRITEBYTECODE=1`, `ENSEMBLE_PYTEST_SCRATCH_ROOT` → `/tmp` |
| Hermeticity | **no daemon boot, no DB, no live-install contact, no live provider, no network** (socket tripwires armed in the packs); no commit / push / tag / stage / promote |

**Frame integrity:** `git rev-parse HEAD` = `549ce1179…`, `git status --porcelain` = **EMPTY** before
and after every run; the diff range is 30 files / +2590 / −72 exactly as declared.

---

## 1. Per-pack results — GREEN legs / RED counter-mutations / VACUOUS

| # | Pack | GREEN | RED counter-mutations | VACUOUS | Exit | Verdict |
|---|---|---|---|---|---|---|
| 1 | `sonic_preflight_hook_behaviour` — **PRESERVED instrument, UNMODIFIED**, branch `sonic/preflight-hook-instrument` @ `c8a40b093153e5cb98f545a349b216c858f82661` | 2/2 arms (negative + **positive control**) | 1/1 (M1: hook moved AFTER `_build_llm_config`) | **0** | 0 | ✅ PASS |
| 2 | `sonic_preflight_loop_blocking` — **TIMING PIN** (T0–T6 + matrix) | **7/7** (T0–T6) | **9/9** (T0–T6 in-process + M1 source clone + **M5-drop-await** source clone) | **0** | 0 | ✅ PASS |
| 3 | `sonic_model_preflight_unit_test` | **20/20** (L1–L19 + H1) | **20/20** | **0** | 0 | ✅ PASS |
| 4 | `sonic_preflight_mutation_proof` | **17/17** (P1…P14 + P1b/P2b/P6b) | **17/17** | **0** | 0 | ✅ PASS |
| 5 | `sonic_agent_defs_unit_test` | 27 legs PASS | — | — | **1** | ⚠️ **PRE-EXISTING — fail set EXACTLY {A3, A9}, byte-identical at base `917c0bd52`** |
| 6 | `sonic_preflight_f1t_killswitch_behaviour` (landed tester instrument) | **10/10** checks on the tip (KS1 6/6, KS3 3/3, KS4 1/1) + **KS2 6/6 on EACH of the 3 pre-fix bases** | — | **0** | 0 | ✅ PASS |
| 7 | `sonic_preflight_f1t_route_census` (landed tester instrument) | 6/6 rules | — | — | 0 | ✅ PASS |
| 8 | **wave-B tester's OWN independent route census** (`waveb_independent_route_census.py`) | 3/3 rules on the tip | — | — | 0 | ✅ PASS (**and RED on the pre-fix base — the instrument has teeth**) |
| 9 | unit slice — **17 files** @ tip `549ce1179` | **339 passed** | — | — | 1 | ⚠️ 5 pre-existing failures (see §5) |
| 10 | unit slice — **15 pre-existing files** @ base `917c0bd52` | **330 passed** | — | — | 1 | ⚠️ **the SAME 5 failures** |
| 11 | `tests/unit/services/test_sonic_preflight_cache_thread_safety.py` — **flake probe** | **6/6 consecutive runs GREEN** (4 passed each) | — | — | 0 | ✅ PASS |

### **VACUOUS COUNT: 0 — across every pack.** (Zero VACUOUS is a hard requirement: **MET**.)

Proof of the zero, read from the packs' own per-mutation logs on disk:

| Pack | mutation logs on disk | logs whose verdict is PASS (VACUOUS) | logs whose verdict is FAIL (RED) |
|---|---|---|---|
| `sonic_preflight_loop_blocking` | 9 (`T0 T1 T2 T3 T4 T5 T6 M1 M5-drop-await`) | **0** | **9** |
| `sonic_preflight_mutation_proof` | 17 | **0** | **17** |
| `sonic_model_preflight_unit_test` | 20 | **0** | **20** (wrapper stdout: 20 × `MUTATION …: RED`, 0 × `VACUOUS`) |

---

## 2. Measured pre-fix vs post-fix loop block

### Post-fix (the tree under test, `549ce1179`)

| Measurement | Run | Value | Bound |
|---|---|---|---|
| **T1** — max event-loop gap during a real sonic spawn (via the facade) | pack run | **0.017 s** | ≤ 1.0 s ✔ |
| T1 — repeat 1 / 2 / 3 (stability probe) | re-runs | **0.006 / 0.029 / 0.023 s** | ≤ 1.0 s ✔ |
| T1 — probe thread vs loop thread | all runs | probe_thread ≠ loop_thread, `to_thread_calls=1`, `probe_calls=4` | ✔ |
| **T0** — the pre-fix PATTERN reproduced on the fixed tree (`gap_slow − gap_fast` is probe-attributable) | pack run | `gap_slow=6.008 s / gap_fast=0.006 s / **delta=6.002 s**` | > 1.0 s ✔ (the defect shape still exists in the pack) |
| T0 — repeats | re-runs | delta 6.001 / 6.001 / 6.002 s | ✔ |

**Post-fix residual (worst of 4 samples): 0.029 s** → the 1.0 s bound sits **≈34× above** the
measured residual (the developer's claimed 167× used a single lucky 0.006 s sample; the honest
headroom on this shared host is ≈34×, still a decisive margin).

### Pre-fix — **NEGATIVE CONTROLS** (the timing pin's own `.py` driven against the detached trees)

| Pre-fix tree | HEAD (verified before use) | pass 1 | pass 2 | exit | verdict |
|---|---|---|---|---|---|
| `…-f1-basecheck` | `b47351d9f844d21b48eefe5bf0da1bbd89be16d3` | **7.038 s** | 7.107 s | **1** | `RESULT: FAIL — no off-loop route` |
| `…-f1-basecheck-new` | `6cd769948ce443f4868eda6fa21127c3e3cd01c0` | **6.875 s** | 7.248 s | **1** | `RESULT: FAIL — no off-loop route` |
| `…-f1-basecheck-tip` | `917c0bd520a6c880df36acf9b15cca76a8074b07` | **7.173 s** | 6.987 s | **1** | `RESULT: FAIL — no off-loop route` |

Every pre-fix measurement is **≥ 6.875 s ≫ 1.0 s** (6.9×–7.2× the bound), and in every pre-fix run
`probe_thread == loop_thread` — the pre-fix semantics (probe ON the loop) are reproduced, so the
negative control is measuring the defect and not an artifact.

**Defect → residual improvement:** 6.875 s (best pre-fix) → 0.006 s (best post-fix) = **≈1150×**;
measured conservatively with the worst post-fix sample: 6.875 s → 0.029 s = **≈237×**.

> Developer claim vs measurement: the handoff quotes 6.939 / 7.186 / 7.262 s; **I measured
> 7.038 / 6.875 / 7.173 s**. The trees and the driver are identical; the figures differ by
> ±0.4 s of host noise (load avg 4–12 on 16 CPUs during the wave). The CLAIM (each > 1.0 s) is
> confirmed; the exact numbers are environment-dependent and are reported as measured, not copied.

---

## 3. Requirement proofs

### (a) Refusal ordering — the gate refuses BEFORE `_build_llm_config` and BEFORE the row write

The **preserved, UNMODIFIED** instrument (byte-verified before use: **14193 B / 4688 B**, git blob
ids `0236b369…` / `c86e1a56…` — an exact match, a size mismatch would have been a STOP) reports:

```
NEGATIVE arm: verdict=refused exception=SonicPreflightError
NEGATIVE arm: hook line 2284 executed=True; _build_llm_config reached=False; row-write line 5990 executed=False
POSITIVE CONTROL arm: verdict=reached-build exception=_Reached
POSITIVE CONTROL arm: _build_llm_config reached=True; build line 2294 executed=True
source anchors: hook=2284  build_llm_config=2294  session.add(new_instance)=5990
order in source: hook(2284) < build(2294) < row_write(5990)  -> True
network tripwire hits: 0 []
RESULT: PASS
```

- The **positive control** is what makes the negative meaningful (the instrument is shown it CAN
  see the reachable state).
- **M1 RED**: moving the hook after `_build_llm_config` turns the pack RED
  (`FAIL: NEGATIVE: the gate did NOT refuse the spawn` / `_build_llm_config WAS reached`) — the
  instrument has teeth.
- Tripwire hits **0** — no egress.
- Independently confirmed in source: `daemon/services/instance_lifecycle.py` has **ZERO diff** in
  the range, and the anchors are unchanged (2284 / 2294 / 5990).

### (b) Negative controls — see §2. All three pre-fix trees FAIL the pin with a measured block
far above the 1.0 s bound.

### (c) Kill-switch semantics UNCHANGED — behavioural, not grep

| Scenario | Tree | probe calls | executor hops | spawn body | outcome | row write |
|---|---|---|---|---|---|---|
| **KS1** kill-switch OFF, sonic agent, via the facade | tip `549ce1179` | **0** | **0** | **ON the loop thread** | proceeded into `_build_llm_config` | none |
| **KS3** gate ENABLED, sonic agent (sensitivity arm) | tip `549ce1179` | **4** | **1** | **OFF the loop thread** | proceeded into `_build_llm_config` | none |
| **KS4** gate ENABLED, NON-sonic agent (hot path) | tip `549ce1179` | **0** | **0** | **ON the loop thread** | proceeded into `_build_llm_config` | none |
| **KS2** base, DIRECT spawn, kill-switch OFF | `b47351d9f` | **0** | **0** | **ON the loop thread** | proceeded into `_build_llm_config` | none |
| **KS2** base, DIRECT spawn, kill-switch OFF | `6cd769948c` | **0** | **0** | **ON the loop thread** | proceeded into `_build_llm_config` | none |
| **KS2** base, DIRECT spawn, kill-switch OFF | `917c0bd52` | **0** | **0** | **ON the loop thread** | proceeded into `_build_llm_config` | none |

- **KS1 ≡ KS2 on every semantic field** (0 probe / 0 hop / body-on-loop / same outcome / same abort
  point / no row write) — the kill-switch route is **identical to base**.
- All **11** facade kwargs are forwarded intact (`agent_id, dispatch_intent, instance_id,
  instance_name, invoked_as_tool, model, parent_id, project_id, room_join, source_type,
  version_tag`).
- **KS3 is the sensitivity arm**: the same harness DOES observe 4 probes + 1 hop + the body OFF the
  loop when the gate is enabled — so the zeros in KS1/KS4 are **discriminating, not vacuous**.

---

## 4. Route claim — independently re-derived TWICE

**(i) The landed tester instrument** `f1t_route_census.py` → `RESULT: PASS (0 failure(s))`,
6/6 rules: 1 facade def (`daemon/manager.py:12336`), 8 `spawn_instance_async` call sites **all
awaited**, exactly **1** sync-in-async (the facade's own no-hop branch at `manager.py:12403`).

**(ii) MY OWN independent census** (`waveb_independent_route_census.py`, written by the wave-B
tester — a different implementation: a whole-`daemon/`-tree walk of every `async def` with an
`ast.Await`-parent check, 2049 async defs scanned):

```
R1_exactly_one_sync_in_async_and_it_is_the_facade_no_hop_branch : true
R2_every_facade_call_in_async_is_awaited                         : true
R3_exactly_one_facade_definition                                 : true
8 awaited facade call sites (manager.py ×1, routers/mappings.py ×1, slack/thread_manager.py ×1, tools/instance.py ×5)
RESULT: PASS — 3 rules, 0 failures
```

**Sensitivity proof for my own instrument (the base is the negative control):** the SAME script on
the pre-fix base `917c0bd52` → **`RESULT: FAIL` — R1 and R3 both RED** (8 sync `.spawn_instance`
calls inside `async def`, no facade). My instrument can fail.

**Seam check (source, independent of any pack):** the facade's engage predicate
(`get_registry().resolve_to_id(agent_id) or agent_id` → `is_preflight_enabled` →
`is_preflight_agent`) is computed on **the same resolved id** the gate itself sees
(`instance_lifecycle.py:1944`: `registry.resolve_to_id(agent_id) or agent_id`, same
`get_registry()` singleton) — so there is no divergence in which spawns get off-loaded. Both
predicates are config-only reads, no network, no DB.

---

## 5. Pre-existing reds — attributed, NOT counted against this change

### 5.1 `sonic_agent_defs_unit_test` — exit 1, fail set EXACTLY {A3, A9}

| Tree | FAIL legs | 27 other legs |
|---|---|---|
| tip `549ce1179` | **A3, A9** | PASS |
| base `917c0bd52` | **A3, A9** | PASS |

The two FAIL messages are **byte-identical** on both sides (same A3 allow-list, same A9 changed-set
list). **The pack exits 1 at Layer A (static) on BOTH trees** — the A/B posture is therefore
identical, and Layer B (the `--real` resolver + the ari terminology pins) is **not reached on either
side** (see §7, item 2).

### 5.2 Unit slice — merged 5F/339P vs base 5F/330P, **identical fail set AND identical signatures**

| # | node id | tip | base |
|---|---|---|---|
| 1 | `tests/test_council_tools.py::TestConveneCouncil::test_convene_council_happy_path` | FAIL | FAIL |
| 2 | `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_happy_path` | FAIL | FAIL |
| 3 | `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_optional_models_and_max` | FAIL | FAIL |
| 4 | `tests/test_snapshot_behavior_spot.py::TestR14InternalSearchContract::test_internal_search_warm_top_match_started_warm` | FAIL | FAIL |
| 5 | `tests/unit/tools/test_version_tag_tool_resolution.py::TestClosureLevelConveneCouncilUsesVersionedMeta::test_v2_governor_team_members_authorize_convene_council` | FAIL | FAIL |

Counts: merged **5 failed / 339 passed** (base 330 + the 9 new tests); base **5 failed / 330 passed**.

**Failure SEMANTICS are identical at both legs** — re-run of the 5 nodes with `--tb=line`:

| leg | tip | base | signature |
|---|---|---|---|
| 1 | `test_council_tools.py:237` | `test_council_tools.py:232` | `AssertionError: expected call not found.` |
| 2 | `test_council_tools.py:715` | `test_council_tools.py:710` | `AssertionError: expected call not found.` |
| 3 | `test_council_tools.py:908` | `test_council_tools.py:903` | `AssertionError: expected call not found.` |
| 4 | `test_snapshot_behavior_spot.py:587` | `test_snapshot_behavior_spot.py:582` | same `assert '[snapshot] started: warm …' in '…'` message |
| 5 | `test_version_tag_tool_resolution.py:1371` | `test_version_tag_tool_resolution.py:1361` | `AssertionError: expected call not found.` |

**Only the LINE NUMBERS shift** (this change added lines to those test files). The failure text is
byte-identical → the reds are the pre-existing stale `dispatch_intent`-kwarg expectations, NOT
caused by this change and NOT fixed here. **Counted as pre-existing, not as new reds.**

### 5.3 Flake probe — the wave-A reviewer's flagged dict-read-outside-the-lock flake: **NOT REPRODUCIBLE**

`tests/unit/services/test_sonic_preflight_cache_thread_safety.py`, run **6 consecutive times**:

```
run 1: 4 passed in 1.05s     run 2: 4 passed in 1.00s     run 3: 4 passed in 1.09s
run 4: 4 passed in 1.02s     run 5: 4 passed in 1.05s     run 6: 4 passed in 1.02s
```

**6/6 GREEN, 0 flakes.** The wave-A revision (every cache read taken UNDER the matching lock) holds.

---

## 6. What I could NOT verify (explicit)

1. **No LIVE daemon spawn.** The 6.1–21.3 s production figure is the commission's measurement, not
   re-measured here; every pack is hermetic (fake provider, socket tripwire, no DB, no daemon boot).
   The LIVE provider's latency profile is NOT measured.
2. **`sonic_agent_defs_unit_test` Layer B was never reached** — the pack exits 1 at Layer A (static)
   on BOTH the tip and the base, so the `--real` resolver and the ari terminology pins were **not
   exercised on either side**. The A/B is exact, but Layer B is unverified on both trees.
3. **The sync spawn on a worker thread is proven by build-time audit + AST, not by executing every
   branch in a worker thread.** No branch-by-branch execution of `spawn_instance` on a worker.
4. **Cancellation asymmetry** (cancelling the awaiting coroutine mid-hop cannot cancel the worker
   thread; the spawn completes) — **untested**.
5. **Room-lock hold time across the hop** (`async with room_lock:` at `tools/instance.py:3844`
   held for the full spawn wall time) — **untested**.
6. **`_CATALOG_LOCK` ≤5 s waiter bound** — reasoned, not timed against a real slow fetch.
7. **Default-executor occupancy / saturation** — a burst of sonic spawns could queue other
   `asyncio.to_thread` users. Not exercised.
8. **`PromptCache`** (`daemon/loader.py:1458`) remains an unlocked plain dict reachable from
   executor threads — the "benign race" claim is **not** probed under load.
9. **`_ANNOUNCED_SKIPPED`** (`sonic_preflight.py:1103`) is a THIRD process-global mutable set OUTSIDE
   the two locks (known risk 2). Observed in source; the duplicate-warning race is **not** exercised.
10. **No e2e / PG-dependent tests; no daemon boot; no DB; no live-install contact; no network.**
11. **The wide suite beyond the 17-file slice was NOT re-run by me** — module A's chunked
    attribution (145-file chunk diff) was **not** independently re-derived.
12. **The OTL lane's own pack** (`maintenance_task_ledger_unit_test.sh`) was NOT run — not this
    commission's pin set.
13. **The env scrub means the packs prove the SHIPPED config defaults.** A deployment whose ambient
    env materially changes gate behaviour diverges from what the packs prove.
14. **The two landed tester instruments carry no internal counter-mutation matrix** — their
    discriminating power rests on their sensitivity arms (KS3 / the base census leg), which I did
    re-run and which did discriminate.
15. `lane-disk-sweep` v1.6.0 not landed; the OTL residuals `92b78757` / `a6a4f861` not landed —
    out of scope, not verified either way.

---

## 7. Fences honoured

- **No commits, no pushes, no tags, no staging, no merges, no code edits** anywhere.
- The tree under test `/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r2` is **UNCHANGED**:
  `HEAD` still `549ce117939f8f1a27cf598016727b6e76c9ef75`, `git status --porcelain` **EMPTY** at
  the end. (The `.pytest-scratch/` directory there is **gitignored** and predates this wave — it
  was created at 10:23/12:50 UTC, this wave started at 13:56 UTC — it is the developer's residue and
  was left intact.)
- **The preserve worktree `/home/nea/ensemble-src-wt-sonic-preflight-verify` was NOT touched**
  (HEAD `c8a40b093153…`, `git status` EMPTY). The preserved instrument was copied **byte-exact**
  (14193 B / 4688 B; git blob ids `0236b369…` / `c86e1a56…` — identical to the pin branch) into my
  OWN scratch tree and NOT modified.
- The developer's trees (`…-f1-bridge`, `…-f1-cachelocks`, `…-f1-offloop`, `…-f1-timingpack`) and
  the three detached pre-fix trees were **read only** — verified clean before AND after
  (`git status --porcelain` EMPTY on all). (`…-f1-bridge` carries the wave-A tester's 2 UNTRACKED
  artifacts — known handoff risk 15, not mine.)
- **My own scratch worktrees only** (both created by me, both detached, both at the declared shas):
  `/home/nea/ensemble-src-wt-sonic-tester-preflight-f1-r2` @ `549ce1179` (the instrument copy + my
  census) and `/home/nea/ensemble-src-wt-sonic-tester-preflight-f1-base917` @ `917c0bd52` (the base
  leg). `uv run` was pinned to `UV_NO_SYNC=1 UV_PROJECT_ENVIRONMENT=/home/nea/ensemble-src/.venv` so
  **no `.venv` was ever created inside a tree** and the canonical venv was not mutated.
- Every pytest run used `ENSEMBLE_PYTEST_SCRATCH_ROOT` → `/tmp` and `-p no:cacheprovider`, so no
  scratch residue landed in any tree.

---

## 8. VERDICT

**TEST: PASS** — the frame `917c0bd520a6c880df36acf9b15cca76a8074b07..549ce117939f8f1a27cf598016727b6e76c9ef75`
(`sonic/preflight-f1-bridge-r2`) satisfies requirements **(a)** refusal ordering, **(b)** the timing
pin with its negative controls, and **(c)** unchanged kill-switch semantics.

**ZERO VACUOUS across every pack run.** The only reds in the frame are **pre-existing and
base-identical** ({A3, A9} and the 5 unit-slice nodes, with byte-identical failure semantics at
`917c0bd52`) and are **attributed, not counted against this change**.

*Measured numbers are reported as measured, not copied from the handoff — the post-fix residual
(0.006–0.029 s) and the pre-fix blocks (6.875–7.248 s) differ from the developer's quoted figures
by host noise; the CLAIMS (each > 1.0 s, residual ≪ 1.0 s) are confirmed.*
