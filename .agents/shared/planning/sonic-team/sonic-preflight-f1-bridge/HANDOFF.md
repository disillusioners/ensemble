# HANDOFF — sonic pre-flight **preflight-gate F1** bridge (event-loop stall)

Commission: `sonic-preflight-f1-bridge`. The F1 named here is the **preflight-gate** event-loop stall: the sonic pre-flight gate's SYNC network I/O on the event loop (6.1–21.3 s blocked per sonic spawn). It is **NOT** the otl-r2 F1 (argv0 matching / explicit selectors / PPID tree-root collapse — **CLOSED**, shipped in v0.32.33/.34). No bare "F1" is used for either event.
Branches: wave A's `sonic/preflight-f1-bridge` (preserved, NOT touched by this pass) and this refreshed cut `sonic/preflight-f1-bridge-r2`.
Bases: commission base `b47351d9f844d21b48eefe5bf0da1bbd89be16d3`; absorbed `6cd769948c` (one-time-task ledger), `298441dcc` (detector body + wrapper), `917c0bd52` (detector + giter reader gate — the CURRENT `origin/latest`, verified against the REMOTE).
Tips: code tip `c04f6e7303f1641ac695e875a62689b1b4500f25`; registry tip `acc13eeaa4ae5f62bb6576e08ccb10b8ec91bd34`; the branch tip INCLUDING this HANDOFF is whatever `git rev-parse sonic/preflight-f1-bridge-r2` names.
**NOT pushed / NOT tagged / NOT staged** — the release cycle is the leader's follow-up after the wave-B reviewer + tester PASS.

## Files touched across modules

Module A — `f1-offloop-route` (`sonic/preflight-f1-offloop` @ `5187870ad`, merge `33b204fb4`):
- `daemon/manager.py` — `InstanceManager.spawn_instance_async` facade (:12336-12429), import (:143), `spawn_instance_with_mcp` route (:12563) + docstring
- `daemon/tools/instance.py` — 5 async call sites (:3848 INSIDE `async with room_lock:`, :3857, :4349, :4558, :4770)
- `daemon/routers/mappings.py` — :119 · `daemon/sources/adapters/slack/thread_manager.py` — :222 (+comment)
- `tests/` — 15 stub files + `tests/helpers/send_message_fixtures.py` (delegating `spawn_instance_async = AsyncMock(...)`); 2 census line-pins re-derived (`tests/unit/sources/test_mint_site_census.py`, `tests/unit/tools/test_instance_auto_join.py`)
- `tests/unit/test_spawn_instance_async_facade.py` (NEW)

Module B — `f1-cachelocks` (`sonic/preflight-f1-cachelocks` @ `5471391f` → revision `2770ff6f8`, merges `e5ac9c076` + `838dc605d`):
- `daemon/services/sonic_preflight.py` — `_FAILURE_CACHE_LOCK` / `_CATALOG_LOCK` (plain `threading.Lock`s, never held together); `_catalog_drift_check`'s whole check→fetch→store under `_CATALOG_LOCK`; the four failure-cache functions locked; shared `_store_entry_unlocked`; concurrency contract in the docstrings. Dict names, `__all__` and the `default_probe`/`fetch_catalog`/`clear_failure_cache` seams unchanged.
- `tests/unit/services/test_sonic_preflight_cache_thread_safety.py` (NEW) — 16-thread storms + a no-op-lock control; **REVISION**: every cache read now taken UNDER the matching lock (the old unguarded read could false-red / raise "dictionary changed size during iteration"); the emptiness claim moved to a deterministic post-storm point; the control asserts `fetch_count > 1` (the locked side stays `== 1`).

Module C — `f1-loop-timing-pack` (`sonic/preflight-f1-timingpack` @ `317d8cb9` → revisions `5c751d976` + `8459b9e8a`, merges `cc1a83436` + `cf46611ff` + `c04f6e730`):
- `test/packs/sonic_preflight_loop_blocking.py` (NEW) — legs T0–T6 + the counter-mutation matrix. **REVISION 1**: T0 is delta-based (`gap_slow − gap_fast > 1.0 s`) after an unmeasured warmup spawn, so the leg's teeth never depend on the environment's on-loop baseline (the old "remove the sleep" mutation had gone VACUOUS once the baseline crossed the bound). **REVISION 2**: T5's "is it awaited" is an AST parent check (`ast.Await`), the string `"await" in window` is gone, plus a NEW source mutation M5-drop-await; the driver chdirs into the tree under test and the gate-relevant env is scrubbed per variable in both the wrapper and the driver.
- `test/packs/sonic_preflight_loop_blocking.sh` (NEW)
- `.agents/tester/PACKS.md` — the lane's own block + the two tester packs' block (all registrations kept)

