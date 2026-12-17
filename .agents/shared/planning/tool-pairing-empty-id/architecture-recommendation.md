# Architecture Recommendation — tool-pairing-empty-id (independent verdict at HEAD)

**Lane:** `feature/tool-pairing-empty-id` · **Worktree:** `/home/nea/ensemble-src-wt-tool-pairing-empty-id`
**HEAD verified:** `f7149382f813725f63fcd339fa36940b70b636d9` (= `origin/latest`, pyproject 0.32.82; tracked tree clean at dispatch)
**Date:** 2026-12-16T22:52Z · **Author:** Architect (controller) · **Mode:** Standard Design, multi-dimensional fan-out (4 read-only workers)
**Run status:** `DEGRADED — skill bank miss (trade-off-analysis / data-flow-design / resilience-design / structural-design)`; analytical lenses were embedded in the worker prompts instead. Anomaly `f3c7e61d` filed.
**Worker instances:** W1 semantics `7b052adf-441f-407b-a284-4cc514c1a24d` · W2 coverage `6ae9fca8-6582-4cda-a074-3eaed3e85ad8` · W3 classifier `21f5d03b-5e1f-4f9e-a457-ddd1c7eafcc2` · W4 blast radius `cae63c2d-4f47-493e-ac67-2c8f340c3b89`
**Method:** every claim below was read in code at HEAD by a worker and is cited `file:line`. Where a worker could not verify, the seam is listed in §9 — no conclusion was manufactured. Worker attribution (W1–W4) is kept so each finding can be traced to its evidence base.

---

## 0. Summary verdict

**Keep candidate (c) RE-ID + ANSWER — do not switch semantics — but the plan is not landable as written.** The empty-id core is the right design and is scan-only on a healthy turn. However, the independent read found **eight blocking defects**: the fresh-path re-id is unreachable for the realistic Shape-A response because the W4 call site reads `tool_calls` only (B1); the pairing-error matcher is unreachable on the live channel because the live 2013 arrives as a bare `openai.APIError`, not a `BadRequestError` (B2); the post-compaction and I5 persistence story is mechanistically false (B3); the S1 "in place via `model_copy`" wording is self-contradictory and the wrong variant breaks object identity (B4); probe leg L2 flags a violation no heal can fix (B5); H3 alters turns HEAD calls clean and may drop the real answer (B6); (c) ships two results for one id on every mid-history phantom (B7); and a pre-existing stale-sentinel `ValueError` sits on the exact C2 return the lane's persistence rides (B8). Four hunk families (H2, H3, T2.3, T2.4) are not kill-switch gated, so SC8 ("byte-for-byte") is false for the lane as a whole. All are fixable inside the chosen semantics with named amendments (§7).

---

## 1. Verdict per focus area

### 1.1 SEMANTICS — keep (c), with amendments

**Would I choose differently? No.** Across the five axes (c) wins on Scalability, Maintainability and code Cost; its Risk is Medium (first-ever synthetic id on the wire + double-answer), versus High for (a) and Medium-behavioural for (b) (W1, §6 table). (b) is the fallback only if the single flipping assumption fails — *the gateway accepts an arbitrary opaque non-empty `tool_call_id` and tolerates a second result for the same call* — in which case apply (b)-strip to mid-history **invalid-only** phantoms (execution impossible there: `langgraph/prebuilt/tool_node.py:1241-1250`) and keep (c) for the fresh executing path (W1).

What the stress test found:

