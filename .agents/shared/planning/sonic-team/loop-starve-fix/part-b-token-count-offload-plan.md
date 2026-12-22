# Part B — Token-count offload & per-message token memo (PLAN)

**Commission:** loop-starve-fix — Part B
**Base:** `0e941e6785571c34d2feccc9b79dd4bc26ec9e9c` (`sonic/B-part-b-plan`)
**Slot:** 3 of 3 (last) — docs only
**Status:** PLAN (no code in this module; the implementation is a LATER commission)
**Scope:** remove the remaining ON-LOOP token-estimate passes from the compaction
pre-call hook / engine, and memoize per-message token counts.

> Every `file:line` below was verified **in this worktree at base `0e941e678`**.
> Method: `read_file` / `grep_files` against `/home/nea/ensemble-src-wt-part-b-plan`
> (the grep surface reports the canonical anchor, but every cited line was
> re-read from the worktree copy before it was written down).

---

## 1. Goal + slot position

### 1.1 Goal

The pre-call 95 % hook already measures its payload **off** the event loop
(`daemon/graph.py:9032` → `daemon/graph.py:12366`). The **engine** it then calls
(`daemon/graph.py:9187` → `daemon/compaction.py:3228`) still measures **on** the
loop — several times, over the same messages, with the same encoder. Part B
removes those on-loop passes and makes the remaining ones cheap via a
**per-message token memo**.

### 1.2 Slot position — Part B is AFTER Part A

Part A is the sibling module (**branch `sonic/A-reconcile-offload`**, worktree
`/home/nea/ensemble-src-wt-reconcile-offload`): the **ephemeral-reconcile
offload**, the *dominant* loop-starvation frame (**13 of 22 captures** — figure
given by the commission's investigation; Part A's own plan doc is the authority
for its internals and is **not** restated here).

**Ruling B-0 (ordering).** Part B is its **own later commission with its own
soak**. It MUST NOT land until Part A has landed **and soaked clean**. Rationale:

* Part A moves the *reconcile* frame off the loop; Part B moves the
  *token-count* frame off the loop. Both attack the same symptom (loop lag);
  landing them together makes the soak **unattributable** — a lag improvement
  could not be attributed to A or to B, and a regression could not be bisected.
* Part B's kill-switch story (§6) assumes the existing offload seam is **already
  armed and soaked** (`LOOP_OFFLOAD_ENABLED` default `true`,
  `daemon/services/loop_offload.py:176`). Part A's soak is the baseline that
  makes Part B's delta legible.
* Part B's measured baseline (§5) is *defined* as the **post-Part-A** baseline,
  not the pre-Part-A baseline. Measuring B against a pre-A baseline would
  double-count A's win.

### 1.3 Measured facts this plan is built on (cited AS GIVEN — the
commission's investigation; not independently re-measured in this module)

| fact | value | where it lands in this plan |
|---|---|---|
| off-loop estimates that exceeded the 2.0 s named deadline | **147 of 5 823** (≈2.5 %) | §2 degradation column, §4 INV-4, §5 |
| the degraded value is the conservative **byte bound** | **1.4–1.9 M "tokens"** against a **700 k** window | §4 INV-4 (the gate fires **EARLY**) |
| `compact_state` entries in the observed window | **205× in 130 min** | §5 soak window length + rate metric |
| Part A's share of loop-starvation captures | **13 of 22** | §1.2 |

The 2.0 s deadline is the seam's named timeout
(`daemon/services/loop_offload.py:179` `DEFAULT_TIMEOUT_S = 2.0`); the byte
bound is `daemon/services/instance_messaging.py:186`
(`_conservative_history_token_bound`), the provable over-estimate.

---

## 2. Current on-loop passes

"on-loop" = the CPU runs on the daemon's event-loop thread. The pre-call hook's
own payload estimate is **already off-loop** (`daemon/graph.py:9032`) — it is
listed in §2.1 only for contrast, not as a target.

### 2.1 The off-loop contrast (not a target)

| # | pass | file:line | what it measures | consumer | on-loop cost |
|---|---|---|---|---|---|
| 0 | `_estimate_payload_tokens_offloop(full_messages)` | `daemon/graph.py:9032` (impl `daemon/graph.py:12366`) | the whole LLM-bound payload | the 95 % gate (`daemon/graph.py:9099`) + the count cache (`daemon/graph.py:9033`) | **OFF-loop** — `offload_call` (`daemon/services/loop_offload.py:542`); on degradation it returns the **conservative byte bound** (`daemon/graph.py:12404`, `daemon/graph.py:12415`) → gate fires **EARLY** |

### 2.2 The on-loop passes — reachable from the pre-call path

Entry: `daemon/graph.py:9187` `await compactor.compact_state(ctx, force=False)`
with `ctx.messages = current_messages` (the **checkpoint channel**,
`daemon/graph.py:9129`) and `ctx.system_prompt_tokens` (measured off-loop at
`daemon/graph.py:9179`).

