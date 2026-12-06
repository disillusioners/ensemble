# HANDOFF — sonic pre-flight **preflight-gate F1** bridge (event-loop stall)

Commission: `sonic-preflight-f1-bridge`. The F1 named here is the **preflight-gate** event-loop stall: the sonic pre-flight gate's SYNC network I/O on the event loop (6.1–21.3 s blocked per sonic spawn). It is **NOT** the otl-r2 F1 (argv0 matching / explicit selectors / PPID tree-root collapse — **CLOSED**, shipped in v0.32.33/.34). No bare "F1" is used for either event.
Branches: wave A's `sonic/preflight-f1-bridge` (preserved; only the wave-B tester's untracked copies were removed from its tree after they were landed here), wave B's `sonic/preflight-f1-bridge-r2`, and this refreshed cut `sonic/preflight-f1-bridge-r3`.
Base chain (each absorbed with `merge --no-ff`): commission base `b47351d9f844d21b48eefe5bf0da1bbd89be16d3` → `6cd769948c` (one-time-task ledger) → `298441dcc` (detector body + wrapper) → `917c0bd52` (detector + giter reader gate) → **`7f2aaf960c41d6cd0fc3c9a05d8340c78f29c759`** (disk-sweep-followups) — the CURRENT `origin/latest`, re-read against the **REMOTE** (`git ls-remote origin refs/heads/latest` = `7f2aaf960c`, matching the local tracking ref at the time of the merge; no sibling-lane skew).
Tips: code tip `be4ae9fb9eb1b56a86f95eeae64246f2ea86ba03`; the branch tip INCLUDING this HANDOFF is whatever `git rev-parse sonic/preflight-f1-bridge-r3` names.
Lane delta vs the current latest `7f2aaf960c`: **32 files, +3088/−72**.
Merge receipts: slot 1 `sonic/preflight-f1-offloop` @ `5187870ad` → `33b204fb4`; slot 2 `sonic/preflight-f1-cachelocks` @ `5471391f` (rev `2770ff6f8`) → `e5ac9c076` + `838dc605d`; slot 3 `sonic/preflight-f1-timingpack` @ `317d8cb9` (revs `5c751d976`, `8459b9e8a`, `8ec06077e0`) → `cc1a83436` + `cf46611ff` + `c04f6e730` + `be4ae9fb9`; base absorbs `7d4894b2b`, `29bb4beac`, `9d2313c28`, `a72a135c1`; evidence landings `c66f4adb3` (wave-A) and `409b6295e` (wave-B); registry refresh `acc13eeaa`.
**NOT pushed / NOT tagged / NOT staged** — the release cycle is the leader's follow-up after the FINAL settling wave.

## Files touched across modules

Module A — `f1-offloop-route` (`sonic/preflight-f1-offloop` @ `5187870ad`):
- `daemon/manager.py` — `InstanceManager.spawn_instance_async` facade (:12336-12429), import (:143), `spawn_instance_with_mcp` route (:12563) + docstring
- `daemon/tools/instance.py` — 5 async call sites (:3848 INSIDE `async with room_lock:`, :3857, :4349, :4558, :4770)
- `daemon/routers/mappings.py` — :119 · `daemon/sources/adapters/slack/thread_manager.py` — :222
- `tests/` — 15 stub files + `tests/helpers/send_message_fixtures.py`; 2 census line-pins re-derived (`tests/unit/sources/test_mint_site_census.py`, `tests/unit/tools/test_instance_auto_join.py`)
- `tests/unit/test_spawn_instance_async_facade.py` (NEW)

