# HANDOFF — sonic pre-flight F1 bridge (event-loop block)

Commission: `sonic-preflight-f1-bridge`. Commission base: `origin/latest` = `b47351d9f844d21b48eefe5bf0da1bbd89be16d3`. CURRENT base (mid-wave move, absorbed): `origin/latest` = `6cd769948ce443f4868eda6fa21127c3e3cd01c0` (tag `v0.32.34`, peeled `6cd769948`; `v0.32.33`/`v0.32.34` belong to the OTL lane).
Merged feature branch: `sonic/preflight-f1-bridge`. Merge tip (all three module merges + the latest absorption): `7d4894b2b174d20ccda316739a4e2cb37bdd7887`; the branch tip INCLUDING this HANDOFF refresh is whatever `git rev-parse sonic/preflight-f1-bridge` names.
Merge receipts (each `merge --no-ff`, dependency order): slot 1 `sonic/preflight-f1-offloop` @ `5187870ad` → merge `33b204fb4`; slot 2 `sonic/preflight-f1-cachelocks` @ `5471391f` → merge `e5ac9c076`; slot 3 `sonic/preflight-f1-timingpack` @ `317d8cb9` → merge `cc1a83436`; base absorption `7d4894b2b` ← `6cd769948` (conflict-free).
Review ranges: vs the CURRENT base `6cd769948..` = **27 files (+1840/−72)** = this lane's 26 product/test files + this HANDOFF; vs the commission base `b47351d9f..` = 54 files (includes the OTL flux absorbed from latest).
Route: plan → THE one explore (TIMED OUT, see UNTESTED) → 3 modules → ONE parallel wave (A,B) → integrate → phase-2 module C from the integrated tip → integrate → base move absorbed → full pin re-proof → this handoff.
**NOT pushed / NOT tagged / NOT staged** — the release cycle runs only on the leader's follow-up after the fresh reviewer + tester PASS.

## Files touched across modules

Module A — `f1-offloop-route` (branch `sonic/preflight-f1-offloop` @ `5187870ad`):
- `daemon/manager.py` — `InstanceManager.spawn_instance_async` facade (:12336-12429), import (:143), `spawn_instance_with_mcp` route (:12563) + docstring
- `daemon/tools/instance.py` — 5 async call sites (:3848 INSIDE `async with room_lock:`, :3857, :4349, :4558, :4770)
- `daemon/routers/mappings.py` — :119
- `daemon/sources/adapters/slack/thread_manager.py` — :222 (+comment)
- `tests/` — 15 stub files + `tests/helpers/send_message_fixtures.py` (delegating `spawn_instance_async = AsyncMock(side_effect=lambda **kw: manager.spawn_instance(**kw))`); 2 census line-pins re-derived (`tests/unit/sources/test_mint_site_census.py`, `tests/unit/tools/test_instance_auto_join.py`: manager.py 12563/12322/12403, slack 222)
- `tests/unit/test_spawn_instance_async_facade.py` (NEW)

Module B — `f1-cachelocks` (branch `sonic/preflight-f1-cachelocks` @ `5471391f`):
- `daemon/services/sonic_preflight.py` — `_FAILURE_CACHE_LOCK` / `_CATALOG_LOCK` (plain `threading.Lock`s, never held together); `_catalog_drift_check` runs the WHOLE check→fetch→store under `_CATALOG_LOCK` (TTL clock starts at fetch time); the four failure-cache functions locked; shared `_store_entry_unlocked`; concurrency contract in the docstrings. Dict objects/names, `__all__`, and the `default_probe`/`fetch_catalog`/`clear_failure_cache` seams unchanged.
- `tests/unit/services/test_sonic_preflight_cache_thread_safety.py` (NEW — 16-thread storms + a no-op-lock negative control)

Module C — `f1-loop-timing-pack` (branch `sonic/preflight-f1-timingpack` @ `317d8cb9`):
- `test/packs/sonic_preflight_loop_blocking.py` (NEW, 761 lines — legs T0-T6 + counter-mutation matrix)
- `test/packs/sonic_preflight_loop_blocking.sh` (NEW)
- `.agents/tester/PACKS.md` — ONE new block at the very top (the base move appended the OTL block at EOF; BOTH registrations kept)