| # | pass | file:line | what it measures | who consumes it | on-loop cost shape |
|---|---|---|---|---|---|
| 1 | `_dedup_injected_tokens = estimate_messages_tokens(_dedup_hoisted)` | `daemon/compaction.py:3305` | the hoisted-injected partition of `context.messages` | the dedup-yield predicate | 1 full encode of the hoisted set |
| 2 | `_dedup_total = estimate_messages_tokens(_dedup_selectable) + _dedup_injected_tokens + system_prompt_tokens` | `daemon/compaction.py:3309` | the selectable partition | the dedup-yield predicate (`:3333` `elif _dedup_total > _dedup_threshold:`) and the dedup skip (`:3353-3355` `return None`) | 1 full encode of the selectable set |
| 3 | `_payload_tokens_obs = estimate_messages_tokens(context.messages) + context.system_prompt_tokens` | `daemon/compaction.py:3370` | the **whole** channel | the `[Compaction][obs]` INFO line only (`:3374-3385`) — **no decision reads it** | 1 full encode of the **entire** channel (the largest of the three) |
| 4 | `injected_tokens = estimate_messages_tokens(hoisted_injected)` | `daemon/compaction.py:3415` | the hoisted partition (**2nd time**) | the gate numerator (`:3561-3565`), the over-budget predicates (`:3478`, `:3523`), the selection budget (`:3623`) | 1 full encode of the hoisted set — **duplicate of #1** |
| 5 | `selectable_tokens = estimate_messages_tokens(selectable_messages)` | `daemon/compaction.py:3427` | the selectable partition (**2nd time**) | the gate numerator (`:3561`), the anti-refire skip (`:3436-3442`), the over-budget predicates | 1 full encode of the selectable set — **duplicate of #2** |
| 6 | `estimate_messages_tokens` passed as `estimate_fn` to `select_compactable_groups` | `daemon/compaction.py:3621` (impl `daemon/compaction.py:1688`, call site `daemon/compaction.py:1733-1736`) | the **preserved pool**, re-measured on every window iteration | group selection | **up to 8 encodes** (window 10 → 3, `daemon/config.py:2437` + `daemon/config.py:2438`), each over a growing preserved set |
| 7 | `preserved_msgs_tokens = estimate_messages_tokens(preserved_msgs)` | `daemon/compaction.py:3641` | the preserved pool (emergency path) | the emergency/floor decision (`:3659`) | 1 full encode (emergency only) |
| 8 | `estimate_fn=estimate_messages_tokens` → `emergency_truncate` | `daemon/compaction.py:3683` (impl `daemon/compaction.py:1751`) | the truncated list, **re-counted on every loop iteration** (`:1790`, `:1802`, `:1814`, `:1852`, `:1869`, `:1879`) | the truncation halving/pop loops | **O(H·N) + O(P·N)** — the quadratic the code itself calls out (`daemon/compaction.py:1818-1823`) |
| 9 | the additivity probe `[estimate_fn([m]) for m in truncated]` | `daemon/compaction.py:1840` | one estimate **per message** | the incremental-regime guard (`:1837-1844`) | **N+1 encodes** (N = message count) |
| 10 | `tokens_after = estimate_messages_tokens(non_removal) + system_prompt_tokens` | `daemon/compaction.py:3706` and `daemon/compaction.py:4018` | the post-compaction replacement | `CompactionResult.tokens_after` / `tokens_saved` | 2 full encodes (floor + summarization paths) |
| 11 | `compactable_tokens = estimate_messages_tokens(compactable_messages)` | `daemon/compaction.py:4144` | the summarizable span | the chunking decision (`:4167`) | 1 full encode (summarization path) |
| 12 | `batch_tokens = estimate_messages_tokens(batch_msgs)` | `daemon/compaction.py:4204` | each 20-group batch | the per-batch truncate decision (`:4207-4212`) | 1 encode **per batch** (summarization path) |
| 13 | `_hoisted_token_overhead = estimate_messages_tokens(_hoisted_for_eval)` | `daemon/compaction.py:2989` | the hoisted set (floor path) | the halving budget (`:2995-3012`) | 1 full encode (floor path) |
| 14 | `tail_tokens = estimate_messages_tokens(tail_msgs)` | `daemon/compaction.py:3004` | the post-snap tail, **re-measured per halving iteration** | the halving loop | **O(H)** encodes (floor path) |
| 15 | `tokens_before = estimate_messages_tokens(context.messages) + system_prompt_tokens` | `daemon/compaction.py:2288` (in `_build_last_effort_replacement`, `daemon/compaction.py:2161`) | the whole channel | the floor result's `tokens_before` | 1 full encode (floor path) |
| 16 | `tokens_after = estimate_messages_tokens([notice_msg, *retained_tail]) + system_prompt_tokens` | `daemon/compaction.py:2292` | the floor replacement | the floor result's `tokens_after` | 1 encode (floor path) |

**Always-on vs conditional.** Passes **#1–#5** run on **every** `compact_state`
entry that gets past the dedup window; #3–#5 run on every entry at all. #6–#16
are conditional (threshold crossed / emergency / summarization / floor).

**The duplication is the headline.** #1 ≡ #4 and #2 ≡ #5 — the engine
**partitions `context.messages` twice** (`daemon/compaction.py:3302-3304` and
`daemon/compaction.py:3399-3401`) and **measures the same two partitions
twice**. #3 re-encodes the **union** of the two partitions a third time.

### 2.3 The two sets differ — the load-bearing caveat

The hook's off-loop number and the engine's numbers are measured over
**different message sets**:

* hook: `full_messages` (`daemon/graph.py:9032`), built at
  `daemon/graph.py:9871` as `[SystemMessage(system_prompt)] + list(messages)`
  **plus** the transient additions — tool-result pairing
  (`daemon/graph.py:10330`, `daemon/graph.py:10600`), injected msgs
  (`daemon/graph.py:10333`), report msgs (`daemon/graph.py:10631`), injected
  reports (`daemon/graph.py:10836`), ephemeral context
  (`daemon/graph.py:10863`);
* engine: `context.messages` = the **checkpoint channel**
  (`daemon/graph.py:9129`, `daemon/graph.py:9178`), with the system prompt
  carried **separately** as `context.system_prompt_tokens`
  (`daemon/graph.py:9179`).

So `estimate(full_messages) ≥ estimate(context.messages)` (superset + the
estimator is a per-message sum, `daemon/loader.py:1667-1706`) — the hook's
figure is a **provable over-estimate** of the engine's figure, never an
under-estimate. But they are **not the same number**, so reusing the hook's
number as the engine's numerator would **change the dedup decision**
(`daemon/compaction.py:3333`) and therefore the **anti-refire stamp
semantics** — which §4 INV-5 forbids. §3.1 resolves this.

---

## 3. Proposed changes

### 3.1 (a) — Remove 3 on-loop estimate passes: **intra-engine reuse**, not cross-boundary reuse

**Ruling B-1.** The brief's intent is "−3 on-loop estimate passes for the dedup
predicate and the obs line". The brief's literal mechanism ("reuse the hook's
off-loop `payload_tokens`") is **NOT SAFE for the dedup predicate** — §2.3: the
hook's set is a strict superset, so the reused number is larger, the
over-budget predicate at `daemon/compaction.py:3333` fires **more** often, and
the anti-refire stamp semantics change (INV-5 broken). The −3 is therefore
achieved **inside the engine**, with **byte-identical results**, by hoisting the
partition:

1. **Hoist the partition.** Call `_partition_injected_for_compaction(context.messages)`
   **once**, at the top of `compact_state` (`daemon/compaction.py:3228+`),
   **before** the dedup window block (`:3284`). The partition is a pure function
   of `context.messages` (`daemon/_content_hardening.py:276-287`) and the
   message list is not mutated between the two existing call sites
   (`:3303` and `:3400`) — hoisting is safe.
   **Raise-semantics note (must be preserved exactly).** Today the partition
   is called **twice with different error handling**: the dedup copy is inside
   a `try` that falls back to `_dedup_total = 0 / _dedup_threshold = 0`
   (`daemon/compaction.py:3316-3322` → the safe dedup **skip** at `:3353-3355`),
   while the main copy (`:3399-3401`) is **not** guarded — a raise there
   propagates out of `compact_state` and is caught by the hook's blanket
   `except` (`daemon/graph.py:9324-9334`) → `_PRECALL_NOOP` (the compaction is
   skipped and the original payload proceeds). The hoisted single call MUST
   reproduce **both** outcomes: a guarded value for the dedup path and an
   **unguarded** propagation for the main path.
2. **Measure the two partitions ONCE** — `estimate(selectable)` and
   `estimate(hoisted)` — and reuse them at:
   * the dedup predicate (replacing `:3305` and `:3309`);
   * `injected_tokens` (`:3415`) and `selectable_tokens` (`:3427`);
   * the obs line (replacing `:3370`).
3. **The obs line becomes free — and provably identical.**
   `daemon/_content_hardening.py:276-287` produces a **disjoint 2-way** split
   of the channel: every message lands in `selectable` **or** `preserved_injected`
   (`absorbed_notes` is a *subset* of `selectable` — same objects,
   `daemon/_content_hardening.py:273-274`, `:284-286` — so it must **not** be
   added on top). Therefore, because the estimator is a per-message sum
   (`daemon/loader.py:1667-1706`):

   ```
   estimate(context.messages) == estimate(selectable) + estimate(hoisted)
   ```

   and the obs numerator `:3370` (`estimate(context.messages) +
   system_prompt_tokens`) is **exactly** `_dedup_total`
   (`daemon/compaction.py:3308-3312`). The obs line is computed from the two
   partition measurements with **zero** new encodes and **zero** change to the
   printed number.
4. **Net effect: −3 on-loop passes** (#1, #2, #3 removed; #4 and #5 become
   *reuses* of the same two measurements) — with **byte-identical** values.

