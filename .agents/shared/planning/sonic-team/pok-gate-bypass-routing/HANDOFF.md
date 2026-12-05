# HANDOFF — POK write-gate: the BYPASS mis-route fix + a judge that produces a PARSEABLE verdict

- **Commission:** `pok-gate-bypass-routing` — fix the heuristic-fallback BYPASS so it can no longer mis-route a fact, and make the JUDGE path produce a parseable verdict.
- **Lane:** sonic-developer (STANDARD path) — 2 modules, 2 sonic-coders, ONE parallel wave, then integration (2 merges, zero conflicts).
- **Base:** `c11ab367f` (= `origin/latest`, the v0.32.19 line). **Integration branch:** `sonic/pok-gate-bypass-routing` — **code tip `fdfa59b74`** (this HANDOFF commit sits on top).
- **Integration worktree:** `/home/nea/ensemble-src-wt-pok-gate-bypass-routing`
- **Merge order:** slot 1 `sonic/pok-gate-judge-parse` (the judge) → slot 2 `sonic/pok-gate-bypass-route` (the bypass), each `merge --no-ff`, **ZERO conflicts** (the disjoint file partition held).
- **Complexity verdict:** MEDIUM (assessed pre-dispatch from the plan; not softened; no handover raised, no override applied).
- **Landing:** merged + pushed on the integration branch ONLY. NOT done, and NOT the front door's to take from me: promote, daemon restart, tag, release cut, stage, any schedule row, any live store write.

## Files touched across modules

**Module B — `pok-gate-judge-parse`** (branch `sonic/pok-gate-judge-parse` @ `cfda8d5d7`, base `c11ab367f`) — merge slot 1:
- `daemon/services/pok_gate.py`
- `daemon/services/pok_gate_timeout_resolver.py`
- `tests/unit/services/test_pok_gate_unit.py`

**Module A — `pok-gate-bypass-route`** (branch `sonic/pok-gate-bypass-route` @ `4f9482bad`, base `c11ab367f`) — merge slot 2:
- `daemon/tools/pok.py`
- `tests/unit/tools/test_pok_gate_tool_unit.py`

**Integration (this lane):**
- `.agents/shared/planning/sonic-team/pok-gate-bypass-routing/HANDOFF.md` (this file)

**Byte-UNCHANGED and never touched:** `daemon/services/pok_service.py` (verified: 0 diff lines vs `c11ab367f`), every `.sql` / `daemon/migrations/**` file (0 diff — **no migration, no new ledger column**), `daemon/repositories/pok/models.py`, `daemon/services/board_service.py`, `daemon/models/board.py`, `test/packs/pok_gate_heuristic_fallback_sonic_test.sh` (the registered pack — UNCHANGED, so `.agents/tester/PACKS.md` needs no refresh). **7 files changed vs base.**

## What changed

### The diagnosis (mine, before any brief — evidence first)

**The live judge defect is NOT the shape the commission carried.** The `finish_reason='length' content_len=0 reasoning_len≈4400` lines in the journal are the **pre-promote** daemon (pid 2205822) running the OLD code at the OLD cap. The **post-promote** daemon (pid 181234, v0.32.18) logs `judge answer unparsable: alias=quick finish_reason='stop' content_len=1376/1200/1263 reasoning_len=9819/7244/4586 usage=CompletionUsage(completion_tokens=2526/1931/1248, ...)` at 23:39:38 / 23:39:56 / 23:42:28 — i.e. **non-empty content that finished normally** and was still thrown away. Later calls at 23:42:46+ parse (`verdict_source=content`).