Integration (this lane): `.agents/shared/planning/sonic-team/sonic-preflight-f1-bridge/HANDOFF.md` (this file).
**NOT touched:** `daemon/services/instance_lifecycle.py` — zero diff. The gate stays INSIDE the sync `spawn_instance` at :2284, before `_build_llm_config` :2294 and before `session.add(new_instance)` :5990 (anchors UNCHANGED after the base move).

## What changed

THE FIX — an async facade `InstanceManager.spawn_instance_async` (`daemon/manager.py:12336-12429`) that chooses the THREAD, never the order:
- Predicate (mirrors the gate's own Gate 0, `sonic_preflight.py:1229-1239`, config-only, no I/O): `resolved = get_registry().resolve_to_id(agent_id) or agent_id`; `engage = is_preflight_enabled(self.config) and is_preflight_agent(resolved, self.config)`.
- NOT engage (`sonic_preflight.enabled: false`, or any non-sonic agent): `self.spawn_instance(...)` DIRECTLY on the loop — NO probe, NO executor hop (byte-for-byte the pre-fix route; the hot path pays two config reads).
- Engage (sonic agent, gate on): `await asyncio.to_thread(self.spawn_instance, ...)` — the whole sync spawn (prompt load, gate + sync httpx probe, graph build, DB row write) on the default executor; contextvars copied; exceptions incl. `SonicPreflightError` propagate out of the await.
All **8** async call sites routed through it: `manager.py:12563` (spawn_instance_with_mcp), `tools/instance.py` :3848/:3857/:4349/:4558/:4770, `routers/mappings.py:119`, `slack/thread_manager.py:222`. (Leader recon said 5 — re-derived to 8; the three extra are the councilor/convene spawns.) AST census on the merged tree: the ONLY `.spawn_instance` attribute-call left inside any `async def` in `daemon/` is the facade's own no-hop branch (`manager.py:12403`).
Refusal ordering preserved by construction: the facade only picks the thread; the gate's position inside the sync spawn is unchanged.
Concurrency (module B): two sonic spawns can now run the gate in two threads, so the gate's process-global caches are lock-guarded; the public catalog is fetched at most once per TTL even under a concurrent cold burst; `_FAILURE_CACHE` read-modify-writes are atomic.
BASE MOVE (mid-wave; no functional delta to this lane): `6cd769948` (the OTL commission + its r2) changes NONE of this lane's six touched daemon files; the only overlapping path is `.agents/tester/PACKS.md` (both registrations kept; the merge was conflict-free). Their `daemon/repositories/factory.py` change only ADDS a ledger-repository factory — the SQLite engine contract cited by the thread-safety audit is untouched (`check_same_thread=False` now at `factory.py:218`, shifted by their +12 import lines; line reference updated, behavior unchanged). Gate anchors re-derived on the merged tree: `2284/2294/5990` UNCHANGED; facade `12336`; `spawn_instance_with_mcp` `12563`; slack `222`; the census pins remain valid (their files did not move).
MEASURED (re-proved on the merged tip after the base move): pre-fix, the same 4-member group probe blocks the loop **6.907 / 6.941 / 6.958 s** (three independent runs of the new pack's T0 against the detached pre-fix tree `b47351d9f`); post-fix, the maximum loop gap during a sonic spawn is **0.006 s**, probe on a non-loop thread. The 1.0 s bound is ~1150× above the measured residual and 6.1× under the commissioned defect floor (6.1 s, lane d8268dc0).

## What is UNTESTED

- The plan-open `explore()` **TIMED OUT after 300 s** (explorer instance `7b5c479f`; anomaly `885e59c5`) — no knowledge result delivered. The ONE-call bound was honored (no retry, no second knowledge call); the briefs carried the injected POK fact `preflight-01-sync-hook-blocks-event-loop` plus direct source reads.
- **No LIVE daemon spawn** was exercised end-to-end: all packs are hermetic (fake provider, socket tripwire, no DB). The live 6.1–21.3 s defect figure is the commission's measurement, not re-measured here.
- The sync-spawn graph on a worker thread is proven by a BUILD-TIME audit (module A's file:line table: zero loop-bound calls in `spawn_instance` :1826-2616, `load_and_cache_prompt`, `create_instance_tools`, `_build_llm_config`, `build_instance_graph`, `_spawn_instance_db_sync`, `_broadcast_spawn_room_join`; `MainLoopBridge.run_async_no_wait` uses a stored loop + `run_coroutine_threadsafe`; `llm_failover._thread_local` only on the LLM-call path) — not by executing every branch in a worker thread. The graph-RUN path is unchanged.
- `tests/e2e` and live-daemon/PG-dependent tests: **NOT RUN**. Attribution: the touched 17-file slice (5 pre-existing failures, identical at BOTH bases) + module A's 145-file chunked FAIL-set diff (base 163 vs module 163 node ids, net new 0).
- The OTL lane's own pack (`test/packs/maintenance_task_ledger_unit_test.sh`) was **NOT run** by this lane — it is theirs, not part of this commission's pin set.
- `PromptCache` (`daemon/loader.py:1458`) remains an unlocked plain dict reachable from executor threads for sonic spawns — benign race (atomic get/set/pop; worst case duplicate compile + last-writer-wins of a valid value), documented follow-up, NOT fixed.
- The `_CATALOG_LOCK` ≤5 s waiter bound is reasoned (one fetch timeout at the call site), not timed against a real slow fetch.
- Module-B call-graph change: `store_failure_cache` no longer delegates through `store_cached_outcome` (both call `_store_entry_unlocked` under the lock; identical behavior; a future pin asserting the old call graph would break).
- The timing pin's T1-GREEN is an in-process measurement with a simulated (sleeping) probe; the LIVE provider's latency profile is not measured here.

## Known risks

1. Sonic-agent spawns now run the ENTIRE sync spawn on the default executor; non-sonic spawns are unchanged. Future code added to the sync spawn that requires the loop thread would fail only for sonic spawns — the T5/T6 source legs + the audit table are the guard.
2. Cancellation asymmetry: cancelling the awaiting coroutine mid-hop cannot cancel the worker thread — the spawn completes; the caller may not see the result. Previously the loop was blocked, so nothing could cancel it — no worse, but now silent.
3. The room lock (`async with room_lock:` at `tools/instance.py:3844`) is held across the hop — intended serialization; the worker never takes an asyncio lock (no deadlock), but a slow sonic spawn holds the room lock for its full wall time.
4. `_CATALOG_LOCK` is held across the catalog fetch (≤5 s): a concurrent drift check waits up to one fetch timeout then hits the fresh cache; a patched `fetch_catalog` that blocks indefinitely would block lock holders too.
5. **Line-number pins are load-bearing**: instance_lifecycle.py anchors 2284/2294/5990 (UNCHANGED by the base move) and the re-derived census pins (`test_mint_site_census.py`, `test_instance_auto_join.py`). A FUTURE re-merge onto a moved origin/latest that touches `manager.py` or the slack thread manager shifts them — update the pins in the same commit and re-run those two files (this is exactly what the `6cd769948` absorption did NOT need: neither file moved).
6. 5 PRE-EXISTING failures in the touched slice (governor `dispatch_intent` kwarg asserts ×4; snapshot internal-search ×1) — identical at the OLD base `b47351d9f` AND the NEW base `6cd769948` (byte-identical FAIL sets) and on the merged tip (5 failed / 339 passed = base's 330 + the 9 new tests). NOT caused by this commission; NOT fixed.
7. `sonic_agent_defs_unit_test` wrapper exits 1 at static with EXACTLY the pre-existing `{A3, A9}` on every tree measured (old base, new base, merged tip). Documented, not fixed (per the commission).
8. Stub risk: module A's delegating stubs preserve the sync-stub assertions, but a whole-manager plain `MagicMock` (not autospec) driving a routed call site would TypeError on the un-awaitable auto-attribute. The touched slice passes; the wide suite was chunk-covered by module A only.
9. `.agents/tester/PACKS.md` is a contended shared registry: this merge was clean because this lane PREPENDS while OTL APPENDS — a future both-prepend pair will conflict and must keep both blocks.

## How to verify

From the merged tree root, canonical venv `/home/nea/ensemble-src/.venv/bin/python`; every wrapper scrubs `POSTGRES_*` per variable (never the glob form) and pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.
1. **The timing pin (the deliverable):** `timeout 900 bash test/packs/sonic_preflight_loop_blocking.sh` → T0-T6 GREEN (T0 pre-fix pattern >1.0 s; T1 ≤1.0 s with the probe on a non-loop thread), mutation matrix **8/8 RED** (7 in-process + M1 source-mutation clone), **0 VACUOUS**, `RESULT: PASS`, exit 0.
2. **Negative control (pre-fix must FAIL the pin):** `timeout 300 /home/nea/ensemble-src/.venv/bin/python test/packs/sonic_preflight_loop_blocking.py <detached-worktree-at-b47351d9f>` → exit **1**, `RESULT: FAIL — no off-loop route`, measured pre-fix block **6.958 s** (runs: 6.907 / 6.941 / 6.958).
3. **Regression instrument (UNMODIFIED, branch `sonic/preflight-hook-instrument` @ `c8a40b09` — NEVER merge):** copy `test/packs/sonic_preflight_hook_behaviour.py|.sh` (14193 B / 4688 B; blobs `0236b369…` / `c86e1a56…`) into a scratch copy's `test/packs/`, `bash test/packs/sonic_preflight_hook_behaviour.sh` → `RESULT: PASS` + M1 RED; remove the untracked copies.
4. **Existing packs on the merged tree:** `bash test/packs/sonic_model_preflight_unit_test.sh` (20 legs + 20 mutations RED, exit 0); `bash test/packs/sonic_preflight_mutation_proof.sh` (17 legs + 17 mutations RED, exit 0); `bash test/packs/sonic_agent_defs_unit_test.sh` (exit 1 — static FAIL = the pre-existing `{A3, A9}` only).
5. **Unit slice:** the 17-file list from module A's report (incl. the 2 NEW tests) → 5 pre-existing failures / 339 passed — the same 5 fail at both bases.
6. **RE-PROOF AFTER THE BASE MOVE (`7d4894b2b`, run by integration):** timing pack T0 6.944 s / T1 0.006 s / T2-T6 PASS / 8/8 mutations RED / 0 VACUOUS / exit 0; negctl exit 1 with 6.958 s; instrument PASS + M1 RED (anchors 2284/2294/5990); model_preflight 20/20 RED / 0 VACUOUS / PASS; mutation_proof 17/17 / 0 VACUOUS / PASS; agent_defs exit 1 with EXACTLY {A3,A9}; merged 17-file slice 5 failed / 339 passed; the SAME 5 node ids fail at the NEW base `6cd769948` (5 failed / 330 passed on the 15 pre-existing files) — FAIL sets byte-identical old base = new base = merged tip.

## Bash-raises used

none — every merge/check ran under the default ≤600 s rule; the long pack runs were background procs (proc-47ad7d4e, proc-eafc7519, proc-d8deaefc, proc-15e19eb4, proc-d5f9c3ea, proc-2f760aa8), never a blocking wait.

## Complexity self-assessment

**medium**. Reasons: the production delta is small and localized (one facade method + 8 one-line call-site edits + two module-level locks); no schema/API/contract change; the gate and its ordering are untouched by construction (`instance_lifecycle.py` zero diff, anchors identical before and after the base move); the risk surface is the mechanical test-stub triage (wide suite, chunk-attributed) and the new measurement pack's rigor. NOT high: no multi-system coupling, no data migration, no release machinery this wave, no novel protocol. The leader's recon figure of 5 async call sites was re-derived to **8** (councilor/convene/convene-with-skill spawns in `daemon/tools/instance.py`), and all 8 are routed. The mid-wave base move (`6cd769948`, OTL + r2) touched none of this lane's files and was absorbed with a conflict-free merge; all pins were re-proved on the new tip.