**Ruling B-2 (the hook's number is still reused, but only where it is safe).**
The hook's off-loop `payload_tokens` (`daemon/graph.py:9032`) is reused by the
engine for **observability only**: the `[Compaction][obs]` INFO line
(`daemon/compaction.py:3374-3385`) gains a **separately named** field
`llm_bound_payload_tokens=<hook figure>` next to the existing
`payload_tokens=<engine figure>`. The engine's own field keeps its meaning and
its value. The hook's figure is a provable over-estimate of the engine's
(§2.3), so the two never contradict; a divergence between them is itself a
useful signal (it is the size of the transient delta).

**Ruling B-3 (the dedup predicate is untouched semantically).** The predicate
keeps comparing `_dedup_total` against `_dedup_threshold`
(`daemon/compaction.py:3313-3315`, `:3333`) with the **same** value it has
today. The dedup window (`dedup_window_s`, `daemon/compaction.py:3286-3288`),
the `force=True` yield (`:3323`) and the over-budget yield (`:3333-3348`) are
**not touched**. The stamp semantics (`daemon/compaction.py:3436-3454`,
`daemon/services/_compaction_persist_seam.py`) are **not touched**.

### 3.2 (b) — Move the remaining measurements onto the off-loop seam

**Ruling B-4 (a new shared seam module; no import cycle).**
`daemon/graph.py:12366` lives in `graph.py`; `daemon/compaction.py` cannot
import it at module level (`daemon/graph.py:8990` imports `.compaction`
*lazily*, inside the hook — the reverse import would create the cycle).
**Proposal:** a new module `daemon/services/token_estimate_offload.py` exposing:

```python
async def estimate_messages_tokens_offloop(messages) -> tuple[int, str | None]
async def estimate_tokens_offloop(text: str)          -> tuple[int, str | None]
```

implemented on the **existing** seam (`daemon/services/loop_offload.py:542`
`offload_call`, `:515` `offload_enabled`), with the **same** named degradations
(`daemon/services/loop_offload.py:154`/`:156`/`:158` `slow`/`failed`/
`queue_full`) and the **same** conservative fallback
(`daemon/services/instance_messaging.py:186`, reached via a **local** import,
exactly as `daemon/graph.py:12400` does).

`daemon/graph.py:12366` is then re-pointed at the new module (its own
behaviour and its `LOOP_OFFLOAD_ENABLED=0` inline fallback at
`daemon/graph.py:12390-12392` are preserved byte-for-byte), and
`daemon/compaction.py` gains the same helper.

**Ruling B-5 (which engine passes go off-loop).**

| pass (from §2.2) | new home | note |
|---|---|---|
| #4/#5 (the two partition measurements) | **one** off-loop call at the top of `compact_state`, over `context.messages` | with the memo (§3.3) the partition values are then **memo-hit sums**, so this is the ONLY encode the engine needs |
| #3 (obs line) | **removed** (derived — B-1 step 3) | |
| #1/#2 (dedup pair) | **removed** (derived — B-1 step 2) | |
| #6 (`select_compactable_groups`, `daemon/compaction.py:1733-1736`) | **memo-backed `estimate_fn`** | the helper is **sync** (`daemon/compaction.py:1688`) and cannot await → it must become a **pure lookup** (§3.3). The memo makes its ≤8 iterations O(1) each. |
| #7 (`daemon/compaction.py:3641`) | memo-backed `estimate_fn` | |
| #8 (`daemon/compaction.py:3683` → `emergency_truncate`) | memo-backed `estimate_fn` | the internal re-counts at `:1790`/`:1802`/`:1814`/`:1852`/`:1869`/`:1879` become lookups; the **mutated** messages miss the memo (new content hash) and cost **one small encode** each — bounded, not quadratic |
| #9 (the additivity probe, `daemon/compaction.py:1840`) | memo-backed `estimate_fn` | the probe stays as the guard (§4 INV-6) but costs **N lookups**, not N encodes |
| #10–#12 (`:3706`, `:4018`, `:4144`, `:4204`) | memo-backed `estimate_fn` | |
| #13/#14 (`:2989`, `:3004`, floor path) | memo-backed `estimate_fn` | |
| #15/#16 (`:2288`, `:2292`, floor result) | memo-backed `estimate_fn` | |

**Net effect:** the engine's on-loop encoder work collapses from
**O(payload) per pass × up to ~20 passes** to **one off-loop pass per
`compact_state` entry**, plus **O(1) memo lookups** everywhere else.

### 3.3 (c) — The per-message token memo

**Ruling B-6 (module + shape).** New module `daemon/services/token_memo.py`:

* a **process-wide**, **bounded** (LRU + TTL) map from a **content hash** to the
  **per-message** token count the estimator produces for that message;
* every value is an **immutable `int`**;
* the memo is **written by the off-loop worker** and **read by the loop thread**
  (§3.4).

**Ruling B-7 (the key).** The key is the **sha256 of the estimator's exact
projection of the message** — i.e. of every field the estimator actually reads
(`daemon/loader.py:1667-1706`):

| field | why it is in the key | estimator site |
|---|---|---|
| message class + `type` | the estimator itself does **not** branch on the class, but the class fixes the *content shape* the estimator walks (`daemon/loader.py:1670-1680`); including it makes a class swap a **miss**, never a wrong hit | `daemon/loader.py:1669` |
| `content` — canonicalised | the dominant term; a list-shaped content is canonicalised to its block structure (keys + text), because the block **classification** (`daemon/loader.py:1586-1639`) reads the block's keys | `daemon/loader.py:1670-1680` |
| `tool_calls` (`args` + `name`, in order) | each call contributes `count(args) + count(name) + 3` | `daemon/loader.py:1686-1694` |
| `name` | contributes `count(name) + 2` | `daemon/loader.py:1697-1698` |
| `additional_kwargs` — only `reasoning_content` / `thinking` | the only additional_kwargs the estimator reads | `daemon/loader.py:1701-1704` |

The memoized value is therefore **exactly** the estimator's per-message
contribution (`+4` per-message overhead included, `daemon/loader.py:1683`).

**The message `id` is DELIBERATELY NOT part of the key.** The estimator never
reads it (`daemon/loader.py:1667-1706` touches only content / tool_calls /
name / additional_kwargs), and the compaction engine **re-ids** messages
(`daemon/compaction.py:2283-2285`, `daemon/compaction.py:3686-3689`) — an
id-keyed cache would miss on exactly the paths that re-measure the same
content. The id is carried **alongside** as a diagnostic label only.

**Ruling B-8 (invalidation).** The key is **content-addressed**, so there is
**no staleness class**: a changed message produces a **different key** (a miss,
not a wrong hit). There is no TTL-based correctness dependency. TTL/eviction are
**capacity** controls only (Ruling B-9).

**Ruling B-9 (the bound).**

| knob | default | rationale |
|---|---|---|
| `ENSEMBLE_TOKEN_MEMO_MAX_ENTRIES` | **8192** | the live scale the estimator itself cites is ~**800 msgs / ~500 k tokens** per payload (`daemon/compaction.py:2483`); 8192 covers ~10 concurrent full payloads without thrash |
| `ENSEMBLE_TOKEN_MEMO_TTL_S` | **300 s** | longer than the offload seam's own 30 s result cache (`daemon/services/loop_offload.py:181`) so a payload re-measured across a few turns still hits |

Eviction: **LRU** on insert + **TTL** on read. The mirror of the existing seam's
generic LRU+TTL cache (`daemon/services/loop_offload.py:172-174`, `:180-181`).

**Ruling B-10 (the aggregate-cap guard — the one place the memo can lie).**
`estimate_messages_tokens` spends a **shared aggregate budget** across the whole
message list (`daemon/loader.py:1534`, `:1536-1561`; default **4 MiB of
characters**, `daemon/loader.py:1297`/`:1314`). Above that budget the
estimator's value is **order-dependent** and is a **byte-bound over-estimate**
(`daemon/loader.py:1267-1271`). Therefore:

* the memo path is used **only while the aggregate budget is NOT exhausted**;
* the memoized pass **tracks the characters it consumed** against the same cap;
* when the cap **would** be exceeded, the memo path is **abandoned** and the
  existing estimator is called (which applies the cap and over-estimates).

⇒ The memo can never produce a figure **below** what today's estimator would
produce for the same list. (§4 INV-1.)

**Ruling B-11 (the special-token WARNING is preserved).**
`estimate_tokens` emits a rate-limited WARNING when a payload contains a cl100k
special token (`daemon/loader.py:1366-1393`, fingerprint-only, never the raw
token). A memo **hit** skips the encode → the warning would be skipped. The
memo therefore also stores the **"special token present"** fact (a bool +
fingerprint) per entry and **re-emits** the warning on a hit — cheap, and it
keeps the rate-limit behaviour (`daemon/loader.py:1361-1363`) intact.

**Ruling B-12 (the encoder call itself is unchanged).** The memo's values are
produced by the **same** `estimate_tokens` / `_block_tokens` code path, so the
`encode_ordinary` property is preserved end-to-end: the estimator counts a
special token as ordinary text and **never raises** (`daemon/loader.py:1415-1422`,
`:1470-1471`). **The memo must never call `encoder.encode`** (the bare call
raises `ValueError` on a disallowed special token and would **silently disable
the 80/95/CLE gates** — the standing lesson). The memo calls the estimator, not
the encoder.

**Ruling B-13 (composition with the count-based cache — compose, do not
fight).** `precall_estimate_needs_refresh` (`daemon/compaction.py:2475-2513`)
and `precall_estimate_record` (`daemon/compaction.py:2515-2522`) are an **O(1)
count-based** cache keyed on `(instance_id → (msg_count, total_tokens))`
(`daemon/compaction.py:2458`). They answer **"should we measure at all?"**. The
memo answers **"how cheaply can we measure when we do?"**. They are **orthogonal
layers** and compose:

* the count cache **gates**; the memo **accelerates**;
* the count cache's recorded `total_tokens` (`daemon/graph.py:9033-9035`) stays
  **the same integer** it is today, because the memo's per-message sum equals
  the estimator's whole-list value in the normal regime (§4 INV-2) — so the
  ≥0.80 at-risk band (`daemon/compaction.py:2511`) does **not** shift;
* on a **degraded** off-loop estimate the hook records the **conservative byte
  bound** (today's behaviour, `daemon/graph.py:9033` + `daemon/graph.py:12404`).
  The memo **must not "repair" that number** — the degradation path is
  unchanged (INV-4).

### 3.4 (c-continued) — Thread-safety story

The memo is **read on the loop thread** and **written from the off-loop worker**
(`daemon/services/loop_offload.py:542` runs the callable on a **dedicated
worker thread**, `:23-26`).

| property | how it is guaranteed |
|---|---|
| **no torn reads** | every value is an immutable `int` stored under a content hash; a reader either sees the entry or not — never a half-written one |
| **no stale-value hazard** | values are content-addressed and the estimator is deterministic ⇒ two workers computing the same key produce the **same** int ⇒ a concurrent write can only **re-affirm** a value, never contradict it. **No ABA.** |
| **no lock held across the encoder** | the encoder runs **outside** the lock (in the worker); only the **publish** step takes the lock |
| **bounded critical section** | the publish is a **single** lock acquisition per batch (`dict.update` of N entries); the loop-side read is N dict lookups under one acquisition |
| **no `await` under the lock** | the lock is a plain `threading.Lock`; the plan forbids any await inside the critical section |
| **lock discipline precedent** | the codebase already uses this exact pattern for the special-token warning (`daemon/loader.py:1361-1363`, `threading.Lock` + a check-then-set that the comment explicitly names as a TOCTOU guard) |
| **read path never mutates** | reads do **not** update the LRU recency **under** a write lock; either the LRU ordering is refreshed on the worker side only, or a separate approximate-recency field is used — the plan prefers the **worker-side-only** refresh so the loop thread takes a **read-only** snapshot |

**Ruling B-14 (no lock on the hot read).** The loop thread's read path takes a
**snapshot copy** of the memo's `dict` under the lock and then sums **outside**
the lock. At ≤8192 entries the copy is cheap (a pointer copy per entry) and it
keeps the loop thread's critical section at **O(1) dict-pointer copies** rather
than O(N) lookups under contention. If the snapshot proves too costly in the
soak, the fallback is a **read-mostly `dict` guarded by a lock with lookups
inside** — the plan's soak measures the loop-side cost either way.

### 3.5 (c-continued) — What the memo makes cheap (the concrete wins)

| consumer | today | with the memo |
|---|---|---|
| `select_compactable_groups` (`:1733-1736`) | ≤8 full encodes of the preserved pool | 8 O(1) sums |
| `emergency_truncate` re-counts (`:1790`/`:1802`/`:1814`/`:1852`/`:1869`/`:1879`) | O(H·N) + O(P·N) encodes | O(1) lookups (mutated messages: 1 small encode each) |
| the additivity probe (`:1840`) | N+1 encodes | N lookups |
| the summarization batch loop (`:4204`) | 1 encode per batch | O(1) per batch |
| the two partition measurements (`:3305`/`:3309`/`:3415`/`:3427`) | 4 full encodes | **0** (derived — B-1) + 1 off-loop pass |

---

## 4. INVARIANTS (must not break)

**INV-1 — never under-estimate (CLE prevention).** Every figure the plan
produces is `≥` the figure today's estimator produces for the same input.
*Proof:* (i) the memo stores the estimator's own per-message contribution
(`daemon/loader.py:1667-1706`) — equal by construction, and the chunked path is
itself an over-count (`daemon/loader.py:1128-1131`, `:1404-1406`); (ii) the
estimator is a **per-message sum**, so the memoized sum **equals** the
whole-list value while the aggregate budget is not exhausted; (iii) above the
budget the memo path is **abandoned** (Ruling B-10) and the estimator's capped
value — itself an over-estimate (`daemon/loader.py:1267-1271`) — is used.
⇒ memo `≥` exact, always. **An under-estimate would let the context exceed the
window ⇒ the LLM call fails ⇒ CLE — the exact failure the gate exists to
prevent.**

**INV-2 — `ENSEMBLE_TOKEN_COUNT_EXACT=1` keeps the exact path byte-identical.**
The kill switch lives at `daemon/loader.py:1158` / `:1164-1168` and restores the
exact (non-chunked) path **everywhere** (`daemon/loader.py:1459-1472`). The memo
does **not** re-implement the estimator: it stores the value the estimator
produced. Therefore with `EXACT=1` the memoized value **is** the exact encode,
and the memo ON / OFF paths must produce **identical integers**. **Proof
obligation:** a differential test that runs the same recorded corpus with the
memo ON and OFF under `EXACT=1` and asserts **byte-identical** output — plus
the same differential under the default (chunked) mode asserting `memo ≥ exact`
and `memo == exact` below the aggregate cap.

**INV-3 — the 95 % / 80 % gate ratios are unchanged.** `PRECALL_COMPACTION_RATIO
= 0.95` (`daemon/graph.py:8878`, used at `daemon/graph.py:9051`, `:9099`); the
escalation ratio `0.80` (`daemon/graph.py:9092`); the engine's
`CompactionConfig.threshold = 0.80` (`daemon/config.py:2436`, used at
`daemon/compaction.py:3314`, `:3485`, `:3529`, `:3581`, `:3659`). **Part B
changes no ratio and no comparison operator.** The memo changes the *cost* of
a measurement, never a threshold.

**INV-4 — the named degradations keep firing the gate EARLY.** `slow` /
`failed` / `queue_full` (`daemon/services/loop_offload.py:154`/`:156`/`:158`)
produce the **conservative byte bound**
(`daemon/graph.py:12400-12415`, `daemon/services/instance_messaging.py:186`),
which is a **provable over-estimate** (`daemon/services/instance_messaging.py:202-205`).
⇒ the gate fires **EARLY**, never late. Part B must not change the degradation
semantics, the counters (`daemon/services/loop_offload.py:520-525`), or the
`LOOP_OFFLOAD_ENABLED=0` inline fallback (`daemon/graph.py:12390-12392`). The
**147/5823** deadline-exceeded estimates (1.4–1.9 M "tokens" against a 700 k
window) are the *existing* behaviour — the gate firing early is the designed
direction, not a bug to be fixed here.

**INV-5 — the dedup / anti-refire stamp semantics are unchanged.** The dedup
window (`daemon/compaction.py:3284-3289`, `dedup_window_s`), the `force=True`
yield (`:3323`), the over-budget yield (`:3333-3348`), the under-budget skip
(`:3353-3355` → `return None`), the stamp-only results
(`daemon/compaction.py:3436-3454`) and the persist seam
(`daemon/services/_compaction_persist_seam.py`) are **byte-identical**. The
predicate's **input value** is unchanged (B-1). This is precisely why B-1
**rejects** the literal "reuse the hook's number" mechanism for the dedup
(§2.3, §3.1): the hook's number is larger, the predicate would fire more
often, and the stamp semantics would drift.

**INV-6 — the additivity guard stays.** `emergency_truncate` enters its
incremental regime **only** when the estimator **provably** decomposes —
`sum(estimate_fn([m])) == estimate_fn(list)`, verified once
(`daemon/compaction.py:1831-1844`). The memo **is** provably additive
(per-message values, summed) — so the probe becomes free — but the probe
**stays** as the guard: any future non-additive estimator still falls back to
the whole-list re-count, byte-identically to today
(`daemon/compaction.py:1766-1772`, `:1833-1836`).

**INV-7 — the `encode_ordinary` property is preserved.** The estimator counts a
special token as ordinary text and **never raises** (`daemon/loader.py:1415-1422`,
`:1470-1471`). The memo **calls the estimator**, never `encoder.encode`
(Ruling B-12). A `ValueError` from a bare `encode` would **silently disable
the 80/95/CLE gates** — the standing lesson.

**INV-8 — the proactive path is unaffected.** `compact_state` is also called
from the proactive path (`daemon/compaction.py:3246-3247` cites
`daemon/services/instance_messaging.py:1179`). The memo is a pure accelerator:
the numbers are identical, so the proactive path's decisions are identical.

**INV-9 — no new on-loop CPU.** The plan's own work (hashing the payload,
computing the per-message values) runs **in the off-loop worker**. The loop
thread's added work is: one `await offload_call(...)` (already the shape of
`daemon/graph.py:12394`) + O(1) memo lookups + one dict snapshot. The
**hash cost is O(payload)** and MUST be inside the worker — a loop-thread hash
of a 500 k-token payload would be a **new** peg, which is the failure mode this
whole commission exists to remove.