- **U1 is under-weighted, not "low-risk".** The four known bodies (`daemon/llm_error_classifier.py:473-478`) are all role/pairing complaints and say nothing about id format; the canonical live body is a *params-validation* error (`tests/integration/test_tool_pairing_original_symptom.py:86-87`). "The declaration itself passed validation" (`semantics-decision.md:25`) is not established — a gateway that checks id format after pairing produces the identical body (W1). Moreover **no synthetic `tool_call_id` has ever shipped from this fleet**: every stub reuses the provider's own id (`tool_pairing_history.py:344`, `graph.py:569`, `instance_messaging.py:554`) (W1). In-repo, nothing assumes an id shape (zero `call_`-prefix/length/regex handling in `daemon/`; the only slice is display-only `services/long_tool_nudge.py:1153`) (W1, W4). → adopt a **provider-shaped** synthetic id (`call_` + 24 hex derived from `sha256(msg.id|ordinal)`), zero cost, removes the id-format class of U1; keep the forensic marker in `additional_kwargs` (M2).
- **Information preservation — honest text is wrong for `tool_calls`-field entries.** After re-id, a `tool_calls`-field entry has a normal id, so `_extract_invalid_only_ids` (`:288-312`) does not see it as invalid and the model receives `PARTNER_SYNTH_TEXT` (`:135-138`) — *"[Tool execution interrupted (daemon restart/crash) — result unavailable]"* — a **false cause** for a call the proxy mangled and that never executed. `invalid_tool_calls`-field entries correctly get `PARTNER_SYNTH_INVALID_TEXT` (`:156-161`) via the `:563-567` selection (W1). → add a third re-id-provenance text (M9). The pre-step must run **before** Phase 1 or `:523` routes on pre-re-id ids (W1).
- **Determinism holds where the plan says, and breaks where it is silent.** `.id` is stable across checkpoint round-trips (`langchain_core/messages/base.py:135`; serializer carries it `langchain_core/load/serializable.py:222-232`; `add_messages` mints only for `None`, `langgraph/graph/message.py:202-208`) (W1). The collision loop "bump k until free" is **non-idempotent** when a prior re-id did not persist: heal #2 sees `tc-synth-{hash}-0` in the payload (the stub's `tool_call_id`) and mints `-1`, orphaning the first stub (W1). → the loop must exclude ids derived from this message (M6).
- **Two empty ids in one message are closed by construction** (k=0/k=1; wire order `tool_calls` then `invalid_tool_calls` matches the ordinal, `langchain_openai/chat_models/base.py:339-344`) (W1). **But Shape B still declares `call_abc` twice** (present in both fields) and nothing in the plan de-duplicates a *declaration* (H2 dedupes the id set, not the wire array) — the `duplicate tool_call id: call_abc` family survives and W2 cannot heal it (L2 only flags it) (W1). Note Shape B is representable (checkpoint/hand-built) but not produced by langchain-openai's per-raw-call split (`langchain_openai/chat_models/base.py:193-202`; `langchain_core/messages/ai.py:302-345`) (W4).
- **Replay of persisted phantoms on live:** the tail guard (`graph.py:508-510, :546-556, :552-554`) and the enqueue-seam guard (`instance_messaging.py:508-509, :539-559, :542`, head prepend `:571`) can mint a stub for the non-empty **sibling** in Shape B and **compose** with S1 (adjacent insert `graph.py:575-578`; W1 then sees the sibling answered). `ToolMessage(tool_call_id="")` **is** constructible (`langchain_core/messages/tool.py:67`, validator `:90-133` coerces, never rejects `""`) (W1).
- **Kill-switch blast radius:** OFF restores the empty-id *blindness* for exactly the three gated items; persisted synthetic ids are benign under OFF (no `tc-synth` special-casing in `daemon/`; the stub id `partner-synth-tc-synth-…` is still recognised by `_is_partner_synth` `:348-361`) (W1). **But H2/H3/T2.3/T2.4 are ungated** (D5, `decisions.md:15`) → SC8 "restores today's blindness byte-for-byte" (`plan-overview.md:181`) is false as a whole-lane statement (W1, W4). → gate them or reword (M1). The switch is boot-time (config-resolution) — a U1 refusal needs a restart, not a flag flip (W1).

### 1.2 PRE-SEND INVARIANT COVERAGE — TRUE WITH EXCEPTIONS (wire) / FALSE (persistence, one send path)

**Wire level — holds for all five agent-loop invoke sites.** Every site passes `_ensure_full_history_pairing` immediately before its invoke and **nothing mutates the payload in between** — verified for all five gaps, not just `:10789→:10807` (`:3919→:3930` log block `:3922-3929`; `:10835→:10865` arms + predicate; `:11243→:11276` log block `:11246-11255`; `:11290→:11305` arm `:11293-11301`) (W2). Exhaustive census of `daemon/graph.py`: `current_llm.` → exactly the five sites; `:2083` (loop-repair text summarizer) and `:13701` (Watchover) are the only other invokes (W2).

**Escaped send path — the Watchover evaluator (`graph.py:13701`).** It ships real typed `AIMessage`/`ToolMessage` delta history (original types preserved `:13622-13624`; payload built `:13619-13640`; `_delta_max` slicing `:13593-13596`) with **no choke point**. Consequence bounded today — a 400 becomes fail-closed "mistake" verdicts (`:13757-13777`), not a turn brick — but the plan's five-site census (§5.1) is incomplete as a *send* census (W2). Adjacent: the watchover path mints `ToolMessage(tool_call_id=tc.get("id",""))` at `graph.py:14300` — an empty `tool_call_id` that HEAD's heal keeps; under S1 it is fixed only if adjacent to its declaring AIMessage (W1).

**Fresh-response path — no divergence, but a hole at the entrance.** No state write of `response` before W4; nothing consumes its `tool_calls` before W4 (`should_continue` routes on committed `messages[-1]`, `:5027-5030`); no early return between invoke and `:11736` (the only agent-node early return `:9804` fires at node entry and persists a text-only terminal); the W4 return value **is** used — the helper mutates `new_ai_message.tool_calls` in place and returns the SAME object (`:919-924, :963-977`), which is what rides `outgoing` (`:11773/:11780/:11783/:11795`) (W2). **But the call site gates on `response.tool_calls` truthiness (`graph.py:11736`)** and the sweep reads `tool_calls` only (`:918`) → a Shape-A response (`tool_calls=[]`, `invalid_tool_calls=[…]` — the realistic shape, `research/seams-at-head.md:82-89`, and the only shape langchain-openai produces) **never reaches W4** (W1, W4; mechanics confirmed by W2). → B1.

