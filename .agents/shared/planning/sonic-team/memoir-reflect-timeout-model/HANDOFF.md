# HANDOFF — Memoir v2 reflection engine: the 180 s call budget + the `quick` model lane

**Commission:** Memoir v2 reflection engine LIVE defect (Emperor, Discord 2026-12-08 ~08:45 ICT).
**Integration tip (merged):** `358a8e65ec31846fc089980459eaf1cf164248c5` on `sonic/memoir-reflect-timeout-model`
**Base:** `acafe86963bb19b8879e5a08df81cc2f28f44428` (= `origin/latest` at merge time)
**Release:** tag `v0.32.39` (next free slot; v0.32.37 was left/burned, v0.32.38 was taken) — STAGED, NOT promoted.
**Live:** unchanged (still v0.32.35). Nothing was promoted.

The symptom: the reflection synthesis call ALWAYS died with `APITimeoutError` after ~48 s; every
pass logged `syntheses=0 llm_calls=1 marked=0`; the lane re-fired the same trigger every tick.

---

## Files touched across modules

**Module 1 — `memoir-reflect-core`** (branch `sonic/memoir-reflect-core`, commit `c55b08462`, merged as `6e4603c9b`):
- `daemon/services/memoir_reflection_service.py`
- `daemon/config.py`
- `daemon/api.py`
- `tests/unit/test_memoir_v2_reflection_timeout_model.py` (NEW — 12 nodes)

**Module 2 — `memoir-reflect-siblings`** (branch `sonic/memoir-reflect-siblings`, commits `09c363eaa`
+ `ff0de6763`, merged as `358a8e65e`):
- `daemon/services/memoir_persona_gate.py`
- `daemon/services/memoir_poignancy_service.py`
- `tests/unit/test_memoir_v2_sibling_lane_timeouts.py` (NEW — 6 nodes)
- `tests/unit/test_memoir_v2_poignancy_service.py` (ONE stale assertion amended — see "What changed")

**Integration (the developer):** this `HANDOFF.md`; the version-bump commit (4 files, the house's own
`scripts/bump_version.py`); the annotated tag `v0.32.39`; the pushed `origin/latest`.

The two module file sets are DISJOINT — both merges were `--no-ff`, zero conflicts.

---

## What changed

### (a) The timeout chain — EVERY layer, before → after

