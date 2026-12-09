# SONIC WAVE-C — FINAL SETTLING TEST WAVE — commission `sonic-preflight-f1-bridge`

**TEST: PASS** — FRAME: tree `/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3`, branch
`sonic/preflight-f1-bridge-r3` @ **`8cfe78b90f16aed78e782c640be156419e348fb1`**,
DIFF RANGE `7f2aaf960c41d6cd0fc3c9a05d8340c78f29c759..8cfe78b90f16aed78e782c640be156419e348fb1`
(32 files, +3088/−72 — re-measured, matches the dispatch).

The F1 under test is the **preflight-gate** event-loop stall (sonic spawn's SYNC gate I/O on the
event loop). It is NOT the otl-r2 F1 (argv0/selectors — CLOSED in v0.32.33/.34).

**VERDICT BASIS:** 6 dispatch steps, every one green; **ZERO VACUOUS counter-mutations across
every pack that has a counter-mutation matrix (47/47 RED)**. The only reds observed are the two
BY-DESIGN kinds: (a) the 4 PRE-FIX negative controls (the pre-fix code must fail the pin), and
(b) the PRE-EXISTING `sonic_agent_defs_unit_test` `{A3, A9}` red — proven BASE-IDENTICAL, hence
not branch-attributable. The 17-file unit slice carries the SAME 5 node ids at the base
(5 failed / 330 passed at base vs 5 failed / 339 passed on the frame).

---

## 1. FRAME INTEGRITY (verified before anything ran)

| Item | Claimed | Measured | ✓ |
|---|---|---|---|
| Tree HEAD | `8cfe78b90f16aed78e782c640be156419e348fb1` | same, branch `sonic/preflight-f1-bridge-r3`, **porcelain 0** (clean) | ✓ |
| Diff range | 32 files, +3088/−72 | `32 files changed, 3088 insertions(+), 72 deletions(-)` | ✓ |
| HANDOFF-v2 | 93-line file at the dispatch path | read; its "How to verify" was the recipe index | ✓ |
| Regression pin branch | `sonic/preflight-hook-instrument` @ `c8a40b093` | branch resolves to `c8a40b093153e5cb98f545a349b216c858f82661` | ✓ |
| Pin file sizes | 14193 B / 4688 B | **14193 / 4688** — exact; blob ids `0236b369…` / `c86e1a56…` == the branch's blobs (byte-identical, UNMODIFIED) | ✓ |

No size mismatch → no STOP condition.

## 2. PER-PACK RESULTS (GREEN legs / RED counter-mutations / VACUOUS)

| # | Pack / instrument | GREEN | RED counter-mutations | VACUOUS | Exit |
|---|---|---|---|---|---|
| W1 | `sonic_preflight_hook_behaviour` (PRESERVED instrument, pin branch blob → scratch tree `/tmp/sonic-wavec-instr`) | base run **PASS** | **1/1** (M1) | **0** | **0** |
| W2 | `sonic_preflight_loop_blocking` (TIMING PIN, r3 tree) | **7/7** (T0–T6) | **9/9** | **0** | **0** |
| W3 | timing driver vs **4 PRE-FIX bases** (NEGATIVE CONTROL) | — (must RED) | **4/4** | 0 | 1 each (expected) |
| W4 | `sonic_preflight_f1t_killswitch_behaviour` on the FIXED tree | **10/10** (KS1 6 · KS3 3 · KS4 1) | n/a | 0 | **0** |
| W4b | same on pre-fix bases `7f2aaf960c` / `b47351d9f` (KS2 A/B) | **6/6** each | n/a | 0 | **0** |
| W5 | `sonic_preflight_f1t_route_census` (REGISTERED) on the FIXED tree | **6/6 rules, 0 failures** | n/a | 0 | **0** |
| W5b | same on **4 PRE-FIX bases** | — (must RED) | **4/4** — `RESULT: FAIL (13 failure(s))` | 0 | 1 each (expected) |
| W6 | `waveb_independent_route_census` (evidence-only instrument) | **3/3 rules** on the fixed tree | **2/2** pre-fix bases RED | 0 | 0 / 1 |
| W7 | `sonic_model_preflight_unit_test.sh` | **20/20 legs** | **20/20** | **0** | **0** |
| W8 | `sonic_preflight_mutation_proof.sh` | **17/17 legs** | **17/17** | **0** | **0** |
| W9 | `sonic_agent_defs_unit_test.sh` | — | — | — | **1** with EXACTLY `{A3, A9}` — **PRE-EXISTING** |
| W10 | unit: `test_sonic_preflight_cache_thread_safety.py` ×3 (flake probe) | **4/4 × 3 runs** | n/a | 0 | **0** ×3 |
| W11 | unit: the two census pin tests | **30/30** | n/a | 0 | **0** |
| W12 | unit: the 17-file slice (frame) | **339 passed** | n/a | 0 | 1 (5 pre-existing) |
| W13 | unit: the same slice at base `7f2aaf960c` (15 files — 2 are new in this branch) | **330 passed** | n/a | 0 | 1 (**SAME 5 node ids**) |