---

## 5. Soak shape

### 5.1 Window

**≥ 130 minutes at fleet-like load** — the same window that produced the
**205 `compact_state` entries** (given, §1.3). The window is measured **after**
Part A has landed and soaked (Ruling B-0), and the **pre-B baseline is captured
over an identically-shaped ≥130 min window on the post-A tree** — otherwise the
delta is unreadable.

### 5.2 What is measured

| # | metric | source | how |
|---|---|---|---|
| M1 | **loop-lag p95 / p50 / max / overflow** | the lag probe `daemon/services/wedge_capture/lag_probe.py:107-108` (nearest-rank percentile) and `:110-121` (the histogram `as_dict`); the probe is driven from the watchdog thread (`daemon/services/wedge_capture/watchdog.py:244`, `:432`) | metrics `ensemble_loop_lag_seconds{stat=p95}`, `ensemble_loop_lag_samples`, `ensemble_loop_lag_overflow_total` — registered at `daemon/services/metrics_query/wiring/w1.py:94-147` |
| M2 | **`compact_state` entries/hour** | the `[Compaction][obs]` INFO line (`daemon/compaction.py:3374-3385`) and the "Compaction triggered:" INFO (`:3593-3599`) | countable from the daemon log per instance |
| M3 | **estimate latency distribution** | the off-load outcome's `elapsed_s` (`daemon/services/loop_offload.py:254`, `:638-641`) | **today the success path does not log it** → Part B adds one DEBUG/histogram line per estimate (a small, deliberate observability addition) |
| M4 | **degradation counts** | `loop_offload.counters()` (`daemon/services/loop_offload.py:520-525`) → `slow` / `failed` / `queue_full` (`:154`/`:156`/`:158`) | counter delta over the window; **the `slow` count must not go UP** |
| M5 | **CLE gate fire rate** | the CLE handler / context-length-exceeded path | per-instance count over the window |
| M6 | **token parity old vs new on a recorded corpus** | a captured payload list (checkpoint channel + hook payload) | the parity harness: `memo_sum(msgs) == estimate_messages_tokens(msgs)` below the cap, `≥` in general; **and** the `EXACT=1` differential (**byte-identical**, INV-2) |