**Persistence level — false on the post-compaction path and I5.** The `:11243` pre-heal is log-only (`:11246-11255`, no arm); `:10789` is in the try body and `:11243` in the `except ContextLengthExceededError` handler (`:10930`) — Python never re-runs the try body after a handler, so ":10789 same channel objects" (`plan-overview.md:220`) is wrong; the handler rebuilds its payload from `aget_state` (`:10945-10946`) and again after the seam write (`:11151-11152`) — fresh copies (W1, W2, W4). I5 (`:3919`) is a **second** no-hop site the plan never lists (W1, W2, W4). → B3.

**Compaction W3:** on the *emergency* path the heal persists via channel replacement (`compaction.py:1916` → `:3691-3696` → `graph.py:11095-11102`); on the **normal** compaction path there is no heal, so the persisted replacement can carry falsy-id entries verbatim and `:11243`'s heal of them is payload-only (W2). The group snap (`:2096`) is a cut-index adjuster, not a send path (W2).

### 1.3 CLASSIFIER SIGNATURES — do not ship any literal as-is; do not land Phase 3 before the channel fix

**Decisive finding: the matcher is unreachable on the live channel.** `_matches_pairing_invalid` is called at `daemon/llm_error_classifier.py:1003` **inside** `except openai.BadRequestError` (`:990`), while the live 2013 arrives as a **bare `openai.APIError`** raised by the SDK's SSE decoder (`openai/_streaming.py:87-99, :95-99`; streaming default ON, `config.yaml:46`). Proof: the live daemon log `/home/nea/agents-ensemble/data/logs/ensemble.log.1:15410` shows `[LLM] Non-retryable API error: openai: invalid params, tool call result does not follow tool call (2013)` — a line emitted only at `:1059` (bare-APIError branch) — with **zero** `BadRequestError` and **zero** `[LLM] Tool-pairing-invalid` lines across `.1`/`.2` (~64k lines, 2 days) despite live 2013 events (W3). Consequence: appending literals changes nothing on the fleet; the canonical body is terminal-on-arrival for a *routing* reason, not a signature reason; the plan's R1 mitigation ("the three new signatures catch the rejection reactively") is void as written; the e2e test T3.6 (`phase3-plan.md:33`) specifies a `BadRequestError` and would certify a matcher production never reaches (W3). → B2.

Per signature (W3):
- **#1 `"duplicate tool_call id"` — do not ship.** Zero provider-body hits; its only in-repo citation is a phrase the repo itself corrected as a false positive (`graph.py:11694-11699`; `tests/unit/tool_pairing_history/test_full_history_heal.py:41-48` — a 12-char-prefix grouping, not a gateway body), and that spelling is `tool_call_id`, which #1 does not match. The underscore spelling exists only in a test-authored mimic (`tests/unit/services/test_d1_seam_langgraph_2013_mimic.py:47-51`).
- **#2 `"tool result's tool id"` — do not ship as-is.** ASCII-apostrophe-only; misses `’` (U+2019), `tool result tool id`, `tool_result's tool_id`.
- **#3 `"tool call id is invalid"` — do not ship as-is.** Exact word order only; misses `invalid tool call id`, `tool_call id is invalid`, `not valid`, `empty`.
- **Missing family:** the repo's own gateway-mimic shape `must be followed by tool messages for every tool_call id` and `unanswered tool call` match no literal (W3).

False positives (W3): #3 on an unhealable id-format body costs one full provider call (timeout 610 s, `config.yaml:25`) then reraise — bounded. **No 5xx/transient regression from the current design** (matcher only on 400s); *but* once the channel fix extends the check to the bare-APIError branch it **must** sit after `_matches_usage_limit` (`:1052`) and `classify_transient_apierror_body` (`:1055-1058`), immediately before the terminal re-raise (`:1059`). The plan's disjointness claim is false: the config validator (`config.py:2257-2283`, `:2268-2270`) knows only the single canonical bad-params shape, not the three new phrases (`semantics-decision.md:132`). D16's premise ("the code is not available in a stable form", `decisions.md:26`) is mechanically wrong — `e.body` and `e.code` are available (`openai/_exceptions.py:39-63`; `_client.py:416-418`; `_streaming.py:98`); on the 400 channel `str(e)` is the whole JSON envelope (`_base_client.py:411-419`), so match the **extracted provider message** (`e.body["message"]`, fallback `str(e)`).

Normalization proposal (W3, applied to lowercased text with `_`→space, whitespace collapse, `’‘´`→`'`; the four pinned literals stay byte-identical and are matched first on the raw string):
- R1 `\bduplicate tool call ids?\b` — accepts `duplicate tool_call id`, `duplicate tool call id: `; rejects "duplicated tool call", "duplicate function name".
- R2 `\btool results?(?:'s)? tool id\b` — accepts `tool result's tool id`, `tool result tool id`, `tool_result's tool_id` (normalized); rejects "tool result id".
- R3 `\btool call ids? (?:is |was )?(?:not )?(?:invalid|malformed|empty|missing|not valid)\b` **or** `\binvalid tool call ids?\b` — accepts the id-format family; **deliberately rejects** `tool call arguments are invalid` (args/schema bodies are unhealable).
- R4 `\btool calls? (?:must|has to|should) be followed by\b` **or** `\bunanswered tool call\b` — the missing family.