**ZERO VACUOUS is satisfied for every pack that carries a counter-mutation matrix (47/47 RED).**

## 3. REQUIREMENT (a) — THE HOOK REFUSES BEFORE THE BUILD AND BEFORE THE ROW WRITE

`sonic_preflight_hook_behaviour` (pin-branch blob, byte-exact) in a scratch copy of the frame tree:

* NEGATIVE arm: `verdict=refused exception=SonicPreflightError`; **hook line 2284 executed=True**,
  **`_build_llm_config` reached=False**, **row-write line 5990 executed=False**.
* POSITIVE CONTROL arm: `verdict=reached-build` / `_build_llm_config reached=True` — the
  instrument can SEE the reachable state, so the negative is not vacuous.
* Source order asserted: `hook(2284) < build(2294) < row_write(5990) -> True`.
* Network tripwire hits: **0**.
* **M1** (hook moved AFTER `_build_llm_config`) → **RED** (3 explicit FAIL lines) → **1/1 RED, 0 VACUOUS**.

## 4. REQUIREMENT (b) — THE TIMING PIN

`timeout 900 bash test/packs/sonic_preflight_loop_blocking.sh` (from the frame tree root) → **exit 0**.

* **T0** (negative control / pre-fix pattern): `gap_slow=6.008 s  gap_fast=0.007 s  delta=6.001 s`
  (bound 1.0 s) → PASS.
* **T1** (the pin): `max_loop_gap_s=0.006` — **probe thread ≠ loop thread**, `to_thread_calls=1` → PASS.
* **T2** kill-switch: `to_thread_calls=0 probe_calls=0` → PASS. **T3** hot path: `0 / 0` → PASS.
* **T4** refusal ordering through the facade: `raised=SonicPreflightError build_reached=False
  db_reached=False`, probe on a NON-loop thread → PASS.
* **T5** source route (AST): **8 `spawn_instance_async` calls, 8 awaited**, 0 failures; anchors
  `manager.py:12563`, `instance.py:3848/3857/4349/4558/4770`, `mappings.py:119`,
  `slack/thread_manager.py:222` → PASS.
* **T6** facade shape + gate-order anchors → PASS.
* Counter-mutation matrix: **9/9 RED** — T0, T1, T2, T3, T4, T5, T6 in-process **+ M1** (source
  clone: the facade stops off-loading to the executor) **+ M5-drop-await** (source clone: the
  slack site stops awaiting) → **0 VACUOUS**, `mutations exercised: 9`, `RESULT: PASS`.

**F3 (the hermeticity fix) CONFIRMED — twice:**
1. *By source*: `test/packs/sonic_preflight_loop_blocking.sh:56` `unset ENSEMBLE_CONFIG`
   (per-variable, never the glob form) + `:82 cd "$PROJECT_DIR"`; the driver repeats the scrub
   in-process (`GATE_ENV_VARS` pop of `ENSEMBLE_CONFIG`) and `os.chdir(ROOT)`.
2. *Empirically*: I re-ran the driver with a **deliberately foreign** `ENSEMBLE_CONFIG`
   (`/tmp/wavec_foreign_config.yaml`: `sonic_preflight.enabled=false`, a nonsense model list)
   left in the environment. The run still resolved the TREE UNDER TEST's config → `RESULT: PASS`,
   T0 delta 6.001 s, **T1 residual 0.006 s**, `to_thread_calls=1`. A foreign config did not
   redirect the load and did not disable the gate.

## 5. REQUIREMENT (c) — KILL-SWITCH SEMANTICS UNCHANGED (REGISTERED PACK)