### 5.3 What proves it

| criterion | threshold |
|---|---|
| **p95 excess loop lag** | **down** vs the post-A baseline (M1) |
| **`compact_state` entries/hour** | **not up** (M2) — a rise means a decision moved (INV-5 broken) |
| **under-estimates** | **ZERO** (M6, INV-1) — a single violation is an immediate abort |
| **EXACT path byte-identical** | **byte-identical** under `ENSEMBLE_TOKEN_COUNT_EXACT=1` (M6, INV-2) |
| **deadline-exceeded count** | **not up** (M4) — the `slow` counter must not increase relative to the baseline (the memo makes the worker *faster*; a rise means the hash/lookup overhead is on the wrong side of the ledger) |
| **CLE fire rate** | **not up** (M5) |
| **dedup/stamp semantics** | **no drift** — the stamp-only skip reasons and the 60 s dedup behaviour identical (INV-5) |
| **estimate latency** (M3) | the off-loop estimate's `elapsed_s` **down** (the memo's whole point) |

### 5.4 Soak arms

1. **Arm A (memo OFF)** — the post-A baseline: `LOOP_OFFLOAD_ENABLED` default
   (`true`), `ENSEMBLE_TOKEN_MEMO_ENABLED` **unset/0**.
2. **Arm B (memo ON)** — `ENSEMBLE_TOKEN_MEMO_ENABLED=1`, everything else
   identical.
3. **Arm C (memo ON + `EXACT=1`)** — the INV-2 byte-identity arm (short: the
   parity harness, not a full 130 min).
4. **Arm D (memo OFF + `LOOP_OFFLOAD_ENABLED=0`)** — the kill-switch arm:
   proves B can be reverted **without** disabling the existing offload and
   **without** touching the exact path (§6).

---

## 6. Kill-switch story

### 6.1 Existing switches (untouched by Part B)