**A bounded provider probe reproduced it 3/3** (house config from `/home/nea/agents-ensemble/.env`, model alias `quick`, `max_tokens=8192`, the REAL `build_judge_prompt`; provider call only — no store write, no restart, no secret printed): `finish_reason='stop'`, `content_len` 476/350/485, `reasoning_len` 3584/16973/3671, `completion_tokens` 903/4041/935, latency 6.2/30.6/8.7 s — and **every** content a complete JSON object `{"verdict": "ACCEPT", "family": null, "explanation": ..., "confidence": 0.9, ...}`. **THE ROOT CAUSE:** the judge answers a non-REJECT verdict with `"family": null` (family is a REJECTION field — an ACCEPT has none to name), and `_try_parse_one_field` required `family in GATE_FAMILIES` for **every** verdict ⇒ a complete, correct ACCEPT was discarded as `unparsable`. The completion budget was never the live issue (903–4041 tokens against an 8192 cap). The dead cap-growth lever (DEFAULT = CLAMP = 8192) was real but SECONDARY.

### Module B — the judge (verdict producible + parseable)

- **The parser:** the closed-set family rule now applies to a **REJECT only** (a rejection must name its routing home, R5). A null/absent family on **ACCEPT/MERGE/ASK parses and carries `None` forward**. An **explicit** non-null family outside `GATE_FAMILIES` stays UNPARSABLE for every verdict — the closed set holds, never a silent default.
- **No `None`-laundering:** `_finalize_verdict` did `family = str(payload["family"])` ⇒ `None` became the STRING `"None"`, and `family_template("None")` silently borrowed the **BOUNDARY** rejection template (`family_home(None)` ⇒ `"rag"`). A null family now stays `None`; every `family_template` / `family_home` use on the non-REJECT paths is guarded, so a null family yields the judge's own explanation/question or `None` — never the boundary rejection text.
- **The cap-growth lever is alive again:** `MAX_GATE_MAX_TOKENS` 8192 ⇒ **32768** (4× the default; `DEFAULT_GATE_MAX_TOKENS` stays 8192), so the one-shot escalation at `pok_gate.py:1841-1856` fires (`cap < MAX_GATE_MAX_TOKENS` is now TRUE) and the escalated attempt is sent with **16384** tokens plus the JSON-only clause. The 300 s wall clock still bounds the cycle; the clamp remains the fat-finger guard.
- **One-line JSON-contract note** (`family` is required for a REJECT only) — the parser fix is the load-bearing one (the model already answers `null`).
- **`GateVerdict.family` is now `str | None`** — a contract widening every consumer must tolerate (`route_for_family` / `park_rejected_write` already accepted `str | None`).

### Module A — the bypass (family from the write, guard, route fires, audit)