Integration (this lane): `.agents/tester/RESULTS/sonic-preflight-f1-bridge-results.md` + `.../artifacts/f1t_killswitch_behaviour.py` + `.../artifacts/f1t_route_census.py` (the wave-A fresh tester's evidence, LANDED VERBATIM) and this HANDOFF.
**NOT touched:** `daemon/services/instance_lifecycle.py` — zero diff. The gate stays INSIDE the sync `spawn_instance` at :2284, before `_build_llm_config` :2294 and before `session.add(new_instance)` :5990.
**Lane delta vs the current latest `917c0bd52`:** 30 files (+2331/−72); vs `298441dcc` 34 files; vs the commission base `b47351d9f` 72 files (includes the absorbed upstream flux).

## What changed

THE FIX — an async facade `InstanceManager.spawn_instance_async` (`daemon/manager.py:12336-12429`) that chooses the THREAD, never the order:
- Predicate (mirrors the gate's Gate 0, `sonic_preflight.py:1229-1239`, config-only, no I/O): `resolved = get_registry().resolve_to_id(agent_id) or agent_id`; `engage = is_preflight_enabled(self.config) and is_preflight_agent(resolved, self.config)`.
- NOT engage (kill-switch `sonic_preflight.enabled: false`, or any non-sonic agent): `self.spawn_instance(...)` DIRECTLY on the loop — NO probe, NO executor hop.
- Engage (sonic agent, gate on): `await asyncio.to_thread(self.spawn_instance, ...)` — the whole sync spawn on the default executor; contextvars copied; `SonicPreflightError` propagates out of the await.
All **8** async call sites routed through it (leader recon said 5 — re-derived to 8: the councilor/convene spawns). AST census on the merged tree: the ONLY `.spawn_instance` attribute-call left inside any `async def` in `daemon/` is the facade's own no-hop branch (`manager.py:12403`).
Refusal ordering preserved by construction (the facade only picks the thread). Concurrency: the gate's two process-global CACHES are lock-guarded so two sonic spawns can run the gate in two threads.
BUNDLE (front-door coupling): this cut descends from `298441dcc` (detector body + wrapper TOGETHER) and from `917c0bd52` (= `298441dcc` + the giter READER GATE), and from `6cd769948c` (one-time-task ledger). Verified substance, not labels: `agents/giter/skills-template/worktree-reclaim.md:462` gates on the `measurement` token ("read `measurement` FIRST … proceed ONLY when `measurement == "ok"`"), `agents/giter/skill-set.yaml` pins `worktree-reclaim` at **1.2.0**, and both `scripts/maintenance/disk_inflight_detector.py` (163 610 B) and `scripts/maintenance/run_disk_inflight_detector.sh` (11 157 B) are present.
MEASURED on the final r2 tip: pre-fix block **6.939 s / 7.186 s / 7.262 s** (against the three pre-fix trees) vs post-fix residual **0.006 s** (probe on a non-loop thread). The 1.0 s bound sits **≈167× above the measured residual** and **≈7× below the measured pre-fix block**; the **≈1150×** figure is the defect→residual IMPROVEMENT factor (6.9 s / 0.006 s), NOT the bound's headroom.

## What is UNTESTED

- The plan-open `explore()` **TIMED OUT after 300 s** (explorer `7b5c479f`; anomaly `885e59c5`) — no knowledge result delivered; the ONE-call bound was honored (no retry); the briefs carried the injected POK fact `preflight-01-sync-hook-blocks-event-loop` plus source reads.
- **No LIVE daemon spawn**: every pack is hermetic (fake provider, socket tripwire, no DB). The 6.1–21.3 s live figure is the commission's measurement, not re-measured here.
- Worker-thread safety is proven by a BUILD-TIME audit (zero loop-bound calls across `spawn_instance` :1826-2616, `load_and_cache_prompt`, `create_instance_tools`, `_build_llm_config`, `build_instance_graph`, `_spawn_instance_db_sync`, `_broadcast_spawn_room_join`; `MainLoopBridge` uses a stored loop + `run_coroutine_threadsafe`) — not by executing every branch in a worker thread.
- `tests/e2e` and live-daemon/PG-dependent tests: **NOT RUN**. Attribution: the 17-file slice (5 pre-existing failures, a fail set IDENTICAL to the base) + module A's 145-file chunked diff (base 163 == module 163 node ids, net new 0).
- The OTL lane's own pack (`maintenance_task_ledger_unit_test.sh`) was NOT run — not this commission's pin set.
- **The landed wave-A verdict was issued at `8886486be`** (before the detector absorption); the full set was re-proved on the FINAL r2 tip, but the tester's own PASS must be RE-ISSUED against the final tip (wave B is the settling wave).
- **`lane-disk-sweep` v1.6.0 is NOT LANDED**: the remote tip pins it at **1.2.0** (`agents/maintenancer/skill-set.yaml:38`) and `git grep 1.6.0` finds nothing; `2d66d40b` is not fetchable ("couldn't find remote ref"). The sweep's resume bar (needs v1.6.0 in the promoted release) is therefore **NOT met by this cut** — named, not papered over.
- The residuals `92b78757` / `a6a4f861` are **not landed** (not fetchable, not in the fetched history): this cut neither waits on them nor cuts ahead of them.
- `PromptCache` (`daemon/loader.py:1458`) stays an unlocked plain dict reachable from executor threads for sonic spawns — benign race, documented follow-up, NOT fixed.
- The T5 "every awaited call must have an `ast.Await` parent" rule would RED on a future legitimate `asyncio.create_task(spawn_instance_async(...))` (zero such sites today) — that needs a pin review, not a weakening.
- The env scrub means the pack proves the SHIPPED config defaults; a deployment whose ambient env materially changes gate behaviour diverges from what the pack proves.
- The `_CATALOG_LOCK` ≤5 s waiter bound is reasoned, not timed against a real slow fetch; module B's call-graph change (`store_failure_cache` no longer delegates through `store_cached_outcome`) is behaviour-identical but a future pin asserting the old graph would break.

## Known risks

1. **Corrected ratios (wave-A MINOR 3):** the bound is ≈167× above the measured residual (1.0 / 0.006) and ≈7× below the measured pre-fix block (6.9 / 1.0). The ≈1150× number is the defect→residual IMPROVEMENT factor; it was previously misattributed to the bound's headroom.
2. **Cache scope (wave-A OBS 5):** "the process-global caches are lock-guarded" is OVERBROAD — `_ANNOUNCED_SKIPPED` (`daemon/services/sonic_preflight.py:1103`, check-then-add at :679-682) is a THIRD process-global mutable set OUTSIDE the two locks: a benign duplicate-warning race under concurrent spawns, not a verdict input.
3. **Default-executor OCCUPANCY (wave-A OBS 6):** a sonic spawn now holds a default-executor thread for the WHOLE sync spawn — up to the gate's **30 s** deadline (`config.yaml:676`) — and the executor holds `min(32, cpu+4)` workers. A burst of sonic spawns could saturate it and QUEUE other `to_thread` users (the daemon's own `asyncio.to_thread` DB bridges). Strictly better than blocking the loop, but recorded.
4. Sonic-agent spawns run the ENTIRE sync spawn on the executor; non-sonic spawns are unchanged. Future code in the sync spawn that needs the loop thread would fail only for sonic spawns — T5/T6 + the audit table are the guard.
5. Cancellation asymmetry: cancelling the awaiting coroutine mid-hop cannot cancel the worker thread — the spawn completes; the caller may not see the result.
6. The room lock (`async with room_lock:` at `tools/instance.py:3844`) is held across the hop; the worker never takes an asyncio lock (no deadlock), but a slow sonic spawn holds the room lock for its full wall time.
7. `_CATALOG_LOCK` is held across the catalog fetch (≤5 s): a concurrent drift check waits up to one fetch timeout, then hits the fresh cache.
8. **Line-number pins remain load-bearing**: `instance_lifecycle.py` 2284/2294/5990 (unchanged by all three absorptions) and the census pins in `test_mint_site_census.py` / `test_instance_auto_join.py`. A future latest that touches `manager.py` or the slack thread manager shifts them — re-derive in the same commit. The tester added a LINE-NUMBER-FREE route census as the durable alternative.
9. 5 PRE-EXISTING failures in the touched slice (governor `dispatch_intent` asserts ×4; snapshot internal-search ×1) — identical at `b47351d9f`, `6cd769948c` and `917c0bd52`, and on the merged tip (5 failed / 339 passed = base's 330 + the 9 new tests). NOT caused here; NOT fixed.
10. `sonic_agent_defs_unit_test` exits 1 at static with EXACTLY the pre-existing `{A3, A9}` on every tree measured.
11. Stub risk: a whole-manager plain `MagicMock` (not autospec) driving a routed call site would TypeError on the un-awaitable auto-attribute; the touched slice passes, the wide suite was chunk-covered by module A only.
12. `.agents/tester/PACKS.md` is a contended registry: three registrations now coexist (this lane's timing pin, the two tester instruments, plus the OTL/detector blocks). Merges were clean because blocks are appended or prepended at the TOP — a future both-prepend pair will conflict and must keep ALL blocks.
13. T5's per-file minimums (manager.py ≥1, tools/instance.py ≥5, mappings.py ≥1, slack ≥1) tolerate ADDED sites but RED on a REMOVED/MOVED one — by design.
14. **Host hygiene (module B's disclosure):** its first stress command used a bare `wait` and left ~24 CPU burners running ~10 min (load avg peaked ~20; other lanes on this shared host may have seen slower runs). Cleaned up (0 spinners left; load decayed to 0.96). It slowed nothing in this lane's measurements (T1 residual 0.006 s ≪ the 1.0 s bound).
15. The wave-A preserve tree (`…-f1-bridge`) still carries the tester's 2 UNTRACKED artifacts — a dirty tree refuses Close-Gate removal (no `--force` allowed). The r2 branch carries them TRACKED; the preserve tree's cleanup belongs to the follow-up.

## How to verify

From the r2 tree root, canonical venv `/home/nea/ensemble-src/.venv/bin/python`; every wrapper scrubs `POSTGRES_*` per variable (never the glob form) and pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.
1. **Timing pin:** `timeout 900 bash test/packs/sonic_preflight_loop_blocking.sh` → T0 `gap_slow 6.008 s / gap_fast 0.007 s / delta 6.001 s`, T1 residual **0.006 s**, T2–T6 GREEN, matrix **9/9 RED, 0 VACUOUS**, exit 0.
2. **Negative controls (pre-fix must FAIL the pin):** the same driver against detached trees at `b47351d9f`, `6cd769948c`, `917c0bd52` → exit **1**, `RESULT: FAIL — no off-loop route`, measured blocks **6.939 s / 7.186 s / 7.262 s**.
3. **Preserved instrument (UNMODIFIED, branch `sonic/preflight-hook-instrument` @ `c8a40b09` — NEVER merge):** copy `test/packs/sonic_preflight_hook_behaviour.py|.sh` (14193 B / 4688 B) into a scratch copy's `test/packs/`, run it → `RESULT: PASS` + M1 RED; remove the untracked copies.
4. **Existing packs:** `sonic_model_preflight_unit_test` 20 legs / 20 RED / 0 VACUOUS / PASS; `sonic_preflight_mutation_proof` 17 / 17 / 0 / PASS; `sonic_agent_defs_unit_test` exit 1 = `{A3, A9}` only.
5. **Unit slice (17 files):** 5 failed / 339 passed — the same 5 node ids fail at `b47351d9f`, `6cd769948c` and `917c0bd52` (fail sets byte-identical).
6. **Cache thread-safety leg:** `pytest -q tests/unit/services/test_sonic_preflight_cache_thread_safety.py` → 4 passed, 6/6 consecutive runs green (flake check).
7. **The landed tester instruments:** `python .agents/tester/RESULTS/sonic-preflight-f1-bridge-artifacts/f1t_route_census.py <TREE>` → PASS (0 failures; 8 awaited sites re-derived from the AST); `python .../f1t_killswitch_behaviour.py <TREE>` → PASS (KS1 6/6, KS3 3/3 sensitivity, KS4 1/1; KS2 on the pre-fix bases 6/6).

## Bash-raises used

none — every merge/check ran under the default ≤600 s rule; long pack runs were background procs (proc-47ad7d4e, proc-eafc7519, proc-d8deaefc, proc-15e19eb4, proc-d5f9c3ea, proc-2f760aa8, proc-f4fd76e2, proc-6ea2bad2, proc-c11f4ec3), never a blocking wait.

## Complexity self-assessment

**medium**. Reasons: the production delta is small and localized (one facade method + 8 one-line call-site edits + two module-level locks); no schema/API/contract change; the gate and its ordering are untouched by construction (`instance_lifecycle.py` zero diff, anchors identical across all three absorptions); the risk surface is the mechanical test-stub triage and the new measurement pack's rigour — plus, this wave, the review-minor repairs (a delta-based pin, an AST pin, a hermeticity fix, a lock-safe test). NOT high: no multi-system coupling, no data migration, no release machinery this wave, no novel protocol. The leader's recon figure of 5 async call sites was re-derived to **8**, all routed.