| switch | default | effect | where |
|---|---|---|---|
| `LOOP_OFFLOAD_ENABLED` | `true` (`daemon/services/loop_offload.py:176`) | `0` → the estimate runs **INLINE** on the loop (the pre-offload shape) | `daemon/services/loop_offload.py:515-517`; consumed at `daemon/graph.py:12390-12392` and (new) `daemon/services/token_estimate_offload.py` |
| `ENSEMBLE_TOKEN_COUNT_EXACT` | unset (= chunked) | `1` → the **exact** (non-chunked) path **everywhere** | `daemon/loader.py:1158`, `:1164-1168`, consumed at `daemon/loader.py:1459` |

### 6.2 The new switch — `ENSEMBLE_TOKEN_MEMO_ENABLED`

**Ruling B-15.** A **dedicated** switch, **default OFF** for the first soak:

| knob | default | effect |
|---|---|---|
| `ENSEMBLE_TOKEN_MEMO_ENABLED` | **0** | `0` → the memo is **bypassed entirely**: every measurement takes today's path (the off-loop seam still applies). `1` → the memo is armed. |
| `ENSEMBLE_TOKEN_MEMO_MAX_ENTRIES` | **8192** | the memo's capacity (Ruling B-9) |
| `ENSEMBLE_TOKEN_MEMO_TTL_S` | **300** | the memo's TTL (Ruling B-9) |

**Default OFF is the house rule, not a preference:** `daemon/services/loop_offload.py:93-100`
— "*this module only ARMS the seam … EVERY CONSUMER MUST OPT IN EXPLICITLY
through its own switch, default OFF*". The memo is a **consumer** of the seam
and must obey the same rule.

**Ruling B-16 (revert independence — the point of the dedicated switch).**
`ENSEMBLE_TOKEN_MEMO_ENABLED=0` must restore **exactly** today's behaviour
**while leaving the existing offload armed and the exact path untouched**:

* `LOOP_OFFLOAD_ENABLED` stays `true` → the estimates still run **off** the
  loop (the seam is unchanged);
* `ENSEMBLE_TOKEN_COUNT_EXACT` still governs the exact path exactly as today
  (the memo never touched it — Ruling B-12);
* the engine's numbers are byte-identical (the memo was a pure accelerator).

⇒ **Part B is revertible without disabling the existing offload and without
disabling the exact path** — the brief's requirement, met by construction.

**Ruling B-17 (the memo never bypasses the EXACT path).** With
`EXACT=1`, the memo (if armed) stores the **exact** per-message counts, so the
memoized sum is byte-identical to the non-memo path (INV-2). The memo is
therefore *compatible* with `EXACT=1` — but the soak's Arm C must still prove
it, and the **default-OFF** posture means `EXACT=1` alone never silently
enables the memo.

---

## 7. Risks + what would make you abort the soak

### 7.1 Risks

