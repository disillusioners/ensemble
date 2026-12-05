# HANDOFF — POK write-gate: the BYPASS mis-route fix + a judge that produces a PARSEABLE verdict

**RE-DISPATCH #1 REFRESH** — the reviewer's F1 BLOCKER (the routed board write bypassed the board's own authorization), F2 (the board item's author stamp), F7 (the SHADOW marker for an unmapped family), the NEW authorization pins, and the landing note the front door ordered.

- **Commission:** `pok-gate-bypass-routing` — fix the heuristic-fallback BYPASS so it can no longer mis-route a fact, and make the JUDGE path produce a parseable verdict.
- **Lane:** sonic-developer (STANDARD path) — 2 original modules + 2 re-dispatch modules, sonic-coders, ONE parallel wave per phase, then integration (5 `merge --no-ff` merges, ONE resolved conflict).
- **Base:** `c11ab367f` (the v0.32.19 line). **`origin/latest` MOVED** to `8abfb8c39` (69 commits) during the commission — it was **merged in FIRST** (merge `8fed4bbcb`, no rebase, no history rewrite) so the fix modules were built on the final tree.
- **Integration branch:** `sonic/pok-gate-bypass-routing` — code tip `8352ce91f` (this HANDOFF commit sits on top).
- **Integration worktree:** `/home/nea/ensemble-src-wt-pok-gate-bypass-routing`
- **Complexity verdict:** MEDIUM — re-stated in §7, NOT softened. No handover raised, no override applied.
- **Landing:** merged + pushed to the trunk `latest` + the branch ref. NOT done, and NOT the front door's to take from me: promote, daemon restart, tag, release cut, stage, any schedule row, any live store write.

## Files touched across modules

**The lane's net delta vs upstream's tip `8abfb8c39` = 11 files** (the previous handoff's "7 files" was WRONG — it counted 6 + the handoff and omitted the tester's pack + the registry row + the RESULTS file).

**Original Module B — `pok-gate-judge-parse`** (branch `sonic/pok-gate-judge-parse` @ `cfda8d5d7`, base `c11ab367f`) — merge slot 1:
- `daemon/services/pok_gate.py`
- `daemon/services/pok_gate_timeout_resolver.py`
- `tests/unit/services/test_pok_gate_unit.py`

**Original Module A — `pok-gate-bypass-route`** (branch `sonic/pok-gate-bypass-route` @ `4f9482bad`, base `c11ab367f`) — merge slot 2:
- `daemon/tools/pok.py`
- `tests/unit/tools/test_pok_gate_tool_unit.py`

**Tester (sonic-tester 8059b79a), commit `4770c73c7` — ADOPTED, not lost** (the placement pack + its registry row + the RESULTS evidence):
- `test/packs/pok_gate_bypass_placement_sonic_test.py`
- `test/packs/pok_gate_bypass_placement_sonic_test.sh`
- `.agents/tester/PACKS.md`
- `.agents/tester/RESULTS/sonic-pok-gate-bypass-routing-results.md`

**Re-dispatch Module C — `pok-gate-board-authz`** (branch `sonic/pok-gate-bypass-routing-fix-authz` @ `dbe05d9fb`, base `8fed4bbcb`) — merge slot 3 → `7b1469517`:
- `daemon/tools/pok.py` (F1 / F2 / F7 + the additive `board_authorized` envelope key)
- `tests/unit/tools/test_pok_gate_tool_unit.py` (4 new pins; the existing board nodes re-based)
- `tests/unit/tools/test_pok_census_route_unit.py` (the T9.3 pin re-based + 3 new nodes) — added by the §8 revision bounce

**Re-dispatch Module D — `pok-gate-bypass-placement-pins`** (branch `sonic/pok-gate-bypass-routing-fix-placement` @ `306c63789`, base `8fed4bbcb`) — merge slot 4 → `671f056f1`:
- `test/packs/pok_gate_bypass_placement_sonic_test.py` (3 new authorization pins; H1 re-based; `run_write` parameterized by agent; the grants monkeypatch save/restored per node)
- `.agents/tester/PACKS.md` (the placement-pack row)

