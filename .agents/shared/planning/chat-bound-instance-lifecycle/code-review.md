# Code Review — chat-bound instance lifecycle (nine phases)

Date: 2026-12-14 (UTC)
Mode: 🔴 Deep-Review — governor council, 2 councilors × `code-review` (models `agentic` + `coding`; the allowed-model list carries exactly two canonical models, one councilor per model ⇒ each councilor owned two areas)
Reviewed SHA: **`793ede1cd1a855d7a44961026ab11d0fe8f78d1c`** (WIP commit "wip: chat-bound instance lifecycle — nine phases, pre-merge of latest"; parent `fc11e0aec`; 92 files = 65 M + 27 A; code delta 65 tracked files +3642/−132 plus 26 new code/test paths). All file:line below are pinned to this SHA; both councilors re-verified their fence-site citations after the base move and reported no drift.
Post-merge: HEAD **`55bbe06c2`** (`793ede1cd` + `c06dedc20`), merge concluded 2026-12-14T03:53:05Z. Merged-tree re-check: see §9.
Session IDs: governor `33c82bac-1114-4b5d-859a-98653cf35991`; councilors `b67c033b-8fa5-4e1c-92ae-c33988a4bb98` (agentic; areas A + D), `82393b71-6d06-4d41-b8da-cf4edc4d6c4f` (coding; areas B + C)

## Status

**NEEDS-FIXES** — 0 🔴 Critical · 3 blocking 🟡 · 2 resolve-or-record 🟡 · 3 further 🟡 (1 resolved at the merge) · 11 🟢.

**The invariant HOLDS in the code as read by both models independently:** after a `/new` supersession at T, no code path starts a new LLM turn on the predecessor; refusals are typed, audited and source-classed; the forward precedes any delete; R8 is clear-only; the enumeration is complete by construction with a three-layer AST census. What blocks ship is one genuine TOCTOU tightening (A2), one hot-path scoping decision (A1), and one missing pin that falsifies a headline claim (D1) — none of which invalidate the design. The council's own verdict form was APPROVE-WITH-CONDITIONS; in this review's binary form that is NEEDS-FIXES.

## Scope

| Area | Question | Owner | Verdict |
|---|---|---|---|
| A | Safety properties read in the code (G1/G2/G3 + 41 surfaces; R5; S5b-pre; S0; read-error lever; R8; refusal translation + rate limit) | agentic | APPROVE WITH CONDITIONS |
| B | Zero behaviour change for non-superseded instances; negative controls non-vacuous; enumeration `validate()` | coding | APPROVE (caveat: does not cover A1 — see §6(b)) |
| C | File-ownership compliance; each recorded deviation; token/convention hygiene + pins | coding | APPROVE |
| D | Tests real? every plan mutation exercised? approver's carried gates | agentic | APPROVE WITH CONDITIONS |
| Front-door | R13 / edge-(e) code question; `config.py` timeout not-covered; two plan contradictions' normative impact | both | see §3 |

Skills used: `code-review` (one skill per councilor).

## 1. The invariant — evidence (convergent, both models)

- **G1** `daemon/services/instance_messaging.py:3146-3169` — fence call at `:3159`, after the target-exists guard and **before** the MessageQueue/Task INSERT (`:3171`), hence before the status flip.
- **G2** `daemon/services/instance_messaging.py:4707-4729` — `arefuse_if_superseded` at `:4722`, before the only production `graph.astream`.
- **G3** `daemon/manager.py:13266-13288` — before the guarded `status=RUNNING` write; the terminal test itself is untouched.
- **Predicate** = row-existence on the dedicated `instance_supersessions` record (`daemon/services/supersession.py:233-271`), whatever the status — orthogonal to the terminal sets. `TERMINAL_INSTANCE_STATUSES` still has exactly four members (`daemon/constants.py:1059-1065`); no `"superseded"` status anywhere in `daemon/`.
- **All 41 registered surfaces** carry a fence call or inherit G1/G3: `manager`; message_queue repo (B13); `answer_helper` (B6); `messages` (B10); `auto_continue` / `boot_consistency` (B12); `instance_messaging`; `job_queue_service` (B25/R12); `question_pause_set` (B32); `schedule_fire_watch` (B29); fire supervisor (B24); `task_processor` (B31); `scheduler` (B28/B41); `instance.py` (B11); `instance_ops.py` (B2/B3); `job_queue.py` (B8); `work_notifier` (B1/B30), RDRS (B4) and `child_reports` (B5) branch on the refusal type and inherit G1/G3.
- **R8 clear-only** — `daemon/services/supersession_release.py:820-888` uses the wake-free `clear_question_pause_marker`, never `release_question_paused_set`; B32 sibling `daemon/services/question_pause_set.py:909-937`. R4 UP suppressed (`supersession_release.py:510-533`).
- **R2 forward-before-delete**, source-classed by true origin, unclassified fails closed — `daemon/services/supersession_teardown.py:96-175`; the band DELETE excludes chat prefixes (`:237-245`); whatsapp/webhook excluded per `daemon/constants.py:144`.
- **Shape A** mint-before-tombstone (`supersession.py:419-451`, `successor_instance_id NOT NULL`). CAS re-point, never wholesale upsert (`_repoint_with_loser_reread`, pinned by `tests/unit/test_supersession_new_race.py:366`).
- **Zero behaviour change**: terminal sets untouched (B3); the S13 compensation path is unchanged for every non-supersession error — `daemon/services/work_notifier.py:1597-1624` drops only on `isinstance(enq_err, SupersededTargetRefused)` **and** `source_class == SOURCE_CLASS_MACHINE`; every other error still reaches the compensation UPSERT (`:1629`), at-least-once preserved (B4).
- **Enumeration** (`daemon/services/turn_start_surfaces.py`, 41 rows / 10 exemptions): completeness is **test-enforced** by `tests/unit/test_supersession_enumeration.py:206-283` — L1 AST call-site census + L2 indirect + L3 literal net + non-vacuity floors; `validate()` (`:887`) only self-checks the registry. P-ENUM-ADD / DEL / FLIP / INDIRECT all have real targets (B1).

## 2. Approver's carried gates (explicit)

| Gate | Result | Evidence |
|---|---|---|
| Service-level `leave_room` (`daemon/repositories/room/service.py:401-416`) is the one wired, not the repo-level | met | release set resolves the service-level function; repo-level `room/repository.py` function is not called by the release path |
| Park predicate at `daemon/services/dependency_bus.py:454` | met | the release path consults the park predicate at that anchor |
| Concurrent-`/new` race sub-case | handled + pinned | `_repoint_with_loser_reread` CAS; `tests/unit/test_supersession_new_race.py:366` |
| Default posture: a fence-read DB error admits one turn on a superseded instance and is COUNTED | met | `fail_open` is the declared default (register row 17); the admit is counted by the `supersession-read-failed` counter and audited via the settings write path |

## 3. Front-door rulings (binding) — outcomes