`f1t_killswitch_behaviour` on the frame tree → **10/10 checks PASS, exit 0**:
* **KS1** (enabled=false, sonic agent, via the FACADE): `to_thread_calls=0`, `probe_calls=0`,
  **spawn body ON the loop thread**, kwargs forwarded intact, same abort point as base (6 checks).
* **KS3** (SENSITIVITY — enabled=true, sonic agent): `to_thread_calls=1`, `probe_calls=4`,
  **body OFF the loop thread** (3 checks) → the negative in KS1 is meaningful, not vacuous.
* **KS4** (hot path — enabled=true, NON-sonic agent): `to_thread_calls=0`, `probe_calls=0`,
  body on the loop (1 check).
* **KS2 A/B target**: the SAME pack on the pre-fix bases `7f2aaf960c` and `b47351d9f` → **6/6 PASS,
  exit 0** → the kill-switch semantics are IDENTICAL before and after the fix (requirement (c) met).

## 6. MEASURED PRE-FIX vs POST-FIX LOOP BLOCK

| Tree | Measured pre-fix block (me) | Developer claim | vs the 1.0 s bound | Result |
|---|---|---|---|---|
| `b47351d9f` (developer tree, HEAD verified) | **7.153 s** | 7.268 s | 7.15× over | exit 1, `RESULT: FAIL — no off-loop route` |
| `6cd769948c` (developer tree, HEAD verified) | **7.342 s** | 7.302 s | 7.34× over | exit 1, same |
| `917c0bd52` (developer tree, HEAD verified) | **6.926 s** | 6.919 s | 6.93× over | exit 1, same |
| `7f2aaf960c` (MY OWN scratch worktree, byte-identical to the commit — 4 key files sha-verified MATCH) | **7.084 s** | 7.001 s | 7.08× over | exit 1, same |
| **FRAME `8cfe78b90f` (post-fix)** | **0.006 s** (T1 max loop gap) | 0.006 s | **167× under** the bound | **PASS** |

In every pre-fix run the probe thread == the loop thread (the defect itself); on the frame the
probe runs on a non-loop thread. My numbers sit within ±0.10 s of the developer's — measurement
noise, same order, same verdict. The pre-fix runs are the pack's OWN teeth: the pre-fix code
fails the pin exactly as it must.

## 7. THE REGISTERED CENSUS ON A PRE-FIX BASE (the wave-B census's TEETH)

`f1t_route_census` (the REGISTERED row) →
* FIXED tree: `RESULT: PASS (0 failure(s))`, exit 0.
* **PRE-FIX `7f2aaf960c`: `RESULT: FAIL (13 failure(s))`, exit 1** — exactly the developer's claim
  (8× R1 on-loop routes, 1× R3 "expected exactly ONE spawn_instance_async definition, found 0",
  4× R6 "awaits the facade 0x, expected Nx").
* The same 13-failure RED on `b47351d9f`, `6cd769948c`, `917c0bd52` (4/4).
The wave-B independent census (landed as EVIDENCE ONLY, no registry row) behaves the same:
PASS (3 rules) on the frame, RED on the pre-fix bases.

## 8. PRE-EXISTING REDS — PROVEN BASE-IDENTICAL (not branch-attributable)

* `sonic_agent_defs_unit_test.sh` → **exit 1 with EXACTLY `{A3, A9}`**:
  * static layer run DIRECTLY in the read-only frame tree → `FAIL A3` (allow/deny drift),
    `FAIL A9` (unexpected `agents/` edit) — the failing-check-id set is exactly `{A3, A9}`;
  * full pack in my scratch worktree at the frame tip → exit 1, `{A3, A9}`;
  * full pack in my scratch worktree at base `7f2aaf960c` → exit 1, `{A3, A9}`;
  * **the failing-check-id sets are IDENTICAL (diff empty)** → PRE-EXISTING.
  * The pack stops at `RESULT: FAIL (static)` → **Layer B (`uv run`, real-resolver + ari
    terminology pins) was never executed**; no `.venv` was created in either scratch tree.