**Re-dispatch Module D — docs stamp** (same branch @ `cb0f37769`) — merge slot 5 → `8352ce91f`:
- `.agents/tester/PACKS.md` (the registered pack's row 241 → 245 nodes + the placement row's measured result)
- `.agents/tester/RESULTS/sonic-pok-gate-bypass-routing-results.md` (one appended re-run section)

**Integration (this lane):**
- `.agents/shared/planning/sonic-team/pok-gate-bypass-routing/HANDOFF.md` (this file)

**Byte-UNCHANGED and never touched** (verified: EMPTY diff vs the lane base `c11ab367f`): `daemon/services/pok_service.py`, `daemon/services/board_service.py`, `daemon/models/board.py`, `daemon/repositories/pok/models.py`, every `.sql` file, `daemon/migrations/**`. **No migration, no new column, no schema change.**

## What changed

### The F1 BLOCKER — the board landing now obeys the BOARD'S OWN RULE

The routed write path authorized itself with `destination_available(captured_agent_id, ("board", "shared_meta_kv"))` — an **ANY** test. A `shared_meta_kv` grant therefore authorized a **global board write** by an agent the board does not authorize (measured by the reviewer live: agent `developer` created board item `durability-01-authz` while its own `board_create` was REFUSED).

The fix (in `daemon/tools/pok.py::destination_available`): when `"board"` is among the requested categories the check now requires **BOTH** (1) the agent's `tools.allow` list contains the literal `"board"` — the empty-allow inherit universe (`_agent_tool_grants` → `None`) does **NOT** auto-grant it, the `board` category is PRIVILEGED — **AND** (2) `_is_board_authorized(agent_id)` is true. That helper is **imported from `daemon/tools/board_tools.py`** and reused; the agent set is **never re-implemented or copied** (`BOARD_AUTHORIZED_AGENTS = frozenset({"ari"})`, the 2026-10-20 ruling). A KV grant can no longer authorize a board write.

An agent that is not board-authorized gets the **EXISTING PARK receipt** — the fact stays out of POK, the route still fires (`route_fired=true`, `family=durability`, `route=board_or_kv`, `store=park`), and the ledger carries the `park:` receipt. The board's rule was **not** weakened to make the route work; the route adapted to the authorization. **The KV half of `board_or_kv` was NOT built** — see Known risks.

### F2 — the board item's author stamp is an instance id, never an agent id