### ITEM 1 — R13 / edge-(e): **YES, refused. R13 is a BOOKKEEPING RESIDUE. The mechanism is named.**
Both councilors traced the chain independently and answered YES:
- **Scheduler additive exclusions (first refusal):** B41 `daemon/sources/adapters/scheduler.py:3435-3443` returns `{"status":"refused","error":"superseded_target"}` **before** `_execute_run` on the re-drive of a deferred `schedule_executions` row (`_resolve_deferrable_target` at `:3431` is status-blind; the refusal that follows it is not). B28 `scheduler.py:4101-4124` sets `FIRE_OUTCOME_REFUSED_PERMANENT` and returns **before** `_defer_delivery` / `_execute_run`.
- **Authoritative gate: G1** (`instance_messaging.py:3159`) — the enqueue fence, if an additive helper were ever to fail open. **Backstop: G2** (`instance_messaging.py:4722`) at the funnel.
- The lingering handle is also actively cleaned: the teardown band DELETE (`supersession_teardown.py:237-245`) removes the scheduler-stamped deferred row, and `supersession_release.py:332-345` terminalizes `DEFERRED` executions → `SKIPPED`. `_defer_gen` is deliberately left intact (`supersession_release.py:316-318`) per plan §4.6.
- **No claim of "cleared" is made:** the guarantee is carried by the scheduler additive exclusion **plus** the G1 enqueue fence (G2 backstop). R13 itself does not hold the release; it is bookkeeping hygiene. (Coding cited the G2 hop; agentic cited B41/B28 + G1 — different hops of one chain, not a disagreement.)

### ITEM 2 — `daemon/config.py` short fence-read timeout: **ACCEPTED AS NOT-COVERED** (not a finding against the implementation).
Consequence read from the code: no per-call timeout exists — `refuse_if_superseded` (`daemon/services/supersession.py:1178`) calls `reader.get_for_predecessor` without one. Under the default `fail_open`, a hung DB read **blocks the turn** (G1 inside `asyncio.to_thread`, G2 inside `await`) until the DB responds or the driver's own timeout fires; under `fail_closed` it blocks indefinitely. The caller sees a stalled turn, not a refusal. Owning follow-up: whoever owns `config.py` / the engine (statement/pool timeouts), or an async timeout wrapper around the `to_thread` call (which would live in the fence, not `config.py`).

### ITEM 3 — the two plan contradictions: **neither resolution changed a normative row (B1–B41) or an acceptance criterion. No quote-and-change line is owed.**
- (i) §10.3 `P-NEG-CONTROL` row vs §10.2 P-2 — the row names P-2 as the expected RED, but P-2 is *defined* as a negative control that passes with the fence absent. Facts agreed by both; readings differ (§6(a)); the P-2 file `tests/unit/test_supersession_fence.py:708-760` carries both baseline-equivalence assertions (green with or without the fence) and fence-presence assertions (red when the fence is removed). Documentation ambiguity only → B2.
- (ii) §12.3 no-`kind=` rule vs acceptance-3's `kind=instance-supersede` — §12.3 CONSEQUENCE 1 is itself the scope split: the dry-run census carries no token (`plan.md:2002`, acceptance 2); the APPLY act carries `kind=instance-supersede` as the final unindented line (`plan.md:2003`, acceptance 3). Implementation matches (census P3 no `kind=`; P4 apply token). C10.
- **NEW, surfaced by the review:** a *third* plan tension — §7.2 pseudo-code and §7.5 require an audited refused row on the S0-OFF path, while §7.2's other limb says the OFF path is byte-identical to today. The implementation followed byte-identical (A3). This needs an explicit designer/leader ruling — see §11.

## 4. Findings

### 🔴 Critical
None.

### 🟡 Warnings — BLOCKING

**A2 — R5 "re-resolve immediately before each cancel" is not met.** `daemon/services/supersession_release.py:212-241`
`_rescan_arms` runs once at `:212`; the loop then cancels over the stale `scan.bound` snapshot (`:218-241`). A `_reuse_alarm` re-bind between the scan and a later cancel would cancel an arm now bound to a live instance — the exact over-reach R5 exists to prevent. Binding-carrier keying and the `not_released_rebound_to_other` skip are otherwise correct.
Fix: re-read the mapping **inside** the loop, immediately before each `cancel_schedule`; skip + record `not_released_rebound_to_other` when `agent_instance_id != instance_id`. Add a test that re-binds between scan and cancel and asserts the skip.

**A1 — `supersession_enabled(...)` is read unconditionally for every inbound message, not only `/new`.** `daemon/sources/registry.py:1275` (before `:1279 if force_new`)
Contradicts §7.2 ("read ONCE, at S0 — inside the /new path and nowhere else") and adds a settings DB read on the hot path. Fail-open, so semantics are unchanged — **not a safety hole, but a hot-path behaviour delta** on a path the plan says must be byte-identical. The P-SWITCH test misses it because `ALLOWED_SWITCH_READERS` whitelists `registry.py` wholesale (`tests/unit/test_supersession_kill_switch.py:36-43`).
Fix: move the read inside the `if force_new:` branch (or gate on `force_new and existing_mapping`); tighten the kill-switch pin to AST-assert the call sits inside that branch. **Fix, or record as a deliberate deviation.** Area B's "zero behaviour change" verdict must not be quoted as covering this (§6(b)).

**D1 — The B31 heartbeat claim-path bypass is implemented but has no pin.** `daemon/services/task_processor.py:1855-1902`
No supersession test references `claim_task` / `heartbeat_emit_stuck` / `TaskProcessor` (grep of all 12 supersession test files + `tests/unit/tools/test_supersession_census.py` = zero). The §10.3 **P-FENCE-CLAIM** mutation ("remove the consult at `task_processor.py:1855`") would **not** go RED. Therefore the implementer's **"21/21 mutation legs RED" claim is not supportable as stated** — it is at least one short regardless of execution.
Fix: add a pin driving `TaskProcessor.claim_task` over an in-memory engine with a seeded superseded `heartbeat_emit_stuck` task, asserting completion as `no_op`/`None`; then restate the mutation table with the exact command and per-leg results.

### 🟡 Warnings — RESOLVE OR RECORD

**A3 — S0-OFF legacy branch writes no audited refused row.** `daemon/sources/registry.py:1298-1315`
§7.2's pseudo-code and §7.5 both require one (`action="instance_supersede"`, `outcome="refused"`, `error_message="supersession disabled by operator"`); the implementation followed §7.2's "byte-identical to today" limb. Internal plan tension (the third one), producing an observability gap, not a safety hole.
Fix: either write the one `instance_ops_audit` `outcome=refused` row (and the M1 `outcome=refused` metric) on the OFF path, **or** record the "byte-identical-wins" adjudication explicitly in `IMPLEMENTATION-PROGRESS.md` so the deviation is deliberate. Needs the ruling in §11.

**A4 — Chat translation arm does not catch a G1-raised `SupersededTargetRefused`.** `daemon/sources/registry.py:1739` (typed arm) vs `:1755` (generic)
The chat arm catches only `SupersededBindingRefusal`. A `SupersededTargetRefused` raised at G1 for a chat-bound message falls to the generic `except Exception`, which records an intake failure but does **not** send the §2.10(b) product string — a user-invisible drop. Reachable only when the mapper record read fail-opens (`daemon/sources/mapper.py:349`) while G1's read succeeds: narrow, but a P-17 edge.
Fix: add a chat arm catching `SupersededTargetRefused` (`source_class == chat`) that sends `SUPERSEDED_SESSION_PRODUCT_STRING`, or prove the mapper fail-open cannot let a chat target reach a fenced G1.