* The 17-file unit slice: frame **5 failed / 339 passed**; base `7f2aaf960c` (15 of the 17 files —
  `test_sonic_preflight_cache_thread_safety.py` and `test_spawn_instance_async_facade.py` are new
  in this branch) **5 failed / 330 passed**; **the 5 failing node ids are IDENTICAL**:
  1. `tests/test_council_tools.py::TestConveneCouncil::test_convene_council_happy_path`
  2. `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_happy_path`
  3. `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_optional_models_and_max`
  4. `tests/test_snapshot_behavior_spot.py::TestR14InternalSearchContract::test_internal_search_warm_top_match_started_warm`
  5. `tests/unit/tools/test_version_tag_tool_resolution.py::TestClosureLevelConveneCouncilUsesVersionedMeta::test_v2_governor_team_members_authorize_convene_council`
  (4 governor/council-dispatch + 1 snapshot internal-search — the handoff's description, exactly.)
* Arithmetic closes: the two new files contribute **5 + 4 = 9** collected tests → 330 + 9 = 339.

## 9. FLAKE PROBE

`pytest -q tests/unit/services/test_sonic_preflight_cache_thread_safety.py` ×3 on the frame:
**4 passed in 1.07 s / 4 passed in 1.20 s / 4 passed in 1.01 s — 3/3 GREEN, exit 0, no flake.**

## 10. HYGIENE (nothing was mutated)

* Frame tree: HEAD `8cfe78b90f`, **porcelain 0** at the end of the run (the only additions are the
  UNTRACKED evidence files of this wave, listed below).
* The developer's trees: `…-basecheck` (b47351d9f), `…-basecheck-new` (6cd769948c),
  `…-basecheck-tip` (917c0bd52) → **porcelain 0** each; the wave-A tree `…-f1-bridge` (8886486be)
  → still exactly its 2 known pre-existing untracked artefacts (the wave-A results + artefacts dir),
  untouched by me; the PRESERVE tree `…-preflight-verify` (c8a40b093) → **porcelain 0**, never touched.
* Everything that mutates ran in MY OWN scratch: `/tmp/sonic-wavec-instr` (instrument),
  `/tmp/sonic-wavec-base-7f2aaf96` (git-archive base; 4 key files sha-verified byte-identical to
  commit `7f2aaf960c`), and two `git worktree add --detach` scratch worktrees of MINE
  (`…-sonic-wavec-r3` @ the frame tip, `…-sonic-wavec-base-7f2aaf96` @ the base).
* Hermeticity: canonical venv `/home/nea/ensemble-src/.venv/bin/python`, per-variable `POSTGRES_*`
  scrub (never the glob form), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned,
  `ENSEMBLE_SELF_ENV=dev`, `PYTHONDONTWRITEBYTECODE=1` (no new `__pycache__` — the 58 in the tree
  all predate this session at 14:59). **No daemon boot, no live install, no live provider, no DB.**
  Tripwire hits: 0 in the instrument.
* **NO commits, NO pushes, NO tags, NO staging, NO promote.** The only git writes are the two
  `git worktree add --detach` scratch registrations (additive, removable).

## 11. WHAT I COULD **NOT** VERIFY (explicit)

1. **NO LIVE DAEMON SPAWN.** Every pack is hermetic (fake provider + socket tripwire). The
   6.1–21.3 s live-block figure remains the commission's measurement, not mine.
2. **NO LIVE PROVIDER, NO DB, NO PostgreSQL.** Real provider responses and the public catalog are
   never exercised; the tripwire fired 0 times, i.e. nothing was proven about real egress.
3. **`tests/e2e` and every PG/DB-dependent suite were NOT RUN.**
4. **The OTL lane's pack was NOT run** (out of this commission's pin set).
5. **Worker-thread safety of the WHOLE sync spawn is proven by a BUILD-TIME source audit**
   (T5/T6 + the route census), not by executing every branch of `spawn_instance` in a worker thread.
6. **`PromptCache` (`daemon/loader.py:1458`)** stays an unlocked plain dict reachable from executor
   threads — a documented follow-up, NOT fixed, and NOT covered by any leg I ran.
7. **`_ANNOUNCED_SKIPPED`** (`daemon/services/sonic_preflight.py:1103`, check-then-add) is a THIRD
   process-global mutable set outside the two locks — a benign duplicate-warning race that **no
   pack leg covers**; I did not test it.
8. **Default-executor OCCUPANCY under a burst** and the **≤5 s `_CATALOG_LOCK` waiter bound** are
   reasoned, not load-timed. Neither was exercised under concurrency pressure here.
9. **Cancellation asymmetry** (cancelling the awaiting coroutine mid-hop cannot cancel the worker
   thread) and the **room lock held across the hop** were NOT exercised.