Harvest diagnostic (closes U2/U14) — the plan has no task for it: today's only capture is `_truncate_error` at ERROR, 300-char cap (`:33`, `:36`), mixed with all 400s, and logs rotate. Add a bounded WARN when a body is unmatched **and** matches `tool[ _-]?call|tool[ _-]?result`: message ≤200 chars + `type(e).__name__` + `e.code` + sha256 prefix of the full message — no args (they echo tool payloads) (W3).

Proof-of-live (W3): **provisional** = no verbatim live body ⇒ ship only with the PROVISIONAL label, the harvest WARN live, and the bounded-retry contract proven. **Verified live** = (i) verbatim body captured from a live log (file:line + ts), (ii) replay test on the **observed exception class** (bare `APIError` with `body={"error":{…}}`) ⇒ `ToolPairingInvalidError`, (iii) second-failure reraise asserted. At stage time with no body: ship the normalized family as PROVISIONAL with the harvest live; do **not** gate the canary (the canary produces the body); add a **separate** kill-switch for the signature family (D5's switch covers re-id semantics only). P0/T0.3 (`phase0-plan.md:18`) must record "U2 capture: NOT OBTAINED" for all three literals — zero hits across six log files (W3).

### 1.4 BLAST RADIUS — "nothing changes" holds for the empty-id core; four hunk families are not confined to the lane

| Hunk | Engages when | Healthy-turn delta | Switch-gated? | In the empty-id lane? |
|---|---|---|---|---|
| F1 `rewritten_messages` field | always (dataclass) | none-but-repr (keyword-only construction `:458/:461`, `graph.py:690`; no `asdict`/eq/repr use) | n/a | yes |
| F2 `_iter_falsy_id_entries` | only when called | none | n/a | yes |
| F3 H2 union dedupe | same id in BOTH fields (Shape B) | none-but-scan; **changes stub count 2→1 on Shape B** | **no** | **no** |
| F4 S1 pre-step | ≥1 falsy id entry, probe dirty (`graph.py:689-690`) | none-but-scan (id-assign ambiguity, M5) | yes | yes |
| F5 H3 dup-TM keep-first | 2 TMs, same `tool_call_id`, one block | **YES — wire loses a result + `RemoveMessage` checkpoint write; HEAD's probe calls this CLEAN** (`:826-831`, `:850-855`) | **no** | **no** |
| F6 L1/L2/L3 | L1 falsy id / L2 within-msg dup / L3 dup TM | L1/L3 none-but-scan; **L2: HEAD-clean payload probes dirty forever** | yes | L1 yes / **L2 no** |
| F7 W4 (T2.2 falsy, T2.3 kept-id, T2.4 invalid sweep) | fresh response w/ `tool_calls` | none for a normal fresh response; **YES for within-msg dup (T2.3) and invalid-field collision (T2.4)** | falsy branch only | T2.2 yes / **T2.3+T2.4 no** |
| F8 kill-switch | boot | none | — | yes |
| F9/F10/F11 accumulator arms | `rewritten_messages` non-empty | none-but-scan (independent `if`s, no `else` to re-attach) | — | yes |
| F12 W2 no-healable predicate | W2 error path only (`:10845-10848`, inside `except` `:10809`) | none | — | yes |
| F13 C2 assembly arms | re-id list non-empty | none; two placement hazards (M3, M4) | — | yes |
| F14 three classifier signatures | a gateway body matches | none until such a 400 arrives | — | yes |

Persistence hops (precise): **6 hop sites at HEAD**, not five — arms `graph.py:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11767-11774`, `:11776-11781`, `:11783-11796`. **Two heal sites have no hop at all** — I5 `:3919-3928` and the post-compaction pre-heal `:11243-11256` (both log-only); U9 names only the latter (W4). Each of the six is a no-op on a healthy turn (empty lists ⇒ `if` skipped) — provided arm (c)'s guard is extended (M3).

---

## 2. Blocking concerns (🔴 — must be fixed before landing)

**B1 — Fresh-path re-id is unreachable for Shape A.** `graph.py:11736` reads `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):`; W4 returns early on empty `tool_calls` (`tool_pairing_history.py:939-941`) and sweeps `tool_calls` only (`:918`). A response with `tool_calls=[]` + `invalid_tool_calls=[…]` never reaches W4 (W1, W4; W2 confirms the mechanics). No hunk in `plan-overview.md` §6 owns `:11736` (F13 owns only `:11767-11796`). Consequence: T2.4/AC2.4 is dead code; SC2/SC3 cannot hold on the fresh path for the realistic shape; the repair lands only on the *next* dispatch. **Required:** give P2 ownership of `:11736` and relax the gate to `tool_calls or invalid_tool_calls` (or route the fresh response through the S1 pre-step); add a mutation row.

**B2 — The pairing matcher cannot see the live channel.** `llm_error_classifier.py:990/:1003` (BadRequestError-only) vs the live bare `openai.APIError` (`openai/_streaming.py:87-99`; `config.yaml:46`; live proof `ensemble.log.1:15410`; zero pairing-invalid lines across ~64k log lines) (W3). Consequence: Phase 3 as written lands literals that never fire; the existing W2 reactive heal never fires live either; R1's mitigation is void; T3.6 certifies the wrong channel. **Required:** add the pairing check to the bare-APIError branch **after** `:1052`/`:1055` and before `:1059`; replay test on the observed class; new hunk owner (P3 currently owns `:473-478` only); separate kill-switch for the family.

**B3 — Post-compaction persistence story is false; SC4/AC2.12 overstated; I5 is a second no-hop site.** `:11243` log-only (`:11246-11255`); `:10789` unreachable after the handler (`:10930`); payload rebuilt as fresh copies (`:10945-10946`, `:11151-11152`); I5 `:3919-3928` log-only (W1, W2, W4). Consequence: F11/T2.7 threads nothing in the exact scenario it was added for; one-dispatch convergence holds only *accidentally* via the earlier-in-dispatch W1 arm and only when compaction preserves the phantom's message id (tail keeps original ids, `compaction.py:354-357`); when compaction summarized the phantom away, the C2 upsert **appends** the healed original at the tail (`langgraph/graph/message.py:225` replace-only-if-present; append `:231-233`) — a resurrection D12 does not admit; and for mid-history phantoms the second heal's report is **never empty** (the persisted stub is non-adjacent at the channel end, so the probe re-flags and the heal re-mints every dispatch — the plan's own acceptance at `semantics-decision.md:59`), so SC4(ii) contradicts it (W1). **Required:** re-word U9 to name both no-hop sites; make T2.12 cover (a) id-preserved → in-place replace, (b) id-summarized → tail append (explicitly permitted or filtered, D14-style), (c) compaction-introduced → next-dispatch convergence; restate SC4 as conditional.

**B4 — "In place via `model_copy`" is self-contradictory; the wrong variant breaks identity.** The heal's removal computation is identity-based (`tool_pairing_history.py:719-727`) and the rebuild substitutes `new_list` (`:476`); the W4 precedent builds new dicts in a new list but assigns to the **same** AIMessage (`:963-974` → `:980-981`; W2: "returns the SAME object", `:919-924`). If S1 substitutes a `model_copy`, the original is marked removed → a `RemoveMessage` sentinel drops the persisted message (position changes); if the copy is not substituted into `new_list`, the payload keeps the empty id and the fix silently does nothing (W1). **Required:** pin "same AIMessage object; reassign `.tool_calls` (new list of new dicts); never `model_copy` for S1" as an AC with its own mutation row.

**B5 — Probe leg L2 flags a persisted-path violation no heal can fix.** L2 (within-message duplicate **non-empty** ids, `plan-overview.md:128`) has no heal action outside W4 (`__dup{N}` exists only at `:959-962`); S1 re-ids only falsy ids; H2 dedupes the union, not the declared set. The choke point is probe → heal → return with no re-probe (`graph.py:689-690`), the heal rebuilds the list every dispatch (`:729-731`), and on a gateway rejection W2 logs "found no healable violation" every time (`:10845-10860`) (W4). W1's Shape-B trace agrees: `call_abc` stays declared twice and "W2 cannot heal it (L2 only flags it)". Violates the doctrine that probe and heal share tracking rules. **Required:** restrict L2 to the fresh path, or add a persisted-path within-message re-id action, or drop L2.

**B6 — H3 changes the wire and the checkpoint on a turn HEAD calls clean; keep-first may drop the real answer.** Duplicate same-id TMs in one block are probe-CLEAN at HEAD (set-based scan `:826-831`, membership `:850-855`); a removed TM's id becomes a `RemoveMessage` sentinel (`:725` → `:733` → `graph.py:10797-10800`) — a real checkpoint write, ungated by D5. "Real TMs precede synths" holds only for Phase-1-minted synths (`:488-493`, block-end `:573-574`); persisted synths are appended at the channel end (`graph.py:10792-10795`) with no ordering guarantee, and the plan does not pin H3's position relative to the partner-synth exemption (`:631-637`; `_is_partner_synth` keys on the **message** id `:348-361`) (W4). **Required:** gate H3 under the switch (or drop L3/H3 from this lane); pin "partner-synth exemption evaluated first; H3 checks only non-partner-synth TMs"; decide explicitly whether the sentinel is threaded.

**B7 — (c) ships two results for one `tool_call_id` on every mid-history phantom (R2 is widened, not inherited).** The persisted stub lands at the channel end (`langgraph/graph/message.py:232-233`) while the payload heal re-inserts it adjacent; the stray is ownership-exempt (`:631-637`) and survives Phase 2 → it ships every dispatch. Pre-existing for non-empty phantoms, **but** today an empty-id phantom gets *no* stub (1 declared / 0 answered → 2013) whereas under (c) it becomes 1 declared / 2 answered — a shape the known corpus says nothing about (all four bodies are "result does not follow call") (W1). With the proxy origin still live in the parallel lane, this converts a loud 2013 into a permanently double-answered call. `semantics-decision.md:169` ("inherits and does not widen") is inaccurate. **Required:** move-not-mint (reuse an existing partner-synth with the target id anywhere in the payload) or adjacent persistence — a correctness requirement under (c), not an optimisation; add a canary assertion for "exactly one result per declared id on the wire".

**B8 — Pre-existing stale-sentinel `ValueError` on the CLE path sits on the C2 return the lane's persistence rides.** W1-arm sentinels are collected pre-invoke (`graph.py:10796-10800`) → invoke raises CLE → the handler persists the compaction replacement through the seam (`:11095-11102`) whose `build_sentinel_replacement` rewrites the whole channel under `REMOVE_ALL_MESSAGES` (`compaction.py:388-392`, docstring `:354-361`) → a heal-removed id inside the summarised span is now absent → `add_messages` raises on an absent-id `RemoveMessage` (langgraph 1.0.9 `graph/message.py:227-230`) → the node raises at superstep end, after a successful invoke, nothing persists (W2; live occurrence UNVERIFIED). **Required:** pre-filter C2 sentinels and re-ids against the post-seam channel, or extend T2.12 to exercise CLE → compaction → C2 in the harness.

---

## 3. Should address (🟡)

- **M1 — Gate or split H2/H3/T2.3/T2.4.** Ungated by D5; each changes a not-strictly-healthy payload (H2: Shape-B stub count 2→1, `:542-545` → `:573-574` → `:344`; H3: B6; T2.3: second of two same-id fresh entries re-id'd `__dup1`, a shape W1(c) accepts today `graph.py:606-614`; T2.4: invalid-field ids join the collision check). Gate under the same switch (cheapest; keeps SC8 honest) or split into a follow-up lane (W1, W4).
- **M2 — Provider-shaped synthetic id.** `call_` + 24 hex from `sha256(msg.id|ordinal)`; forensic marker in `additional_kwargs` (wire-inertness pin U8). Changes D3; zero cost (W1).
- **M3 — F13 arm (c) guard must be extended.** `graph.py:11784-11789` guards on `injected_msgs or injected_report_msgs or pairing_synthesized_msgs or pairing_remove_sentinels`; a re-id-ONLY return through the plain (most common) arm is silently dropped unless the re-id list joins the condition. Not stated in F13/AC2.9; M12d must exercise a re-id-only return through arm (c) (W4).
- **M4 — F13 arm (a) is placement-sensitive; D14's filter does not transfer.** `_repair_channel` starts with `RemoveMessage(REMOVE_ALL_MESSAGES)` (`graph.py:2992-2993`, `:11741`) and the reducer truncates `right` (`langgraph/graph/message.py:206-213`) → the re-id list must sit **after** `_repair_channel` to persist, but then it resurrects surgery-removed AIMessages; `_kept_pairing` filters by tool_call_id membership (`:11750-11754`), which cannot express "AIMessage removed by the surgery". Pin placement and a **message-id**-based filter (W4).
- **M5 — F4 id-assignment ambiguity.** The "` .id` is `None` → mint uuid4 and ASSIGN" clause (`phase1-plan.md:44`, `semantics-decision.md:108`) is not scoped to the falsy-entry branch. As a pre-pass it gives healthy None-id messages a new `add_messages` key (`langgraph/graph/message.py:202-208`); if such a message then rides `outgoing`, its id is absent from the channel → appended as a duplicate (`:232-233`). Pin: assign only inside the falsy-entry branch; never ride a freshly-id'd message into `outgoing` (W4).
- **M6 — Collision loop must not self-bump** on ids derived from this message (else a second synthetic for the same entry and an orphaned stub) (W1).
- **M7 — Watchover send is outside the invariant** (`graph.py:13701`; B-level: fail-closed verdicts, not a brick) and mints empty `tool_call_id` TMs at `:14300`. Document the escape; ideally probe the delta list with `has_pairing_violations` before `:13701` (W2, W1).
- **M8 — Classifier package (beyond B2):** normalized matcher R1–R4 on the extracted provider message; amend D16 explicitly (four pinned literals byte-identical and matched first; new family normalized + message-scoped); fix #1's spelling; add R4; exclude args/schema bodies; insert after usage-limit/transient checks; add the harvest WARN as a P3 task with an AC; record U2 NOT OBTAINED in P0; separate kill-switch for the family (W3).
- **M9 — Third stub text for re-id provenance** ("the provider returned an empty tool_call id; the call was not executed"); both existing texts assert a cause that did not happen for `tool_calls`-field entries (`:135-138` vs `:156-161`, selection `:563-567`) (W1).
- **M10 — Citation drift in the plan:** the choke-point heal call is `graph.py:696`, not `:677` (`plan-overview.md:73`, `semantics-decision.md:102`); the chain is 6 hop sites, not "four hops" (`phase2-plan.md:81`) or five (W4).
- **M11 — F9–F13 may be largely redundant under in-place mutation** (`full_messages = [SystemMessage] + list(messages)` copies the list, not the elements, so the channel already holds the mutated objects; the upsert matters where the payload was rebuilt with copies, e.g. precall compaction `graph.py:10777-10778`) (W4). Hypothesis only — runtime reducer behaviour UNVERIFIED. Verify with the F22 round-trip pin; do **not** remove F9–F13 on this basis.

---

## 4. Confirmed sound (🟢)

- F1/F2/F8/F9–F12/F14 are no-op on a healthy turn (keyword-only construction; independent `if`s; error-path-only predicate) (W4).
- All five heal→invoke gaps are mutation-free; W4 rebinds the persisted object in place — **no payload/persistence divergence** on the fresh path once it is reached; routing, the tools node and watchover consume post-commit state; the tail guard and the enqueue-seam guard are mutate-only, not send paths; no middleware slot invokes the LLM with history; no early return persists an un-W4'd fresh response (W2).
- Two empty ids in one message: closed by construction; ordinal order matches wire order (W1).
- `.id` stable across checkpoint round-trips (W1). Persisted synthetic ids benign under the switch OFF (W1).
- Compaction W3 emergency path heals and persists via channel replacement (`compaction.py:1916` → `:3691-3696` → `graph.py:11095-11102`) (W2).
- No 5xx/transient regression from the classifier as currently scoped (matcher only on 400s) (W3).
- W6 re-assigns `truncated-{uuid4}` ids **after** the W3 heal (`compaction.py:3686-3689` vs `:1898`) — changes the `.id` anchor for later re-heals of R3-class entries; no falsy ids survive W3, so the invariant is unaffected; note it in F4's docstring (W2).

---

## 5. Approach comparison (five axes) — W1, confirmed by aggregation

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: (a) ANSWER with `tool_call_id=""` | Medium — inverts 12 truthiness guards | Poor — one key for all empty calls | Poor — falsy-vs-None semantics everywhere | High — `""` acceptance unknown; cannot represent two empties | Low code / high blast radius | Reject |
| B: (b) DROP/SANITIZE | High — new strip machinery, no in-repo precedent | Poor — drops declared intent; routing/payload divergence | Medium — heterogeneous invariant | Low on the wire; Medium on behaviour (fresh path) | Medium code | Reject; keep as R1 fallback for mid-history invalid-only phantoms iff U1 fails |
| **C: (c) RE-ID + ANSWER** | Medium — reuses W4 rewrite + stub factory + C2 | Good — per-entry deterministic ids, O(n) probe | Good — one namespace, one determinism story | Medium — first-ever synthetic id (M2) + double-answer (B7) | Low code, Medium verification (Tier-2 gate) | **Choose — with the §2/§3 amendments** |

Dominant axis: **Maintainability + Risk** — (c) composes with the existing heal instead of inverting or replacing it, and its risks are bounded by named, testable amendments rather than by a semantics change.

**Confidence:** Medium-High. Flipping assumption: *the gateway accepts an arbitrary opaque non-empty `tool_call_id` and tolerates a second result for the same call.* Secondary: the live-channel finding (B2) rests on the live log line + SDK code; the live streaming env override was not read (`.env` constraint) — the log line is the indirect proof.

---

## 6. Recommended amended design (mapped to the plan)

| Plan item | Change |
|---|---|
| D3 / S1 id scheme | Provider-shaped `call_`+24hex from `sha256(msg.id\|ordinal)`; forensic marker in `additional_kwargs` (M2) |
| F4 / T1.4 | Pin: same AIMessage object, reassign `.tool_calls`; never `model_copy` (B4); uuid4 assignment only inside the falsy-entry branch (M5); pre-step strictly before Phase 1; collision loop excludes own-derived ids (M6); third stub text (M9) |
| F6 / T1.7 | L2 restricted to the fresh path, or paired with a persisted-path within-message re-id action, or dropped (B5); L3/H3 gated or moved out (B6) |
| F5 / T1.5 | H3 gated under the switch; partner-synth exemption first; non-partner-synth TMs only; sentinel threading decided (B6) |
| F3, T2.3, T2.4 | Gate under `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS` or split into a follow-up lane (M1) |
| **NEW hunk** `graph.py:11736` | P2 owns the call-site gate → `tool_calls or invalid_tool_calls` (B1) |
| F13 / T2.9 | Extend arm (c)'s guard (M3); arm (a) placement after `_repair_channel` + message-id filter (M4) |
| U9 / SC4 / T2.12 | Name both no-hop sites (I5 `:3919`, pre-heal `:11243`); SC4 restated as conditional; T2.12 covers the three compaction cases; pre-filter C2 sentinels/re-ids against the post-seam channel (B3, B8) |
| R2 | Move-not-mint or adjacent persistence; wire assertion "exactly one result per declared id" (B7) |
| **NEW hunk** `llm_error_classifier.py:1035-1059` | Pairing check in the bare-APIError branch, after usage-limit/transient, before the terminal re-raise; replay test on bare `APIError` (B2) |
| F14 / T3.1 | Normalized family R1–R4 on the extracted provider message; D16 amended; #1 respelled; R4 added; args/schema excluded (M8) |
| **NEW task** P3 | Harvest WARN for unmatched tool-ish bodies (M8) |
| P0 / T0.3 | Record "U2 capture: NOT OBTAINED" (W3) |
| D5 | Separate kill-switch for the signature family; document boot-time semantics (W1, W3) |
| Plan text | `:677`→`:696`; hop count 6 (M10) |

---

## 7. Decisions pending (leader)

1. **Gate vs split H2/H3/T2.3/T2.4 (M1).** Gate under the same switch → SC8 becomes true as written; split → this lane shrinks to the empty-id core and lands sooner. I would gate.
2. **Synthetic id shape (D3 vs M2).** Keep `tc-synth-…` (forensically obvious, first non-provider-shaped id on the wire) or `call_`+24hex (provider-shaped, marker in `additional_kwargs`). I would switch.
3. **Scope of the classifier channel fix (B2).** In-lane as a new P3 hunk at `:1035-1059` with its own kill-switch (I recommend — otherwise Phase 3 is dead code) or a separate lane.
4. **Watchover send (`:13701`, M7).** Document-and-defer, or add a `has_pairing_violations` probe before the send (cheap, bounded, outside current hunk ownership).
5. **Stale-sentinel `ValueError` (B8, pre-existing).** Pre-filter in this lane (the lane's persistence rides the same C2 return) or open a separate defect.

---

## 8. Trade-offs the leader should know

- **Persistence-by-explicit-upsert vs persistence-by-in-place-mutation.** The plan's F9–F13 chain is the explicit, testable mechanism; W4's redundancy hypothesis (M11) suggests the in-place mutation may already persist on the non-compaction path. Keep the explicit chain until F22 proves otherwise — relying on implicit identity is fragile where payloads are rebuilt as copies (post-compaction, precall compaction).
- **Honest stub text vs routing simplicity.** A third provenance text (M9) adds one branch to the `:563-567` selection; without it the model is told a crash happened when the proxy mangled an id.
- **Signature breadth vs wasted invokes.** R3's breadth costs one full provider call per unhealable id-format 400 (bounded, then reraise); excluding args/schema bodies keeps that cost off the most common unhealable family.

---

## 9. Seams not verified (carried, not concluded)

- Whether the gateway accepts a synthetic non-empty `tool_call_id` (U1) or indexes `""` as a pairing key (candidate (a)'s premise) — server-side; no gateway code in the repo. (W1, W4)
- The gateway's validation order (pairing vs id-format) — not determinable from a four-body corpus. (W1)
- Whether the live incident was Shape A or Shape B (U3) — no live transcript; structurally langchain-openai produces only Shape A. (W1, W4)
- Live bodies for the three sibling literals (U2/U14) — zero hits across six daemon log files (Dec 15–16 window); every spelling claim about the new family is inference. (W3)
- Whether the fleet's live `OPENAI_STREAMING` is `true` — `.env` not read; the bare-APIError log line is the indirect proof. Numeric provider code as a structured field — not observed in a captured body. The Aug-25 event's channel — original log rotated. Proxy-side origin of the `openai: ` prefix — proxy repo not read. (W3)
- Live occurrence of the stale-sentinel `ValueError` (B8) — mechanism verified in code and pinned venv; no runtime evidence. (W2)
- Runtime reducer behaviour for in-place-mutated messages (M11) — nothing executed (read-only mandate). (W4)
- Whether a persisted partner-synth can precede a real TM with the same `tool_call_id` inside one block (H3's keep-first premise) — unproven rather than refuted; whether the surgery's hoisted messages carry fresh ids (D14's filter rule). (W4)
- Pinned versions of `langchain_core`/`langchain_openai` (langgraph 1.0.9 confirmed via dist-info) — library-behaviour claims beyond langgraph are version-qualified. (W2)
- SSE/streaming transport history sends outside the five sites; per-caller payloads for 5 of 6 `embedded_llm_stream` consumers; whether `_pending_ghost_terminal` can carry `tool_calls` (all three construction sites mint text-only). (W2)
- Checkpoint-blob id padding (mentioned in the brief) — no such routine located in this worktree. (W1)

---

## 10. Gaps and run status

- Fan-in: 4/4 worker nodes complete; no node failed, no re-dispatch needed.
- `DEGRADED — skill bank miss`: none of the four architecture execution skills exist in this project's skill bank; lenses were embedded in the prompts. The reports are complete on evidence; the gap is in skill-evolution attribution, not in coverage.
- W3 read the **live daemon log** (`/home/nea/agents-ensemble/data/logs/ensemble.log.*`, read-only, no `.env`, no credential values) as the only source of real 400 bodies; that read lies outside the lane worktree and is flagged here for provenance.
- W1 reported intermittent `bash` refusals under the fleet RAM budget (its own anomaly `79876be6`); `grep_files` is hard-bounded to the stale main checkout, so all worktree greps were routed through bash/`read_file`.

## 11. Front-door disk steer compliance

Reviewed in place at HEAD `f7149382f`; no repo copy under `/tmp`, no base/delta pair, no linked worktree created. **Architect: no `/tmp` artifacts. Workers: all four report `no /tmp artifacts`.** `df -h /` baseline at steer: `/dev/sda1 230G — 210G used — 21G avail — 92%`; the pre-existing `/tmp/*rev4*`, `/tmp/r3-council-export`, `/tmp/*r4sec*`, `/tmp/*bareid*` entries belong to other lanes and were neither read nor touched.