`created_by_instance` was `captured_agent_id or current_instance_id or "unknown"` — an **agent** id in a column documented as the authoring **instance** id. It is now `current_instance_id` when non-empty, else the system author token `"daemon:pok-write-gate"` (the librarian's `daemon:<lane>` convention, `daemon/services/pok_librarian.py:1197`). A write no longer asserts agent authorship for something that agent was not authorized to make.

### F7 — SHADOW records `route=none` for an unmapped family

In SHADOW an unmapped family recorded the operational default `route=pok` as if it were that family's route. It now records `route=None` / `content_class=None` (the marker renders `route=none`).

### The additive envelope key

The routed envelope gained `board_authorized` (bool — the board landing's authorization verdict). `destination_available` now means "the board landing is authorized" rather than "any of these categories is granted".

### The pins (the evidence, not the decoration)

- **Module C, 4 new unit pins** + the existing board nodes re-based onto the contract (they ran as `developer` with no grants, which is no longer authorized).
- **The census T9.3 pin was the bug written down as an expectation** — `destination_available("a", ("board","shared_meta_kv")) is True` for an agent that holds the grant but is not board-authorized. Re-based, plus 3 new nodes (ari reaches the board; a KV grant does not; an unrestricted agent does not auto-grant the board).
- **Module D, 3 new placement pins**: a `shared_meta_kv`-only agent ⇒ board items 0 / POK rows 0 / park receipt / `store=park`; an authorized agent (explicit `board` grant + board-authorized) ⇒ board item 1; `created_by_instance` is the instance id, never the agent id. H1 was re-based on the post-fix contract.
- **The new pins' load-bearing proof is their own RED→GREEN flip**: on the pre-fix base they measured **50 pass / 6 RED** (`PIN1.a`, `PIN1.c`, `PIN1.d`, `PIN1.e`, `PIN2.d`, `PIN3.b`); on the merged tree they are **56/56 GREEN**. The F1 bug itself is the mutation that reds them.

### The upstream move

`origin/latest` moved `c11ab367f` → `8abfb8c39` (69 commits) during the commission. It was merged in FIRST (`merge --no-ff`, no rebase, no rewrite, no force-push) so the fix modules were built on the final tree. The ONE conflict was `.agents/tester/PACKS.md`, where both sides **appended** a registration block; it was resolved mechanically by **keeping BOTH** (upstream's own precedent in `6e2371a4e`) — no registration dropped, no product source touched by the resolution. The gates were re-run on the merged tree.

### The production grant reality (read-only, measured)

The fix does not merely satisfy the tests — it matches the live grants. `ari` carries `"board"` in `tools.allow` **and** is in the board's authorized set ⇒ **the route can and does reach the board for ari**. Every other POK-writing agent (`leader`, `developer`, `devops`, `sonic-leader`, `sonic-developer`, `sonic-coder`) carries `shared_meta_kv` but **not** `board` ⇒ their durability facts now land in the **PARK receipt**, never a global board item. That is the BLOCKER fixed in production, not only in a fixture.

## What is UNTESTED

**From the original commission (still true, unchanged):**
- The **live** judge path: no live gate call since the daemon was never restarted; the parser fix was verified against the probe's captured real shape offline, not end-to-end against a live provider.
- The **8192→32768 clamp + the 16384 escalated cap** are proven against **fakes only** — live latency and live answer quality unmeasured. The 300 s wall clock still bounds the cycle.
- The `pok_gate_timeout_resolver.py` change is proven offline only.
- The integration pack `tests/integration/test_pok_gate_llm_integration.py` was **not** run (no live proxy here).
- No boot/`livez` sweep, no promote, no PG round-trip on a live database.

**From the re-dispatch (the new privileged write path):**
- The F1-gated board landing is proven by **scratch in-memory SQLite + fakes only** — **no live board write, no live POK write, no live DB write of any kind, no daemon restart**. The live gate switch was measured **read-only** (below); the ENFORCE behaviour itself was never exercised against a live store.
- The board's authorized-agent gate was exercised through the **board's own helper** with a **monkeypatched grant list** in the unit/pack pins. The live `tools.allow` sets were read from the agent `meta.json` files (a file read); the reviewer's live-registry read of the same grants agrees.
- **F5 — the board idempotency marker was NOT implemented** (the cheap `BoardService.list_items(tag=…)` pre-create lookup was judged racy/non-atomic), so the retry-duplication residual below is **unfixed and untested**.
- **The KV half of the `board_or_kv` route does not exist** — there is no code path to exercise.
- The census file's other nodes are untouched; only the board pins moved.
- **Upstream's own 69 commits were not re-verified by this lane.** The gates re-run on the merged tree cover the POK surface only.
- The two **pre-existing** failures (red at base `c11ab367f`, identical set, NOT chased and NOT quarantined): `test_pok_grant_pins.py::…test_ari_tail_is_preserved_after_the_grant` and `test_pok_explicit_scope_unit.py::test_audit_line_names_the_read_tool`.

## Known risks

- **The route now only reaches the board for `ari`** — every other agent's durability fact lands in the **PARK receipt** (audited, out of POK) instead of a board item. That is the intended consequence of the board's rule, but it IS a behaviour change: if a non-ari agent is meant to reach a board, the grant must be changed by the board's owner (an explicit `tools.allow: ["board"]` **and** the authorized-agent set) — **a board-owner decision, not this lane's.**
- **F3 — the D5 no-op echo seam (PRE-EXISTING, unchanged, NOT fixed):** a durability write whose body **exactly** matches an existing POK row short-circuits BEFORE the gate slot (`daemon/services/pok_service.py:585-588`, byte-unchanged) ⇒ it stays in POK, **no NEW row is written**, and **the route never fires**. R2's "not in the reasoning store" and R5's refusal therefore do **not** hold on that seam. Stated plainly because it is the one path where a durability fact can still land in POK.
- **F5 — the board retry duplication (PRE-EXISTING, unchanged, NOT fixed):** a second board item per retry after an ambiguous failure; the **park path IS idempotent** (content-derived id). The cheap idempotency marker was judged too invasive/racy to add safely; tracked here instead.
- **F6 — the SHADOW posture is HONEST BUT NOT SAFE:** under SHADOW the guard is advisory — an unmapped family still lands in POK, audit-recorded (`store=pok`, `route_fired=false`). **The LIVE posture is ENFORCE** — measured read-only by this lane against the live settings: `pok_gate.semantic_enforcement = True` (`pok_gate.softmax_tightening = False`); the **BUILD default is SHADOW** (both switches OFF at build). The shadow path must never be described as safe.
- **The route names `board_or_kv` but only the board half exists.** A non-board-authorized agent's durability fact goes to the **PARK receipt, not to the shared KV** — the KV landing was not built (the leader allowed either path; the board-gated path was taken).
- **The bypass is much NARROWER** (the front door's ruling): under judge-unavailability only `{reason, redundancy, scope}` are admitted into POK; family-less slugs, unmapped families and `boundary` are REFUSED. A mis-routed fact is worse than a refused one.
- **Module B's wider cap is bounded only by the 300 s wall clock**; **the null-family widening** means every consumer of `verdict.family` must tolerate `None`; **the prompt bytes changed**, so the live judge's answer shape may shift (the parser tolerates a null family, but the live behaviour is unverified).
- **Merge/integration risks:** five `merge --no-ff` merges, **zero source conflicts** — the disjoint file partition held. The ONE conflict was the PACKS.md registry append (both sides kept). The upstream move was merged without a rebase and the gates re-run on the merged tree; upstream's own surface was not re-verified here.
- **Process:** a pin can encode a bug — the census T9.3 pin asserted the pre-fix board behaviour for months of green. The board pins are now the contract, but a green pin is evidence only of what it asserts.

## How to verify

On the MERGED tree (branch `sonic/pok-gate-bypass-routing` @ the tip that carries this HANDOFF):

```
cd /home/nea/ensemble-src-wt-pok-gate-bypass-routing
PY=/home/nea/ensemble-src/.venv/bin/python

# 1) the four no-regression files — expect 267 passed (gate 129 + gate-tool 75 + tools 41 + census-route 22)
PYTHONDONTWRITEBYTECODE=1 timeout 600 $PY -m pytest \
  tests/unit/services/test_pok_gate_unit.py \
  tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/unit/tools/test_pok_tools_unit.py \
  tests/unit/tools/test_pok_census_route_unit.py -q -p no:cacheprovider

# 2) the REGISTERED pack — expect 245 passed / RESULT: PASS
PYTHONDONTWRITEBYTECODE=1 timeout 300 bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh

# 3) the PLACEMENT pack — expect 56 passed / 0 failed / RESULT: PASS (56/56)
PYTHONDONTWRITEBYTECODE=1 timeout 300 $PY test/packs/pok_gate_bypass_placement_sonic_test.py

# 4) the F1 acceptance greps — expect NO hits on the ASSIGNMENT form
grep -rn 'family="reason"' daemon/tools/pok.py daemon/services/pok_gate.py
# (the DICT-LITERAL form yields exactly ONE hit — the stub judge's REJECT
#  template, see the note below — so it is NOT a "no hits" check)
grep -rnE '"family"[[:space:]]*:[[:space:]]*"reason"' daemon/tools/pok.py daemon/services/pok_gate.py

# 5) the byte-unchanged / no-migration claims — expect EMPTY
git diff --stat c11ab367f..HEAD -- daemon/services/pok_service.py daemon/services/board_service.py \
  daemon/models/board.py daemon/repositories/pok/models.py '*.sql' daemon/migrations

# 6) the changed-file count — expect 11
git diff --name-only 8abfb8c39..HEAD | wc -l
```

**A NOTE ON ACCEPTANCE GREP #3 (F8):** the earlier handoff's grep `grep -rniE 'default.{0,12}reason|fallback.{0,12}reason' … | grep -v unavailable_reason` yields **4 hits on the LOCAL VARIABLE `fallback_reason`** (`daemon/tools/pok.py:2485, 2497, 2498, 2523`) — a benign name, not a family default. **The substantive claim is the family-ASSIGNMENT grep** (check #4): `family="reason"` → **no hits**, in both the tool and the gate module.

**AND ONE MORE LITERAL, CHARACTERIZED (not hidden):** the dict-literal form `"family": "reason"` yields **exactly ONE hit** — `daemon/services/pok_gate.py:1451`, the **stub judge's** REJECT verdict for a write with no operational claim (the `reason` family's rejection TEMPLATE, in the test/dev stub-judge seam). It is a family TEMPLATE, **not** a write's default family, and it is unrelated to the bypass (whose family comes from the write's own slug). So: **assignment form → 0 hits; template form → 1 hit, accounted for.** The old handoff's "no hits" wording on the template form was imprecise and is corrected here.

**The board-authorization contract, in one place:**
- The board landing fires **iff** the agent's `tools.allow` contains the literal `"board"` **and** `_is_board_authorized(agent_id)` is true (the board's own shared helper; the authorized set is `{"ari"}`).
- Otherwise the fact is **PARKED**: POK rows 0, board items 0, a `park:` receipt in the ledger, envelope `store="park"`, `route_fired=true`, `board_authorized=false`.
- The board item's `created_by_instance` is `current_instance_id` else `"daemon:pok-write-gate"` — **never an agent id**.

**The stored row alone must tell the story:**
```
SELECT project_id, candidate_slug, verdict, judge_explanation, confidence, created_at
FROM pok_write_gate_ledger WHERE judge_explanation LIKE '[heuristic-fallback]%'
ORDER BY created_at DESC;
```
A routed admission reads `family=durability; route=board_or_kv; route_fired=true; store=board` (or `store=park`); a POK admission reads `family=reason; route=pok; route_fired=false; store=pok`. The pre-fix rows carry no family/route/store at all — the old shape is distinguishable by absence.

**The live switch (READ-ONLY — never write it):**
```
python - <<'PY'
# build the engine from the house .env, then read the two managed keys
from daemon.tools.pok import read_gate_switches
print(read_gate_switches(engine))   # (semantic_enforcement, softmax_tightening)
PY
```
Measured by this lane on the live settings: `(True, False)` — the LIVE gate runs in **ENFORCE**.

## Bash-raises used

**none.** Every command stayed inside the `[sonic-bash-rule-v1]` default (≤ 600 s): the 4-file sweep (~9 s), the registered pack (~6 s), the placement pack (~6 s), the read-only live-settings probe (120 s timeout, 2 booleans printed, no secret printed or committed) and the git/merge machinery (all fast, no `proc` background work needed). The commission's single plan-open `explore()` (the ORIGINAL dispatch) timed out at 300 s — an `explore` tool timeout, **not** a bash raise (anomaly `807e64f8`).

## Complexity self-assessment

**MEDIUM** — the verdict was reached before any dispatch, from the plan, and it is **NOT softened** here. No handover was raised, and no override was applied (the verdict stands as recorded).

Why medium and not high: every design question was pre-ruled by the front door (the allow-list's derivation from the route table, the audit surfaces to extend instead of a new column, the board/park seams to reuse instead of a parallel path, the parser's null-family tolerance, the cap lever); the change touched **3 source files + 3 test files + the registry/evidence**, added **no schema, no migration and no service change** (`pok_service.py` is byte-unchanged), and rewrote no prompt beyond one contract line. The depth is real but bounded.

**The re-dispatch did NOT change the band, and it is stated plainly why:** the F1 fix opens a **new privileged write path**, which is exactly what made the reviewer's verdict NEEDS-REVISION rather than PASS — but the fix is a **gate on an existing path**, not a new capability: the board landing already existed and already wrote; what changed is that it now consults the board's own rule instead of a cross-store grant. The measured cost of the fix is a **narrower** route (only `ari` reaches the board; every other agent parks). The re-dispatch's own modules self-assessed `medium` (the fix) and `low` (the two docs/pin bounces) — neither softened, and neither above the commission's band.

**Two behaviour changes are stated plainly** (both are the front door's ruling, both are visible): (1) under judge-unavailability the bypass now **REFUSES** a family-less or unmapped-family write instead of admitting it into POK; (2) the bypass now **ROUTES** a `durability`-family write to the board (or the park receipt) instead of POK. A third, from this re-dispatch: (3) **the board landing is now authorized by the board's own rule**, so a `shared_meta_kv` grant no longer creates a global board item, and a non-`ari` agent's routed fact lands in the **park receipt**. A fourth, smaller one: (4) the judge accepts a null family on a non-REJECT verdict — a verdict previously discarded as `unparsable`.