10. **`lane-disk-sweep` v1.6.0 is NOT LANDED** — the tree pins `1.2.0`; the promised 1.6.0 artifact
    is not fetchable, so the sweep's resume bar is **NOT met by this cut** (as the handoff states).
    I verified the giter reader-gate token at `:462` and the `1.2.0` pin in the tree, but I could
    NOT verify the 1.6.0 content.
11. **The residuals `92b78757` / `a6a4f861` are not landed and not fetchable** — I could not test
    their content at all (this cut neither waits on them nor cuts ahead of them).
12. **T5's "every awaited call needs an `ast.Await` parent" rule** would RED on a future
    legitimate `asyncio.create_task(spawn_instance_async(...))` — a pin review; that future shape
    does not exist today and was not tested.
13. **M5-drop-await's runtime semantics are never executed** (AST-level pin by design). I proved the
    mutation is RED; I did not prove the runtime would misbehave in a specific way.
14. **The env scrub proves the SHIPPED config defaults.** I proved the `ENSEMBLE_CONFIG` scrub
    specifically (foreign-config run); I did NOT exhaustively prove every gate knob inert under
    every possible ambient value.
15. **`sonic_preflight_hook_behaviour` has NO row in `.agents/tester/PACKS.md` in this tree.** It is
    the preserved regression pin on `sonic/preflight-hook-instrument`, which the dispatch forbids
    merging. I ran it from the pin branch's blob into a scratch tree. It is therefore **not
    gate-verifiable in this tree** — deliberately, and I added no registry row (that would require
    landing its files, which the dispatch forbids).
16. **The `A9` static leg is environment-sensitive in principle** (it judges the committed-delta ∪
    working-tree union under `agents/`). I proved base-identity at `7f2aaf960c` only — I did not
    re-prove it at `b47351d9f`/`6cd769948c`/`917c0bd52` for this leg.
17. **The agent_defs pack's Layer B** (real-resolver via `uv run` + the ari terminology pins) was
    **never executed** — the pack exits at the (pre-existing) static FAIL.
18. **The wave-A/wave-B verdicts were re-derived independently; I did not re-run their packs' full
    matrices beyond what is listed above** (the wave-B `waveb_independent_route_census` WAS run,
    on the frame and on 2 pre-fix bases).

## 12. OBSERVATIONS FOR THE CLOSE GATE (not verdict-bearing)

* **OBS-WC-1 (registry staleness).** The `sonic_preflight_loop_blocking` row in `.agents/tester/PACKS.md`
  still carries the **r2-era** negative-control numbers (6.939 / 7.186 / 7.262 s) and the cell
  "awaiting the wave-B independent sonic-tester verdict". My wave-C measurements on the r3 tip are
  7.153 / 7.342 / 6.926 / 7.084 s with the post-fix residual at 0.006 s. The row's verdict cell is
  historical evidence, not a stale claim — but a refresh would be honest housekeeping.
* **OBS-WC-2 (measured-vs-claim drift).** The developer's pre-fix numbers differ from mine by
  ≤ 0.10 s (measurement noise, same verdict). The developer's unit-slice numbers match EXACTLY
  (5/339 frame, 5/330 base, same 5 node ids).
* **OBS-WC-3.** The two registered tester-pack rows are stamped "2026-12-06 @
  `sonic/preflight-f1-bridge-r2`" — re-verified by me at the r3 tip `8cfe78b90f` (KS 10/10,
  census 0 failures / 13 on the pre-fix bases).

## 13. EVIDENCE LANDED (UNTRACKED, in the frame tree — the release step lands them)

* `…/.agents/tester/RESULTS/sonic-preflight-f1-bridge-wavec-results.md` (this file)
* `…/.agents/tester/RESULTS/sonic-preflight-f1-bridge-wavec/instruments/` — the 5 runner scripts I
  authored (negative controls · registered packs · agent-defs pre-existing-red proof · unit slice
  + flake probe · provenance + F3 proof)
* `…/.agents/tester/RESULTS/sonic-preflight-f1-bridge-wavec/logs/` — every raw pack log
  (timing pin base + 9 mutation logs, hook-behaviour log, model-preflight log, mutation-proof log,
  per-base negative-control logs, per-run registered-pack logs, agent-defs logs, unit logs,
  provenance/F3 log, wave-B census logs)

Nothing in this wave is committed, pushed, tagged, staged or promoted.