| # | Layer | file:line (BEFORE on the base) | BEFORE | AFTER |
|---|---|---|---|---|
| L1 | the per-call timeout constant | `daemon/services/memoir_reflection_service.py:127` | `MEMOIR_REFLECTION_CALL_TIMEOUT_S = 45.0` | `= 180.0` (now `:157`) |
| L1b | the config-section default | `daemon/config.py:4661` | `call_timeout_s: float = Field(default=45.0)` | `default=180.0` (now `:4669`) |
| L2 | the httpx timeout | `daemon/services/memoir_reflection_service.py:1551` (`:1630` after) | `httpx.Timeout(45.0, connect=5.0)` | `httpx.Timeout(180.0, connect=5.0)` — **the CODE is unchanged** (`httpx_timeout(timeout_s)` already took the value as an argument); only the docstring moved. `connect` stays **5.0** — TCP/TLS establishment is a DIFFERENT axis from the request: a dead peer must fail fast, a slow-but-alive peer must be allowed to finish. |
| L3 | the OpenAI SDK client | `memoir_reflection_service.py` `_house_llm_call` | `timeout=httpx_timeout(timeout_s)`, `max_retries=0` | **UNCHANGED in shape** — the SDK's own default request timeout stays overridden by our `httpx.Timeout`, and `max_retries=0` stays OFF (the facade owns the retry discipline; the SDK must not add a second, invisible ladder). |
| **L4** | **THE OUTER CUT** | `memoir_reflection_service.py:1380` | `invoke_raw_with_failover(_factory, config)` — **no `wall_clock_cap_s`** ⇒ it inherited the facade's shared `45.0` | `invoke_raw_with_failover(_factory, config, transient_max=1, timeout_max=1, wall_clock_cap_s=timeout_s)` (now `:1451`) — **per-call, no global mutation** |
| L4b | the attempt budget (derived) | same site | the shared default ladder `transient_max=3, timeout_max=2` ⇒ up to **6** attempts with a backup, 3 without | `transient_max=1, timeout_max=1` ⇒ **1 attempt** with no backup, **2** with one (the primary plus ONE swap) — measured through the REAL facade, see "How to verify" |
| L5 | the tenacity ladder | `daemon/services/llm_failover.py:568/:854` | `stop_after_attempt(N) \| stop_after_delay(wall_clock_cap_s)` | **UNCHANGED** — the cap still fires BETWEEN attempts, not mid-call; the per-attempt `httpx` timeout is the real mid-call cut. That is why the cap is set to the SAME 180 s as the attempt timeout. |
| L6 | the sibling lanes | `memoir_persona_gate.py:1125`, `memoir_poignancy_service.py:712` | both `invoke_raw_with_failover(...)` with **no cap** ⇒ both inherited the shared 45.0 | both now pass `transient_max=1, timeout_max=1, wall_clock_cap_s=<their own timeout>` |
| L6b | the poignancy lane's own knob | `memoir_poignancy_service.py:123` | `MEMOIR_POIGNANCY_CALL_TIMEOUT_S = 30.0` | `= 180.0` |
| L6c | the persona gate's knob | `memoir_persona_gate.py:280` | falls back to the reflection lane's `MEMOIR_REFLECTION_CALL_TIMEOUT_S` | **no change needed** — it RIDES the reflection knob (the F2 wiring), so it moves to 180 s with L1 |
| L7 | the upstream gateway (llm-supervisor-proxy) | — | — | **NOT cut below 180 s** — measured, see "How to verify" |
| L8 | the worker / outer budget | `daemon/services/memoir_reflection_worker.py` | no `asyncio.wait_for`, no executor timeout; `_REFLECT_EXECUTOR` is unbounded | **UNCHANGED and proven not to cut**: `run_in_executor` awaits the pass with no wall-clock bound, so nothing below 180 s sits above the call. |
| — | the per-PASS budget | `memoir_reflection_service.py:124`, `daemon/config.py:4655` | `MEMOIR_REFLECTION_TICK_BUDGET_S = 60.0` / `tick_budget_s default=60.0` | `180.0` (now `:140` / `:4658`) — it is a PRE-DISPATCH check BETWEEN chunks, never a mid-call abort, but it must not sit BELOW the per-call timeout |

**The shared facade defaults are UNCHANGED** — `daemon/services/llm_failover.py:529`, `:623`, `:706`
still read `wall_clock_cap_s: float = 45.0`. Every other call site keeps its current failover latency;
widening the shared default would have made every one of them slower to give up on a hung primary.

### (b) The model lane — `quick`, not the global `agentic`

| file:line | BEFORE | AFTER |
|---|---|---|
| `daemon/services/memoir_reflection_service.py:1343` | `model = str(config.get("model") or "gpt-4")` | `model = str(self._settings.model or config.get("model") or MEMOIR_REFLECTION_MODEL)` (now `:1392`) |
| NEW `memoir_reflection_service.py:166` | — | `MEMOIR_REFLECTION_MODEL = "quick"` (exported in `__all__`) |
| NEW `memoir_reflection_service.py` `ReflectionSettings` | — | `model: str = MEMOIR_REFLECTION_MODEL` (resolved PER TICK) |
| NEW `daemon/config.py:4679` | — | `model: str = Field(default="quick", ...)` — env `ENSEMBLE_MEMOIR_REFLECTION_MODEL` on the ENV-ONLY lane section |
| `daemon/api.py:598` `_reflection_llm_config` | `return _memoir_lane_llm_config(config)` | the shared builder is untouched; the dict's ONE key (`"model"`) is overridden with the lane's model — **SCOPED** to a config that carries the `memoir_reflection` section (see "Known risks") |
| `daemon/services/memoir_persona_gate.py:1098` | `model = str(config.get("model") or "gpt-4")` | `model = str(config.get("model") or "quick")` — the fallback literal now agrees with the lane family |
| `daemon/services/memoir_poignancy_service.py:677` | `model = str(config.get("model") or "gpt-4")` | **UNCHANGED** — the poignancy lane is NOT on the reflection path; its model source is another module's file (out of scope) |