- **The family is TAKEN FROM THE WRITE:** `build_heuristic_fallback_verdict` derives `family = _slug_family_of(slug)` (the slug's own `-NN-` family key) and stamps it on the verdict + the marker payload. **The hard-coded `family="reason"` is GONE** (verified: no `family="reason"` anywhere in `daemon/tools/pok.py` or `daemon/services/pok_gate.py`, and no default-to-reason anywhere in the bypass). A write with **no** family ⇒ typed refusal `pok_gate_bypass_no_family`; an **unmapped** family ⇒ `pok_gate_bypass_family_unmapped`.
- **THE GUARD is CODE, not discipline:** `POK_BYPASS_ADMISSIBLE_FAMILIES` is a `frozenset` **derived from the route table** (`f for f, cls in REFUSAL_FAMILY_CLASSES.items() if CONTENT_CLASS_ROUTES[cls]["route"] == "pok"` ⇒ `{reason, redundancy, scope}`) — never hand-typed, so a change to the table moves the allow-list with it. The pure `bypass_decision(family, enforcement_on=…)` decides `admit` / `route` / `refuse`. The `boundary` family (route ⇒ `rag`, no daemon-side landing path) is **refused with the route, destination and instruction in the envelope** — visible, never silent.
- **THE ROUTE FIRES:** the gate slot signals the tool with a typed control signal (`pok_gate_bypass_route`; the service propagates it — **nothing is written to POK**, the gate slot precedes insert/supersede) and the **TOOL executes**: reachable (`destination_available(agent_id, route["categories"])`) ⇒ `BoardService.create_item(title=slug, body_md=body+reason, project_id=…, tags=[pok-route, pok-heuristic-fallback, family], created_by_instance=agent_id)` ⇒ `store="board"`; unreachable or board-unavailable ⇒ `park_rejected_write(..., routed=True)` ⇒ `store="park"`. **Never a silent drop, never a POK fallback.**
- **THE AUDIT (per admitted write):** the `[heuristic-fallback]` marker payload on `judge_explanation` now carries `unavailable_reason=…; family=…; route=…; route_fired=true|false; store=pok|board|park; model_alias=heuristic; rule_applied=heuristic-fallback; …`. The envelope carries the same fields (POK admission: additive `family`/`route`/`route_fired=false`/`store="pok"`; routed: a success-shaped `action="routed"` dict with `admission`, `unavailable_reason`, `family`, `route`, `content_class`, `destination`, `route_fired=true`, `store`, `destination_available`, `board_item_id`|`parking_id`, `retained`, `gate_id`). `record_heuristic_fallback_decision` gains the same fields additively. **No new column, no migration** — the established `[heuristic-fallback]` prefix remains the discriminator (the curator query `WHERE judge_explanation LIKE '[heuristic-fallback]%'` still works).
- **SHADOW stays advisory:** it never refuses and never routes; the write lands in POK and the audit records that honestly. The enforce-mode guard + routing are the bypass ADMISSION's business.

### Integration

Two `merge --no-ff` merges, **zero conflicts** (Module B: `daemon/services/*` + the services test; Module A: `daemon/tools/pok.py` + the tools test — disjoint). Tip `fdfa59b74`.

## What is UNTESTED

**From Module B:**
- The **live** judge path: no live gate call since the daemon was never restarted. The fix was verified against the probe's captured real shape offline (`ACCEPT + family null` ⇒ parses, family `None`; `REJECT + family null` ⇒ refuses; `ACCEPT + family "vibes"` ⇒ refuses) — but not against the live provider end-to-end.
- The integration pack `tests/integration/test_pok_gate_llm_integration.py` was NOT run (no live proxy in this environment).
- The broad services+tools sweep was stopped early (killed at 1700 s) — only the gate pack, the three tools files and the cap/prompt packs were run to completion.
- The **8192→32768 clamp + the 16384 escalated cap** are proven only against fakes: their live latency and live answer quality are unmeasured.
- The JSON-contract note changes the prompt bytes ⇒ live judge behaviour is unverified.
- A hand-built REJECT payload with `family=None` (unreachable via the parser) degrades to the judge's own text instead of the family template — safe, but not exercised by a test.

**From Module A:**
- **No live store write anywhere**: no POK row, no board row and no ledger row was written against a live DB — every exercise is a scratch in-memory SQLite engine, and the daemon was never restarted. The enforce-mode bypass behaviour is proven by fakes only.
- The `boundary`/`rag` refusal code (`pok_gate_bypass_route_unsupported`) reaches the same guard path as T2/T3 but has **no dedicated T1–T5 test**; the reject-path pins in `test_pok_census_route_unit.py` cover the `route_for_family` / `destination_available` sides.
- **Retry duplication on the board is not implemented**: the board has no natural idempotency key, so a repeated routed write creates a SECOND board item (the park path IS idempotent — its id is content-derived).

**Integration seams the merges created (unexercised):**
- The **no-op echo short-circuit**: a durability-family write whose body exactly matches an existing POK row short-circuits BEFORE the gate (the D5 no-op path) — it refreshes `last_verified` in POK and **never routes to the board**. Unchanged by this commission (the gate slot sits after it), untested here, and it is the one path where a durability fact can still land in POK.
- Module B's `GateVerdict.family: str | None` widening × Module A's consumers (`route_for_family`, `park_rejected_write`, the envelope) — covered by the 3 tools files (121 nodes) but never exercised live.
- The **shadow posture under the new guard** (writes land in POK, the audit says so) is asserted by one test only.
- No boot/`livez` sweep, no promote, no PG round-trip on a live database.

## Known risks

- **The bypass is now much NARROWER** (the front door's ruling): when the judge is unavailable, only `{reason, redundancy, scope}` are admitted into POK; family-less slugs, unmapped families (e.g. `disk-census-03-…`) and `boundary` are **refused**. Writes that the old bypass carried into POK (possibly mis-routed) now fail **visibly**. That is the intended trade — a mis-routed fact is worse than a refused one — and it is precisely why the judge fix (Module B) is the load-bearing half of this commission.
- **Board retry duplication** (Module A): a retried routed write creates a second board item; the park path is idempotent. Not fixed (out of the brief's scope).
- **`created_by_instance` carries the captured agent id** on the board item — the board column is documented as an *instance* id, so this is a mild semantic mismatch, disclosed.
- **Module B — the wider cap is bounded only by the 300 s wall clock**: a slow provider could burn the whole wall on the retry (the attempt then fails as `timeout` and the fallback decides).
- **Module B — the null-family widening**: every consumer of `verdict.family` must now tolerate `None` (the verdict cache replays it, the envelope prints it, the ledger's family template path is skipped).
- **Prompt bytes changed** (the one-line JSON-contract note) ⇒ the live judge's answer shape may shift; the fix is robust to it (the parser accepts a null family), but the live behaviour is unverified.
- **Merge/integration risks:** every merge landed with **zero conflicts** — the disjoint file partition held; the two modules share exactly one contract (`GateVerdict.family`, now `str | None`), and Module A's own consumers already accepted `str | None`. The single shared surface (`daemon/tools/pok.py` vs `daemon/services/pok_gate.py`) was never edited by both.
- **Process:** during Module A's run a broad `pytest tests/unit/tools` sweep ran ~9.4 min under its own `timeout 900` (busy-slow, not wedged; self-terminated). The commission's single plan-open `explore()` **timed out at 300 s** (anomaly `807e64f8`) — the briefs were built from source ground truth + the live journal + the provider probe instead.

## How to verify

On the MERGED tree (branch `sonic/pok-gate-bypass-routing` @ `fdfa59b74`):

```
cd /home/nea/ensemble-src-wt-pok-gate-bypass-routing

# 1) the four no-regression files — expect 260 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_pok_gate_unit.py \
  tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/unit/tools/test_pok_tools_unit.py \
  tests/unit/tools/test_pok_census_route_unit.py -q -p no:cacheprovider

# 2) the REGISTERED pack — expect RESULT: PASS (241 passed; the pack runs 3 of the 4 files)
timeout 300 bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh

# 3) the acceptance greps — expect NO hits
grep -rn 'family="reason"' daemon/tools/pok.py daemon/services/pok_gate.py
grep -rniE 'default.{0,12}reason|fallback.{0,12}reason' daemon/tools/pok.py | grep -v unavailable_reason

# 4) the parser spot-check on the REAL probe shape — expect PARSED / refused / refused
/home/nea/ensemble-src/.venv/bin/python -c "
import sys; sys.path.insert(0, '.')
from daemon.services.pok_gate import parse_verdict_payload, POKGateUnavailable
a='{\"verdict\": \"ACCEPT\", \"family\": null, \"explanation\": \"durable rule\", \"confidence\": 0.9}'
try: print('ACCEPT+null ->', parse_verdict_payload(a)['verdict'], parse_verdict_payload(a)['family'])
except POKGateUnavailable as e: print('ACCEPT+null -> REFUSED', e.reason)
r='{\"verdict\": \"REJECT\", \"family\": null, \"confidence\": 0.9}'
try: print('REJECT+null -> PARSED (WRONG)')
except POKGateUnavailable as e: print('REJECT+null -> refused', e.reason)
v='{\"verdict\": \"ACCEPT\", \"family\": \"vibes\", \"confidence\": 0.9}'
try: print('ACCEPT+vibes -> PARSED (WRONG)')
except POKGateUnavailable as e: print('ACCEPT+vibes -> refused', e.reason)
"

# 5) the byte-unchanged / no-migration claims — expect EMPTY
git diff --stat c11ab367f..HEAD -- daemon/services/pok_service.py
git diff --stat c11ab367f..HEAD -- '*.sql' daemon/migrations
```

**The new proofs (node ids on the merged tree):**
- Module A — `tests/unit/tools/test_pok_gate_tool_unit.py::TestBypassGuard`: `test_t1_a_durability_fact_lands_on_the_board_and_never_in_pok`, `test_t1_an_unreachable_destination_parks_the_fact_instead_of_writing_pok`, `test_t1_an_unavailable_board_parks_the_fact_instead_of_writing_pok`, `test_t2_a_family_less_slug_is_refused_and_nothing_is_written`, `test_t3_an_unmapped_family_is_refused_and_nothing_is_written`, `test_t4_the_audit_row_records_the_family_taken_from_the_write`, `test_t5_the_admitted_row_carries_the_route_facts_and_the_envelope_too`, `test_t5_the_routed_row_carries_the_route_facts_and_the_envelope_too`, `test_the_shadow_posture_never_refuses_and_audits_honestly`, `test_the_allow_list_is_derived_from_the_route_table`.
- Module B — `tests/unit/services/test_pok_gate_unit.py`: `test_t6a_a_reasoning_only_verdict_with_a_null_family_parses_end_to_end`, `test_t6b_a_reasoning_only_answer_without_a_verdict_never_falls_through`, `test_t6c_a_content_verdict_with_a_null_family_parses`, `test_t6d_the_escalation_lever_is_alive_and_the_cap_grows_past_the_default`, plus the null-family parser/finalization pins and the clamp pins.
- **Mutation evidence (Module A, self-reported):** re-hard-coding `family="reason"` REDS 8 of the 10 new tests; disabling the board landing REDS the T1 board test — the new pins are load-bearing, not decorative.

**The curator query (the audit row alone must tell the story):**
```
SELECT project_id, candidate_slug, verdict, judge_explanation, confidence, created_at
FROM pok_write_gate_ledger WHERE judge_explanation LIKE '[heuristic-fallback]%'
ORDER BY created_at DESC;
```
A correctly-routed admission reads `family=durability; route=board_or_kv; route_fired=true; store=board`; a POK admission reads `family=reason; route=pok; route_fired=false; store=pok`. The pre-fix rows carry no family/route/store at all — the old shape is distinguishable by absence.

**Live provider re-probe (allowed, provider call only, no store write):** repeat the bounded probe against the gate alias and expect the same `finish_reason='stop'` + a **parseable** verdict through `parse_verdict_payload`.

## Bash-raises used

**none.** Every command stayed inside the `[sonic-bash-rule-v1]` default (≤ 600 s): the test runs (~7–10 s each), the registered pack (≤ 300 s by its own `timeout`), the 4-file sweep (≈ 7 s) and the 3-call provider probe (≈ 46 s total). The 300 s timeout that emptied this commission's single knowledge read was the **`explore` tool, not bash** (anomaly `807e64f8`).

## Complexity self-assessment

**MEDIUM** — the verdict was reached before any dispatch, from the plan, and it was **not** softened afterwards.

Why medium and not high: every design question was pre-ruled by the front door (the allow-list's derivation from the route table, the audit surfaces to extend instead of a new column, the board/park seams to reuse instead of a parallel path, the parser's null-family tolerance, the cap lever); the change touched **3 source files + 2 test files**, added **no schema, no migration and no service change** (`pok_service.py` is byte-unchanged), and rewrote no prompt beyond one contract line. The depth is real but bounded: a routing decision in the gate slot, a tool-side route execution (board / park), a per-write audit payload, a parser-semantics change and one constant. The two modules partitioned cleanly and **both merges landed with zero conflicts** — the split doing its job.

**Two behaviour changes are stated plainly** (both are the front door's ruling, both are visible): (1) under judge-unavailability the bypass now **REFUSES** a family-less or unmapped-family write instead of admitting it into POK (it used to be admitted, possibly mis-routed); (2) the bypass now **ROUTES** a `durability`-family write to the board (or the park receipt) instead of POK. A third, smaller one: the judge now accepts a null family on a non-REJECT verdict — a verdict that was previously discarded as `unparsable`.

**No handover was raised and no override was applied** — the verdict stands as recorded.