### 🟡 Warnings — other

**B2 / ITEM 3(i) — P-NEG-CONTROL row wording.** `tests/unit/test_supersession_fence.py:708-760`; plan §10.3 vs §10.2.
Fix: make the row name the specific RED assertions (the fence-before-flip tests `test_the_fence_is_evaluated_before_the_flip_at_g1/g2/g3`) rather than the P-2 file, so neither reading is contradicted. Documentation only; no normative row changes.

**C4 / ITEM 2 — no per-call fence-read timeout.** `daemon/services/supersession.py:1178` — record in not-covered material with the consequence in §3 ITEM 2; owner = `config.py`/engine.

**C9 / D3 — `.agents/tester/PACKS.md` PHASE 9 census block was duplicated in the WIP commit** (marker `chat-bound-supersession-census-20261213-begin` ×2; the copies differed in one character, "20 nodes" vs "19 nodes"). **RESOLVED AT THE MERGE `55bbe06c2`**: giter kept the "20 nodes" copy (measured `--collect-only` = 20) and removed the 11-line "19 nodes" copy; dispatcher-confirmed on HEAD: begin marker ×1, end marker on the file's last line (6723). Residual cosmetic: no blank line between the upstream block end (6662) and ours (6663).

### 🟢 Suggestions

| # | file:line (`793ede1cd`) | Note | Fix |
|---|---|---|---|
| D2 | `daemon/services/supersession.py:455-461`; `tests/unit/test_supersession_release.py:186-271` | P-S5BPRE-ORDER has forward tests but **no act-level call-order pin** (`forward_fn` before `terminate_fn`). Structurally safe anyway: the band's `message_queue` DELETE removes only non-chat rows (`supersession_teardown.py:237-245`), so a chat row cannot be destroyed. | Add a recording-fn call-order test injected into `run_supersession_act`. |
| D5 | `daemon/services/supersession_teardown.py:196-258` vs `daemon/services/instance_lifecycle.py:5757-5834` | The P-scoped band **re-derives** the terminate band's five SQL statements instead of calling them — Phase-5 acceptance 3 met in spirit (the DELETE is deliberately narrowed to machine-only), but the two copies can drift. | Cross-reference comment/pin from the band to the lifecycle band, or extract a shared statement source. |
| D4 | — | The implementer's "201 passed / 1 deselected, 21/21 RED" was **not executed by this council** (merge fence; intermittent `bash.exec` refusals `budget-reservation-saturated`). Static reading shows pins are substantive (real functions over in-memory SQLite, typed refusals, row counts), not tautological — except D1. | Re-run the pack on the concluded merge tree and adjudicate the mutation table there. |
| B1 | `tests/unit/test_supersession_enumeration.py:206-283`; `turn_start_surfaces.py:887` | Completeness is test-enforced, not runtime-enforced: `validate()` only self-checks the registry. By design (§3.6). | State the boundary in the plan's "COMPLETE BY CONSTRUCTION" claim so no reader expects `validate()` to be the detector. |
| B3 | `daemon/constants.py:1059-1065` | Terminal sets untouched — four members, no `"superseded"`. ✔ | None. |
| B4 | `daemon/services/work_notifier.py:1597-1624`, `:1629` | Negative control A non-vacuous; at-least-once preserved. ✔ | None. |
| B5 | `daemon/services/instance_messaging.py:4722`; `daemon/sources/adapters/scheduler.py:4101` | ITEM 1 funnel half: YES, refused. ✔ | None — §3 ITEM 1. |
| C1 | `daemon/api.py` (+89, 2 hunks @4414, @4519) | Ownership clean: `daemon/config.py`, `daemon/repositories/task/repository.py`, `tests/conftest.py`, `daemon/services/instance_lifecycle.py` untouched; `api.py` = one registration block + one boot-half block exactly; PACKS rows appended at the end. Verified via `git diff --name-only fc11e0aec..HEAD`. ✔ | None. |
| C2 | `daemon/services/supersession.py` | Classifier homed here (plan's §11.3 map omitted it) — acceptable: the module owns predicate, act, release set, refusal envelope, counters. | Record as intentional. |
| C3 | `daemon/services/metrics_query/wiring/vocab.py` | M3 = 11 labels (G1/G2/G3 + B2/B3/B6/B8/B9/B10/B11/B34), not the plan's 14 entry-surface names — shared choke points cannot know which entry surface converged on them; 14 would declare values no site can emit. Reconciled at import against `FENCE_CLASSES` ∪ registered `surface_id`s. | None. |
| C5 | `daemon/tools/supersession_census_auth.py`; `daemon/tools/_tool_registry.py:999`; `agents/ari/meta.json` | Census id ari-only, privileged category 24→25, ari meta tail entry — matches D-46. ✔ | None. |
| C6 | `daemon/tools/instance_ops.py:2895-2931` | Successorless retire = one audit row (`:2905`) + p-scoped teardown (`:2922`) + release with `successor_instance_id=None` (`:2926`), no tombstone — as recorded. ✔ | None. |
| C7 | `daemon/services/event_registry/catalog.py:340-379` | Kinds bridged (`instance_superseded`, `instance_supersede_skipped`), observer writer untouched, both satisfy `_KIND_RE` (underscores, no hyphen); catalog 24→26. ✔ | None. |
| C8 | `tests/unit/test_supersession_*.py` | Mutation restores by byte-copy rather than `git checkout --` — correct for an uncommitted (now WIP-committed) tree. ✔ | None. |
| C10 | plan §12.3; census P3/P4 | ITEM 3(ii) reconciles inside the plan; implementation matches. ✔ | None. |

Hygiene summary (area C): one canonical vocabulary; typed refusal tokens as the plan names them; VOCABULARY_VERSION 13 / artifact 68 / catalog 26 / category 24→25 consistent with the registration pins as read; observer-channel kinds satisfy `_KIND_RE`. The three pre-existing `VOCABULARY_VERSION` drift pins (code 12 vs pins asserting 11 at the pre-implementation tip) were **not exercised** by this council.

## 5. File-ownership compliance (priority 4)

- `daemon/config.py`, `daemon/repositories/task/repository.py`, `tests/conftest.py`: **untouched**. `daemon/services/instance_lifecycle.py`: **untouched** (no edits at all, hence none outside the ~5450–5862 band) — the teardown band re-derives its statements instead (D5).
- `daemon/api.py`: **exactly +89 in 2 hunks** (@4414 registration block, @4519 boot-half block) — confirmed, nothing else.
- `.agents/tester/PACKS.md`: rows appended at the END; the WIP commit carried a duplicated census block, resolved at the merge (C9/D3); dispatcher-confirmed on `55bbe06c2`.
- Docs 01–04 and the plan set: the planning directory is untracked, so adjudicated by mtime only — docs dated Dec 13 01:04–03:20; `IMPLEMENTATION-PROGRESS.md` Dec 14 03:20. No evidence of edits to 01–04 or the plan set.

## 6. Disagreements, surfaced explicitly

- **(a) P-NEG-CONTROL reading.** coding: "the row's expected RED should read P-1/P-8, not P-2". agentic: "reconciled by §10.3's own parenthetical — the P-2 file carries both assertion classes". Agreed on facts and on "no normative row changed". Adjudication: agentic's reading is the stronger one; coding's is the actionable one — name the specific RED assertions (B2).
- **(b) Is A1 an area-B violation?** coding approved B without assessing the unconditional `supersession_enabled` read; agentic flags it as a hot-path settings read on every non-`/new` message. **Not converged.** Semantically neutral (fail-open) but a behaviour delta on a path the plan says must be byte-identical ⇒ belongs to both A and B; B's verdict does not cover it.
- **(c) D5 vs C1.** Not contradictory — C1 verified *ownership* (lifecycle file untouched); D5 flags that the untouched band is now *duplicated by re-derivation*. Both stand; D5 is the forward-risk item.
- **(d) ITEM 1 citations.** coding cited G2 (`instance_messaging.py:4722`); agentic cited B41 (`scheduler.py:3435-3443`), B28 (`:4101-4124`) and G1 (`:3159`) with G2 as backstop. Complementary hops of one chain; same YES.
- **(e) Evidence arithmetic.** Implementer: "201 passed / 1 deselected". coding measured **221 passed / 1 deselected** on the supersession pack at `793ede1cd` (clean tree, pre-merge). Scope difference unexplained — the implementer should state the exact command. Neither figure has been reproduced on the merged tree.
- **(f) Count note.** coding's summary line says "7 🟢" while its table lists 12; the table is what counts (folded to 11 here after moving C9 to 🟡). Immaterial; recorded for integrity.

## 7. Tests (priority 7) — what was run, by whom, on which SHA

| Who | What | SHA / tree | Result |
|---|---|---|---|
| coding councilor | supersession pack (scoped) | `793ede1cd`, clean tree, before the merge began (03:42:14Z) | **221 passed / 1 deselected** |
| agentic councilor | none — static reading of the pins | `793ede1cd` (+ post-move re-verification of fence sites) | verdict by reading; `bash.exec` intermittently refused (`budget-reservation-saturated`) |
| council (both) | **mutation legs: NOT executed** (governor read-only precedence — no temporary source edits) | — | the "21/21 RED with byte-identical restore" claim is **unverified by execution**; D1 shows at least one leg has no pin ⇒ false as stated |
| giter (not this council) | guideline pin suite `tests/unit/test_guideline_absent_config_neutral_pins.py` | `55bbe06c2` | 3 failed / 51 passed — all three = ONE pre-existing rotted LINE pin `daemon/services/ram_guard/guard.py:866` (anchor now at `:879`; reworked upstream 2026-12-13, not this lane) |
| dispatcher | no pytest — held per the leader's "do not run the suite until I tell you the merge is concluded" | — | see §9 for the read-only confirmation performed |

Pin quality (static): real functions over in-memory SQLite, typed refusals, row counts — substantive, not tautological, **except D1**. Every plan-named mutation except P-FENCE-CLAIM has a target in the test files as read.

## 8. Not covered

- Mutation legs by execution (see §7); the merged-tree pack run; the three pre-existing `VOCABULARY_VERSION` drift pins; the `fail_closed` slow-read audit path (no timeout exists to trigger it).
- **ITEM 2** — `config.py` short fence-read timeout: accepted as not-covered; consequence in §3; owner = `config.py`/engine.
- Docs 01–04 / plan set: mtime adjudication only (untracked directory).
- `origin/latest` has moved again to `efd4db30` (4 commits past `c06dedc20`); intersection with this lane's 92 files = 0 (giter-reported) — a follow-up merge is conflict-free; not reviewed here.

## 9. Post-merge re-check (leader's item 3) — dispatcher-confirmed on HEAD `55bbe06c2`

Read-only `git show HEAD:<path> | grep` on 2026-12-14 after the governor's report:
- `MERGE_HEAD` absent; `UU` count 0; porcelain = 1 entry (the untracked planning dir).
- `docs/guidelines/guideline-absent-config-neutral.md`: rows **12–15 = live-views**, **16 = `INSTANCE_SUPERSESSION_ENABLED`**, **17 = `INSTANCE_SUPERSESSION_READ_ERROR_MODE`** (lines 102–107); paragraph at 318–319 reads "EXACTLY 47 pins = 4 line/range pins + 43 token pins … 47 (36 shipped + 7 live-views rows 12–15 + 4 chat-bound rows 16 and 17)". Zero conflict markers.
- `tests/unit/test_guideline_absent_config_neutral_pins.py`: `EXPECTED_PIN_COUNT = 47` (`:166`); comment at `:161` cites "rows 16-17 … 4 line/range pins + 43 token"; zero conflict markers. (`MIN_PINS = 47`, `token == 43`, `line == 4` are giter-reported via the suite's own parser; not separately grepped by the dispatcher.)
- `.agents/tester/PACKS.md`: census begin marker ×**1**; end marker at line **6723 = last line of the file** ⇒ our rows appear exactly once and at the END.
- Verdict on item 3: **renumbering and constants are consistent in the merged document.** The suite's residual red is the upstream-rotted `guard.py:866` LINE pin, owned elsewhere.

## 10. Recommendations (priority-ordered)

1. **A2** — per-cancel R5 re-resolve in `supersession_release.py:212-241` + a re-bind-between-scan-and-cancel test.
2. **A1** — scope the `supersession_enabled` read to the `/new` branch (`registry.py:1275`) and tighten `test_supersession_kill_switch.py:36-43` off the wholesale whitelist — or record the deviation.
3. **D1** — add the B31 claim-path pin; restate the mutation table with the exact command and per-leg results.
4. **A3 / A4** — resolve or record, after the §11 ruling on the third plan tension.
5. On the concluded merge tree `55bbe06c2`: run `test/packs/chat_bound_supersession_fence.sh` + the supersession unit set; execute the mutation legs there with byte-copy restore; reconcile 201 vs 221.
6. B2 row wording; D2 call-order test; D5 cross-reference; record ITEM 2 as not-covered.
7. Follow-up merge to `efd4db30` before the tester starts (intersection 0) — giter-owned.

## 11. Open questions for the orchestrator

1. **A3 — the third plan tension (§7.2 audit row vs §7.2 byte-identical OFF path): which limb wins?** If byte-identical wins → I record it as a deliberate deviation in `IMPLEMENTATION-PROGRESS.md` and the review closes A3 as recorded. If the audit row wins → the OFF path must write one `instance_ops_audit outcome=refused` row + M1 `outcome=refused` before ship.
2. **A1 — fix or record?** I recommend the fix (move the read inside `if force_new:`; small, restores §7.2 literally) plus the AST-scoped kill-switch pin. If recorded instead, area B's zero-behaviour-change verdict must carry the A1 caveat explicitly.
3. **Authorization to run the scoped pack + supersession unit set on the concluded merge tree `55bbe06c2`** (`-p no:cacheprovider`, `PYTHONDONTWRITEBYTECODE=1`, byte-copy restores). Without it, the mutation table stays unverified by execution and the 201-vs-221 delta stays open.


---

## Fix-pass re-review

Date: 2026-12-14 (UTC)
Mode: **Direct code re-review (read-only, NO council, no sub-agents)** — the recovery path after two council-based re-reviews spawned idle councilors. Every verdict below is read from the CODE in the worktree, not from the implementer's report. Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `55bbe06c2`, fix pass = the uncommitted delta.

### Stat confirmation (exact)
`git diff 55bbe06c2 --stat` → **7 files, +907 / −108**, names EXACTLY as expected: `.agents/tester/PACKS.md` (+10/−6), `daemon/services/supersession_release.py` (+46/−17), `daemon/sources/registry.py` (+211/−68), `tests/unit/test_supersession_fence.py` (+89), `tests/unit/test_supersession_kill_switch.py` (+106/−17), `tests/unit/test_supersession_refusal.py` (+235), `tests/unit/test_supersession_release.py` (+210). No extra, none missing. `git status --porcelain` = the 7 modified + one untracked entry (the planning dir, left alone). ✔

### Check 1 — A2 (R5 TOCTOU) — **FIXED, pin non-vacuous**
The per-cancel re-resolve is real: `supersession_release.py:250-268` re-reads `get_instance_mapping(source_id, mapping.external_user_id)` **immediately before** `cancel_schedule(source_id)` (`:272`). Foreign binding ⇒ `late_rebound` + `_emit_rebound` + `_rebound_receipt`, `continue` (cancel skipped); vanished row ⇒ `late_unbound` ⇒ `not_released_classification_unknown`. `_rescan_arms` (`:156-191`) itself calls `get_instance_mapping` per arm, so the test's call-ordering is sound: `TestP18RebindSurvival::test_an_arm_rebound_between_the_scan_and_its_cancel_survives` subclasses the repo so `get_instance_mapping` call **#1 = the scan** (returns P) and call **#2 = the per-cancel re-read** (returns Q); it asserts `cancelled == []`, the `not_released_rebound_to_other` receipt present, the M5 counter emitted once, and the arm still armed. This is a genuine between-scan-and-cancel re-bind, not a trivially-passing mock. Mental mutation P-REBIND-SKIP (drop the per-cancel re-read) ⇒ only call #1 runs ⇒ `scan.bound=[arm-1]` ⇒ `cancel_schedule("arm-1")` fires ⇒ `cancelled==["arm-1"]` ⇒ **RED**. ✔

### Check 2 — A1 (S0 read scoping) — **FIXED**
`supersession_enabled(...)` now sits inside `if force_new:` (`registry.py:1275` guard, `:1287` read). The non-`/new` path is unchanged except the removal of the one previously-unconditional read — i.e. relative to `55bbe06c2` the SOLE non-`/new` delta is the A1 fix itself; relative to the true legacy baseline the hot path is byte-identical (zero supersession reads, no branch, no counter). The three AST pins in `test_supersession_kill_switch.py` are non-vacuous by mental mutation: `test_the_act_switch_read_sits_inside_the_force_new_branch` asserts exactly ONE call, owner `_handle_message`, and walks parents requiring the call node to be in an `if force_new:` **`.body`** — moving the read back out makes the assignment a sibling BEFORE the `If`, never its descendant, so `guarded_by_force_new` stays False ⇒ **RED**; `test_no_module_outside_the_new_branch_calls_the_act_switch` bounds callers to `REGISTRY_MODULE`; `test_the_read_error_lever_is_read_only_by_the_fence_and_the_auto_heal` keeps the LEVER (`supersession_read_error_mode`) on its `{supersession.py, mapper.py}` whitelist (`:33-42`). ✔

### Check 3 — D1 (B31 claim-path pin) — **PIN ADDED, fence pre-existing, control non-vacuous**
`test_supersession_fence.py::TestPB31ClaimGateHeartbeat` drives the REAL `TaskProcessor.claim_task` over an in-memory engine with a seeded superseded `heartbeat_emit_stuck` task ⇒ `claimed is None`, row `COMPLETED`, result `{"success": True, "emission": "no_op", "reason": "superseded_target"}`; negative control (live sibling) claims (`claimed.id == task.id`). The fence itself lives at `daemon/services/task_processor.py:1856-1890` (guard on `task_type == "heartbeat_emit_stuck"` + `_instance_is_superseded` ⇒ `complete_task({... "superseded_target"})` ⇒ `return None`), and it is **present verbatim in `793ede1cd`** (`git show 55bbe06c2:... | grep` → `:1856`+). No caller fix was required — the pin-only claim in the report is correct. Mutation P-FENCE-CLAIM (consult ⇒ `if False:`) ⇒ the superseded heartbeat is claimed/run ⇒ fenced leg **RED** (executed, byte-identical restore `0aecc1c9394a…`). ✔

### Check 4 — A4 (chat arm) — **FIXED**
Bounded 2-attempt re-route at the durable enqueue (`registry.py:1686-1733`): `for _enqueue_attempt in range(2)` catches `SupersededTargetRefused`; attempt 0 + chat ⇒ `_reroute_superseded_chat_target` (`:2190`, which calls the mapper auto-heal `_resolve_superseded_binding(mapping, source_id, external_user_id)` — signature verified at `mapper.py:352-356`) re-targets and retries; attempt 1 or non-chat ⇒ raise. Except-ladder order is correct: `SupersededBindingRefusal` (`:1785`) → `SupersededTargetRefused` (`:1801`) → `Exception` (`:1821`) — both typed arms BEFORE the generic. `_refusal_is_chat` (`:2177`) derives from `source_class_for(...)`, never the presentation role. Loud typed fallback: chat ⇒ `_translate_superseded_refusal` (`:2110`, widened to carry both typed refusals, successor id from `successor_instance_id` OR `superseded_by`) ⇒ explicit `adapter.send(...)` verbatim product string + `return` — no path drops a chat message silently and no path returns 500. `TestA4TheG1ChatArm` in `test_supersession_refusal.py` (+235). Duplication note (🟢, not blocking): the two typed arms both call `_record_intake_failure` + `_translate_superseded_refusal` for chat — mild and justified (the machine-path behaviour differs). The +211 lines place the helpers at the class tail after `_translate_superseded_refusal`, which is natural. ✔

### Check 5 — D2 (order pin) — **PIN ADDED, matches plan §2.3**
Plan §2.3 (`plan.md:250-256`): S0→S4→**S5a(tombstone)**→**S5b-pre(forward)**→**S5b(teardown)**→S5c→S6→S7 — "the durable mark precedes anything that moves a message." Code order matches: `supersession.py:458` `forward_fn()` runs before `:461` `terminate_fn()`, after the S5a commit. `TestPS5bpPreOrder::test_the_forward_precedes_the_teardowns_message_queue_delete` asserts `order == ["forward", "teardown"]`, the tombstone row is committed before the forward, the chat row has left P at teardown entry, lands on S, and the machine row is dropped. Mutation P-S5BPRE-ORDER (swap) ⇒ `["teardown","forward"]` ⇒ **RED**. ✔

### Check 6 — Mutation-table honesty — **HONEST**
`PACKS.md` + `IMPLEMENTATION-PROGRESS.md` both restate: P-FENCE-CLAIM and P-S5BPRE-ORDER are **EXECUTED** (RED + byte-identical restore hashes `0aecc1c9394a…` / `3ac841c8a9e6…`); P-REBIND-SKIP shows two executions (P8 scan-time + per-cancel, restore `d28d49c0c8b0…`); the twelve §10.3 legs without an executed mutation are named as **"pin present — mutation leg DEFERRED-BY-DISK (not executed)"** and "must not be counted"; executed-to-date total = **24**. No leg claims RED without an executed run. **No mutation residue:** `git diff 55bbe06c2 --stat` = only the 7 expected files, and the two in-place-mutated sources are pristine — `git diff 55bbe06c2 --stat -- daemon/services/task_processor.py daemon/services/supersession.py` is EMPTY (byte-identical). ✔

### Check 7 — Fences untouched — **YES**
`git diff 55bbe06c2 --stat -- daemon/config.py daemon/repositories/task/repository.py tests/conftest.py daemon/services/instance_lifecycle.py daemon/api.py docs/guidelines/guideline-absent-config-neutral.md` is **EMPTY**. The PACKS census block is untouched: begin marker `chat-bound-supersession-census-20261213-begin` ×1 (`PACKS.md:6718`) and end marker at `:6727` = the file's last line (the delta's +10/−6 edits sit at `:6674-6708`, before the block). ✔

### Check 8 — R13 property read + posture
**PROPERTY = HANDLE-ONLY (no instance predicate at write time).** The carrier reset in `_release_schedule_executions` calls `source_repo.apply_scheduler_defer_state(source_id, count_delta=0, reset_count=True, clear_since=True, clear_message_id=True)` at `supersession_release.py:389`; the underlying UPDATE is `... WHERE source_id = :source_id RETURNING config` — `daemon/repositories/source/repository.py:662` (PostgreSQL / jsonb branch) and `:690` (SQLite branch). **No `agent_instance_id` column / no CAS** — keyed by handle only. The window is `_rescan_arms(...)` at `supersession_release.py:377` → the write at `:389`; there is **no** `get_instance_mapping` re-read between them (the loop only re-reads `get_source_config` for `had_episode`). The docstring at `:350-351` — "The carrier clear is BINDING-CHECKED (an arm re-bound to Q keeps Q's deferral state)" — is **contradicted by the code**: the caller passes no instance id and the SQL has no instance predicate.

Per the stated rule, **handle-only ⇒ BLOCKING-class**: a row re-bound to the SUCCESSOR between the scan and the reset has its carrier (`_defer_message_id` anchor / `_defer_since` clock / `_defer_count`) reset FOR the successor — a silently corrupted/dropped delivery for the LIVE instance. **This is PRE-EXISTING** (the `_release_schedule_executions` function is unchanged by the delta: `git diff 55bbe06c2 -- daemon/services/supersession_release.py | grep '_release_schedule_executions\|apply_scheduler_defer_state'` → none), **but the delta fixed A2 in the sibling `_release_schedule_configs` and left R13 at the identical pre-fix state.**

**Genuine difference?** No. R13 has the same shape A2 had before the fix — a fresh `_rescan_arms` snapshot followed by a loop that writes without an inner re-read. R5 (which runs first) genuinely reduces exposure (arms bound to P are disarmed before R13), but the scan→write window survives it, exactly as the scan→cancel window survived R5 in A2. **⇒ A2 and R13 must end with the SAME posture; they do not.** Recommendation (small, ~10 lines — the A2 pattern): inside the `for mapping in scan.bound:` loop, immediately before `apply_scheduler_defer_state`, re-read `source_repo.get_instance_mapping(source_id, mapping.external_user_id)`; if `getattr(current, "agent_instance_id", None) != instance_id`, SKIP the reset (and exclude it from `carriers_cleared`), optionally emitting the same `not_released_rebound_to_other` receipt. Also correct the false "BINDING-CHECKED" docstring (implement the check, or reword it).

### Check 9 — Pre-existing failure classes — untouched
`tests/.../test_chat_source_live_injection.py` and `tests/.../test_mapper_e1…` are **not** in the delta (`git diff 55bbe06c2 --name-only | grep -i 'chat_source_live_injection\|mapper_e1'` → none); `daemon/sources/mapper.py` is not in the delta either. Zero diff hunks in those regions. Not run, per instruction. ✔

### Check 10 — Counts (four figures)
- **Collect-only, 13 files** (the pack's 12 + `tests/unit/tools/test_supersession_census.py`): `230/231 tests collected (1 deselected) in 3.85s` → **collected 231 / deselected 1** (230 selected for run). (The census file's 20 nodes are not in the pack: 231 − 211 = 20.)
- **Lane pack run, 12 files** (`bash test/packs/chat_bound_supersession_fence.sh`): `210 passed, 1 deselected, 15 warnings in 45.03s` → **passed 210 / collected 211 / deselected 1 / failed 0** — `RESULT: PASS`, rc=0.

### Not covered
- The §10.3 `DEFERRED-BY-DISK` mutation legs (12) remain unexecuted (owned by the tester's A/B; disclosed honestly in both docs).
- `test_chat_source_live_injection` / `test_mapper_e1` were NOT run (per instruction); confirmed untouched.

### Verdict
The five named fix-pass items (A1, A2, A4, D1, D2) are correctly implemented, correctly pinned (each pin non-vacuous under mental/executed mutation), the pack is green (210 passed / 211 collected / 1 deselected / 0 failed), no mutation residue exists, and the fences + census block are pristine. **The one blocking item is R13** (`supersession_release.py:377-389`): the carrier reset is handle-only at the write (no instance predicate), the "BINDING-CHECKED" docstring is false, and the delta fixed A2 while leaving its sibling at the identical pre-fix posture — so the release does not end with the same posture A2 was just given. Fix = the small A2-pattern per-item re-resolve on R13's loop + the docstring correction.

**VERDICT: NEEDS-FIXES** — blocking: R13 carrier reset is handle-only (`supersession_release.py:389` → `WHERE source_id=:source_id`, `repository.py:662/:690`), with a false "BINDING-CHECKED" docstring (`:350-351`) and inconsistent posture vs the now-fixed A2.


---

## Fix-pass re-review — round 2

Date: 2026-12-14 (UTC)
Mode: **Direct read-only spot-check (no council, no sub-agents)**, worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `55bbe06c2`, cumulative uncommitted delta. Verdicts read from CODE, not the implementer's report. (The `bash.exec` RAM guard was fleet-saturated; the lane pack was run via `proc_run` — the documented escape hatch — and exited rc=0.)

### Stat / scope (cumulative)
`git diff 55bbe06c2 --stat` → **still exactly 7 files, now +1141 / −125** (round-1 was +907/−108): `PACKS.md` (+?), `daemon/services/supersession_release.py` (167 changed), `daemon/sources/registry.py` (278 changed), `test_supersession_fence.py` (+89), `test_supersession_kill_switch.py` (+123), `test_supersession_refusal.py` (+235), `test_supersession_release.py` (357 changed). `git status --porcelain` = the 7 modified + the untracked planning dir only. ✔

### 1 — R13 per-reset re-resolve — **CORRECT**
`_release_schedule_executions` (`supersession_release.py:357`) re-reads `get_instance_mapping(source_id, mapping.external_user_id)` at **:422-424, immediately before** each `apply_scheduler_defer_state` reset (:437-444). Foreign binding ⇒ `late_rebound` + `_emit_rebound("schedule_executions", source_id)` + `skip_outcomes.append(_not_reset_rebound_receipt(source_id))` + `continue` (:428-432) — and because the `continue` precedes the `if had_episode: carriers_cleared += 1` (:445-446), the skipped arm is **excluded from `carriers_cleared`**. Vanished row ⇒ `late_unbound` (:425-427) ⇒ `not_released_classification_unknown` (:452-467). Scan-time `scan.rebound` is also receipted (:448-450). Summary note composes `carriers_cleared={carriers_cleared} rebound={len(scan.rebound)+len(late_rebound)}` (:469-485) and returns `[summary] + skip_outcomes`. Matches the claim file:line-for-file:line. ✔

### 2 — Docstring — **ACCURATE**
`:360-379` now states the ACTUAL behaviour: "The carrier clear is BINDING-CHECKED: `_rescan_arms` classifies each arm, then — per item — the arm's current C1 mapping row is re-read IMMEDIATELY before its reset. An arm re-bound to another instance (Q) is SKIPPED (recorded `not_released_rebound_to_other`; Q keeps its deferral state) and excluded from `carriers_cleared`; a vanished binding is recorded `not_released_classification_unknown`." This is now TRUE of the code (the earlier false "BINDING-CHECKED" claim is retired — it is binding-checked by the :422 re-read). ✔

### 3 — Test non-vacuous — **GENUINE**
`test_supersession_release.py:631-775` `TestR13CarrierRebind::test_a_carrier_rebound_between_the_scan_and_its_reset_survives`. A repo double sequences TWO mapping reads (call #1 = scan → P; call #2 = per-reset → Q) and records every `apply_scheduler_defer_state` call. Asserts: `not_released_rebound_to_other` present; summary note has `carriers_cleared=0` and `rebound=1`; `summary.count == 0`; `emitted == [("schedule_executions", SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)]`; `reset_calls == []` (reset never reached); and Q's `_defer_message_id`/`_defer_since`/`_defer_count` **survive verbatim** (:751-775). Mental mutation P-R13-CARRIER-REBIND (remove the :422 re-read) ⇒ only call #1 runs ⇒ arm stays P-bound ⇒ reset fires ⇒ `reset_calls=["arm-1"]` AND `_defer_message_id` wiped ⇒ **RED** on ≥2 independent assertions. A single mock cannot express the window — the test does. ✔

### 4 — Receipt vocabulary — **INTACT**
`_not_reset_rebound_receipt` (`:213-232`) reuses `RECEIPT_REBOUND = "not_released_rebound_to_other"` (`:78`) — no new receipt status. The closed `RECEIPT_*` set is unchanged at 6 (`:75-85`: released, already_absent, not_released_classification_unknown, not_released_rebound_to_other, failed, not_released_suppressed). The counter token is the SAME `SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN = "supersede_not_released_rebound_to_other"`, and the handle kind `"schedule_executions"` is a **pre-existing** member of `daemon/services/supersession.py`'s `RELEASE_REGISTRY`/`RELEASE_ORDER` (that file is byte-identical to `55bbe06c2`; residue check below). **No new token, no M5/P7 metric-label change.** ✔

### 5 — registry.py EOF — **CLEAN**
`git diff --check c06dedc20 -- daemon/sources/registry.py` → rc=0 (no trailing-whitespace / blank-at-EOF error). The file ends with exactly ONE `\n` after the last code line (`return None\n`; `trailing_newlines == 1`). registry.py changed-line count dropped 279→278 vs round 1, consistent with the single trailing-blank-line strip. ✔

### 6 — No other changes — **YES**
Diff = the 7 files only. Fenced files `config.py`, `task/repository.py`, `conftest.py`, `instance_lifecycle.py`, `api.py`, and `docs/guidelines/guideline-absent-config-neutral.md` (rows 16–17 / 47 pins) have **empty** diff vs `55bbe06c2`. PACKS census block intact: begin marker ×1, end marker ×1 at `PACKS.md` line 6728 = the last line (untouched; the delta's edits are at :6672-6708, before the block). PACKS mutation→test table registers **`P-R13-CARRIER-REBIND` EXECUTED 2026-12-14 fix round 2** (RED `1 failed`, restore byte-identical `168e81cab07b…`), restatement total moves 24→**25**, and the twelve `DEFERRED-BY-DISK` legs still read "pin present — mutation leg DEFERRED-BY-DISK (not executed)" — no leg claims RED unexecuted. ✔

### 7 — No mutation residue — **YES**
`git diff 55bbe06c2 --name-only | wc -l` = 7. `task_processor.py` and `supersession.py` (the two in-place-mutated sources) have **empty** diff vs `55bbe06c2`; so do every fenced file and the guideline register. ✔

### Re-run — four figures
`bash test/packs/chat_bound_supersession_fence.sh` (via `proc_run`, rc=0): `211 passed, 1 deselected, 15 warnings in 47.66s` → **passed 211 / collected 212 / deselected 1 / failed 0** — `RESULT: PASS`. (Round 1 was 210 passed; the +1 is the new `TestR13CarrierRebind` node — it ran and passed, not deselected.) Matches the implementer's 211/212/1/0 exactly. ✔

### Verdict
All seven claims verified against the code. The R13 handle-only defect is cured: the carrier reset is now binding-checked per-reset (posture identical to A2/R5), the pin is genuine and mutation-RED, the receipt vocabulary is unchanged, the docstring is truthful, the EOF is clean, and no residue or scope-creep exists. Pack green.

**VERDICT: APPROVE** — the delta is ready for the tidier and the tester. (The 12 §10.3 `DEFERRED-BY-DISK` mutation legs and the A/B regression remain the tester's, as recorded.)


---

## Fix-pass re-review — round 3

Date: 2026-12-14 (UTC)
Mode: **Direct read-only regression check (no council, no sub-agents)** — scope = the CHANGED sections only, confirm behaviour-preservation and that nothing else moved. Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `55bbe06c2`, cumulative uncommitted delta. Verdicts read from CODE. (Pack run via `proc_run`, rc=0 — the fleet RAM guard was saturated.)

### Stat / scope
`git diff 55bbe06c2 --stat` → **exactly 8 files, +1280 / −156** + the untracked planning dir: `PACKS.md`, `daemon/services/supersession.py`, `daemon/services/supersession_release.py`, `daemon/sources/registry.py`, `test_supersession_fence.py`, `test_supersession_kill_switch.py`, `test_supersession_refusal.py`, `test_supersession_release.py`. `PACKS.md` byte-unchanged this round (17 changed as at round 2); `test_supersession_kill_switch.py` unchanged this round. Fenced files `config.py`, `task/repository.py`, `conftest.py`, `instance_lifecycle.py`, `api.py` and `docs/guidelines/guideline-absent-config-neutral.md` → **empty** diff. PACKS census block intact (begin ×1, end ×1 = last line). registry.py EOF still clean (`git diff --check c06dedc20 → rc=0`, exactly one trailing `\n`). ✔

### 1 — `supersession.py` header/comment only + one log — **CONFIRMED by independent AST re-derivation**
Re-derived: parse current and `git show 55bbe06c2:daemon/services/supersession.py`; strip the module docstring; compare. **Body statements: 70 both sides**; `ast.dump` differs in exactly **ONE** top-level statement — body index 51 = `_read_managed_overrides` (`:890`), which carries the item-5 `logger.debug` (`:923`). All other differences are docstring (:1, :56-74) / comment (:562-566) text, which are not AST nodes. The implementer's 70-node claim is exactly reproduced. ✔

### 2 — `supersession_release.py` design docstring — **ACCURATE**
`:15` now reads "Receipt-returning, failure-visible: a releaser RETURNS a receipt rather than raising — a genuine failure becomes a `failed` receipt …". Verified against the code: `_release_park_tombstone` (`:927`) returns `status=RECEIPT_FAILED` on a failed clear (`:988`), it does not raise — so "returns a receipt" is truthful. `_emit_rebound` (`:183-192`) is a `try/except → logger.debug` best-effort hook — matching the docstring's second "deliberately best-effort" clause. ✔

### 3 — parameterized `_rebound_receipt` — **behaviour-identical at both call sites**
`_rebound_receipt(source_id, *, noun="arm", action="not cancelled", contract="B1 TOCTOU re-resolve, §4.1 R5/P-18", release_fn="…scheduling_service.py::cancel_schedule", storage="instance_mappings")` (`:195`); `_not_reset_rebound_receipt` is a thin specialization (`:225`) passing `noun="carrier", action="NOT reset", contract="R13 TOCTOU re-resolve, §4.1 R13", release_fn="…apply_scheduler_defer_state", storage="source_configs.config"`. Rendering the note template `f"{noun} {source_id} re-bound to another instance — {action} ({contract})"`: R5 → `"arm {id} re-bound to another instance — not cancelled (B1 TOCTOU re-resolve, §4.1 R5/P-18)"`; R13 → `"carrier {id} re-bound to another instance — NOT reset (R13 TOCTOU re-resolve, §4.1 R13)"` — **character-identical** to the pre-refactor inline notes. Status `RECEIPT_REBOUND`, `count=0`, `list_fn`, `release_fn`, `storage` all unchanged. No caller-visible behaviour change. ✔

### 4 — shared `_record_and_maybe_translate_typed_refusal` + arms — **DISTINCT behaviour preserved**
Helper at `registry.py:2132`: `_record_intake_failure(...)` then, if `always_translate or _refusal_is_chat(...)`, `_translate_superseded_refusal(...)` + return True, else return False. Arms: `except SupersededBindingRefusal` (`:1790`) calls `always_translate=True` then `return` (`:1809`) — unconditional translate as before; `except SupersededTargetRefused` (`:1810`) calls `always_translate=False`, returns on True (chat), else falls to the inject-stage/timeout re-raise (`:1832-1833`) — machine handling as before. `except Exception` (`:1834`) follows both typed arms. The two types remain DISTINCT (each caught by its own arm; the helper does no isinstance-folding — the distinction lives in `always_translate` + the caller tails). Ordering pin `test_supersession_refusal.py:576` asserts `SupersededTargetRefused` before `Exception` (`:598`), and `:205` asserts `SupersededBindingRefusal` before `Exception`. Shared tail is genuinely common (record + conditional translate); the only per-arm difference (binding unconditional vs target chat-only) is preserved by the flag. ✔

### 5 — `logger.debug` on both swallows — **cannot raise, stays fail-open**
`registry.py:2012-2022` (predecessor-status snapshot) and `supersession.py:923` (settings `close()`). Both log `type(exc).__name__` + `exc` with lazy `%s`; a `str(exc)`/format failure is caught by the logging handler's `handleError` (never propagated into the `except`), so the swallow stays a swallow. The `str(predecessor_id)[:8]` slice is safe for str/None. Neither `except` re-raises or alters the post-block flow — the act/reader still fails open. ✔

### 6 — `_MAX_ENQUEUE_ATTEMPTS` — **same bound**
`registry.py:90` `_MAX_ENQUEUE_ATTEMPTS = 2`; used at `:1692` `for _enqueue_attempt in range(_MAX_ENQUEUE_ATTEMPTS)` (first attempt + one re-route). Unchanged semantics. ✔

### 7 — corrected comments — **TRUTHFUL**
`registry.py:1810-1819` now says the generic arm "swallows it … it RE-RAISES on inject-stage/timeout" — matches `:1834-1839`. `supersession.py:562-566` says "Every releaser is wired … dispatched in the corrected order R5 → R13 → R2/R14" — matches `RELEASE_ORDER` (`:623`, R5 first at :625, validated as a permutation of `RELEASE_REGISTRY` at :655-666) and there is **no active `seam(phase5)`** left (the only two mentions, :25 and :564, are prose describing the replacement). ✔

### 8 — test assertions — **strengthened, none weakened**
Across the three touched test files the only removed line is `- assert "not_released_rebound_to_other" in statuses` — re-added WITH a message at `test_supersession_release.py:503` and `:760`. `TestPB31`'s negative control now also asserts the persisted `row.status == TaskStatus.RUNNING` and `row.worker_id == "worker-b31"` (claim ownership), beyond `claimed.id`/`task_type`. No assertion was deleted or loosened. ✔

### 9 — deferred quality items — **RECORDED, not dropped**
`IMPLEMENTATION-PROGRESS.md` `### Deferred quality items` (`:959`) lists **9** rows (`:963-973`), including row 4 = testkit extraction named `seed_supersession_binding_fixture` ("one helper seeding instance + binding + supersession row; touches 4 test files beyond the named pins"). Each carries a one-line rationale. ✔

### Re-run — four figures
`bash test/packs/chat_bound_supersession_fence.sh` (via `proc_run`, rc=0): `211 passed, 1 deselected, 15 warnings in 46.26s` → **passed 211 / collected 212 / deselected 1 / failed 0** — `RESULT: PASS`. Matches the implementer's 211/212/1/0. ✔

### Verdict
Every round-3 claim verified against the code: behaviour is preserved (receipts byte-identical, refusal arms distinct + correctly ordered, swallows stay fail-open and now observable, enqueue bound unchanged, docstrings/comments truthful), the AST body-minus-docstring proof reproduces exactly, the sole code change is the two `logger.debug`s, deferred items are recorded, and the pack is green. Nothing outside the 8 claimed files moved; the fences, guideline register and PACKS census block are untouched.

**VERDICT: APPROVE — READY TO LAND.** The tree is ready for the giter's commit (the 8-file delta + the untracked `chat-bound-instance-lifecycle` planning directory), the merge of `latest`, and the tester's scoped legs (the 12 §10.3 `DEFERRED-BY-DISK` mutation legs + the A/B regression remain the tester's, as recorded).