**Why `quick`:** the SAME reflection prompt measured live against `llm.ensem.dev` took **78.1 s** on the
global `OPENAI_MODEL=agentic` and **19.2 s** on `quick` (HTTP 200, valid envelope, both). The 45 s budget
was below the `agentic` call's own duration — the timeout was the disease, not the model — but the
cheap lane also makes the 180 s budget comfortable rather than marginal.

### (c) The stale assertion that moved with the change

`tests/unit/test_memoir_v2_poignancy_service.py::test_the_house_client_disables_the_sdk_retry_and_keeps_the_backup_url`
asserted `captured["factory_kwargs"] == {}` — i.e. "the service does NOT override the facade's budget",
which is exactly the intent this commission REVERSES. It now asserts the per-call budget
(`transient_max=1`, `timeout_max=1`, `wall_clock_cap_s=180.0`); its other legs (the SDK retry stays
disabled, the backup URL is preserved) are untouched. Left unchanged it would have been a NET-NEW RED.

### (d) What was NOT changed

- **The cadence.** No backoff, no progress latch, no tick-interval change. The diagnosis is in the
  report; the fix is proposed as a SEPARATE decision.
- The shared facade defaults, every other call site, the persona gate's knob wiring, the prompt
  content, the parse rules, the synthesis/constellation budgets, and the DB schema.

---

## What is UNTESTED

- **No live proxy call is exercised by the test suite** (the tests make no network call). The 180 s
  budget is pinned by KWARG assertions, not by a timed hang: nothing in the suite proves the call
  SURVIVES 180 s — it proves the facade is handed a 180 s cap and a one-attempt budget.
- The facade's `stop_after_delay` mid-cycle behaviour under a real 180 s hang was never timed.
- The `quick` alias is resolved SERVER-SIDE by the proxy; the daemon-side alias path was not
  exercised against a live proxy in the suite (it was proven out-of-band — see "How to verify").
- The boot-time dict path was exercised with a stub config, not the daemon's live `Config` instance.
- The env knob `ENSEMBLE_MEMOIR_REFLECTION_MODEL` was exercised in-process only — no daemon restart,
  no live env provisioning.
- The production wiring (injected `llm_caller` callers) is not exercised by the house-caller tests.
- **The cadence is not tested at all** — the re-fire-every-tick behaviour is diagnosed, not fixed,
  and no pin covers it.
- **The cross-site consistency is verified by INTEGRATION INSPECTION, not by an automated test.**
  A parallel two-module split cannot host a green cross-site pin without a cross-module dependency
  (the pin would be red in each module's own worktree), so each module pins its OWN site and the
  integrator verified that all three agree. A cross-site pin is owed as a follow-up.
- The proxy's LIVE upstream timeout values were NOT readable from this host (SSH to 10.44.0.1 closed,
  `/fe/api/config` OAuth-gated) — the proxy's bound is proven by an out-of-band measurement plus the
  proxy's own source, not by reading its live config.

---

## Known risks

- **The attempt ladder for these three lanes dropped from up to 6 attempts (3/2 with a backup) to at
  most 2 (1/1).** A transient blip the old ladder rode out now fails the call. The consequence is
  bounded: the pass continues, the chunk stays UNMARKED and is re-considered next pass, and the dedup
  key makes that retry idempotent — so the recovery moves from "within the call" to "the next tick".
  This is the deliberate trade the front door asked to be reported.
- **The per-pass tick budget is now 180 s**: a pass that dispatches several chunks can hold the worker's
  dedicated thread longer than before. The budget is a pre-dispatch check between chunks, so a single
  in-flight call can still exceed it by up to one call's duration.
- **THE DEVIATION I ADJUDICATED (module 1, `daemon/api.py`):** the dict's `"model"` override is SCOPED to
  a config that carries the `memoir_reflection` section, because the unconditional form turns a
  PRE-EXISTING pin (`test_the_real_reflection_llm_config_carries_the_failover_backup`, which asserts
  `llm_config["model"] == "gpt-test"` for a section-less stub config) red, and that file was outside
  the module's fence. It is production-equivalent: the daemon's `Config` ALWAYS carries the section
  (a field with a default factory), and the service's own per-tick `ReflectionSettings.model` is the
  authoritative copy of the model anyway — so the reflection path selects `quick` in production TWICE
  over. The pre-existing pin stays green and unmodified. If the reviewer prefers the unconditional
  form, the F2 pin must be updated in the same commit.
