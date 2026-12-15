HANDOFF_PATH = .agents/shared/planning/sonic-team/memoir-timeout-180/HANDOFF.md

# HANDOFF — memoir-timeout-180 (raise the memoir LLM-call timeout 88 s -> 180 s)

Commission: Emperor directive 2026-12-15 (relayed by Ari) — "raise the MEMOIR LLM-call timeout from ~90s (1m30s) to 180s (3 min)", SMALL and SURGICAL.
Base `ee6827215` (origin/latest @ dispatch, v0.32.76 bump). Integration tip `2a8b8dda7a272ed562265ee8b7c528f975a4dcca` — LOCAL ONLY.
Diff range for the verification wave: `ee6827215..2a8b8dda7` (module commit `37af95b61`, merged `--no-ff` as `2a8b8dda7`).
Task worktree `/home/nea/ensemble-src-wt-memoir-timeout` (branch `sonic/memoir-timeout-180`); module worktree `/home/nea/ensemble-src-wt-memoir-timeout-mod` (branch `sonic/memoir-timeout-180-mod`).
Fences honored: NO promote, NO daemon restart, NO push to origin/latest, NO tag, NO stage, NO live install / releases/ / state.json / live symlink, NO proxy-repo change, NO retry/backoff change, NO tick/pass budget change.

## Files touched across modules

module `memoir-timeout-180-mod` (sonic-coder `0e5c9018`, branch `sonic/memoir-timeout-180-mod` @ `37af95b61`):
- `daemon/services/memoir_reflection_service.py` — the per-call timeout constant + value-quoted prose (docstring table, constant comment block, `_house_llm_call` comments, `httpx_timeout` docstring)
- `daemon/config.py` — `MemoirReflectionConfig.call_timeout_s` Field default + its description
- `tests/unit/test_memoir_v2_reflection_timeout_model.py` — `LANE_TIMEOUT_S`, `LANE_TOTAL_BOUND_S`, the T8 pin (re-specified + renamed) and docstrings

integration (sonic-developer, this author):
- `.agents/shared/planning/sonic-team/memoir-timeout-180/HANDOFF.md` (this file)

## What changed

