# HANDOFF — Memoir v2 reflection engine: the 180 s TOTAL call budget + the `quick` model lane

**Commission:** Memoir v2 reflection engine LIVE defect (Emperor, Discord 2026-12-08 ~08:45 ICT).
**Release:** tag `v0.32.40` (the next free slot — v0.32.37 was left/burned, v0.32.38 was taken, **v0.32.39 is SUPERSEDED before promotion**).
**Base:** `db0c61521` (= `origin/latest` at cut time = the v0.32.39 pre-review build).
**Live:** UNCHANGED. Nothing was promoted. `current` still points at `releases/v0.32.38`.

The symptom: the reflection synthesis call ALWAYS died with `APITimeoutError` after ~48 s; every
pass logged `syntheses=0 llm_calls=1 marked=0`; the lane re-fired the same trigger every tick.

---

## THE FOUR REVIEWER POINTS, BY NAME, AND HOW EACH WAS RESOLVED

1. **"the 30.0→180.0 change is collateral, not the same defect class"** — **RESOLVED by REVERTING.**
   `daemon/services/memoir_poignancy_service.py` `MEMOIR_POIGNANCY_CALL_TIMEOUT_S` **180.0 → 30.0**,
   the `#:` comment restored to record V2-44's substance (V2-D 4.2's 30 s IS the per-call knob and
   stays 30 s; the operator's lever is `ENSEMBLE_MEMOIR_POIGNANCY_TICK_S`), and the per-call facade
   kwargs **KEPT** (`transient_max=1, timeout_max=1, wall_clock_cap_s=timeout_s` → they now TIGHTEN
   the inherited shared 45 s cap to the lane's own 30 s). V2-44 was **not** re-opened. The pins that
   depended on 180.0 were retargeted to 30.0: `test_memoir_v2_sibling_lane_timeouts.py` S4/S5/S6, plus
   `test_memoir_v2_poignancy_service.py:449,452` (an out-of-brief but value-coupled pin on the same
   constant — it WAS in the module's VERIFY set and would have shipped a net-new red; kept as a
   separable commit `6a417b5a6` so it can be dropped independently). `docs/memoir-v2/implementation-notes.md`
   §6 ("one scoring call = min(30 s, the tick's remaining budget)") is **true again** by the revert.
2. **"the handoff's wall-clock claim is false"** — **RESOLVED TWICE: the claim was made true, then the
   design was CHANGED so the bound is the Emperor's number.**
   (a) The claim was corrected everywhere (code comments, module docstring, this handoff): the 180 s
   per-attempt timeout did **not** bound the call — `stop_after_delay` fires BETWEEN attempts, so the
   true worst case was **≈362 s** (180 + ~1–2 s backoff + 180). (b) The ruled design now makes the
   **TOTAL** wall clock **≤ 180 s**: the per-call timeout is **88 s** and the facade's cap is the same
   **88 s**, so the worst case is `88 (cap) + ≤2 (backoff) + 88 (per-attempt) = 178 s` — the **ladder is
   kept** (a fast primary failure still reaches the backup, with ≈84 s of the call's remaining budget).
   A **measuring** test now proves it (see "How to verify"), not a constant assertion.
3. **"the model-override scoping is CORRECT, not a latent hole"** — **CONFIRMED CLEAN; NOT CHANGED.**
   `daemon/api.py`'s override is scoped to a config carrying `memoir_reflection`, and every production
   `Config` carries it (a `default_factory` field); a section-less config still reaches `quick` because
   `_house_llm_call` reads `self._settings.model` FIRST.
4. **"the pins are NOT green-while-broken"** — **CONFIRMED CLEAN; NOT WEAKENED.** The outer-budget pin's
   fake facade still mirrors the REAL facade's 45.0 shared default, so a service that stops passing the
   keyword receives 45.0 and the pin goes RED — the property survives the 180 → 88 retarget.

---

## Files touched across modules

**Module 1 — `memoir-reflect-core`** (`c55b08462`, merged `6e4603c9b`): `daemon/services/memoir_reflection_service.py`,
`daemon/config.py`, `daemon/api.py`, `tests/unit/test_memoir_v2_reflection_timeout_model.py` (NEW).
**Module 2 — `memoir-reflect-siblings`** (`09c363eaa`+`ff0de6763`, merged `358a8e65e`): `daemon/services/memoir_persona_gate.py`,
`daemon/services/memoir_poignancy_service.py`, `tests/unit/test_memoir_v2_sibling_lane_timeouts.py` (NEW),
`tests/unit/test_memoir_v2_poignancy_service.py`.
**RE-DISPATCH #1 — FIX-1 `memoir-fix1-poignancy`** (`cd04a0a88`+`6a417b5a6`, merged `129d3be5a`): the V2-44 revert
(poignancy service + both pin files).
**RE-DISPATCH #1 — FIX-2 `memoir-fix2-wallclock`** (`d67145392`, merged `c0225e712`): the honest-bound comments (comment-only).
**RE-DISPATCH #1 — FIX-3 `memoir-fix3-total-bound`** (`b5155753e`, merged `b8caf97b8`): the 88 s design + the measuring test
(`memoir_reflection_service.py`, `config.py`, the timeout/model pin file).

**The whole cut vs v0.32.39 is 6 files** (`daemon/config.py`, `daemon/services/memoir_poignancy_service.py`,
`daemon/services/memoir_reflection_service.py`, and three test files) — **the reviewed Memoir fix ONLY**.
The batched merges (boot-recovery, RAM-guard, claim-gate, turn-budget guard) are **NOT** in this cut
(`origin/latest` had not moved at cut time: `db0c61521`, 0 commits ahead).

---

## What changed

### (a) THE EXACT LAYER CHANGED — one line

**The reflection call site's PER-CALL `wall_clock_cap_s`** (an INPUT to the facade's tenacity stop
predicate, `daemon/services/memoir_reflection_service.py` `_house_llm_call`) — **strictly per-call**: the
facade's SHARED defaults at `daemon/services/llm_failover.py:529`, `:623`, `:706` are **UNCHANGED at
`wall_clock_cap_s: float = 45.0`**, so **no other caller of that cap is affected**.

### (b) THE TIMEOUT CHAIN — every layer, before → after

| layer | file:line (base) | BEFORE | AFTER |
|---|---|---|---|
| L1 per-call constant | `memoir_reflection_service.py:127` | `MEMOIR_REFLECTION_CALL_TIMEOUT_S = 45.0` | **`88.0`** (now `:200`) |
| L1b config default | `config.py:4661` | `call_timeout_s` default `45.0` | **`88.0`** (now `:4669`) |
| L2 httpx | `memoir_reflection_service.py:1551` | `httpx.Timeout(45.0, connect=5.0)` | `httpx.Timeout(88.0, connect=5.0)` — **connect stays 5.0** (TCP/TLS establishment is a DIFFERENT axis: a dead peer must fail fast, a slow-but-alive peer must be allowed to finish) |
| L3 SDK client | `_house_llm_call` | `timeout=httpx_timeout(timeout_s)`, `max_retries=0` | UNCHANGED in shape — the SDK's default request timeout stays overridden by our `httpx.Timeout`, and `max_retries=0` stays OFF (the facade owns the retry discipline) |
| **L4 THE OUTER CUT** | `:1380` | `invoke_raw_with_failover(_factory, config)` — **no `wall_clock_cap_s`** ⇒ it inherited the facade's shared **45.0** | `invoke_raw_with_failover(_factory, config, transient_max=1, timeout_max=1, wall_clock_cap_s=timeout_s)` — **per-call** (now `:1513`) |
| L4b attempt ladder | same site | shared default `transient_max=3, timeout_max=2` ⇒ up to **6** attempts with a backup | `transient_max=1, timeout_max=1` ⇒ **1 attempt** with no backup, **2** with one (the primary + ONE swap) — measured through the REAL facade |
| L5 tenacity | `llm_failover.py:568`/`:854` | `stop_after_attempt(N) \| stop_after_delay(cap)` | **UNCHANGED** — the cap fires BETWEEN attempts, so it is an input to the stop predicate, NOT a hard total |
| L6 persona gate | `memoir_persona_gate.py:1125` | no cap ⇒ inherited 45.0 | + the same 3 kwargs; its timeout **RIDES** the reflection knob (F2), so it moves 180 → 88 with it |
| L6b poignancy lane | `memoir_poignancy_service.py:123` | `MEMOIR_POIGNANCY_CALL_TIMEOUT_S = 30.0` (raised to 180 in v0.32.39) | **reverted to `30.0`** (V2-44) + the same 3 kwargs (tightening the inherited 45 s cap to 30 s) |
| L7 the proxy | `llm.ensem.dev` (10.44.0.1) | — | **NOT cut below 180 s** — a live **223.8 s** non-streaming call returned HTTP 200; its bounds are `MaxGenerationTime` (config.go default 300 s) and the server `WriteTimeout` (`max(5min, 3×MGT)`); the 110 s `StreamDeadline` is a no-forwardable-byte guard, not a cut |
| L8 the worker | `memoir_reflection_worker.py` | — | **no outer cut below 180 s**: `run_in_executor` awaits the pass with no wall-clock bound and the worker has no `wait_for`. **BUT** `_REFLECT_EXECUTOR` is `ThreadPoolExecutor(max_workers=1, thread_name_prefix="memoir-reflect")` — **bounded to ONE thread**, so a ~178 s call **BLOCKS the lane's only reflection thread** (an occupancy fact, not a cut) |
| per-pass budget | `:124`, `config.py:4655` | `60.0` | **`180.0`** — a PRE-DISPATCH check between chunks (never a mid-call abort); the pass makes **TWO** LLM calls (synthesis + constellation), each with its own budget |

**THE TOTAL, ARITHMETIC (written into the code at the call site and at the constant):** the cap is an
input to the stop predicate, so the worst case is `C + backoff + T`; with **C = T = 88 s** and
`wait_exponential_jitter()` = 1 s + jitter(0,1) ⇒ `88 + ≤2 + 88 = 178 s ≤ 180 s`. The measured
legitimate durations: **19.2 s on `quick`** (the shipped default — a 4.6× margin) and **78.1 s on
`agentic`** (an operator override — a 12.7% margin; the backup gets ≈84 s after a fast failure).
**CAVEAT:** T is an httpx **READ** timeout (per-read), so a peer that trickles bytes can exceed T inside
ONE attempt — 178 s is the normal-case bound, not an absolute ceiling.

### (c) THE MODEL LANE — `quick`, not the global `agentic`

`memoir_reflection_service.py:1343` `model = str(config.get("model") or "gpt-4")` → `str(self._settings.model or
config.get("model") or MEMOIR_REFLECTION_MODEL)`; NEW `MEMOIR_REFLECTION_MODEL = "quick"`; NEW
`ReflectionSettings.model`; NEW `MemoirReflectionConfig.model` (env `ENSEMBLE_MEMOIR_REFLECTION_MODEL`);
`api.py:598 _reflection_llm_config` overrides the dict's ONE key (`"model"`) with the lane's model;
`memoir_persona_gate.py:1098` fallback literal `"gpt-4"` → `"quick"`. **The poignancy lane deliberately
keeps the global model** (`memoir_poignancy_service.py:677`) — it is NOT on the reflection path.

**`quick` RESOLVES — measured through the SAME endpoint and client construction the service uses:**
`openai.OpenAI(base_url=https://llm.ensem.dev/v1, timeout=httpx.Timeout(180.0, connect=5.0), max_retries=0)`
→ `chat.completions.create(model="quick", ...)` = **HTTP 200**, 1.5 s, usage 19+8 tokens. The proxy
resolves the alias SERVER-SIDE (`quick` → `quick-group` → `quick-main`; `/v1/models` lists the group
members, not the bare alias). The SAME reflection prompt: **78.1 s on `agentic`** vs **19.2 s on `quick`**.
Call sites checked for an override back to `agentic`: `api.py:566` (sets the global model — neutralised
for this lane), `api.py:598` (now overrides), `api.py:3699` (wiring), `service:1343` (now
settings→dict→constant), `service:368` (no model), `service:1392` (the constellation extraction — same
caller), `persona_gate:1098` (the same dict, now `quick`), `poignancy:677` (**its own** dict/global model —
disclosed, stays). No agent-meta path feeds this lane's model.

**`ENSEMBLE_MEMOIR_REFLECTION_MODEL` is read from the BOOT-TIME section object — NOT re-read from env per
tick** (unlike the numeric knobs, which the worker re-resolves every tick). **An env change to the model
therefore needs a RESTART.**

### (d) THE CADENCE — reported, and ANSWERED

**Is the cadence STILL WRONG after the fix? The cadence KNOBS are not wrong; the ZERO-PROGRESS LOOP was,
and the fix breaks it.** Intended shape (no code changed): the worker ticks every **30 s**
(`MemoirReflectionConfig.tick_interval_s`); the in-day trigger is `derived_sum ≥ 25 AND (idle ≥ debounce
60 s OR elapsed ≥ force_fire 3600 s)` (`memoir_reflection_service.py` `evaluate_in_day`), and after every
pass `_reset_cadence_state` returns the debounce to its 60 s base. The loop closed because the pass
marked NOTHING (`marked=0, syntheses=0` — the call died), so the watermark never advanced, so the derived
sum stayed ≥ threshold and `idle_s` kept growing ⇒ the SAME trigger re-qualified EVERY tick. Live proof:
"the in-day pass is due (reason=idle)" at 01:33:34 / 01:35:23 / 01:37:14 / 01:38:55 / 01:40:46 / 01:42:48 /
01:44:47 — each cycle = a 70–91 s pass + the 30 s tick.

**What the house should expect INSTEAD:** with the timeout fixed the pass COMPLETES and advances the
watermark, so the derived sum drops below the threshold and the next tick reads `below_threshold` — the
re-fire loop breaks, and the log shows a completed pass (`syntheses≥1 marked>0`) followed by silence
until new episodes accumulate. **Honest caveat:** a pass that still yields ZERO progress would re-fire
every tick again — and the two zero-progress paths differ: a model **REFUSAL** is a valid-empty and the
chunk **IS** marked (the watermark advances, the loop breaks), while a **BATCH PARSE FAILURE** (garbage
JSON ⇒ `None`) leaves the chunk UNMARKED ⇒ re-considered next pass ⇒ the re-fire returns.
**Occupancy at the 178 s worst case:** a pass = 2 calls ⇒ up to ~356 s + the 30 s tick ⇒ ~9.3 passes/h and
~18.5 LLM calls/h, the lane's single thread busy ~93 % of the hour (with `quick` at 19.2 s measured, ~40 s
per pass ⇒ ~57 %). **The backoff / progress-latch remains a SEPARATE DECISION and is NOT implemented**
(evidence for it: the live re-fire log above; the rule would be "after a zero-progress pass, do not
re-qualify until the derived sum changes or a minimum pass interval elapses").

### (e) THE LIVE SIGNATURE THAT SHOULD DISAPPEAR

`01:43:33Z … WARNING - [MemoirReflection] the synthesis call failed (APITimeoutError) — the batch is not
marked and is re-considered next pass` **should STOP appearing.** In its place: the completed pass line
`[MemoirReflection] cadence=in_day considered=N marked=N syntheses=N rejected=0 duplicates=0 llm_calls=1
constellation_calls=1 lines=N deferred=0 duration=NNs` with `syntheses ≥ 1` and `marked > 0`, and the
"the in-day pass is due (reason=idle)" lines should stop repeating every ~30 s.

---

## What is UNTESTED

- **No live/provider call in the test suite.** The 19.2 s / 78.1 s durations are carried from the
  2026-12-08 live measurement, not re-measured by the suite.
- The 178 s bound is proved by **SHAPE at a small scale** (the scale-invariance argument) plus a
  constant-level arithmetic pin — it is NOT measured at 88 s (that would need a ~3-minute wall-clock test).
- The per-read trickle caveat is stated, not measured (inherent to httpx's read timeout).
- The proxy's LIVE timeout config values were **not readable** from this host (SSH to 10.44.0.1 closed,
  `/fe/api/config` OAuth-gated): the "≥180 s" conclusion rests on a live 223.8 s call + the proxy's source.
- The boot-time dict was exercised with a stub config, not the daemon's live `Config` instance; the env
  knob was exercised in-process only (no restart, no live env provisioning).
- Production wiring (injected `llm_caller` callers) is not exercised by the house-caller tests.
- **The cross-site consistency pin** (all three memoir lanes agreeing on the budget shape) is verified by
  INTEGRATION INSPECTION, not by an automated test — a parallel module split cannot host a green
  cross-site pin without a cross-module dependency. Owed.
- The cadence is NOT tested — the re-fire loop is diagnosed, deliberately unfixed.
- `docs/memoir-v2/implementation-notes.md` still carries the pre-existing stale row
  ("HTTP requests per scoring call | 6 with a configured backup / 3 without one" — with the kept kwargs it
  is 4/1) and its pre-existing 45 s/60 s figures; the docs fence holds.

---

## Known risks

- **The attempt ladder for the reflection + persona-gate calls dropped from up to 6 attempts to at most 2.**
  A transient blip the old ladder rode out now fails the call; the pass continues, the chunk stays
  UNMARKED and is re-considered next pass (the dedup key makes that retry idempotent) — recovery moves
  from "within the call" to "the next tick".
- **The `agentic`-override margin is now 12.7 %** (78.1 s against an 88 s per-attempt timeout; it was 56 %
  against 180 s). The shipped default is `quick` (19.2 s, a 4.6× margin); an operator who overrides to a
  slower model on a slower day can now hit the read timeout — the mitigation on record is to raise the knob.
- **The persona gate RIDES this knob**, so its budget moved 180 → 88 s too (its source was not touched).
- **A ~178 s call blocks the lane's ONLY reflection thread** (`_REFLECT_EXECUTOR` is `max_workers=1`).
- The measured-leg assertions carry a 0.35 s scheduling tolerance; on a badly loaded box the tight bound
  could get tight (measured 0.574 s against a 0.950 s bound — a 56 % margin).
- **NEW `ENSEMBLE_MEMOIR_REFLECTION_MODEL`** is a knob on an ENV-ONLY section: an operator who points it
  at a name the proxy does not resolve gets provider errors, NOT a fallback; and a change to it needs a
  **restart** (it is not re-read per tick).
- The POIGNANCY lane still runs on the GLOBAL model (`agentic`) — deliberately out of scope.
- The shared facade defaults stay at 45.0 ⇒ every other call site keeps its current failover latency.
- **Two pre-existing reds are NOT fixed** (both base-proven, see "How to verify"):
  `test_llm_failover_v2_resilience.py::TestFallbackComposition::test_skill_search_falls_back_to_degraded_select_when_facade_exhausts`
  and the intermittent timing flake `TestLatencyCaps::test_title_generation_30s_cap_actually_fires`.
- **`v0.32.39` is SUPERSEDED BEFORE PROMOTION**: a `SUPERSEDED` marker file sits BESIDE its manifest
  (the manifest and both sidecars are untouched), it must never be promoted, its slot is not reused, and
  the tree is NOT deleted — it retires by rule after v0.32.40 is promoted.
- **An anomaly was filed (`17a8c53d`, critical):** during an earlier gate run, a source file
  (`daemon/repositories/memoir/repository.py`) was truncated to **0 bytes** in a task worktree. It was
  restored; the blast radius is **zero** (the same file is intact in the canonical checkout and seven
  other worktrees); it does **not** reproduce per-file or on the full scope; no test opens a `daemon/**.py`
  for writing. Suspected carrier: a pack-side pytest run with `--override-ini="addopts="` (which clears
  the marker filter) plus a cwd-relative write — the unfenced-path class of the 2026-10-12 live-install
  deletion. NOT fixed here.

---

## How to verify

```bash
cd <any checkout at tag v0.32.40>
SCRUB="env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD \
 -u POSTGRES_URL -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PGHOST -u PGPORT -u PGDATABASE \
 -u PGUSER -u PGPASSWORD -u PG_TEST_PASSWORD -u PG_TEST_USER -u ENSEMBLE_CONFIG"

# 1. the pins + the MEASURING wall-clock legs (no network, no DB)
$SCRUB ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_memoir_v2_reflection_timeout_model.py tests/unit/test_memoir_v2_sibling_lane_timeouts.py \
  --tb=short -q -rfE -p no:cacheprovider --timeout=120

# 2. the touched surfaces + the facade (the gate scope)
$SCRUB … -m pytest <the 11 files> --tb=line -q -rfE -p no:cacheprovider --timeout=120

# 3. the house pre-stage packs for the touched surfaces (SERIAL; each its own pytest)
for p in memoir_v2_reflection_service_test memoir_v2_reflection_worker_test memoir_v2_numeric_knob_test \
         memoir_persona_lane_unit_test memoir_v2_poignancy_service_test llm_failover_unit_test \
         llm_failover_v2_unit_test llm_failover_v2_resilience_unit_test llm_failover_v2_adversarial_unit_test; do
  $SCRUB MEMOIR_PACK_PYTHON=/home/nea/ensemble-src/.venv/bin/python timeout 600 bash "test/packs/$p.sh"
done

# 4. the `quick` lane, resolved end-to-end through the service's own client construction
python3 - <<'PY'
import httpx, openai
c = openai.OpenAI(api_key=…, base_url=…, timeout=httpx.Timeout(88.0, connect=5.0), max_retries=0)
r = c.chat.completions.create(model="quick", messages=[{"role":"user","content":"ok"}], max_tokens=8)
print("quick resolves ->", r.model, r.usage.total_tokens)
PY
```

**The gate, measured on the merged tip (serial, parallelism 1):**

| leg | tree | scope | result |
|---|---|---|---|
| A (unit) | tip | 11 files, **320 nodes** | **1 failed, 319 passed** (225 s) |
| A (base) | `db0c61521` | the same 9 pre-existing files, **316 nodes** | **1 failed, 315 passed** (262 s) |
| B (packs) | tip | 9 house packs | 8 PASS (43/17/42/23/56/64/45/48) + `llm_failover_v2_resilience` exit 1 (**19 passed, 1 red**) |
| B (base) | `db0c61521` | the same 9 packs | 8 PASS + `llm_failover_v2_resilience` exit 1 (**18 passed, 2 reds**); `memoir_persona_lane` FAIL is a `git grep` artifact of the non-git throwaway base tree (the tip, a real worktree, PASSED it) |
| delta | — | 320 − 316 | **+4 nodes (the three measuring legs + the production-scale pin), all green** |
| **net-new reds** | — | — | **0** — the tip's red set is a SUBSET of the base's |

**The two residual reds, base-proven:** `TestFallbackComposition::test_skill_search_falls_back_to_degraded_select_when_facade_exhausts`
(identical node, identical `TypeError` on both trees) and the intermittent timing flake
`TestLatencyCaps::test_title_generation_30s_cap_actually_fires` (red on the base leg this run; the tip's
run did not fire it — RED on BOTH trees at the same rate per the tester; an anomaly was filed; **not**
counted lane-attributable, **not** fixed here).

**Peak RSS of the gate fleet: 334,632 KiB (0.32 GiB), parallelism 1 (SERIAL — the repo's `addopts` carry
no `-n` and none was added).**

**The attempt-budget proof, through the REAL facade:** with the derived budget the call makes **1 attempt**
with no backup endpoint and **2** with one (the primary + a single swap); with the shared default it makes
3 and 6 — so the 88 s is never multiplied by the attempt count, and the TOTAL is bounded at
`88 + ≤2 + 88 = 178 s`.

---

## Bash-raises used

**none.** Every command stayed inside the 600 s default; the long gate legs were split into bounded calls
rather than raised.

---

## Complexity self-assessment

**`medium`** — unchanged from the original verdict, and **not negotiated down**: five source files across
three services, three new pins' worth of behaviour change (a NEW per-lane knob, a NEW module constant, a
changed retry SEMANTIC), a **re-derived** wall-clock bound, a re-litigation of the review, and a new
release slot. It is not high/extremely-high: no shared default was widened, the change is confined to the
memoir lane family, the modules split cleanly on disjoint files, and the arithmetic is derivable from one
knob.

**Two decisions the commission deliberately did NOT fold in:** the **cadence** backoff / progress-latch
(diagnosed, proposed, NOT implemented) and the **cross-site consistency pin** (owed).
