# Sonic pre-flight F1-bridge — FRESH TESTER RESULTS

> **NAMING.** The "F1-bridge" in this record is the **preflight-gate F1** — the sonic pre-flight gate's SYNC network I/O on the event loop (6.1–21.3 s per sonic spawn). It is NOT the otl-r2 F1 (argv0 matching / explicit selectors — **CLOSED** in v0.32.33/.34).

**TEST: PASS**

- Commission: `sonic-preflight-f1-bridge` (the F1 bridge: the sonic pre-flight gate did SYNC NETWORK I/O ON THE EVENT LOOP — 6.1–21.3 s per sonic spawn).
- Tester: fresh sonic-tester (this wave), independent of the developer's lane.
- Tree under test: `/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge` @ `8886486be3a6d73eebad6d756f1849ce77ba213e` (clean; merge tip `7d4894b2b` + HANDOFF refresh).
- Commission base `b47351d9f844d21b48eefe5bf0da1bbd89be16d3` · absorbed base `6cd769948ce443f4868eda6fa21127c3e3cd01c0`.
- Date: 2026-12-06. Env: canonical venv `/home/nea/ensemble-src/.venv/bin/python`, `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned, per-variable `POSTGRES_*` scrub (never the glob form). HERMETIC: no daemon boot, no DB, no live-install contact, no promote/flip/stage, no live-provider contact.

## 1. Pack results — GREEN legs / RED counter-mutations / VACUOUS

| # | Pack | GREEN legs | RED counter-mutations | VACUOUS | Exit |
|---|---|---|---|---|---|
| 1 | `sonic_preflight_hook_behaviour` (PRESERVED instrument, UNMODIFIED, branch `sonic/preflight-hook-instrument` @ `c8a40b09`) | 2/2 arms (negative + positive control) | 1/1 (M1: hook moved AFTER `_build_llm_config`) | **0** | 0 PASS |
| 2 | `sonic_preflight_loop_blocking` (NEW timing pin) | 7/7 (T0–T6) | 8/8 (T0–T6 in-process + M1 source-clone) | **0** | 0 PASS |
| 3 | `sonic_model_preflight_unit_test` | 20/20 | 20/20 (L1–L19 + H1) | **0** | 0 PASS |
| 4 | `sonic_preflight_mutation_proof` | 17/17 | 17/17 (P1…P14 + P1b/P2b/P6b) | **0** | 0 PASS |
| 5 | `sonic_agent_defs_unit_test` (merged) | 25 PASS legs | — | — | **1 — pre-existing {A3, A9} only** |
| 6 | `sonic_agent_defs_unit_test` (base `6cd769948c`) | 25 PASS legs | — | — | 1 — pre-existing {A3, A9}, byte-identical |
| 7 | unit slice (17 files, merged) | 339 passed | — | — | 1 — 5 pre-existing failures |
| 8 | unit slice (15 pre-existing files, base `6cd769948c`) | 330 passed | — | — | 1 — the SAME 5 failures |
| 9 | kill-switch behavioural proof (tester's own instrument) | 4/4 scenarios (KS1–KS4) + 6/6 base A/B checks | — | **0** | 0 PASS |
| 10 | route AST census (tester's own instrument, line-number-free) | 6/6 rules | — | — | 0 PASS |

**VACUOUS COUNT: 0** across every pack run (a mutated run that still passed would have failed the pack loudly; none did).

## 2. Measured pre-fix vs post-fix loop block

| Measurement | Tree | Value | Bound |
|---|---|---|---|
| Pre-fix block — old base `b47351d9f` (negctl) | detached worktree | **6.949 s** | > 1.0 s ✔ (exit 1, "no off-loop route") |
| Pre-fix block — absorbed base `6cd769948c` (negctl) | detached worktree | **6.994 s** | > 1.0 s ✔ (exit 1, "no off-loop route") |
| Pre-fix pattern ON the merged tree (T0, direct on-loop call) | merged tip | **6.962 s** | > 1.0 s ✔ |
| Post-fix max loop gap during a sonic spawn (T1) | merged tip | **0.006 s** | ≤ 1.0 s ✔ (probe thread ≠ loop thread, `to_thread` calls = 1) |

Improvement ≈ **1160×** (6.96 s → 0.006 s). The 1.0 s bound sits **≈167× above the measured residual** (1.0 s ÷ 0.006 s) — but the wave-B tester's four samples on this shared host measured **0.006–0.029 s**, so the honest WORST-CASE headroom is **≈34×** (1.0 s ÷ 0.029 s), still a decisive margin — and **~7× below** the measured pre-fix block. The **1160×** is the defect→residual IMPROVEMENT factor (6.96 s ÷ 0.006 s), NOT the bound's headroom. Probe call count per spawn = 4 (the 4-member group probe); on the pre-fix trees the probe ran **on the loop thread** (`probe_thread == loop_thread`).

## 3. Requirement proofs

- **(a) Refusal ordering — sensitivity PROVEN, not assumed.** The preserved instrument's negative arm: `verdict=refused exception=SonicPreflightError`, hook line 2284 executed, `_build_llm_config` **not** reached, row-write line 5990 **not** executed. Sensitivity: the instrument's POSITIVE CONTROL arm reaches `_build_llm_config` (line 2294) on a healthy provider, so a negative is meaningful; and M1 (hook moved after `_build_llm_config`) turns the pack **RED** — the instrument has teeth. Source anchors on the merged tip: hook 2284 < build 2294 < row write 5990.
- **(b) Negative controls.** Both pre-fix trees FAIL the timing pin (exit 1) with blocks of 6.949 s / 6.994 s — far above the 1.0 s bound.
- **(c) Kill-switch — behavioural, not grep.** With `sonic_preflight.enabled: false` and a sonic agent, the merged tree's facade route shows **0 probe calls, 0 executor hops, spawn body ON the loop thread, kwargs forwarded intact (all 11 facade params)**, and the spawn proceeds into `_build_llm_config` with **no row write** — identical to BOTH base trees on every semantic field (probe 0 / hop 0 / body-on-loop / same outcome / same abort point). **Sensitivity arm:** with the gate ENABLED the same harness observes 4 probe calls, 1 `to_thread` hop and the spawn body **off** the loop thread — so the zeros above are discriminating, not vacuous. Non-sonic agent: 0 probe, 0 hop, body on loop (hot path untouched).

## 4. Route claim — independently re-derived (tester's own AST census, line-number-free)

- The ONLY `.spawn_instance(...)` call inside any `async def` in `daemon/` is the facade's own no-hop branch (`daemon/manager.py:12403`).
- **8** `spawn_instance_async` call sites, **all awaited**: `manager.py:12563`, `tools/instance.py:3848/3857/4349/4558/4770`, `routers/mappings.py:119`, `sources/adapters/slack/thread_manager.py:222`. (The leader's recon figure of 5 is refuted; the handoff's re-derivation to 8 is confirmed.)
- Repo-wide scan (excluding `tests/`): no other live async `.spawn_instance(` call site — the only other hit is a preserved historical receipt artifact under `.agents/tester/RESULTS/2026-11-01-.../original.manager.py`, not live code.
- Exactly ONE facade definition; it calls `asyncio.to_thread`, consults both config-only predicates, and does **not** catch `SonicPreflightError` (the refusal propagates).

## 5. Pre-existing reds — attributed, NOT counted against this change

- `sonic_agent_defs_unit_test`: exit 1 with **exactly {A3, A9}** on the merged tree; the FAIL set is **byte-identical (same sha256 `562bc797…`)** at the required base `6cd769948c`. At the older base `b47351d9f` the same two legs fail, with A9's file list differing by ONE file (`agents/maintenancer/one-time-tasks.yaml`) that arrived with the absorbed OTL base move — not with this commission.
- Unit slice: merged **5 failed / 339 passed**; base `6cd769948c` **5 failed / 330 passed**; the FAIL sets are **identical**:
  1. `tests/test_council_tools.py::TestConveneCouncil::test_convene_council_happy_path`
  2. `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_happy_path`
  3. `tests/test_council_tools.py::TestConveneCouncilWithSkill::test_convene_council_with_skill_optional_models_and_max`
  4. `tests/test_snapshot_behavior_spot.py::TestR14InternalSearchContract::test_internal_search_warm_top_match_started_warm`
  5. `tests/unit/tools/test_version_tag_tool_resolution.py::TestClosureLevelConveneCouncilUsesVersionedMeta::test_v2_governor_team_members_authorize_convene_council`
  Root cause (observed): stale `dispatch_intent`-kwarg expectations in these pre-existing tests (`Expected: spawn_instance(... version_tag=None)` vs `Actual: ... dispatch_intent={...}`) — a production-side change from an earlier lane, identical at both bases. NOT caused by this commission; NOT fixed here.
- The 9 new tests (2 NEW files: `tests/unit/test_spawn_instance_async_facade.py` = 5, `tests/unit/services/test_sonic_preflight_cache_thread_safety.py` = 4) all pass; the thread-safety file carries its own teeth arm (`test_negative_control_burst_without_locks_breaks_dedupe` — with no-op locks the burst MUST fetch more than once).

## 6. What I could NOT verify (explicit)

1. **No LIVE daemon spawn.** The 6.1–21.3 s production figure is the commission's measurement, not re-measured here; all packs are hermetic (fake provider, socket tripwire, no DB). The LIVE provider's latency profile is NOT measured.
2. **The sync spawn on a worker thread is proven by BUILD-TIME audit, not by executing every branch.** The pack's T5/T6 source legs + the AST census are the guard; no branch-by-branch execution in a worker thread.
3. **Cancellation asymmetry and room-lock hold time are untested** (known risks 2 and 3): cancelling the awaiting coroutine mid-hop cannot cancel the worker thread; a slow sonic spawn holds the room lock for its full wall time.
4. **`_CATALOG_LOCK` ≤5 s waiter bound is reasoned, not timed** against a real slow fetch (known risk 4) — a `fetch_catalog` that blocks indefinitely would block lock holders.
5. **No e2e / PG-dependent tests run**; the wide suite beyond the 17-file slice was not re-run by me (module A's chunked attribution was not independently re-derived).
6. **The OTL lane's own pack** (`test/packs/maintenance_task_ledger_unit_test.sh`) was NOT run — it is not this commission's pin set.
7. **`PromptCache`** (`daemon/loader.py:1458`) remains an unlocked plain dict reachable from executor threads — benign race, documented, NOT fixed by this change (I did not attempt to prove the benign-race claim under load).
8. **Line-number pins remain load-bearing** (harness risk 5): the pack's T5 pins 8 line numbers; my census re-derives the route without them, but a future re-merge that shifts `manager.py` / the slack thread manager will move the pack's pins.
9. **`store_failure_cache` no longer delegates through `store_cached_outcome`** (both call `_store_entry_unlocked`) — a call-graph change; no current pin asserts the old graph, but a future one would break.

## 7. Fences honoured

No commits, pushes, tags, staging, merges or code edits in the merged worktree; HEAD still `8886486be3a6d73eebad6d756f1849ce77ba213e`; `git status --porcelain` EMPTY at the end (the pytest-scratch sessions and `__pycache__` dirs my runs created were removed — the developer's own 07:59/08:42 scratch sessions left intact). All scratch worktrees were my own detached trees under `/tmp` (`f1t-merged-tip`, `f1t-oldbase`, `f1t-newbase`), removed after the run. The preserve worktree `/home/nea/ensemble-src-wt-sonic-preflight-verify` was NOT touched. The preserved instrument was copied byte-exact (14193 B / 4688 B; blobs `0236b369…` / `c86e1a56…`) into a scratch tree and NOT modified.