- **`ENSEMBLE_MEMOIR_REFLECTION_MODEL` is a NEW env knob on an ENV-ONLY section**: an operator who
  points it at a name the proxy does not resolve gets provider errors, NOT a fallback.
- **The POIGNANCY lane still runs on the GLOBAL model** (`agentic`) — deliberately out of scope (the
  commission's model task was the reflection path). Its timeout went 30 s → 180 s, so a slow scoring
  call may now occupy that lane's thread for up to 180 s where it used to be cut at 30 s.
- **The shared facade defaults stay at 45.0 s** ⇒ every other call site keeps its current failover
  latency. That is the intended trade (a per-call fix over a global one), but it means the 45 s cut
  still exists for every OTHER caller.
- **Two pre-existing reds are NOT fixed** (proved pre-existing on the base, see "How to verify"):
  `test_llm_failover_v2_resilience.py::TestFallbackComposition::test_skill_search_falls_back_to_degraded_select_when_facade_exhausts`
  (also red inside its own pack) and `test_memoir_registration.py::TestTheAriOnlyAllowList::test_ari_meta_carries_the_category_key`.
- The MEMOIR_REFLECTION docs still cite the old 60 s/45 s figures (`docs/memoir-v2/…`) — the docs fence
  put that outside this commission.
- The concurrency note from the front door: the expert team is landing an unrelated boot-recovery
  change on this repo. `origin/latest` had NOT moved at merge/push time (still `acafe8696`); if it moves
  after the push, the release is superseded by their cut, not by a conflict.

---

## How to verify

All commands run from the MERGED tree. The venv is the canonical one; the `env -u` list scrubs ONE
variable at a time (`env -u POSTGRES_*` is a silent NO-OP — bash does not glob env names), and
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` is pinned explicitly.

```bash
cd /home/nea/ensemble-src-wt-memoir-reflect-timeout-model   # or any checkout at tag v0.32.39
SCRUB="env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD \
 -u POSTGRES_URL -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PGHOST -u PGPORT -u PGDATABASE \
 -u PGUSER -u PGPASSWORD -u PG_TEST_PASSWORD -u PG_TEST_USER -u ENSEMBLE_CONFIG"

# 1. the outer-budget + quick-lane pins (18 nodes, no network, no DB)
$SCRUB ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_memoir_v2_reflection_timeout_model.py \
  tests/unit/test_memoir_v2_sibling_lane_timeouts.py \
  --tb=short -q -rfE -p no:cacheprovider --timeout=120

# 2. the touched surfaces + the facade (the gate scope; 316 nodes)
$SCRUB … /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_memoir_v2_reflection_timeout_model.py tests/unit/test_memoir_v2_sibling_lane_timeouts.py \
  tests/unit/test_memoir_v2_reflection_service.py tests/unit/test_memoir_v2_reflection_worker.py \
  tests/unit/test_memoir_v2_numeric_knob.py tests/unit/test_memoir_v2_poignancy_service.py \
  tests/unit/test_memoir_v2_poignancy_worker.py tests/unit/test_memoir_persona_lane.py \
  tests/unit/test_llm_failover_v2.py tests/unit/test_llm_failover_v2_resilience.py \
  tests/unit/test_memoir_v2_jev_classifier.py --tb=line -q -rfE -p no:cacheprovider --timeout=120

# 3. the house pre-stage packs for the touched surfaces (SERIAL; each is its own pytest)
for p in memoir_v2_reflection_service_test memoir_v2_reflection_worker_test memoir_v2_numeric_knob_test \
         memoir_persona_lane_unit_test memoir_v2_poignancy_service_test llm_failover_unit_test \
         llm_failover_v2_unit_test llm_failover_v2_resilience_unit_test llm_failover_v2_adversarial_unit_test; do
  $SCRUB MEMOIR_PACK_PYTHON=/home/nea/ensemble-src/.venv/bin/python timeout 600 bash "test/packs/$p.sh"
done

# 4. the OUTER budget, seen from the outside (no repo needed)
python3 - <<'PY'
import httpx, openai, time
c = openai.OpenAI(api_key=…, base_url=…, timeout=httpx.Timeout(180.0, connect=5.0), max_retries=0)
r = c.chat.completions.create(model="quick", messages=[{"role":"user","content":"ok"}], max_tokens=8)
print("quick resolves ->", r.model, r.usage.total_tokens)
PY

# 5. the proxy's own bound (a LONG non-streaming call is served, not cut)
#    measured 2026-12-08: HTTP 200 at 223.8 s (11000 completion tokens) ⇒ the proxy does not cut
#    below 180 s; its bounds are MaxGenerationTime (config.go default 300 s) and the server
#    WriteTimeout (max(5min, 3 x MGT)); the 110 s StreamDeadline is a no-forwardable-byte guard,
#    not a cut (race_coordinator.go).

# 6. the pushed state, read-only
git ls-remote origin refs/heads/latest
git ls-remote --tags origin refs/tags/v0.32.39 refs/tags/v0.32.39^{}
```

**The gate numbers, measured on the merged tree at `358a8e65e`:**

| leg | scope | result |
|---|---|---|
| A (unit) | 11 files (9 pre-existing + 2 new) | **1 failed, 315 passed** (316 nodes), 217.5 s, SERIAL |
| B (packs) | 9 house packs | 8 PASS (`43 / 17 / 42 / 23 / 56 / 64 / 45 / 48` nodes) + `llm_failover_v2_resilience_unit_test` exit 1 with **1 failed, 19 passed** |
| BASE leg | the same 9 pre-existing files at `acafe8696` | **1 failed, 297 passed** (298 nodes) |
| delta | 316 − 298 | **+18 nodes = the 18 new pins, all passing** |
| **net-new reds** | — | **0** |
| residual red | `test_llm_failover_v2_resilience.py::TestFallbackComposition::test_skill_search_falls_back_to_degraded_select_when_facade_exhausts` | identical node, identical `TypeError` (`_fake_bm25() got an unexpected keyword argument 'agent_id'`), **reproduced on the base tree** (1 failed, 19 passed) ⇒ PRE-EXISTING, not lane-attributable |

**Memory-safety of the gate (the front door's constraint):** ONE gate leg, **serial — parallelism 1**
(the repo's `addopts` carry no `-n`, and I added none), the full per-variable env scrub, an out-of-tree
`--basetemp` + `ENSEMBLE_PYTEST_SCRATCH_ROOT`. It HELD for the other lane's mid-gate sweep (220 s)
rather than stacking a third fleet, and the `test/packs/ab/*` packs (which embed unbounded `-n auto`)
were deliberately NOT run. **Peak RSS: my gate's own fleet 299,784 KiB (0.29 GiB); host-wide including
the other lane's processes sampled before the leg began 689,044 KiB (0.66 GiB).**

**The attempt-budget proof (through the REAL facade, not a mock):** with the derived budget the call
makes **1 attempt** with no backup endpoint and **2** with one (the primary plus a single swap); with
the shared default it makes 3 and 6 respectively — so the 180 s is never multiplied by the ladder.

---

## Bash-raises used

**none.** No command in this commission needed a raise over the 600 s default (the bash tool's hard max
is 1800 s). The gate leg ran under `proc` (background) precisely so no long blocking call was needed;
the longest single foreground command was the ~4-minute base leg, inside the default.

---

## Complexity self-assessment

**`medium`** — and the ORIGINAL verdict, unchanged (no override was requested or applied).

Why medium and not low: the change touches five source files across three services plus two new test
files, it introduces a NEW per-lane knob and a NEW module constant, it changes the retry SEMANTICS of
three call sites (not just a constant), and it required an integrator adjudication of a deliberate
deviation on a pre-existing pin. It is not high/extremely-high: no shared default was widened, the
change is confined to the memoir lane family, the files split cleanly into two disjoint modules, the
budget semantics are derivable from one knob, and the release path is the house's own
(`scripts/bump_version.py` → tag → explicit-refspec push → `stage.sh`).

A note for the leader: the commission carried two decisions that I did NOT fold into this change, by
instruction — (i) the **cadence** (the in-day trigger re-qualifies on EVERY tick because a zero-progress
pass never advances the watermark; the proposed fix is a progress-latch / minimum-pass-interval, to be
taken as its own decision), and (ii) the **cross-site consistency pin** described under "What is UNTESTED".
