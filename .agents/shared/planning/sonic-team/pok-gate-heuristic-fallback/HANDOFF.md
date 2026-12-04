# HANDOFF — POK write-gate: CHECK + FIX (the Emperor's Part C fallback)

- **Commission:** POK write-gate CHECK + FIX (Emperor's fallback requirement) — `pok-gate-heuristic-fallback`
- **Lane:** sonic-developer (STANDARD path) — 2 modules, 2 sonic-coders, one parallel wave; then TWO closure rounds (reviewer minors + a tester coverage gap; then the owner-authorised residual close-out)
- **Project:** agents-ensemble (`83da04de-a410-4fb5-9e92-251a99d28a52`), base `01d271f81` (origin/latest)
- **Feature branch:** `sonic/pok-gate-heuristic-fallback` — merged code tip **`225c663b8`** (final evidence round; this HANDOFF commit sits on top)
- **Task worktree:** `/home/nea/ensemble-src-wt-pok-gate-fallback`
- **Merge order:** slot 1 `sonic/pok-gate-fallback-m1` → slot 2 `sonic/pok-gate-fallback-m2`, each `merge --no-ff`, **zero conflicts** (the disjoint file partition held)
- **Verdicts:** REVIEW **PASS** + TEST **PASS** → closure round 1 (the single allowed re-dispatch) → closure round 2 (owner-authorised residual close-out); all fixes landed and re-verified below.
- **Landing (owner-authorised; performed in this turn immediately after this commit):** the feature branch is **pushed to `origin` under its own name**, **merged to `latest` with `--no-ff`** (no force, no rebase of published history), and `latest` is pushed. The merge commit is the `origin/latest` tip visible in `git log origin/latest` (the exact sha is in the developer's final report). **STILL NOT AUTHORISED and NOT performed:** tag, release cut, `stage.sh`, promote, daemon restart, settings/schedule rows — those remain the owner's ceremony. The live daemon therefore still runs the OLD fail-closed code until that ceremony promotes it.
- **Live store:** untouched — no `pok_upsert` was executed against a live store; no POK row was written by this commission.

## Files touched across modules

**m1-gate** (branch `sonic/pok-gate-fallback-m1`; commits `07f0c9039`, `abcec83a2`, closure `e7159ddd`):
- `daemon/services/pok_gate.py`
- `daemon/services/pok_gate_timeout_resolver.py`
- `tests/unit/services/test_pok_gate_unit.py`

**m2-fallback** (branch `sonic/pok-gate-fallback-m2`; commits `54325c7cc`, `d4b2b3e38`, closure `f7c59fbe4`):
- `daemon/tools/pok.py`
- `tests/unit/tools/test_pok_gate_tool_unit.py`
- `tests/unit/tools/test_pok_tools_unit.py`
- *(declared scope deviation — isolated, labelled commit `d4b2b3e38`)* `tests/unit/tools/test_pok_curate_basis_unit.py`
- *(declared scope deviation — isolated, labelled commit `d4b2b3e38`)* `tests/unit/services/test_pok_trust_tier_unit.py`

**tester artifacts** (committed by the developer at the leader's request — a registered pack is the only gate-verifiable one; commit `1d4c25ca5`):
- `.agents/tester/PACKS.md` (the registration row for `pok_gate_heuristic_fallback_sonic_test`)
- `.agents/tester/RESULTS/sonic-pok-gate-heuristic-fallback-results.md`
- `test/packs/pok_gate_heuristic_fallback_sonic_test.sh` (mode `-rwxr-xr-x`)

**integration** (this lane):
- `.agents/shared/planning/sonic-team/pok-gate-heuristic-fallback/HANDOFF.md`

`daemon/services/pok_service.py` is **BYTE-UNCHANGED** — verified by blob identity at base AND tip (`0c462493a6e0d40dd2cca10b941895d14463faee`). No ledger model, migration, or `.sql` file was touched. **12 files** changed vs base.

## What changed

### Part A — diagnosis, with live evidence

**What the failure IS**

1. **DECISIVE — the shipped completion cap is below what the quick-group's reasoning members need.** `DEFAULT_GATE_MAX_TOKENS` was `1024`; the group fills `reasoning_content` first. Live journald (re-derived, 3 days): **128** × `[pok_gate] judge shape failure: reason=truncated alias=quick finish_reason='length' content_len=0 reasoning_len=4440..4579`, each followed by `judge unavailable (reason=truncated) — not retried` — i.e. **every** failure is this one shape. Measured: `reasoning_len` 3128–5125 chars at cap 1024; the reasoning **expands with the cap** (it is not a fixed size), so the cap must cover the **worst** member, not the average.
2. **REAL, OVER-BROAD — a complete verdict was thrown away.** `_factory` raised `POKGateUnavailable("truncated")` whenever `finish_reason == "length" OR not content`, discarding a **complete, parseable verdict that sat in `content`** (live probe #1: `finish=length`, `content_len=583`, VALID verdict JSON). Fixed: the factory now RECORDS the shape and RETURNS both fields; the classification happens after a parse failure.
3. **REQUIRED FOR A GROUP (not the observed failure) — the parser had no `reasoning_content` path.** `parse_verdict_payload` read only the content string, so a member that files the verdict in `reasoning_content` was unparsable by construction. Members differ: at cap 4096 the verdict landed in **both** fields (3/3), at cap 8192 one member put it in **content only**.

**What the failure is NOT**

- **NOT** "the verdict was present in `reasoning_content` and the gate threw it away" **at the live cap**: probe #2 at cap 1024 had **no** verdict JSON anywhere (the reasoning was cut mid-sentence). The intake's hypothesis "(c) with (a) decisive" is therefore **not supported at 1024** — it is supported only at the probe-1 shape (complete content + `finish=length`).
- **NOT a timeout**: measured per-call latency 12.3 s (cap 1024) and 17.2 s (cap 8192) against a 300 s per-attempt / 300 s wall budget — orders of magnitude inside it; the timeout path (reason `timeout`) never fired in the journal.
- **NOT a provider/transport error**: no `llm_error` shape-failure in the journal; HTTP 200 with a body.
- **NOT a prompt defect**: the same prompt produced a valid verdict on other calls (the group coin-flip — my own cap-1024 probe landed `finish=stop` with 983 chars of valid verdict JSON, while the leader's identical probes truncated).
- **NOT an alias/member misconfiguration**: the alias default stays the literal `"quick"`; `quick` is a load-balanced failover group whose members differ in reasoning shape.
- **NOT a store/fence defect**: the deterministic layer is healthy — a 49-char slug is refused `pok_slug_oversize` before the gate slot, `pok_reason_required` fires at the tool layer, and the R0 fence, the 240-char body budget, the active-entry cap and the family bound all run before the gate.

**MEMBER IDENTITY — not exposed (first-hand re-derivation, direct provider call, `model="quick"`, no POK write):** response header **names** = `content-length`, `content-type`, `date` (no `x-*` member header); body top-level **keys** = `choices`, `created`, `id`, `model`, `object`, `service_tier`, `system_fingerprint`, `usage` — **no member field anywhere**; `model` echoes the alias `"quick"`; `message` carries `annotations`, `audio`, `content`, `function_call`, `refusal`, `role`, `tool_calls` (+ `reasoning_content` as a non-declared extra). The **only** per-request discriminator is `response.id` (the proxy request id). ⇒ **the serving member is not attributable client-side**; the fix logs `response.model` (alias) + `response.id` + the shape (status, `content_len`, `reasoning_len`, `finish_reason`, `usage`) and **invents no member field**.

**GENERIC OR QUICK-SPECIFIC — generic.** The code path reads whatever fields the provider returns (content first, then `reasoning_content`) and classifies on the SHAPE (`finish_reason` / length / empty). There is **no alias-specific or member-specific branch**; the only alias-coupled constant is the default alias `"quick"` (`POK_GATE_MODEL`, unchanged). The reasoning path is therefore valid for **any** alias and **any** member of a failover group.

**ATTRIBUTION — the owner's explicit ask (closure M2).** Because the proxy exposes no member identity, **content-vs-`reasoning_content` is the only attribution the client can produce**: the gate now records `verdict_source` (`"content"` | `"reasoning_content"`) in the shape sink and logs it on the success path (`[pok_gate] judge verdict accepted: verdict_source=… alias=… response_model=… response_id=…`). A group member's answering style is therefore attributable in the journal, with **no** new ledger column and **no** new `GateVerdict` field.

### Part B — the patch

**m1-gate — the judge (gate module + resolver):**
- New frozen `JudgeAnswer(content, reasoning_content)`; `parse_verdict_payload` accepts `str | JudgeAnswer | mapping | object` — **content-first**, `reasoning_content` fallback, and only a CLOSED-SET-VALID candidate wins (an invalid verdict in `content` no longer blocks a valid one in the reasoning field). `_parse_verdict_with_source(raw) -> (payload, source)` names the winning field; `parse_verdict_payload` delegates to it (public contract unchanged).
- `_house_llm_call` returns `JudgeAnswer`, **records** the shape (adds `response_model`, `response_id`, `usage`, all `getattr`-read so absent-safe), and **no longer raises `truncated`**; gained a keyword-only `max_tokens_override`.
- `_call_judge_with_retry` classifies **after** a parse failure: `truncated` **iff** the parse failed AND (`finish_reason == "length"` OR both fields empty); otherwise `unparsable`. A **complete parseable content with `finish_reason="length"` is ACCEPTED**.
- **One-shot escalation on `truncated`**: the single retry (GATE_MAX_RETRIES stays 1 — at most **two** attempts, no loop) is escalated: a larger cap `min(max(2·cap, cap+2048), MAX_GATE_MAX_TOKENS)` **when the resolved cap is below the clamp**, plus a **JSON-only clause** on the SYSTEM prompt (`JSON_ONLY_ESCALATION_CLAUSE`). With the new default at the clamp, the cap cannot grow and the clause is the lever — and the journal now **says so** (closure M4: one INFO line `[pok_gate] escalation: cap at the clamp (…) — the JSON-only clause is the lever`, emitted only on that branch).
- `DEFAULT_GATE_MAX_TOKENS` **1024 → 8192** (the `MAX_GATE_MAX_TOKENS` clamp) — the honest worst-member value: at cap 4096 the worst member consumed **3828/4096 (~7 % headroom)**, at cap 8192 the worst measured completion was 1430 tokens at ~17 s. `POK_GATE_MAX_TOKENS` stays the operator override (MIN 64 / MAX 8192 unchanged). **The resolver caches the value at first use, so the new default applies on the NEXT PROCESS START (the promote) — no operator env var is needed.**

**m2-fallback — the Emperor's Part C requirement:**
- `build_heuristic_fallback_verdict(...)` — a module-level **pure** function: it re-verifies slug shape, slug size, the R0 body fence and reason presence and raises the **typed** `POKError` when one fails (**never admits a broken write**); it also **validates `unavailable_reason` against `POK_GATE_UNAVAILABLE_REASONS`** (closure M1 — an unknown value raises the typed `pok_gate_unavailable_reason_invalid` and never an admission, so the marker can never be laundered into the reason slot); otherwise it returns `ACCEPT` / family `reason` / `confidence=None` / `model_alias="heuristic"` / `rule_applied="heuristic-fallback"` / `unavailable_reason=<reason>` / a fresh `gate_id` / `advisory=(not enforcement_on)`, with the marker prefix built from the constant `POK_GATE_HEURISTIC_FALLBACK_MARKER`.
- `_gate_fn` — on `POKGateUnavailable` in **BOTH** modes: `gate_state["unavailable"] = exc.reason`, build the heuristic verdict, log the **decision**, return it. This **replaces** the enforce-mode `raise` (D2 fail-closed) and the shadow-mode `verdict=None` gap row — in SHADOW the write already proceeded; what changes is that the ledger now records **what the deterministic checks would have decided**.
- **Audit + counter (closure M3 — counter accuracy):** the gate-time line is now a **decision** (`[pok_gate] heuristic-fallback decision: unavailable_reason=… project=… slug=… mode=…`) and it fires even when a later guard (a pinned/curated supersede) refuses the write; the **counter increments at COMMIT** (in `pok_upsert`, after the write actually succeeds, keyed by the same unavailable reason), so a refused write leaves the counter **unmoved** while the decision line still appears. `HEURISTIC_FALLBACK_COUNTER` / `heuristic_fallback_counts()` keep their names.
- **Tool response (ADD-only)**: `admission="heuristic-fallback"` + `unavailable_reason` — a fallback admission never reads like an LLM acceptance.
- **Ledger markers with NO schema change**: the ledger has **no** `model_alias` / `rule_applied` / `unavailable_reason` columns and gains **none**; the marker rides `judge_explanation` and `confidence = NULL`. **Both** the ADMISSION row (`_append_verdict_row`) and the EXECUTION row (the service's `_execution_ledger_row`) carry it.
- **Curator query** (documented beside the builder): `SELECT project_id, candidate_slug, verdict, judge_explanation, confidence, created_at FROM pok_write_gate_ledger WHERE judge_explanation LIKE '[heuristic-fallback]%' ORDER BY created_at DESC;`. **The `[heuristic-fallback]` PREFIX on `judge_explanation` is the discriminator**; `confidence IS NULL` **corroborates** it but does not define it — a judge payload that simply omits `confidence` also parses to `None`, so a NULL confidence alone is not proof of a heuristic admission.
- The four unavailable reasons keep their tokens and their meaning (`timeout` | `truncated` | `unparsable` | `llm_error`); `heuristic-fallback` is the **admission marker only** and is never an unavailable reason. The `POKGateUnavailable` catch in `pok_upsert` is kept as a safety net with its reason token intact.

### The cap-expansion safety property (the actual safety chain of this fix)

**8192 is the CLAMP, not a guarantee that no member overflows.** The property this fix provides is a *chain*, stated here as an explicit property rather than left to be inferred from three separate parts:

> **When the worst group member still overflows at 8192 tokens, the write is never lost and never silently mis-adjudicated:**
> **(a)** the **content-first** path accepts a COMPLETE parseable verdict **even at `finish_reason="length"`** — a verdict the member finished before the cut is used, not discarded (the live probe-1 defect);
> **(b)** the **one-shot escalation** has nowhere left to grow — the cap IS the clamp — so the **JSON-only clause is the lever**, and the journal says so (the `cap at the clamp` INFO line);
> **(c)** if both attempts fail, the **code-logic fallback is the floor that cannot fail** — the write is decided by the deterministic admissibility checks and recorded as a `[heuristic-fallback]` admission, distinguishable from an LLM acceptance.

The chain — content-first acceptance → clause-only escalation → deterministic floor — is the fix's safety property. No single part carries it alone: (a) alone would still lose a member that keeps reasoning past 8192; (b) alone would lose a completed verdict; (c) alone would silently absorb a truncation the judge could have handled. Measured context for the clamp: the worst observed completion was 3828 tokens at cap 4096 (~7 % headroom) and 1430 tokens at cap 8192, at ~17 s latency — 8192 covers every member observed to date, and the chain covers the member that tomorrow it does not.

### Part C — the fallback's bias, residual risk and mitigations

**THE BIAS (stated plainly): ADMIT-WHEN-ADMISSIBLE.** When the judge is unavailable the write is admitted **iff the deterministic admissibility checks pass** — the alternative (fail closed) loses legitimate writes on every call for as long as the provider group is degraded, which live was every call for three days.

**What can get in that should not:** semantic junk; near-duplicates (semantic redundancy the judge owns); R-RET mismatches (a slug/body pair the judge would have flagged for renaming); wrong-family facts; anything the judge's rules (R1 boundary / R2 rolling / R3 durability / R4 redundancy / R5 scope / R-PROV / R-RET) would have rejected. The fallback decides **admissibility, never semantics**. The near-duplicate case is now pinned by a test (closure item 6a): a similar-but-not-identical body is **admitted and FLAGGED** — the marker on the ledger rows, the envelope's `admission`, and the counter are what make it visible.

**What mitigates it:** (1) the **marker** — `[heuristic-fallback]` on `judge_explanation`, `confidence` NULL, `model_alias=heuristic`, `rule_applied=heuristic-fallback`, plus `admission`/`unavailable_reason` on the envelope — a store reader always tells code-decided from LLM-judged; (2) the **durable ledger query** above — every fallback admission is enumerable by a curator; (3) the **curator's re-judge** (`pok_curate` / archive) remains available; (4) the **spike audit** — the structured decision line (at gate time) plus the counter (at commit, keyed by reason) make a provider-degradation spike visible in the daemon log; (5) the **upstream fences are NOT weakened** — they run before the gate slot and (for the supersede leg) after it, so a structurally broken write still gets its typed refusal. The tool path now proves the slug-shape and oversize-slug refusals **through the tool** (closure item 6b): the service refuses them before the gate slot, the fallback never fires, and the counter does not move.

**Residual risk:** a degraded provider silently becomes a semantic blind spot — while the group stays down, every write is admitted on admissibility alone and the marker is the only signal. Restricting the fallback to a window or to a curator-approved subset is **not** implemented here (out of scope; the Emperor's ruling is unconditional). The fallback also does **not** seed the standing-defect residual rows (they are the judge subsystem's dispositions, written the first time the gate judges) — on a permanently degraded project they stay unseeded until a real judgement.

**Timeout value and why:** **300 s per attempt AND a 300 s TOTAL wall** (the Emperor's 2026-11-25 five-minute ruling; env-tunable via `ENSEMBLE_POK_GATE_TIMEOUT_S` / `ENSEMBLE_POK_GATE_WALL_CLOCK_S`, clamps 10–360 s / 30–1800 s). A timeout produces the **same** deterministic fallback (reason `timeout`) and never hangs the write: the wall bounds every request because the client timeout is re-derived from the **live remaining deadline** on every facade attempt. Measured per-call latency: **12.3 s** (cap 1024), **17.2 s** (cap 8192), 12–15.5 s in the leader's probes — far inside the budget.

### Tests and results (merged tree, tip `225c663b8`)

| Run | Result |
|---|---|
| `pytest tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/tools/test_pok_tools_unit.py` (the **combined** suites) | **216 passed** (206 at the first merge + 7 in closure round 1 + 2 in closure round 2 + 1 final evidence node) |
| `bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh` (the **registered** pack) | **RESULT: PASS** (216 passed) |
| `pytest tests/unit -k pok` (full POK surface, final merged code tip `225c663b8`) | **704 passed, 2 failed** |
| `pytest tests/unit -k pok` (same sweep, **base `01d271f81`** — base blobs of the changed files restored in place) | **653 passed, 2 failed** — the **SAME two** failures |
| M1 mutation check | 8 mutations (drop reasoning fallback / always-truncated / always-unparsable / no escalation clause / no cap escalation / no response fields / retry-budget 3 / default cap 1024) each turned the suite **red** |
| Live store / PG / boot / promote | **none** — no live `pok_upsert`, no store write, no PG round-trip, no boot smoke |

The two failures are **PRE-EXISTING at base and NOT caused by this change**: `tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant` (a stale pin — ari's `tools.allow` tail gained `dynamic-skill`) and `tests/unit/tools/test_pok_explicit_scope_unit.py::test_audit_line_names_the_read_tool` (order-dependent — it passes in isolation). Both are out of scope here.

## What is UNTESTED

**From m1-gate:** the live-LLM integration path (skipped — no `OPENAI_BASE_URL` / `OPENAI_API_KEY` in the coder's shell); the escalation against the **real** quick-group alias (the JSON-only clause and the 8192 cap are proven only against fakes); the 8192 default's effect on real latency and answer quality (measured live per the brief, not re-measured by the module).

**From m2-fallback:** no live/PG run (no live store touched, no promote); no boot/`livez` sweep; the counter's metrics surface has **no live consumer** yet; the service-side slug-validation ORDERING is not independently exercised beyond the tool path (the tool-path refusals are proven, the service's internal order is not). (A live `pok_upsert` of the coder's own lesson was ATTEMPTED and **refused by the LIVE gate** — reason `truncated`, the live daemon still runs the old fail-closed code — so **no POK row was written**.)

**Integration seams the merges created (unexercised):**
- the M1 judge changes × the M2 fallback seam — the fallback path never runs against M1's `JudgeAnswer`/`verdict_source` path in a live call (fakes only);
- the **end-to-end** path (real judge → real store → real ledger rows) was never exercised against a live store or PG — no PG round-trip, no boot smoke, no promote;
- the **ENFORCE-mode live behaviour** (`pok_gate.semantic_enforcement=true` + a degraded provider) is not proven live;
- the **8192 default's live effect** — the resolver is cached at first resolve, so it applies only after the next process start;
- the **attribution** (`verdict_source`) has never been observed on a **live** judge answer — the journal line exists but no live call has produced it yet;
- the two pre-existing failing tests in the POK sweep are **not** fixed here (out of scope).

## Known risks

**Module risks (as reported, carried forward):** the escalated retry spends the **same single retry** as a plain retry — a truncated answer gets one chance, then falls to the caller's deterministic logic; the 8192 default is cached at first resolve (restart-read); the fallback decides only admissibility, never semantics; the fallback does not seed the standing-defect residual rows; the counter has no live consumer; the old fail-closed pins were **renamed** (`TestFailClosed` → `TestUnavailableJudge` — the legacy node ids are quoted in the class docstring; no external references exist).

**Closure risks:** the counter now moves at COMMIT, so a decision that never commits (a pinned/curated supersede refused after the fallback decided) shows in the journal but **not** in the counter — the two surfaces now answer different questions on purpose (decision vs admission); the gate-time logger has ONE name, `record_heuristic_fallback_decision` (daemon/tools/pok.py:422, called at :1209) — the earlier `record_heuristic_fallback_admission` definition and its alias were **DELETED**, the function is new in this commission, so no pre-existing caller and no stale symbol exists, and the increment lives in `increment_heuristic_fallback_counter`; the new log wordings (`verdict_source=…`, `escalation: cap at the clamp …`, `heuristic-fallback decision: …`) are **not** pinned strings — if a grader expects an exact phrase, that is a one-line follow-up, not a re-design.

**Merge / integration risks:** every merge landed with **zero conflicts** (the disjoint file partition held — the one deviation was two test-fixture files inside M2's module, not a source collision); the M2 fixture change is **in** the merge and a reviewer must accept it (the ledger table is schema — `create_all` plus the `20261124_060000` migration — so every tool fixture must carry it; the precedent is "new-evidence-leg-needs-fixture-table"); the M2 test-class rename could break an external selector that referenced the old node ids (checked: none exist).

**Process risk, recorded honestly:** during M1's FIRST revision the coder ran `git stash push` (this lane's brief forbids **any** stash) to probe base behaviour; it popped the stash immediately and verified the diff byte-identical. Verification shows the repository's **39 pre-existing foreign stashes intact and no residue** (a stash `drop` rewrites the reflog). Contained to ~1 minute, self-disclosed, no other lane affected — filed as anomaly `3a34ec96`. The closure briefs repeated the prohibition explicitly. A second anomaly, `607119cb`, records a **mid-review surface swap** (contained; the tree was re-verified clean against the then-tip `4a4f1cb8d`) — carried for the record, no action required.

**Operational risk for the next lane:** the live daemon remains **broken** until this branch is promoted (`pok_gate.semantic_enforcement=true` + a degraded provider = every POK write refused — the M2 coder hit it live). And the host ran at **100 % disk** during this commission: module worktrees were materialized **sparse** (`daemon/` + `tests/` + root files ≈ 101 MB each, per-worktree config only) and tests ran on the **shared interpreter** — a full checkout of this repo is ≈ 413 MB plus a 237 MB venv.

## How to verify

On the merged tree (branch `sonic/pok-gate-heuristic-fallback` @ `225c663b8`):

```
cd /home/nea/ensemble-src-wt-pok-gate-fallback

# 1) the three key files — expect 216 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_pok_gate_unit.py \
  tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/unit/tools/test_pok_tools_unit.py -q -p no:cacheprovider

# 2) the REGISTERED pack — expect RESULT: PASS
timeout 300 bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh

# 3) the full POK surface — expect 704 passed, 2 failed (both PRE-EXISTING at base)
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit -k pok -q -p no:cacheprovider

# 4) the pre-existing-failure claim: restore the base blobs of the changed
#    files, re-run (3), then restore the merged tree
#    git checkout 01d271f81 -- <the changed paths>  → expect 653 passed, 2 failed (same two)
#    git checkout HEAD -- <the changed paths>

# 5) the byte-unchanged claim
git diff --stat 01d271f81..HEAD -- daemon/services/pok_service.py   # expect EMPTY
```

**Live provider probe (no store write)** to confirm the new cap's shape: a direct call to `model="quick"` at `max_tokens=8192` with the real `build_judge_prompt` → expect `finish_reason=stop`, the verdict JSON in `content` (and often in `reasoning_content` too), `completion_tokens` ≈ 1300–1500, latency ≈ 17 s, and — on the merged tree — a `[pok_gate] judge verdict accepted: verdict_source=…` line naming the field that carried the verdict.

**Fallback durable record:** the curator query in Part C — every heuristic-fallback admission is a `pok_write_gate_ledger` row whose `judge_explanation` starts with `[heuristic-fallback]`.

## Bash-raises used

**none.** Every bash command stayed inside the `[sonic-bash-rule-v1]` default (≤ 600 s): the longest were the `-k pok` sweeps (115 s merged / 48 s base) and the provider probes (≈ 30 s each). (The 300 s timeout that emptied this commission's single knowledge read was the `explore` tool, not bash — anomaly `9958bcf3`.)

## Complexity self-assessment

**MEDIUM** — the verdict was reached before any dispatch, from the plan, and it was **not** softened by the closure.

Why medium and not high: the commission's design questions were all pre-answered by the owner rulings (the cap value and its headroom argument, the one-retry-not-a-loop escalation budget, the closed reason-token set, the ledger marker shape, the fallback's bias and mitigations); the change touched 3 source files and 5 test files; no schema, CHECK constraint, alias default, or service file was modified; the two modules partitioned cleanly and **every merge landed with zero conflicts**, which is the split doing its job. The depth is parsing/classification, a one-shot escalation state machine, and one policy change (fail-closed → admit-with-audit) that the Emperor ruled explicitly together with its mitigations — a policy change with a stated bias and a durable audit trail is ordinary work at this size.

Cost that actually bit: M1 needed **one** revision bounce in the first pass (the proofs were missing and two load-bearing WHY docstrings had been deleted — my only bounce, inside the leader's max-1 re-dispatch rule), and M2 needed a **fixture** fix outside its brief (two files, 7 lines each) because Part C makes an unavailable-judge write carry its transactional EXECUTION ledger row — every tool fixture that exercises a judged write must now carry the ledger table. The closure rounds added proof nodes (206 → 216 combined; the final evidence round added the post-gate pinned-refusal node that proves the counter-at-commit behaviour — decision line fires, counter unmoved, no write). Two of the closure fixes ARE behaviour changes, both inside the closure brief and both stated plainly here: **M1** — `unavailable_reason` is now validated against the closed D2 set, so an unknown reason raises the typed `pok_gate_unavailable_reason_invalid` instead of being admitted (a new typed refusal is behaviour, even though it can never fire from a legitimate path); **M3** — the counter moved from gate time to commit time, so a decision that a later pinned/curated guard refuses is no longer counted as an admission (the journal line still fires; the counter no longer over-counts). The remaining closure items (M2 attribution, M4 log line, the comment doctrine, the naming unification) are instrumentation/documentation and change no outcome. Closure round 2 also proves the typed refusal end-to-end (direct + tool path: typed envelope, NO write, NO ledger row, counter unmoved) and unifies the gate-time name to `record_heuristic_fallback_decision` (the old `…_admission` definition and its alias are deleted).

**No handover was raised and no override was applied** — the verdict stands as recorded.