| # | risk | severity | mitigation |
|---|---|---|---|
| **R-1** | **The two sets differ** (§2.3): reusing the hook's number as the engine's numerator would change the dedup decision and the stamp semantics | **HIGH** (if implemented naively) | Ruling B-1 (**intra-engine** reuse, byte-identical) + Ruling B-2 (the hook's number is observability-only) + INV-5 |
| **R-2** | **The memo lies above the aggregate cap** (the estimator is order-dependent there, `daemon/loader.py:1534-1561`) | **HIGH** | Ruling B-10: the memo path is abandoned above the cap ⇒ the memo can never under-count (INV-1) |
| **R-3** | **The hash cost lands on the loop** — hashing a 500 k-token payload is O(payload) | **HIGH** (it would be a *new* peg) | INV-9: the hashing + the per-message encodes run **in the worker**; the loop only sums lookups |
| **R-4** | **The memo grows unbounded** | MEDIUM | bounded LRU + TTL (Ruling B-9); the memo is a process-wide dict like `daemon/compaction.py:2458` |
| **R-5** | **The special-token WARNING is skipped on a hit** | LOW (observability) | Ruling B-11: memoize the fact and re-emit |
| **R-6** | **The additivity probe is defeated** if the memo is ever non-additive | MEDIUM | INV-6: the probe stays as the guard (`daemon/compaction.py:1831-1844`) |
| **R-7** | **Sync helpers cannot await** (`daemon/compaction.py:1688`, `:1751`) | MEDIUM | the memo-backed `estimate_fn` is **pure/lookup-only**; misses are bounded (one small encode for a mutated message) |
| **R-8** | **The off-loop worker's own cost rises** (hash + per-message encodes) → the `slow` counter could rise | MEDIUM | M4 is a pass criterion; the worker is already 2 workers / 8 queue slots (`daemon/services/loop_offload.py:177-178`) |
| **R-9** | **The memo's value diverges from the estimator** if the estimator's shape changes (a new field read by `daemon/loader.py:1667-1706`) | MEDIUM | the key is derived from the **estimator's own projection** (Ruling B-7); the parity harness (M6) fails loudly if a new field appears. A **comment pin** at the key builder must say: "*every field the estimator reads belongs in this key*" |
| **R-10** | **Part A and B land together** → the soak is unattributable | HIGH (process) | Ruling B-0: B is a **later** commission with its **own** soak, measured against a **post-A** baseline |
| **R-11** | **A memo hit masks a payload mutation** (e.g. a tool result edited in place) | LOW | the key is content-addressed ⇒ a mutation is a **different hash** ⇒ a miss, not a wrong hit (Ruling B-8) |
| **R-12** | **The engine's `context.messages` differs from the hook's payload** ⇒ the memo is warmed for the wrong set | LOW | the engine's own off-loop pass warms the memo for **its** set; the two sets share their common messages, so the warm-up is reused, never wasted |

### 7.2 Abort the soak if any of these happen

1. **A single under-estimate is observed** (memo `<` the estimator's value) ⇒
   **immediate abort** (CLE risk — INV-1). Non-negotiable.
2. **The `EXACT=1` differential is not byte-identical** (INV-2).
3. **`compact_state` entries/hour rises** vs the post-A baseline (M2) ⇒ a
   decision moved; INV-5 is broken.
4. **The `slow` (deadline-exceeded) counter rises** vs the baseline (M4) ⇒ the
   memo made the off-loop path *slower*.
5. **The CLE fire rate rises** (M5).
6. **The dedup / stamp behaviour drifts** in any observable way (INV-5).
7. **p95 loop lag does not improve** **and** M3 (estimate latency) does not
   improve ⇒ Part B is not earning its complexity; do not proceed to the
   default-ON flip.
8. **The loop-side cost of the memo** (the snapshot copy, §3.4) shows up as new
   loop lag ⇒ the read path must be re-designed before any further soak.

---

## 8. Implementation checklist (for the later Part B commission)

1. New module `daemon/services/token_memo.py` — the bounded, content-addressed,
   lock-guarded per-message memo (+ `ENSEMBLE_TOKEN_MEMO_ENABLED` /
   `_MAX_ENTRIES` / `_TTL_S`).
2. New module `daemon/services/token_estimate_offload.py` — the shared
   off-loop wrapper (`estimate_messages_tokens_offloop` /
   `estimate_tokens_offloop`) with the **named** degradations and the
   conservative fallback.
3. `daemon/graph.py:12366` — re-point `_estimate_payload_tokens_offloop` at the
   new seam; behaviour and the `LOOP_OFFLOAD_ENABLED=0` fallback unchanged.
4. `daemon/compaction.py:3228` (`compact_state`) — hoist the partition; measure
   the two partitions **once** (off-loop + memo-backed); derive the dedup
   predicate and the obs line from them (Ruling B-1); add the hook's
   `llm_bound_payload_tokens` obs field (Ruling B-2).
5. `daemon/compaction.py:1688` / `:1751` / `:3621` / `:3683` / `:4211` — swap
   `estimate_messages_tokens` for the **memo-backed** `estimate_fn`.
6. Tests — the parity harness (M6), the `EXACT=1` differential, the
   additivity-probe guard, the memo bound/TTL/LRU behaviour, the
   degradation-named-reason behaviour, and the "memo OFF ≡ today's numbers"
   differential.
7. Soak — Arms A/B/C/D (§5.4) over ≥130 min each at fleet-like load.

---

## 9. Citation index (all verified at base `0e941e678`)

**Pre-call hook** — `daemon/graph.py:8878` (`PRECALL_COMPACTION_RATIO = 0.95`),
`:8931` (`_maybe_precall_compact_95`), `:9006-9010` (the O(1) pre-filter),
`:9032` (the off-loop payload estimate), `:9033-9035` (`precall_estimate_record`),
`:9051`/`:9092`/`:9099-9100` (the gate), `:9102-9113` (the obs DEBUG line),
`:9127-9129` (the checkpoint channel), `:9177-9186` (the `CompactionContext`),
`:9179` (the off-loop system-prompt count), `:9187` (the `compact_state` call),
`:9871`/`:10330`/`:10333`/`:10600`/`:10631`/`:10836`/`:10863` (the payload's
transient additions), `:12366-12415` (the off-loop helper + the conservative
fallback), `:12390-12392` (the inline kill-switch path).

**Engine** — `daemon/compaction.py:82` (the partition import), `:1688-1748`
(`select_compactable_groups`; `:1733-1736` the per-iteration estimate),
`:1751-1916` (`emergency_truncate`; `:1766-1772` the additivity requirement,
`:1790`/`:1802`/`:1814`/`:1852`/`:1869`/`:1879` the re-counts, `:1831-1844` the
additivity probe), `:1919` (`_truncate_batch_to_fit`), `:2161`/`:2288`/`:2292` (the floor replacement builder),
`:2458` (the count cache), `:2475-2513` (`precall_estimate_needs_refresh`),
`:2515-2522` (`precall_estimate_record`), `:2676` (`_last_effort_tail_truncation`),
`:2989`/`:3004` (the floor's hoisted/tail estimates), `:3228` (`compact_state`),
`:3284-3289` (the dedup window), `:3302-3315` (the dedup partition + predicate),
`:3333-3348` (the over-budget yield), `:3353-3355` (the dedup skip),
`:3369-3387` (the obs line), `:3399-3401` (the main partition), `:3414-3417`
(`injected_tokens`), `:3427` (`selectable_tokens`), `:3436-3454` (the stamp-only
skip), `:3477-3513`/`:3522-3554` (the over-budget predicates), `:3561-3565`
(`total_tokens`), `:3580-3587` (the threshold check), `:3593-3599` (the trigger
log), `:3615-3624` (the selection call; `:3621` the `estimate_fn`),
`:3641-3684` (the emergency path; `:3683` the `estimate_fn`),
`:3706`/`:4018` (`tokens_after`), `:4144`/`:4204`/`:4211` (the summarization
path).

**Partition** — `daemon/_content_hardening.py:254-287`; `:273-274` and
`:284-286` — `absorbed_notes` ⊆ `selectable` (the disjointness proof).

**Estimator** — `daemon/loader.py:1128-1131` (the chunked over-count),
`:1137-1154` (the fidelity contract), `:1155-1156` (the chunk defaults),
`:1158`/`:1164-1168` (the EXACT kill switch), `:1297`/`:1314` (the aggregate
cap), `:1361-1363`/`:1366-1393` (the special-token warning + its lock),
`:1396-1472` (`estimate_tokens`; `:1459-1468` the chunked path, `:1470-1471` the
exact `encode_ordinary` path), `:1475-1706` (`estimate_messages_tokens`;
`:1534-1561` the aggregate budget, `:1667-1706` the per-message loop, `:1683`
the `+4` overhead).

**Offload seam** — `daemon/services/loop_offload.py:23-37` (the pool/queue/
timeout/cache contract), `:93-100` (the opt-in policy), `:154`/`:156`/`:158`
(the named reasons), `:168-181` (the env keys + defaults), `:254` (`elapsed_s`),
`:515-525` (`offload_enabled` / `counters`), `:542-641` (`offload_call`;
`:593-608` the `slow` branch).

**Conservative bound** — `daemon/services/instance_messaging.py:186-234`
(`_conservative_history_token_bound`; `:202-205` the over-estimate proof);
`daemon/_token_encoder.py:72` / `:111-133` (`conservative_token_bound`).

**Config** — `daemon/config.py:2436` (`threshold = 0.80`), `:2437`
(`recent_message_window = 10`), `:2438` (`min_recent_window = 3`), `:2474`
(`target_ratio = 0.40`), `:2488` (`min_messages_before_compaction = 10`),
`:2489` (`summarization_chunk_threshold = 0.60`).

**Lag probe** — `daemon/services/wedge_capture/lag_probe.py:107-116` (the
percentile), `:110-121` (the histogram `as_dict`), `:124-129` (the probe),
`daemon/services/wedge_capture/watchdog.py:244`/`:432` (the driver),
`daemon/services/metrics_query/wiring/w1.py:94-147` (the metric registration).