The memoir LLM-call timeout moves 88.0 s -> 180.0 s. The Emperor's "~90s / 1m30s" IS this constant — no literal `90.0` exists anywhere in the memoir surface. It exists in TWO copies and BOTH moved:
- `daemon/services/memoir_reflection_service.py:206` — `MEMOIR_REFLECTION_CALL_TIMEOUT_S` 88.0 -> 180.0 (the `ReflectionSettings` default AND the persona gate's fallback default)
- `daemon/config.py:5318-5319` — `MemoirReflectionConfig.call_timeout_s` Field default 88.0 -> 180.0 (the OPERATIVE runtime value: `resolve_reflection_settings()` reads the config section, so changing only the module constant would have been INERT)

Effective binding timeout per memoir activity AFTER the change:
- **Reflection synthesis** (`memoir_reflection_service.py:1458` call, `max_retries=0`): per-attempt httpx READ 180 s; facade `wall_clock_cap_s=180` (between attempts); `transient_max=1/timeout_max=1` = ONE attempt per endpoint (1 without a backup endpoint, 2 with one) -> worst case 180 + <=2 + 180 = **362 s**. NO outer `wait_for` exists on this path (the worker uses `run_in_executor` with no timeout, `memoir_reflection_worker.py:204/220`). The 180 s reflection TICK budget (`:149`) is a PRE-DISPATCH check BETWEEN chunks (`:780`) and NEVER aborts an in-flight call. **The raise is EFFECTIVE: 88 s -> 180 s per attempt.**
- **Constellation extraction + tier-2 summarization**: rides the same `self._llm_caller` (`:931`, `:1334`) -> 180 s per call; the constellation budget is call-COUNT only (2/pass, 1/purpose). **EFFECTIVE.**
- **Persona gate (JEV classification + composition)**: rides `call_timeout_s` by reference (reflection passes it at `:486`; the gate's own fallback defaults to the module constant at `memoir_persona_gate.py:277-281`, applied at `:1101/:1108/:1140-1141`) -> 180 s. `memoir_persona_gate.py` itself is UNTOUCHED. **EFFECTIVE.**
- **Poignancy scoring**: UNCHANGED at 30.0 s (`memoir_poignancy_service.py:130`), and its effective per-episode ceiling is <= 20 s (the per-episode `asyncio.wait_for` is sized to the remaining tick budget, `memoir_poignancy_worker.py:431-432`, `TICK_SCORE_BUDGET_S=20.0` at `:157`). Raising it would be INERT. **Deliberately left alone.**
- **Keepsake proposals**: NO LLM calls at all (heuristic + render; `memoir_keepsake_proposal_service.py:72`); its 8.0 s constant is a non-LLM enqueue timeout. Nothing to raise.
- **Wake-refresh**: NO LLM call (a context-block assembly gate, `context_messages.py:640+`); `MEMOIR_READ_TIMEOUT_S=10` / `MEMOIR_BUILD_BUDGET_S=5.0` are non-LLM DB/build bounds. Nothing to raise.
- **Embedding / query-embed**: 30.0 s / 5.0 s — embedding, not the chat LLM. Left alone.
- **Shared helper**: `httpx_timeout()` (`memoir_reflection_service.py:1701-1709`) is parameterized and carries no constant of its own; the facade's SHARED default 45.0 s (`llm_failover.py:529/623/706`) is UNTOUCHED (pinned by `test_the_facades_shared_default_is_untouched`).

Test pins moved deliberately:
- `tests/unit/test_memoir_v2_reflection_timeout_model.py` — `LANE_TIMEOUT_S` 88.0 -> 180.0; `LANE_TOTAL_BOUND_S` 178.0 -> 362.0; `TOTAL_BUDGET_S` stays 180.0 (re-framed as the per-pass TICK budget, no longer a cap on the per-call total); `test_the_production_sizing_keeps_the_total_inside_the_budget` -> `test_the_production_sizing_documents_the_total_bound`, which now asserts the HONEST relation `LANE_TOTAL_BOUND_S > TOTAL_BUDGET_S` (the old `<=` assertion is deliberately dropped) plus `MemoirReflectionConfig().tick_budget_s == TOTAL_BUDGET_S == 180.0`. The `tick_budget_s >= LANE_TIMEOUT_S` invariant is KEPT (it holds at equality).
- `tests/unit/test_memoir_v2_sibling_lane_timeouts.py` — NOT touched: its `MEMOIR_POIGNANCY_CALL_TIMEOUT_S == 30.0` pin stays, documenting that poignancy is a separate 30 s lane.
- No other test in the repo pins the value (`test_memoir_v2_jev_classifier.py` uses the constant only as a discriminator; `test_memoir_v2_numeric_knob.py` lists only the env-var NAME).

## What is UNTESTED

- No live / networked reflection call at the new 180 s per-attempt timeout (the suites are network-free by design: a fake `openai` client + the real facade in-process). The shape is measured at a small scale (0.3 s) and the production arithmetic is asserted, but no real 180 s call was ever made.
- The upstream llm-supervisor-proxy window was NOT measured (the proxy repo is out of scope). The ~120 s read-window / Cloudflare-524 observation from another lane is UNVERIFIED here.
- No promote, no restart, no live-install verification (fenced by the commission).
- The PG packs (`memoir_v2_*_pg_test`, `memoir_pg_corpus_test`) and the v1 memoir packs were NOT run — the change is pure Python constants and docstrings; those legs cover DB schema/behaviour unrelated to the timeout.
- REGISTRATION GAP (not a red): `test_memoir_v2_reflection_timeout_model.py` and `test_memoir_v2_sibling_lane_timeouts.py` — the two files that pin this change most directly — are referenced by NO pack script under `test/packs/`. They are covered only by a direct pytest run.
- Integration seam: the merge was a trivial 3-file `--no-ff` with zero conflicts; the merged tree was re-verified by re-running all 10 packs + both pin files (below).

## Known risks

- The per-call worst case is now **362 s**, which OUTLIVES the 180 s reflection tick budget. That is BY DESIGN (the tick budget is a pre-dispatch check between chunks at `memoir_reflection_service.py:780`; it never aborts an in-flight call), but a single slow call can now run ~2x the tick budget, so the pass's wall clock is no longer bounded by the tick budget and the remainder of the pass defers to the next tick. Before the change the two-attempt worst case (178 s) fit INSIDE the 180 s budget.
- The persona gate's per-call timeout moved 88 -> 180 s too (it rides the knob by reference) — `memoir_persona_gate.py` itself is untouched, so this is a behaviour change with no source diff in that file.
- The client-side raise does NOT prevent an upstream cut: if the llm-supervisor-proxy still has a ~120 s read window (Cloudflare 524s at ~120 s observed on another lane), a peak-hour call can still die before 180 s. Out of scope — NOT fixed.
- Poignancy stays INERT at <= 20 s (30 s per-call + 20 s tick budget). If the Emperor wants 3 minutes to mean anything there, the tick budget would have to move — NOT done here (fenced).
- An operator-set `ENSEMBLE_MEMOIR_REFLECTION_CALL_TIMEOUT_S` still wins over the new default (env tier > config tier), so a deployment that pins the knob keeps its own value.
- Stale prose elsewhere: `.agents/shared/planning/sonic-team/memoir-reflect-timeout-model/HANDOFF.md` (the previous lane's handoff) still quotes the 88 s / 178 s design — a historical artifact, deliberately left alone.
- Pre-existing duplicated `import httpx` inside `httpx_timeout()` (base lines 1699-1700) — harmless, reported by the module, left alone under the "nothing else moves" fence.

## How to verify

Run from the MERGED tree `/home/nea/ensemble-src-wt-memoir-timeout` (it has NO `.venv`; use the main checkout's interpreter — verified: it imports `daemon` from the worktree when cwd is the worktree):

```
cd /home/nea/ensemble-src-wt-memoir-timeout
# the two direct pin files (22 nodes)
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_memoir_v2_reflection_timeout_model.py tests/unit/test_memoir_v2_sibling_lane_timeouts.py -q --tb=line -p no:randomly --override-ini="addopts="
# the 10 memoir-v2 unit packs (323 nodes; 20 deselected)
for p in memoir_v2_reflection_service_test memoir_v2_reflection_worker_test memoir_v2_numeric_knob_test memoir_v2_constellation_service_test memoir_v2_jev_classifier_test memoir_v2_persona_composition_test memoir_v2_poignancy_service_test memoir_v2_poignancy_worker_test memoir_v2_keepsake_proposals_test memoir_v2_wake_refresh_test; do MEMOIR_PACK_PYTHON=/home/nea/ensemble-src/.venv/bin/python timeout 300 bash test/packs/$p.sh 2>&1 | tail -3; done
# the runtime values
/home/nea/ensemble-src/.venv/bin/python -c "from daemon.services.memoir_reflection_service import MEMOIR_REFLECTION_CALL_TIMEOUT_S as C, MEMOIR_REFLECTION_TICK_BUDGET_S as T, resolve_reflection_settings; from daemon.config import MemoirReflectionConfig; print(C, MemoirReflectionConfig().call_timeout_s, resolve_reflection_settings().call_timeout_s, T)"   # expect 180.0 180.0 180.0 180.0
# the diff range
git diff --stat ee6827215..2a8b8dda7
```

Measured on the MERGED tree (2026-12-15, proc-409481a9): packs 43 / 17 / 42 / 17(+4 deselected) / 26 / 13 / 56 / 26 / 43(+16 deselected) / 40 = **323 passed, 0 failed, 20 deselected**; direct pins **22 passed**. Baseline at `ee6827215` before the change was equally green (43/43, 42/42, 22/22), so there are **0 net-new reds and 0 pre-existing reds** in the exercised corpus.

## Bash-raises used

none — no command exceeded the 600 s default. The merged-tree pack sweep (10 packs, ~3.5 min) ran as a background `proc` (auto-kill 900 s), never as a blocking bash call.

## Complexity self-assessment

low