Module B — `f1-cachelocks` (`sonic/preflight-f1-cachelocks` @ `5471391f` → rev `2770ff6f8`):
- `daemon/services/sonic_preflight.py` — `_FAILURE_CACHE_LOCK` / `_CATALOG_LOCK` (plain `threading.Lock`s, never held together); `_catalog_drift_check`'s whole check→fetch→store under `_CATALOG_LOCK`; the four failure-cache functions locked; shared `_store_entry_unlocked`; concurrency contract in the docstrings. Dict names, `__all__` and the injectable seams unchanged.
- `tests/unit/services/test_sonic_preflight_cache_thread_safety.py` (NEW; **revision**: every cache read under the matching lock — the old unguarded read could false-red / raise "dictionary changed size during iteration"; the emptiness claim moved to a deterministic post-storm point; the no-op control asserts `fetch_count > 1` while the locked side stays `== 1`).

Module C — `f1-loop-timing-pack` (`sonic/preflight-f1-timingpack` @ `317d8cb9` → revs `5c751d976`, `8459b9e8a`, `8ec06077e0`):
- `test/packs/sonic_preflight_loop_blocking.py` (NEW) — legs T0–T6 + the counter-mutation matrix. **Rev 1**: T0 is delta-based (`gap_slow − gap_fast > 1.0 s`) after an unmeasured warmup spawn — its teeth no longer depend on the environment's on-loop baseline (the old "remove the sleep" mutation went VACUOUS once that baseline crossed the bound). **Rev 2**: T5's "is it awaited" is an AST parent check (`ast.Await`), + a new source mutation M5-drop-await (matrix 9). **Rev 3**: `ENSEMBLE_CONFIG` scrubbed per variable in the driver AND the wrapper (it is the one var that redirects `load_config()` off the tree under test; the scrub is load-bearing — the previous driver dies with `FileNotFoundError` under a foreign `ENSEMBLE_CONFIG`).
- `test/packs/sonic_preflight_loop_blocking.sh` (NEW) — per-variable scrub (never the glob form), `cd "$PROJECT_DIR"`, `ENSEMBLE_CONFIG` unset.
- `.agents/tester/PACKS.md` — this lane's timing-pin block + the two tester packs' block (ALL registrations kept; upstream's `sonic-disk-sweep-followups` block, the OTL and detector rows all intact).

Integration (this lane): the wave-A and wave-B testers' evidence, LANDED TRACKED — `sonic-preflight-f1-bridge-results.md` (wave-A), `sonic-preflight-f1-bridge-r2-waveb-results.md` (wave-B, sha256 `a6fa117b…a068`), `artifacts/f1t_killswitch_behaviour.py`, `artifacts/f1t_route_census.py`, `artifacts/waveb_independent_route_census.py` (sha256 `2f33d799…b2bc7c`) — plus this HANDOFF.
**NOT touched:** `daemon/services/instance_lifecycle.py` — zero diff; the gate stays INSIDE the sync `spawn_instance` at :2284, before `_build_llm_config` :2294 and before `session.add(new_instance)` :5990.

## What changed

THE FIX — an async facade `InstanceManager.spawn_instance_async` (`daemon/manager.py:12336-12429`) that chooses the THREAD, never the order:
- Predicate (mirrors the gate's Gate 0, `sonic_preflight.py:1229-1239`, config-only, no I/O): `resolved = get_registry().resolve_to_id(agent_id) or agent_id`; `engage = is_preflight_enabled(self.config) and is_preflight_agent(resolved, self.config)`.
- NOT engage (kill-switch `sonic_preflight.enabled: false`, or any non-sonic agent): `self.spawn_instance(...)` DIRECTLY on the loop — NO probe, NO executor hop.
- Engage (sonic agent, gate on): `await asyncio.to_thread(self.spawn_instance, ...)` — the whole sync spawn on the default executor; contextvars copied; `SonicPreflightError` propagates out of the await.
All **8** async call sites routed through it (the leader's recon said 5 — re-derived to 8). AST census on the merged tree: the ONLY `.spawn_instance` attribute-call left inside any `async def` in `daemon/` is the facade's own no-hop branch (`manager.py:12403`).
Refusal ordering preserved by construction. Concurrency: the gate's two process-global CACHES are lock-guarded, so two sonic spawns can run the gate in two threads.
BUNDLE (front-door coupling): this cut descends from `298441dcc` (detector body + wrapper TOGETHER), `917c0bd52` (= `298441dcc` + the giter READER GATE), `6cd769948c` (one-time-task ledger) and `7f2aaf960c` (disk-sweep-followups). Verified by SUBSTANCE, not labels: `agents/giter/skills-template/worktree-reclaim.md:462` still gates on the `measurement` token ("read `measurement` FIRST … proceed ONLY when `measurement == "ok"`"; an absent token or a degraded body = UNKNOWN-IN-FLIGHT, never "nothing in flight"); `agents/giter/skill-set.yaml` pins `worktree-reclaim` at **1.2.0**; upstream's re-pin of that file touched only a stale detector CITATION line, NOT the gate — the gate's line number is **still :462** at the new tip; both `scripts/maintenance/disk_inflight_detector.py` and `run_disk_inflight_detector.sh` are present.
LINE PINS RE-DERIVED AND PROVEN ON THE r3 TREE (upstream touched no `daemon/` file): `manager.py:12563`; `tools/instance.py:3848/3857/4349/4558/4770`; `routers/mappings.py:119`; `slack/thread_manager.py:222`; `instance_lifecycle.py:2284/2294/5990`; facade def `manager.py:12336` — every one unchanged from the r2 cut.
MEASURED on the final r3 tip: pre-fix block **7.268 s / 7.302 s / 6.919 s / 7.001 s** (against `b47351d9f` / `6cd769948c` / `917c0bd52` / `7f2aaf96c`) vs post-fix residual **0.006 s** (probe on a non-loop thread). Ratios, stated honestly: the improvement is ≈**1150–1160×** (6.9 s → 0.006 s); the **1.0 s bound** sits ≈**167× above the BEST observed residual** (1.0 ÷ 0.006 s) and ≈**34× above the WORST observed** (1.0 ÷ 0.029 s — the wave-B tester's four samples were 0.006/0.017/0.023/0.029 s), and ≈**7× below** the measured pre-fix block.

## What is UNTESTED

- The plan-open `explore()` **TIMED OUT after 300 s** (explorer `7b5c479f`; anomaly `885e59c5`) — no knowledge result; the ONE-call bound was honored (no retry).
- **No LIVE daemon spawn**: every pack is hermetic (fake provider, socket tripwire, no DB). The 6.1–21.3 s live figure is the commission's measurement.
- Worker-thread safety is proven by a BUILD-TIME audit (zero loop-bound calls across `spawn_instance` :1826-2616, `load_and_cache_prompt`, `create_instance_tools`, `_build_llm_config`, `build_instance_graph`, `_spawn_instance_db_sync`, `_broadcast_spawn_room_join`; `MainLoopBridge` uses a stored loop + `run_coroutine_threadsafe`) — not by executing every branch in a worker thread.
- `tests/e2e` and live-daemon/PG-dependent tests: **NOT RUN**. The OTL lane's own pack was NOT run (not this commission's pin set).
- The wave-A and wave-B verdicts were issued at `8886486be` and `549ce1179` respectively — the FINAL settling wave must re-issue against the r3 tip.
- **`lane-disk-sweep` v1.6.0 is NOT LANDED**: the remote tip pins it at **1.2.0** (`agents/maintenancer/skill-set.yaml`), the skill body's frontmatter says `version: 1.2.0`, and `git grep 1.6.0 -- agents` finds nothing; `2d66d40b` is not fetchable ("couldn't find remote ref"). **The sweep's resume bar (v1.6.0 in the promoted release) is NOT met by this cut** — stated plainly, not waited on.
- The residuals `92b78757` / `a6a4f861` are **not landed** (not fetchable, not in the fetched history): this cut neither waits on them nor cuts ahead of them.
- The T5 "every awaited call must have an `ast.Await` parent" rule would RED on a future legitimate `asyncio.create_task(spawn_instance_async(...))` (zero such sites today) — a pin review, not a weakening.
- The env scrub means the packs prove the **shipped config defaults**; a deployment whose ambient env materially changes gate behaviour diverges from what they prove.
- `PromptCache` (`daemon/loader.py:1458`) stays an unlocked plain dict reachable from executor threads for sonic spawns — benign race, documented follow-up, NOT fixed.
- The `_CATALOG_LOCK` ≤5 s waiter bound is reasoned, not timed against a real slow fetch; module B's call-graph change (`store_failure_cache` no longer delegates through `store_cached_outcome`) is behaviour-identical but a future pin asserting the old graph would break.
- The drop-await mutation's runtime semantics are never executed (AST-level pin by design).

## Known risks

1. **Corrected ratios (wave-A MINOR 3 / wave-B F2):** the 1160× is the defect→residual IMPROVEMENT factor, NOT the bound's headroom — the bound's headroom is ≈167× at the best observed residual and ≈34× at the worst. The correction reached the HANDOFF **and** the landed wave-A record; the wave-B record already stated the honest ≈34×.
2. **Cache scope (wave-A OBS 5):** "the process-global caches are lock-guarded" is OVERBROAD — `_ANNOUNCED_SKIPPED` (`daemon/services/sonic_preflight.py:1103`, check-then-add at :679-682) is a THIRD process-global mutable set OUTSIDE the two locks: a benign duplicate-warning race, not a verdict input.
3. **Default-executor OCCUPANCY (wave-A OBS 6):** a sonic spawn holds a default-executor thread for the WHOLE sync spawn — up to the gate's **30 s** deadline (`config.yaml:676`) — and the pool holds `min(32, cpu+4)` workers; a burst could queue other `to_thread` users (the daemon's own DB bridges). Strictly better than blocking the loop, but recorded.
4. Sonic-agent spawns run the ENTIRE sync spawn on the executor; non-sonic spawns are unchanged. Future code in the sync spawn that needs the loop thread would fail only for sonic spawns — T5/T6 + the audit table are the guard.
5. Cancellation asymmetry: cancelling the awaiting coroutine mid-hop cannot cancel the worker thread — the spawn completes; the caller may not see the result.
6. The room lock (`async with room_lock:` at `tools/instance.py:3844`) is held across the hop; the worker never takes an asyncio lock (no deadlock), but a slow sonic spawn holds the room lock for its full wall time.
7. `_CATALOG_LOCK` is held across the catalog fetch (≤5 s): a concurrent drift check waits up to one fetch timeout, then hits the fresh cache.
8. **Line-number pins remain load-bearing** (they held across all FOUR absorptions, but a future latest touching `manager.py` or the slack thread manager shifts them — re-derive in the same commit). The testers' line-number-free route census is the durable alternative.
9. 5 PRE-EXISTING failures in the touched slice (governor `dispatch_intent` asserts ×4; snapshot internal-search ×1) — IDENTICAL fail sets at `b47351d9f`, `6cd769948c`, `917c0bd52`, `7f2aaf96c` and on the r3 tip (5 failed / 339 passed = base's 330 + the 9 new tests). **No red is branch-attributable to us.**
10. `sonic_agent_defs_unit_test` exits 1 at static with EXACTLY the pre-existing `{A3, A9}` on every tree measured.
11. Stub risk: a whole-manager plain `MagicMock` (not autospec) driving a routed call site would TypeError on the un-awaitable auto-attribute.
12. `.agents/tester/PACKS.md` is a contended registry: the `7f2aaf96c` merge produced EXACTLY ONE conflict (both sides prepend at the TOP) — resolved by keeping ALL blocks; the block-marker census was diffed against BOTH sides (nothing missing, nothing introduced). A future both-prepend pair will conflict again; keep every row.
13. T5's per-file awaited minimums (manager.py ≥1, tools/instance.py ≥5, mappings.py ≥1, slack ≥1) tolerate ADDED sites but RED on a REMOVED/MOVED one — by design.
14. Host hygiene (module B's disclosure): its first stress command left ~24 CPU burners running ~10 min (load avg peaked ~20); cleaned up (load decayed to 0.96) — it slowed nothing measured here.
15. The wave-A preserve tree still carries the wave-A tester's 2 untracked artefacts (landed tracked here); the wave-B copies were removed from the r2 tree once landed, so the **r2 tree is now CLEAN**; the wave-A tree's own cleanup is the Close Gate's step on the leader's follow-up.

## How to verify

From the r3 tree root, canonical venv `/home/nea/ensemble-src/.venv/bin/python`; every wrapper scrubs per variable (never the glob form) and pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.
1. **Timing pin:** `timeout 900 bash test/packs/sonic_preflight_loop_blocking.sh` → T0 `gap_slow 6.009 s / gap_fast 0.008 s / delta 6.001 s`, T1 residual **0.006 s**, T2–T6 GREEN, matrix **9/9 RED, 0 VACUOUS**, exit 0.
2. **Negative controls (the pre-fix must FAIL the pin):** the same driver against detached trees at `b47351d9f`, `6cd769948c`, `917c0bd52`, `7f2aaf96c` → exit **1**, `RESULT: FAIL — no off-loop route`, measured blocks **7.268 / 7.302 / 6.919 / 7.001 s**.
3. **Preserved instrument (UNMODIFIED, branch `sonic/preflight-hook-instrument` @ `c8a40b09` — NEVER merge):** copy `test/packs/sonic_preflight_hook_behaviour.py|.sh` (14193 B / 4688 B) into a scratch copy's `test/packs/`, run it → `RESULT: PASS` + M1 RED; remove the untracked copies.
4. **Existing packs:** `sonic_model_preflight_unit_test` 20 legs / 20 RED / 0 VACUOUS / PASS; `sonic_preflight_mutation_proof` 17 / 17 / 0 / PASS; `sonic_agent_defs_unit_test` exit 1 = `{A3, A9}` only.
5. **Unit slice (17 files):** 5 failed / 339 passed — the same 5 node ids fail at every base measured.
6. **Cache thread-safety leg:** `pytest -q tests/unit/services/test_sonic_preflight_cache_thread_safety.py` → 4 passed, 6/6 consecutive green.
7. **Tester instruments:** `f1t_killswitch_behaviour.py <TREE>` → PASS (10 checks on the fixed tree; 6 on a pre-fix base); `f1t_route_census.py <TREE>` → PASS on the fixed tree, **exit 1 (13 failures)** on a pre-fix base; `waveb_independent_route_census.py <TREE>` → PASS on the fixed tree, exit 1 on a pre-fix base — landed as **EVIDENCE ONLY** (the REGISTERED census already reds on a pre-fix base, so a second pack row would duplicate a gate that is already gate-verifiable; no row was added and no row was dropped).

## Bash-raises used

none — every merge/check ran under the default ≤600 s rule; the long pack runs were background procs, never a blocking wait.

## Complexity self-assessment

**medium**. Reasons: the production delta is small and localized (one facade method + 8 one-line call-site edits + two module-level locks); no schema/API/contract change; the gate and its ordering are untouched by construction (`instance_lifecycle.py` zero diff, anchors identical across all FOUR absorptions); the risk surface is the mechanical test-stub triage and the measurement pack's rigour — plus, across three waves, the reviewer-driven repairs (a delta-based pin, an AST pin, a config/env hermeticity fix, a lock-safe test, a corrected ratio). NOT high: no multi-system coupling, no data migration, no release machinery this wave, no novel protocol. The leader's recon figure of 5 async call sites was re-derived to **8**, all routed.
