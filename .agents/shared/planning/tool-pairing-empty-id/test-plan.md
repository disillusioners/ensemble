# test-plan — tool-pairing-empty-id — **v6 (REVISED IN PLACE)**

**Status:** **v6 (in place) — approver iteration-002 REJECTED fixes applied: B5 (M14 now asserts (1)–(4) only with SW2 ambient; (5) remains M27's; M14/M27 Mutation column reworded to the code-level gate-break; §5.3 :340 parenthetical reworded to per-leg verdicts) + B6 (fails-at-base now carries all THREE shapes per §1.1; lead-in reworded to 'The three shapes:'). Anchor corrections: boot INFO :11579-11585, tool_node :977/:1204. Hygiene: AC4.4 lists M35. Design unchanged.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B5** — M14 asserts (1)–(4) only and states SW2 stays ambient/default; (5) remains M27's (SW2-domain); M14/M27 Mutation column reworded to the code-level gate-break; §5.3 `:340` parenthetical reworded to per-leg verdicts (vacuous = passes regardless of state) | §2 row M14 · §2 row M27 · §5.3 `:340` | **B5** |
| 2 | **B6** — §1.1 lead-in reworded to **'The three shapes:'** (was 'Both shapes:'); the three shapes listed verbatim (empty id in `tool_calls` only / Shape A / Shape B) | §1.1 lead-in | **B6** |
| 3 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) | §0.6/§0.11 (none present here) | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B1** — **M20(iii) split by phantom position** (the old "second report is empty" clause was unsatisfiable under cross-pass move-not-mint): (a) mid-history persisted ⇒ move-only (moved-ids entry present, `rewritten_messages` empty, `synthesized` empty, one stub, wire 1:1); (b) tail-adjacent persisted ⇒ probe CLEAN, no heal, no stub minted; (c) non-persisted ⇒ `rewritten_messages` non-empty, same S | §2 row M20 | **B1** |
| 2 | **B3** — the M35 §2 row's Phase corrected **P2 → P4** and the §3 row's file corrected to `test_tool_pairing_reid_persistence.py` (NEW) with home P4 — `test_reid_branch_tool_message_persists_via_c2_upsert` is created by `phase4-plan.md` T4.4 ONLY | §2 row M35 · §3 row M35 | **B3** |
| 3 | **B4** — §3 home rows ADDED: `test_carried_tm_none_id_gets_uuid4` (M45, P1, `test_reid_empty_id.py`) and `test_w2_predicate_full_condition_reid_and_moved` (M16b, P2, `test_tool_pairing_w2_reid_predicate.py`) — they were live §2 rows with no §3 home | §3 rows M45 / M16b | **B4** |
| 4 | **Count corrected** — "43 live rows" is re-counted to **49** (the §2 table carries 49 `^\| M[0-9]` rows at v5; 3 dropped; 27 added since v2) | the status line | W3 note N3 |
| 5 | **§0.3 additional-hit disclosure (W3 note N7)** — `grep -n "llm.invoke," daemon/graph.py` at HEAD also hits `:2028`, `:2083`, `:12352`, `:13827`; `:13701` (the escaped Watchover send) is the load-bearing hit this row asserts — **additional hits are not drift** | §0.3 | W3 note N7 |
| 6 | **T-10 re-run list made identical** to `gate-and-release.md` T-10 (test-plan:133 vs gate-and-release:88 differed) | the §2 execution-home line | W3 note N9 |
| 7 | **§2.1 repaired** — the truncated duplicate fragment after the sweep line is REMOVED; the L1b (`→M41/M42/M43/M44`) and carried-TM-uuid4 (`→M45`) guard mappings are folded into the single sweep line | §2.1 | W3 note N4 |
| 8 | **M27 aligned to B2** — the SW2 OFF row now states the harvest WARN is ungated and its presence is asserted by M28 + the OFF checklists | §2 row M27 | B2 |
| 9 | **§5.3 insertion-point note** — the `daemon/config.py:9525-9560` getter shape is declared an INSERTION-POINT template (the symptom-repair getters at HEAD — insert, never overwrite) | §5.3 | W2 note 1 |
| 10 | **§4.7 INCONCLUSIVE retry bound** — max 3 attempts; after 3 ⇒ STOP, reported to the leader as **BLOCKED** (not REFUSED, not ACCEPTED) | §4.7 (the taxonomy table's INCONCLUSIVE row) | W1 note 3 |
| 11 | **§4.9 T-16 coupling note** — `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` (behaviour-coupled oracle `:5504-5507`); fine for the differential (byte-identical on both sides) and recorded in the spec | §4.9 | W1 note 4 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file or in the file it names.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-1b** — the matrix gains **M41** (revert (x) ⇒ the falsy TM ships), **M42** (revert the (y) drop ⇒ the stray survives), **M43** (drop the D3 marker WRITE ⇒ second stub at dispatch 2), **M44** (record the pre-salt id ⇒ idempotence/collision regression), **M45** (carried TM `.id is None` ⇒ uuid4, S1); §2.1's guard sweep lists the L1b guard | §2 rows M41–M45 · §2.1 | BLK-1b, S1 |
| 2 | **BLK-2** — M12D/M13/M29 home is the NEW `test_tool_pairing_reid_persistence.py`; M35's home too; the P1 rows' home is the NEW `test_reid_empty_id.py` — `test_full_history_heal.py` and `test_tool_pairing_original_symptom.py` are untouched | §3 integration/harness table | BLK-2 |
| 3 | **S4** — M16 names the FULL predicate condition (`not synthesized and not removed_message_ids` **plus** `not rewritten_messages` **and** `not moved_ids`) and a second row **M16b** mutates each new term separately | §2 rows M16 / M16b | S4 |
| 4 | **F14** — the checklist's `:918` is `:947` and §0.9/§0.14 say additional hits are not drift (carried from v3) | §0.8 · §0.9 · §0.14 | F14 |

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F14** — the seam checklist is corrected: §0.8 now expects **`:947`** (`:918` is inside the W4 docstring, NOT the loop); §0.9 and §0.14 gain "**expected hits must be present; additional hits are not drift**"; M4B's file:line is **`:947`** | §0.8 · §0.9 · §0.14 · M4B | F14 |
| 2 | **F13** — the **raw form** and the **gate command** are raised to the **canonical fence**: the `PG*` family, `DATABASE_URL`, `ENSEMBLE_SELF_ENV`, the `ENSEMBLE_UPGRADE_*` names, the **whole** `ENSEMBLE_AUTH_*` family, `PORT`, `PYTHONDONTWRITEBYTECODE=1`, and the LLM overrides (`OPENAI_BASE_URL` → a dead local port, `OPENAI_REQUEST_TIMEOUT=5`, `QUEUE_LLM_RETRY_*_ATTEMPTS=1`) — **per-variable, never globbed; ONE line; no `#` anywhere in it**; `scripts/run_tests_scrubbed.sh` is the alternative route | the raw form (after "Suite invocation") · §4.2 the gate command + the "One line — no backslash continuation" note | F13 |
| 3 | **F15** — the canary leg now declares a minimal **`tools` array** whose function name matches the tool_call (`ping` / `{}` / the matching `tool` message) and fixes the **verdict taxonomy**: **ACCEPTED** (2xx) · **REFUSED** (400 whose body matches the pairing family) · **INCONCLUSIVE** (anything else ⇒ **retry, NEVER stop**); **only a pairing-body refusal stops the lane** | §4.7 (the canary leg + the taxonomy table) | F15 |
| 4 | **F7** — §4.8's OFF leg is widened to **all five OFF behaviours** + the **harvest-WARN presence/absence** and states it is **lane-suite scoped** (no whole-tree OFF identity claimed); **§4.9 (new) — the base-differential OFF leg is REQUIRED**: the lane suites' bare-id FAILED digest at BASE must equal the digest at HEAD with SW1=0/SW2=0 (`cmp` rc=0, `comm -13` EMPTY, both `(form, sha256)` recorded) | §4.8 · §4.9 · M14 | F7 |
| 5 | **F8** — §5.3 now specifies the **switch-flip mechanism** (a **subprocess with the env set at process start**, or **monkeypatch the cached getter** — `daemon/config.py:9525-9560` shape) and the **non-vacuity assertion** (each switch test must be **RED under the mutation AND GREEN when the switch is genuinely on**; M14/M27 carry it) | §5.3 · M14 · M27 | F8 |
| 6 | **F9** — **M20 is re-scoped** to the three assertions (healthy None-id ⇒ no id and **not** in `rewritten_messages`; falsy-entry None-id ⇒ uuid4 assigned **and** present in `rewritten_messages`; a simulated C2 upsert + reload ⇒ the second heal mints the **same S**, the report is **empty**, exactly **one** stub) plus the negative "no `partner-synth-*` stray with an undeclared `tool_call_id` survives two dispatches" | M20 | F9 |
| 7 | **B7** — **M21** keeps the single-pass assertion and **M34 (new)** adds the **dispatch-2 persisted shape** (after the re-id persisted, dispatch 2 must NOT mint a second stub); **M35 (new)** is the (i)-branch TM persistence hop (the re-id'd real `ToolMessage` is upserted in place, not appended again) | M21 · M34 · M35 | B7 |
| 8 | **F10** — **eleven new rows M30–M40** are added, each with a phase home, and §2.1's guard sweep lists the corresponding guards | §2 rows M30–M40 · §2.1 | F10 |
| 9 | **F11** — the Shape-A claim is **reworded**: `_convert_dict_to_message` (`langchain_openai/chat_models/base.py:195-202`) routes to `invalid_tool_calls` **only when `parse_tool_call` raises**, so a **well-formed** empty-id entry parses into `tool_calls` with `id=""` ⇒ the "**empty id in `tool_calls` only**" shape **and** Shape B are also produced; the **W4 same-field write-back** is pinned (W4 must re-id BEFORE routing — `should_continue`, the load-bearing read **`graph.py:5033`** (corrected v5; `:5027` is a docstring line) — and write back to the **same** field; today `:981` assigns `.tool_calls` only) | §1.1 · M37 | F11 |
| 10 | **F12** — **M38** pins that L1 flags a falsy id in **BOTH** `tool_calls` and `invalid_tool_calls` | M38 · §2.1 | F12 |
| 11 | **F2** — **M39** pins that the extraction ladder never raises (`str(e)`, an envelope body, and an empty/None body all reach the matcher) | M39 | F2 |
| 12 | **F1** — **M40** pins that the MOVE happens during the Phase-1 rebuild (`n`/`:460` and `next_non_tool_after`/`:464` are computed on the **ORIGINAL** list) and that the moved source TM is suppressed ⇒ **no two TMs for one id** | M40 | F1 |
| 13 | **F17** — §1.4 now records the **M18 evidence**: the RED-at-base failure MUST be the **empty-id assertion** (not an import/collection/missing-symbol error), with the **payload-form** and **wire-form** RED texts recorded separately | §1.4 | F17 |
| 14 | **F6** — M23 records that **SW1 wraps the WHOLE F31 expression**, so the relaxed gate is itself inside the switch | M23 | F6 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **Dropped rows**: M7 (L2 leg), M8 (L3 leg), M9 (H3 keep-first). **Added rows**: M19 (same-object identity), M20 (uuid4 confinement), M21 (move-not-mint), M22 (W4 early return), M23 (`:11736` commit gate), M24 (arm (c) guard), M25 (arm (a) placement/filter), M26 (bare-`APIError` channel), M27 (SW2), M28 (harvest WARN), M29 (B8 pin) | Rows must track guards; the dropped guards are gone and the new ones had none | D-A, B1, B2, B4, B5, B7, A-M3, A-M4, B8 |
| 2 | **§1.3 assertion strengthened** to "exactly one result per declared id" | B7 is correctness | B7 |
| 3 | **§2.3 PROVISIONAL → verified-live** transition added | U2/U14 need a defined closure mechanism | A-M8 |
| 4 | **§4.7 canary leg** added, and the gate legs pin both switches | The lane's start gate and its OFF claim must both be evidenced | U1 gate, SC8 |
| 5 | §0 seam checklist updated: heal call `:696`; the `:11736` gate; the classifier channel slots | A-M10 | |

**Base for every "RED at base" claim:** `f7149382f813725f63fcd339fa36940b70b636d9`.
**Suite invocation (house form):** `cd $WT && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh <files…> -p no:randomly -q`.
**Raw form (canonical fence — ONE LINE, no `#` anywhere in it):** `timeout 300 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGSERVICE -u PGOPTIONS -u ENSEMBLE_SELF_ENV -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR -u ENSEMBLE_RESTART_UNIT -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_DISCOVERY_URL -u ENSEMBLE_AUTH_CLIENT_ID -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE -u PORT OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_BASE_URL_BACKUP=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS=1 QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest <SUITE> -q --tb=short -p no:randomly -n 8` (§5.2). **`env -u` takes LITERAL names — a glob (`env -u POSTGRES_*`) is a silent NO-OP** (bash does not glob env names), so the list is enumerated per variable; the `ENSEMBLE_AUTH_*` family is scrubbed **whole or none** (a partial scrub breaks collection). The alternative — `scripts/run_tests_scrubbed.sh` — carries the same fence and is preferred for the long legs.
**Scratch root:** export `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` (POK `verify-scratch-02-pack-scratch-root`).

---

## 0. Seam re-verification checklist (P0's pasteable evidence)

| # | Command | Expectation @ HEAD |
|---|---|---|
| 0.1 | `grep -n "_ensure_full_history_pairing(" daemon/graph.py` | def `:591`; **heal call `:696`**; sites `:3919`, `:10789`, `:10835`, `:11243`, `:11290` |
| 0.2 | `grep -n "current_llm.invoke(" daemon/graph.py` | `:3930`, `:10807`, `:10865`, `:11276`, `:11305` (+ docstring hits) |
| 0.3 | `grep -n "llm.invoke," daemon/graph.py` | **`:13701`** — the **escaped** Watchover send (the load-bearing hit this row asserts). Additional HEAD hits `:2028`, `:2083`, `:12352`, `:13827` (verified at HEAD `f7149382f`) are **NOT drift** — expected hits must be present; additional hits are not drift |
| 0.4 | `grep -n 'if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):' daemon/graph.py` | `:11736` — the commit gate (B1) |
| 0.5 | `sed -n '11783,11796p' daemon/graph.py` | arm (c)'s guard lists 4 accumulators and **no** re-id list (A-M3) |
| 0.6 | `sed -n '11740,11742p' daemon/graph.py` | `_repair_channel = list(_repair_surgery_prefix)` — sentinel-first (A-M4) |
| 0.7 | `sed -n '936,942p' daemon/tool_pairing_history.py` | W4 early return on empty `tool_calls` (B1) |
| 0.8 | `grep -n "for tc in tool_calls" daemon/tool_pairing_history.py` | **`:947`** — the sweep reads `tool_calls` only (B1). (`:918` is inside the W4 docstring, NOT the loop) |
| 0.9 | `grep -n "except openai.BadRequestError\|except openai.APIError\|_pairing_sig = _matches_pairing_invalid\|if _matches_usage_limit\|wrapper = classify_transient_apierror_body\|Non-retryable API error" daemon/llm_error_classifier.py` | `:990`, `:1035`, `:1003`, `:1052`, `:1055`, `:1059` (B2). **Expected hits must be present; additional hits are not drift.** |
| 0.10 | `sed -n '719,727p' daemon/tool_pairing_history.py` | identity-based removal (B4) |
| 0.11 | `sed -n '474,479p' daemon/tool_pairing_history.py` | `new_list.append(msg)` — the rebuild substitutes (B4) |
| 0.12 | `grep -rn "removed_duplicate_indices" daemon/ tests/` | docstring `:181`, field `:204`, two test pins — **no producer** (H3 dropped; U11) |
| 0.13 | `grep -n "0\.32\.82" pyproject.toml daemon/__init__.py uv.lock tests/test_api.py` | four files; `frontend/package.json:3` = `"0.0.0"` (U12) |
| 0.14 | `grep -n "_stage_disk_headroom_gate" scripts/upgrade/stage.sh scripts/upgrade/lib.sh` | `stage.sh:249`, `lib.sh:2426`. **Expected hits must be present; additional hits are not drift.** |
| 0.15 | `grep -n "test_extract_tool_call_ids_skips_malformed_invalid_entry" tests/unit/tool_pairing_history/test_full_history_heal.py` | `:1217` — must SURVIVE |
| 0.16 | `grep -n "class TestToolPairingInvalidSignature" tests/unit/tool_pairing_history/test_full_history_heal.py` | `:1090` (A-M10 — **not** in `test_llm_error_classifier.py`) |
| 0.17 | `grep -rln "ToolPairingInvalidError" tests/` | the file list that **excludes** `tests/unit/test_llm_error_classifier.py` |
| 0.18 | `grep -n "except ContextLengthExceededError" daemon/graph.py` | `:10930` — the CLE handler (B3: `:10789` is in the try body and never re-runs) |

---

## 1. The fails-at-base test (the lane's headline proof)

**File:** `tests/unit/tool_pairing_history/test_reid_fails_at_base.py` (NEW — P4)
**Class:** `TestReidFailsAtBase`
**Ids:** `test_outgoing_payload_has_no_empty_tool_call_ids`, `test_wire_shape_has_no_empty_tool_call_ids`, `test_exactly_one_result_per_declared_id`
**Home:** P4; the RED-at-base run happens in a DETACHED worktree at the base commit.

### 1.1 The history under test

`SystemMessage` → `AIMessage` carrying one `id=""` call plus one `id="call_abc"` call → the adjacent block answering `call_abc`. **The three shapes (v6, B6):**
- **"empty id in `tool_calls` only"** — `tool_calls=[{id:"",…},{id:"call_abc",…}]`, `invalid_tool_calls=[]`. **This shape IS produced by langchain-openai:** `_convert_dict_to_message` (`langchain_openai/chat_models/base.py:195-202`) routes an entry into `invalid_tool_calls` **only when `parse_tool_call` raises** — an empty-id entry whose arguments are **well-formed JSON parses fine** and therefore lands in `tool_calls` with `id=""`. It is NOT the only shape — and it is the shape that motivates the W4 same-field write-back (M37);
- **Shape A** — `tool_calls=[]`, `invalid_tool_calls=[{id:"",…},{id:"call_abc",…}]` (the malformed-args flavour: the entry only reaches `invalid_tool_calls` when parsing raises);
- **Shape B** (checkpoint/hand-built): the id present in BOTH fields.

All three must be asserted — their heal outputs differ at base.

**The W4 same-field write-back (F11) — a routing consequence of the first shape.** A **well-formed** empty-id call in `tool_calls` routes to the tools node via `should_continue` (the load-bearing read `if getattr(last_message, 'tool_calls', None):` at `graph.py:5033`; `:5027` is a docstring line), which would mint `ToolMessage(tool_call_id='')` unless W4 (a) re-ids it **BEFORE** routing and (b) writes it back to the **SAME field** — today `tool_pairing_history.py:981` assigns `.tool_calls` **only**, so an entry living in `invalid_tool_calls` would be re-id'd but never written back. **Both halves are pinned** (M37) and asserted by the wire-shape test.

### 1.2 How the outgoing payload is captured

**Level 1 — the choke point.** Call `_ensure_full_history_pairing` (the helper all five agent-loop sites call immediately before invoke; heal call `graph.py:696`, probe short-circuit `:689-690`; nothing mutates the payload in between). The mutated-in-place list **is** the outgoing payload.
**Level 2 — the fake LLM.** The graph-level twin (P4's M13) installs a fake `current_llm` that RECORDS the payload at the invoke (harness pattern `tests/integration/test_tool_pairing_original_symptom.py:11-16`).
**Wire layer.** Convert each healed message with `langchain_openai.chat_models.base._convert_message_to_dict` (empty dict per message) and assert on the WIRE shape.

### 1.3 The assertion shape

```
# list level
declared_ids = [every entry id in tool_calls] + [every entry id in invalid_tool_calls], for every AIMessage
assert all(isinstance(i, str) and i.strip() != "" for i in declared_ids)     # no empty ids, either field
for each AIMessage and its adjacent contiguous ToolMessage block:
    assert every declared id appears EXACTLY ONCE in the block
    assert no answered id is empty
# arity (v2 — B7 correctness)
assert for every declared id: count of TMs in the WHOLE payload with tool_call_id == id is EXACTLY 1
# wire level
for each converted dict: no wire tool_call has an empty id; no role="tool" has an empty tool_call_id
assert for every declared wire id: exactly one wire tool message carries that tool_call_id
```

### 1.4 Why it FAILS at base and PASSES at the fix

At base: `_extract_tool_call_ids` drops the falsy id (`:272`/`:279`) ⇒ no stub is minted ⇒ the phantom's `id=""` reaches the outgoing payload ⇒ the first assertion fails. At the fix: the S1 pre-step re-ids it to `call_<24hex>`, the adjacent real TM is re-id'd (or an existing answer is moved, or the stub machinery answers it) ⇒ clean. **v2 addition:** the arity assertion also catches the naive-minting regression (1 declared / 2 answered) that B7 identified — so the same test guards both directions.

**M18 evidence record (F17).** The RED-at-base record MUST show that the failure is the **empty-id assertion** — **not** an import error, **not** a collection error, **not** a missing symbol. Two forms, two different RED texts, and **both are recorded verbatim**:
- **payload form** (`test_outgoing_payload_has_no_empty_tool_call_ids`): at base the choke point's probe runs on `ai_tc_ids=['call_abc']` with its adjacent `ToolMessage` present ⇒ probe False ⇒ `validate_and_heal_messages` never runs (`_ensure_full_history_pairing` short-circuits at `graph.py:689-690`) ⇒ `id=""` survives into the payload ⇒ **RED on the empty-id assertion**;
- **wire form** (`test_wire_shape_has_no_empty_tool_call_ids`): `_convert_message_to_dict` (`langchain_openai/chat_models/base.py:320`) emits the invalid entry with `id=""` (`:338-344`) ⇒ **RED on the empty-id assertion**.
The **arity** assertion is what catches the naive-mint regression; it is NOT the RED reason at base.

---

## 2. The mutation-proof matrix

**Canon:** mutate → scrubbed pytest → RED for the exact reason → restore byte-identically (sha256 printed + compared; ABORT if the restore differs). "A guard that cannot fail is a comment."
**Execution home:** P4 (throwaway DETACHED worktree at the lane tip). **P5 re-runs** the rows covering the changed core seams — **identical to `gate-and-release.md` T-10 (v5, N9): M2, M4, M5, M12A, M12B, M17, M12D, M16, M23, M24, M26, M30, M31, M32, M33, M34, M35, M37, M38, M39, M40** — and any the reviewer names.
**Numbering note.** `M*` = mutation rows (this table). The architecture review's amendment items are cited as **A-M1..A-M11** so the two sequences never collide.

| Row | Guard | File:line | Mutation (exact revert) | Test id | RED reason | Phase |
|---|---|---|---|---|---|---|
| M1 | Probe leg **L1** | `tool_pairing_history.py:747-862` | Make L1 a no-op | `test_probe_flags_empty_id_entry` (Shape A + B) | Probe False on a phantom-only history | P1 |
| M1b | Companion helper | NEW after `:227` | Yield nothing | `test_falsy_id_helper_sees_empty_and_missing_ids` | Helper output empty | P1 |
| M2 | S1 pre-step (re-id + pair-or-stub) | `:385-744` | Skip the re-id sweep | `test_heal_reids_empty_id_entry_and_synthesizes_stub` + `..._pairs_adjacent_real_tm` | Entry id unchanged; no stub / TM not re-id'd | P1 |
| M3 | Determinism / idempotence | pre-step mint | Replace the deterministic mint with a per-call uuid4 | `test_empty_id_reid_deterministic_and_idempotent_across_heals` | Second heal re-ids again; id differs | P1 |
| M3B | Collision loop (A-M6) | pre-step mint | Remove the own-derived-id exclusion | `test_synthetic_id_collision_is_deterministic_and_excludes_own_derived_ids` | A second synthetic is minted for the same entry / the first stub is orphaned | P1 |
| M6 | H2 union dedupe | `:230-285` | Revert the dedupe | `test_extract_tool_call_ids_dedupes_duplicate_ids_in_union` | `["call_abc","call_abc"]` | P1 |
| M14 | SW1 kill-switch (SW1-domain OFF behaviours only) | L1 + pre-step + H2 + W4 (falsy/kept/sweep/early-return) + the `:11736` gate | break the SW gate in code (the gated behaviour fires unconditionally); run the switch test at `=0` per §5.3; OFF leg RED under the mutation, GREEN at restore; ON-state leg GREEN when genuinely on; both verdicts recorded. **SW2 stays ambient/default during M14 (v6, B5):** M14 asserts **(1)–(4) only** — (1) probe-clean on a phantom-only history, (2) no synthetic minted, (3) no TM moved, (4) W4 leaves a falsy id untouched. Clause **(5) "a pairing body takes the terminal re-raise" is a SW2-domain behaviour** (the family+channel block is SW2-gated: `phase3-plan.md` T3.2, D20/D21) and **remains M27's** — it is NOT asserted under an SW1-only flip. T-14/T5.13 keep the **five-behaviour UNION at both=0** (already correct — do not touch) | `test_kill_switch_restores_legacy_blindness` | M14 asserts (1)–(4) only (SW2 ambient): (1) probe-clean on a phantom-only history, (2) no synthetic minted, (3) no TM moved, (4) W4 leaves a falsy id untouched. Clause (5) (a pairing body takes the terminal re-raise) is **SW2-domain and stays M27's** — it is not asserted here because with SW1=0 and SW2 at default ON a pairing body raises `ToolPairingInvalidError`, so (5) would be RED both under the mutation AND after restore and the row could never be GREEN. **Non-vacuity: the same test must be RED under the code-level mutation and GREEN when genuinely on** | P1 |
| M15 | `_tc_id_from_entry` contract | `:223-227` | Return `""`/a sentinel | `test_tc_id_from_entry_returns_none_for_falsy_ids` | Return-value assertion fails | P1 |
| M19 | **Same-object reassignment (B4)** | `:385-744` | Substitute a `model_copy` for the in-place reassignment | `test_reid_preserves_message_object_identity` | Identity changes ⇒ a `RemoveMessage` sentinel drops the persisted message (or the payload is unfixed) | P1 |
| M20 | **uuid4 confinement (A-M5) — RE-SCOPED v3; (iii) SPLIT BY PHANTOM POSITION, v5 (B1)** | pre-step | Assign a uuid4 to every `None`-id message (pre-pass) | `test_uuid4_confined_to_falsy_entry_branch` | A healthy None-id message acquires an id. The test asserts: (i) a **healthy** `None`-id message gets **no** id and does **not** appear in `rewritten_messages`; (ii) a **falsy-entry** `None`-id message gets a **uuid4 assigned AND appears in `rewritten_messages`**; **(iii) BY PHANTOM POSITION** (aligned with `plan-overview.md` §8 SC4 + F12): **(iii-a) mid-history, persisted** ⇒ the second heal is **MOVE-ONLY** — a **moved-ids entry is present** (F12), `rewritten_messages` is **EMPTY**, `synthesized` is **EMPTY**, **exactly one stub** for S exists in the payload, and the wire is **1:1**; **(iii-b) tail-adjacent, persisted** ⇒ the probe is **CLEAN** (`tool_pairing_history.py:854-855`, `graph.py:689-690`) — **no heal runs**, the report is empty because nothing ran, **no stub is minted**; **(iii-c) non-persisted re-heal** ⇒ `rewritten_messages` is **NON-empty** and the **same S** is recomputed from the same `(msg.id, ordinal)`. **Negative:** no `partner-synth-*` stray carrying an undeclared `tool_call_id` survives two dispatches | P1 |
| M21 | **Move-not-mint (B7)** | `:385-744` | Always mint instead of moving | `test_move_not_mint_yields_exactly_one_result_per_id` | Two TMs with the same `tool_call_id` in the payload | P1 |
| M4 | W4 falsy re-id | `:949-954` | Restore the pass-through | `test_w4_reids_empty_id_in_fresh_response` | Entry keeps `""` | P2 |
| M4B | W4 invalid sweep | `:947` | Restrict the sweep to `tool_calls` | `test_w4_reids_empty_id_in_invalid_tool_calls` | Invalid-field entry keeps its falsy id | P2 |
| M5 | W4 kept-id hole | `:955-957` | Revert the `existing_ids.add` | `test_w4_dedupes_within_message_duplicate_ids` | Both entries keep `call_x` | P2 |
| M22 | **W4 early return (B1)** | `:939-941` | Restore the `tool_calls`-only early return | `test_w4_early_return_admits_invalid_only_response` | Shape A never reaches the body | P2 |
| M23 | **Commit gate (B1)** | `graph.py:11736` | Restore the HEAD gate — whose FULL line is `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):` — i.e. undo the `tool_calls or invalid_tool_calls` relaxation; **SW1 wraps the WHOLE F31 expression**, so the relaxed gate is itself inside the switch | `test_commit_gate_admits_invalid_only_response` | A Shape-A response is not re-id'd at the commit boundary (it lands only on a later dispatch) | P2 |
| M12A | W1 accumulator arm | `:10792-10800` | Drop the hop | `test_w1_arm_threads_rewritten_messages` | The W1 heal's re-id is not returned | P2 |
| M12B | W2 primary arm | `:10838-10844` | Drop the hop | `test_w2_primary_arm_threads_rewritten_messages` | Not returned | P2 |
| M17 | W2 post-compaction arm | `:11293-11301` | Drop the hop | `test_w2_compact_arm_threads_rewritten_messages` | Not returned | P2 |
| M16 | W2 no-healable predicate | `:10845-10860` | Drop `rewritten_messages` (and the moved-ids term) from the condition | `test_w2_predicate_treats_reid_only_heal_as_healable` | "found no healable violation" logged for a re-id-only heal | P2 |
| M16b | W2 no-healable predicate — FULL condition | `:10845-10860` | The predicate is `not synthesized and not removed_message_ids` **plus** the new `not rewritten_messages` **and** `not moved_ids`. Mutate EACH of the two new terms separately: (a) drop `not rewritten_messages` ⇒ a re-id-only heal is mislogged; (b) drop `not moved_ids` ⇒ a **move-only** heal is mislogged | `test_w2_predicate_full_condition_reid_and_moved` | "found no healable violation" logged for a re-id-only OR a move-only heal | P2 |
| M24 | **Arm (c) guard (A-M3)** | `graph.py:11784-11789` | Remove the re-id list from the guard | `test_arm_c_guard_admits_reid_only_return` | A re-id-only return through the plain arm is dropped | P2 |
| M25 | **Arm (a) placement/filter (A-M4)** | `graph.py:11766-11774` | Put the list BEFORE `_repair_channel`, or filter by tool_call_id | `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` | Truncated by the sentinel, or a surgery-removed AIMessage is resurrected | P2 |
| M12D | C2 assembly arms | `graph.py:11766-11796` | Drop the re-id list from one arm | `test_w1_persists_reid_via_c2_upsert` | The checkpoint keeps the phantom | P4 |
| M13 | I5 choke-point coverage | `graph.py:3919` | Bypass the heal at the repair site | `test_preterminal_site_receives_sanitized_payload` | The fake LLM records `""` | P4 |
| M10 | Pinned literals + family | `llm_error_classifier.py:473-478` | Remove one family member | `test_duplicate_tool_call_id_signature_matches` (+ R2/R3/R4) | Match returns None | P3 |
| M10B | Family / usage-limit disjointness | same | (a PIN) | `test_family_does_not_match_usage_limit_bodies` | RED if a future edit makes a rule match a quota body | P3 |
| M11 | Precedence | tuple order | Move a family rule above the canon | `test_canonical_signature_wins_over_new_signatures` (+ the `:1090+` pins) | The canonical body reports the family rule | P3 |
| M26 | **Bare-`APIError` channel (B2)** | `:1052`-`:1060` | Remove the pairing block from the bare branch | `test_bare_apierror_reaches_pairing_match` | A live-class body falls to the terminal re-raise; no `ToolPairingInvalidError` | P3 |
| M27 | **SW2 kill-switch** | the family + channel | break the SW gate in code (the gated behaviour fires unconditionally); run the switch test at `=0` per §5.3; OFF leg RED under the mutation, GREEN at restore; ON-state leg GREEN when genuinely on; both verdicts recorded. **SW2-domain (v6, B5):** M27 is the **sole owner of clause (5) "a pairing body takes the terminal re-raise"** — the SW2-gated family+channel block (`phase3-plan.md` T3.2, D20/D21) — and keeps the RED reason: the family/raise fires with the switch off; the re-raise is today's terminal re-raise and the ungated F29 harvest WARN still fires (its presence under SW2=0 is asserted by M28 and the T-14/T5.13 OFF checklists; B2) | `test_signature_switch_off_restores_terminal_reraise` | The family/raise fires with the switch off — the re-raise is today's terminal re-raise and the ungated F29 harvest WARN still fires (its presence under SW2=0 is asserted by M28 and the T-14/T5.13 OFF checklists; B2). **Non-vacuity: RED under the mutation AND GREEN when the switch is genuinely on** | P3 |
| M28 | **Harvest WARN** | same region | Remove the harvest | `test_harvest_warn_bounded_redacted_no_args` | No WARN for an unmatched tool-ish body / the WARN carries args or a raw secret | P3 |
| M18 | Wire-shape invariant (end-to-end) | the S1 pre-step as a whole | Skip the re-id sweep end-to-end | `test_outgoing_payload_has_no_empty_tool_call_ids` + `..._wire_shape...` + `..._exactly_one_result...` | `id:""` reaches the outgoing payload | P4 |
| M29 | **B8 pin (D-E)** | the C2 return path | (pin, not a guard) — perturb the CLE→compaction→C2 path to reintroduce an absent-id sentinel | `test_cle_compaction_c2_return_has_no_absent_id_valueerror` | `ValueError` from an absent-id `RemoveMessage` | P4 |
| M30 | **F28 channel-block ORDERING / precedence** | `llm_error_classifier.py:1052`-`:1060` | Move the pairing block **above** `:1052` (i.e. before the usage-limit check) | `test_channel_block_precedence_over_usage_limit_and_transient` | A usage-limit / transient body is re-typed as a pairing error | P3 |
| M31 | **arm (b) threading** | `graph.py:11776-11781` | Drop the re-id list (and the sibling TM list) from **arm (b) only** | `test_arm_b_threads_the_reid_and_tm_lists` | A re-id-ONLY return through the precall-prefix arm is dropped | P2 |
| M32 | **F4 field preservation** | `:385-744` | Move a re-id'd entry across `tool_calls` / `invalid_tool_calls` | `test_reid_entry_never_moves_between_fields` | The re-id'd entry changed field (the entry's origin field is not preserved) | P1 |
| M33 | **Pre-step BEFORE the Phase-1 walk** | `:479` (pre-step) vs the Phase-1 walk | Relocate the pre-step to run **after** the Phase-1 walk | `test_pre_step_runs_before_phase_1_walk` | The entry is re-id'd after `_extract_tool_call_ids` already ran ⇒ **no stub is minted** | P1 |
| M34 | **Move-not-mint ACROSS DISPATCHES** | `:385-744` (cross-pass scope) | Scope the move to **this pass's** ids only (drop the cross-pass provenance read from `additional_kwargs["tool_pairing_reid"]`) | `test_move_not_mint_holds_across_dispatches` | The **dispatch-2 persisted shape**: after the re-id persisted, dispatch 2 mints a **SECOND** stub ⇒ two TMs for one id | P1 |
| M35 | **(i)-branch TM persistence hop** | the six hops (`:10792-10800`, `:10838-10844`, `:11293-11301`, `:11766-11774`, `:11776-11781`, `:11783-11796`) | Drop the sibling (i)-branch TM list from one hop / arm | `test_reid_branch_tool_message_persists_via_c2_upsert` | The re-id'd real `ToolMessage` is appended again (or dropped) instead of being upserted in place ⇒ `tool_call_id=''` ships on dispatch ≥ 2. **Home (v5, B3): P4 — created by `phase4-plan.md` T4.4 in `tests/integration/test_tool_pairing_reid_persistence.py`** (the v4 stale P2 mirrors are corrected) | P4 |
| M36 | **Four pinned literals byte identity** | `llm_error_classifier.py:473-478` | Mutate **one** pinned literal | `test_four_pinned_literals_are_byte_identical` | The canonical signature no longer matches (a pinned body's reported signature changed) | P3 |
| M37 | **W4 same-field write-back** | `tool_pairing_history.py:981` | Write the re-id'd entry back to a field **other than** the one it came from (today `:981` assigns `.tool_calls` only) | `test_w4_writes_back_to_the_same_field` | The `invalid_tool_calls` entry is re-id'd but never written back ⇒ the falsy id still ships | P2 |
| M38 | **L1 BOTH fields** | `:747-862` | Make L1 scan `tool_calls` only | `test_probe_flags_falsy_id_in_invalid_tool_calls` | A falsy id in `invalid_tool_calls` is not flagged ⇒ the probe reports CLEAN on a phantom-only history | P1 |
| M39 | **F28 message-extraction ladder (never raising)** | the F28 block | Replace the ladder with a direct `e.body["message"]` index | `test_message_extraction_ladder_never_raises` — `str(e)`, an envelope body, and an empty/None body all reach the matcher | A `KeyError`/`TypeError` escapes the classifier (the agent turn crashes instead of a missed signature) | P3 |
| M40 | **No two TMs for one id after a MOVE** | `:460` / `:464` / `:476` | Mutate `messages` **before** `:460` (`n = len(messages)` and `next_non_tool_after` are computed on the ORIGINAL list) instead of during the Phase-1 rebuild | `test_no_two_tool_messages_for_one_id_after_a_move` | The moved source TM survives at its original position ⇒ **two** TMs for one id | P1 |
| M41 | **L1b revert (x)** | `:747-862` (L1b leg) + `:385-744` (heal) | Revert (x): do NOT re-id the stray TM to the unanswered re-id-provenance S (leave it falsy) | `test_l1b_revert_x_falsy_tm_ships` | A falsy-id `ToolMessage` reaches the outgoing payload on every dispatch | P1 |
| M42 | **L1b revert (y)** | `:385-744` (heal) | Revert the (y) drop: keep the stray TM in the payload instead of dropping it | `test_l1b_revert_y_stray_survives` | The stray `tool_call_id=""` TM ships on every dispatch (perpetual un-healed stray) | P1 |
| M43 | **D3 marker WRITE dropped** | the pre-step (marker write) | Drop the WRITE of the D3 marker (`additional_kwargs["tool_pairing_reid"]`) | `test_marker_write_dropped_second_stub_at_dispatch_2` | The cross-pass move-not-mint has no provenance to read ⇒ dispatch 2 mints a **SECOND** stub ⇒ 1 declared / 2 answered | P1 |
| M44 | **Pre-salt id recorded** | the pre-step (marker write) | Record the **pre-salt** id in the D3 marker instead of the **FINAL** minted id (the collision salt may bump it) | `test_pre_salt_id_recorded_idempotence_regression` | A repeated heal on the same input mints a **different** id (idempotence / collision regression) | P1 |
| M45 | **Carried TM `.id is None`** | `:385-744` (the (i)-branch carry) | Do NOT mint a uuid4 for a carried TM whose `.id is None` (carry it as-is) | `test_carried_tm_none_id_gets_uuid4` | `add_messages` appends the carried TM at the channel end instead of upserting it ⇒ 1 declared / 2 answered | P1 |
| **M46** | **Arm (a) (i)-branch TM predicate — A1 / D46** | `graph.py` arm (a) region (`:11741-11754` / `:11766-11774`) | Filter the (i)-branch TM list by message `.id` against the surviving-AIMessage message-id set (the pre-amendment single predicate) | `test_arm_a_tm_list_filtered_by_tool_call_id` | The (i)-branch TM is dropped whenever arm (a) runs (1 declared / 2 answered on the surgery path) | P2 |
| **M47** | **Arm (a) rider SUBSTITUTION into the prefix — D50** | `graph.py` arm (a) (`:11984-11988` at the D50 tip) | Drop the substitution — restore the pre-D50 append-after behaviour (the riders ride AFTER `_repair_channel` instead of taking the prefix's own slot) | `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` | The healed entry rides after the prefix; the post-assembly invariant keeps the FIRST occurrence (the prefix's STALE pre-heal copy) ⇒ the healed declaration is effectively dropped ⇒ no AIMessage declares the synthetic id | P2 |
| **M48** | **Arm (b) rider SUBSTITUTION into the precall prefix — D50** | `graph.py` arm (b) (`:12049-12052` at the D50 tip) | Drop the substitution — restore the pre-D50 append-after behaviour (the riders ride AFTER the precall prefix) | `test_arm_b_threads_the_reid_and_tm_lists` | The same mechanism as M47 on the precall path: the invariant keeps the prefix's STALE falsy copy ⇒ the healed entry never declares the synthetic id | P2 |
| **M49** | **(i)-branch TM RE-ADD predicate — D50 (the M46 shape through the REAL reducer)** | `graph.py` arm (a) (`:12021-12025` at the D50 tip) | Drop the re-add predicate (`_kept_reid_tms = []` — the surgery-removed (i)-branch TM is never re-added) | `test_arm_a_tm_list_filtered_by_tool_call_id` | The surgery-removed (i)-branch TM is not re-added ⇒ 1 declared / 0 answered on the surgery path | P2 |
| **M50** | **Post-assembly no-duplicate-ids invariant — D50 / N7 (switch-independent)** | `graph.py` (`:12095-12097` at the D50 tip) | Drop the invariant (the `_collapse_duplicate_ids_after_sentinel` call) | `test_arm_b_pairing_stub_duplicate_collapsed` | The PRE-EXISTING arm-(b) pairing-stub duplication returns: the precall stub rides the prefix AND the rider list ⇒ two entries for one id in the channel | P2 |
| **M51** | **W4 invalid-field sweep — SW1 gate** | `tool_pairing_history.py:1664` (the W4 dedupe sweep) | Drop the SW1 gate on the invalid-field branch (restore today's ungated walk over `invalid_tool_calls`) | `test_w4_off_invalid_field_untouched` | With SW1 OFF a committed `invalid_tool_calls` id is renamed `__dup1` and counted (`assert 1 == 0`) — the undisclosed OFF deviation §6.1 row F7(c) claims gated | Warnings-fix round (W1) |
| **M52** | **W4 fresh-path D3 marker WRITE** | `tool_pairing_history.py:1768` (the W4 write-back block) | Drop the WRITE of `additional_kwargs["tool_pairing_reid"]` on the fresh path | `test_w4_fresh_path_writes_d3_marker_with_final_ids` | A fresh-path synthetic carries NO provenance (`assert [] == ['call_2bf4a2…']`) ⇒ the next pass's cross-pass move-not-mint cannot see it | Warnings-fix round (W4) |
| **M53** | **W5 no-AIMessage pre-step guard** | `tool_pairing_history.py:991` (the S1 pre-step gate) | Remove the guard (the pre-step runs on an all-`ToolMessage` payload) | `test_all_tool_message_payload_never_emptied` | The payload is EMPTIED (`assert []`) — every stray falsy-id TM is (y)-dropped ⇒ the caller's `current_llm.invoke([])` | Warnings-fix round (W5) |
| **M54** | **W5 defensive belt (empty-list refusal)** | `daemon/graph.py` five `current_llm.invoke` sites (`:3945`, `:10993`, `:11069`, `:11480`, `:11522`) | Neutralize `_refuse_empty_messages` (helper returns the list without raising) | `test_empty_list_raises_value_error_naming_site` (+ siblings) in `tests/unit/tool_pairing_history/test_w5_defensive_belt.py` | Verbatim RED: `Failed: DID NOT RAISE <class 'ValueError'>` (2 failed, 2 passed); restored sha256 `b0d5526d…87167`; Verdict = RED-as-stated | Cleanup round (W5 belt) |
| **M55** | **Y1 — the BOTH-FIELDS declared-id tuple** | `daemon/graph.py:9576` (`_declared_tool_call_ids`) | Restrict the tuple to `("tool_calls",)` — the invalid-field declaration becomes invisible | `test_arm_a_shape_a_invalid_field_declaration_readded_once` (`tests/integration/test_tool_pairing_w2_reid_predicate.py::TestAssemblyArms`) | The Shape-A (i)-branch TM is never re-added ⇒ 1 declared / 0 answered (`assert (None is not None)`) | Fold round (Y1) |
| **M56** | **Y3 — the W5 ALL-STRAY pre-step guard** | `daemon/tool_pairing_history.py:1030` (the `payload_all_stray` predicate) | Restore the BROAD guard (`if sw1_on and payload_has_aimessage:`) | `test_mixed_payload_without_aimessage_drops_the_stray_and_stays_non_empty` (`tests/unit/tool_pairing_history/test_w5_no_empty_payload.py`) | The mixed payload's stray falsy-id TM SHIPS (a live pairing violation) | Fold round (Y3) |
| **M57** | **Y4 — the harvest redaction anchor** | `daemon/llm_error_classifier.py:603-607` | Restore the word-boundary anchor (`\b`) | `test_secret_redaction_covers_underscored_prefixes` (`tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py`) | `api_key_abcdefgh123456` ships UNREDACTED (`_` is a word char ⇒ `\b` never fires after it) | Fold round (Y4) |
| **M58** | **G4 — the belt/invoke pairing (source level)** | `daemon/graph.py` the five `current_llm.invoke` sites (`:3944`, `:11069`, `:11146`, `:11558`, `:11601`) | Delete ONE belt call (the `:3944` one) | `test_every_current_llm_invoke_is_immediately_preceded_by_the_belt` (`tests/unit/tool_pairing_history/test_w5_defensive_belt.py`) | The invoke at `:3944` is NOT immediately preceded by a belt call (`assert False`) | Fold round (G4) |
| — | **DROPPED: L2 leg** | — | **No L2 in v2** (B5) — no persisted-path heal action | — | — | — |
| — | **DROPPED: H3 keep-first** | — | **No H3 in v2** (D-A) | — | — | — |
| — | **DROPPED: L3 leg** | — | **No L3 in v2** (D-A/B6) — died with H3 | — | — | — |
| — | Existing "no extra" leg | probe `:843-855` / heal `:639-648` | n/a — unchanged | `TestBlockOwnershipMisplacement` `:508`, `TestBlockOwnershipProbePin` `:697` | already carried | P1 (assert) |
| — | Existing `:1217` pin | `:230-285` | n/a — must NOT be re-pinned | `test_extract_tool_call_ids_skips_malformed_invalid_entry` | would RED if visibility were "fixed" inside the extractor | P1 (assert) |

### 2.1 Guard sweep (every changed guard has a row)

`L1 probe`→M1 · **`L1 both fields`→M38** · **`L1b stray falsy TM`→M41/M42/M43/M44** · **`carried-TM `.id is None` uuid4 (S1)`→M45** · `companion helper`→M1b · `S1 pre-step`→M2 · **`pre-step before the Phase-1 walk`→M33** · **`pre-step no-AIMessage guard (W5)`→M53** · `synthetic mint`→M3 · `collision loop`→M3B · `pair-or-stub (real TM)`→M2 · **`move-not-mint`→M21** · **`move-not-mint across dispatches`→M34** · **`same-object reassignment`→M19** · **`uuid4 confinement`→M20** · **`F4 field preservation`→M32** · `H2 dedupe`→M6 · `rewritten_messages field`→M12A/M12B/M17 (its consumers) · **`(i)-branch TM hop`→M35** · `W1 arm`→M12A · `W2 primary arm`→M12B · `W2 compact arm`→M17 · `W2 predicate`→M16 · **`arm (a)`→M25** · **`arm (b)`→M31** · **`arm (c) guard`→M24** · `W4 falsy branch`→M4 · `W4 kept-id hole`→M5 · `W4 invalid sweep`→M4B · **`W4 same-field write-back`→M37** · **`W4 early return`→M22** · **`commit gate :11736`→M23** · **`W4 invalid-field SW1 gate`→M51** · **`W4 fresh-path D3 marker`→M52** · `SW1`→M14 · `SW1 resolver fail-loud`→M51 (the OFF gate; the resolver pins live in `test_switch_resolvers_boot_line.py`) · `_tc_id_from_entry`→M15 · `pinned literals`→M10 · **`four pinned literals byte identity`→M36** · **`normalized family`→M10** · **`channel hunk`→M26** · **`F28 ordering / precedence`→M30** · **`F28 extraction ladder`→M39** · **`SW2`→M27** · **`harvest WARN`→M28** · `wire-shape invariant`→M18 · `I5 choke point`→M13 · **`no two TMs for one id after a move`→M40** · **`both-fields declared-id tuple (Y1)`→M55** · **`W5 ALL-STRAY pre-step guard (Y3)`→M56** · **`harvest redaction anchor (Y4)`→M57** · **`belt/invoke pairing at the source level (G4)`→M58**. **Any guard without a row is a plan defect, reported before the gate.**

Row-id note (warnings-fix round, 2026-12-17): M47–M50 are reserved by the D50 graph rows above (owned by the graph.py lane); the warnings-fix round takes **M51–M53**; the cleanup round adds **M54** (W5 defensive belt). The W3 pins (switch resolvers fail-loud + the boot INFO line) are PIN rows with no mutation of their own (they pin the resolver/boot contract; the mutation that matters for the W4 invalid-field OFF gate is M51).

Row-id note (fold round, 2026-12-17 — the council re-review of tip `685e70e5b`): the fold round takes **M55–M58** — M55 (Y1, the both-fields declared-id tuple), M56 (Y3, the W5 ALL-STRAY pre-step guard), M57 (Y4, the harvest redaction anchor), M58 (G4, the belt/invoke pairing at the source level). All four are RED-as-stated with a byte-identical restore at the fold tip (`daemon/graph.py` `5c4223f2…b7a3c2c30`, `daemon/tool_pairing_history.py` `d64de0a1…e3366e06f`, `daemon/llm_error_classifier.py` `c8099f39…9199a233`); the execution record (verbatim REDs + restore proofs) is in `research/mutation-matrix.md`. **Re-anchoring (Y5b):** M46–M50/M53–M54 cited the D50-commit lines and are re-anchored at the fold tip — and were RE-RUN there, so every re-anchored row carries a fold-tip restore proof. The log-only folds (G2, the ERROR log of a collapsed response id) and the behaviour-neutral folds (G5, the deleted dead aliases; Y5a, the self-measured belt site — covered by the M54/M58 rows) carry no row of their own.
### 2.2 Restore proof
`sha256sum <file>` before the mutation and after the restore; compared; a mismatch ABORTS the run and is reported (never hand-fixed silently).

### 2.3 PROVISIONAL → verified-live (family rules)

A rule moves to **verified-live** only when **(i)** a verbatim provider body is captured from a live log with `file:line` + timestamp, **(ii)** the replay runs on the **observed exception class** and raises `ToolPairingInvalidError` with the expected signature, and **(iii)** the second-failure reraise is asserted. Until then it ships **PROVISIONAL** with the harvest live and SW2 available. At stage time with no capture: ship PROVISIONAL; do **not** gate the canary on it (the canary is what produces the body).

---

## 3. Integration / harness tests

| Test id | File | Proves | Home |
|---|---|---|---|
| `test_w1_persists_reid_via_c2_upsert` | `test_tool_pairing_reid_persistence.py` (NEW) | M12D — the re-id rides the C2 return and upserts in place | P4 |
| `test_preterminal_site_receives_sanitized_payload` | same | M13 — I5 receives zero falsy ids | P4 |
| `test_cle_compaction_c2_return_has_no_absent_id_valueerror` | same | **M29 (B8)** — CLE → compaction → C2 raises no `ValueError` and still persists | P4 |
| `test_w2_predicate_treats_reid_only_heal_as_healable` | `test_tool_pairing_w2_reid_predicate.py` | M16 | P2 |
| `test_w2_predicate_full_condition_reid_and_moved` | `test_tool_pairing_w2_reid_predicate.py` | **M16b** (S4 — the FULL predicate condition; each new term mutated separately; added to §3, v5 B4) | P2 |
| `test_w2_compact_arm_threads_rewritten_messages` | same | M17 | P2 |
| `test_arm_c_guard_admits_reid_only_return` | same | M24 (A-M3) | P2 |
| `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` | same | M25 (A-M4) | P2 |
| `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` | same | **M47** (D50 — the arm-(a) rider substitution; the same node also carries the reducer-level "exactly once" proof) | P2 |
| `test_arm_b_threads_the_reid_and_tm_lists` | same | **M48** (D50 — the arm-(b) rider substitution; the same node also carries the reducer-level "exactly once" proof) | P2 |
| `test_arm_a_tm_list_filtered_by_tool_call_id` | same | **M49** (D50 — the (i)-branch TM re-add predicate; the M46 shape through the REAL reducer) | P2 |
| `test_arm_b_pairing_stub_duplicate_collapsed` | same | **M50** (D50 / N7 — the post-assembly no-duplicate-ids invariant; the pre-existing arm-(b) pairing-stub duplicate) | P2 |
| `test_persistence_convergence_matrix` | same | **B3** — the three compaction cases + the mid-history steady state + the **move-only heal's moved-ids entry** (F12 predicate honesty) | P2 |
| `test_reid_persisted_exactly_once` | same | **U9** — both no-hop sites; no duplicate append | P2 |
| `test_arm_b_threads_the_reid_and_tm_lists` | same | M31 | P2 |
| `test_reid_branch_tool_message_persists_via_c2_upsert` | `test_tool_pairing_reid_persistence.py` (NEW) | M35 — the (i)-branch TM hop (**v5, B3: home P4 — created by `phase4-plan.md` T4.4 in this file; the stale P2 mirrors are corrected**) | P4 |
| `test_move_not_mint_holds_across_dispatches` | `test_reid_empty_id.py` (NEW) | M34 — the dispatch-2 persisted shape | P1 |
| `test_reid_entry_never_moves_between_fields` | `test_reid_empty_id.py` | M32 | P1 |
| `test_pre_step_runs_before_phase_1_walk` | `test_reid_empty_id.py` | M33 | P1 |
| `test_probe_flags_falsy_id_in_invalid_tool_calls` | `test_reid_empty_id.py` | M38 | P1 |
| `test_no_two_tool_messages_for_one_id_after_a_move` | `test_reid_empty_id.py` | M40 | P1 |
| `test_l1b_revert_x_falsy_tm_ships` | `test_reid_empty_id.py` | M41 | P1 |
| `test_l1b_revert_y_stray_survives` | `test_reid_empty_id.py` | M42 | P1 |
| `test_marker_write_dropped_second_stub_at_dispatch_2` | `test_reid_empty_id.py` | M43 | P1 |
| `test_pre_salt_id_recorded_idempotence_regression` | `test_reid_empty_id.py` | M44 | P1 |
| `test_carried_tm_none_id_gets_uuid4` | `test_reid_empty_id.py` | **M45** (S1 — the carried-TM uuid4; added to §3, v5 B4) | P1 |
| `test_w4_writes_back_to_the_same_field` | `test_w4_reid_fresh_path.py` | M37 | P2 |
| `test_channel_block_precedence_over_usage_limit_and_transient` | `test_pairing_classifier_signatures.py` | M30 | P3 |
| `test_four_pinned_literals_are_byte_identical` | `test_pairing_classifier_signatures.py` | M36 | P3 |
| `test_message_extraction_ladder_never_raises` | `test_pairing_classifier_signatures.py` | M39 | P3 |
| `test_add_messages_replace_preserves_position` | `test_reid_persistence_roundtrip.py` | U5 pin (and A-M11's hypothesis, empirically) | P4 |
| `test_message_id_preserved_across_checkpoint_roundtrip` | same | R5 pin | P4 |
| `test_bare_apierror_reaches_pairing_match` / `test_new_signature_triggers_w2_heal_once` | `test_tool_pairing_new_signature_e2e.py` | M26 (B2) + docstring rule: 2 invokes, clean second payload, loud reraise | P3 |
| `test_signature_switch_off_restores_terminal_reraise` | same | M27 (SW2) | P3 |
| `test_harvest_warn_bounded_redacted_no_args` | same | M28 | P3 |

### 3.4 Surviving pins (asserted, never edited)

`test_extract_tool_call_ids_skips_malformed_invalid_entry` (`test_full_history_heal.py:1217`) → P1 · both `removed_duplicate_indices == []` pins → P1 · the four canonical-literal pins (`TestToolPairingInvalidSignature` `:1090+`) → P3 (witness) / P1 (file owner) · the non-transient pin (`test_tool_pairing_original_symptom.py:574-577`) → P3 (assert) / P4 (file owner) · the probe-perf pins → P1 · `test_compaction.py:5523` → P1 / P4.

---

## 4. House gate legs (Phase 5)

### 4.1 Tier
**Tier 2 — whole-tree dual-side** (the diff touches `daemon/graph.py`). Chosen BEFORE the run; escalation mechanical. Budget ≤90 min advisory; per-shard 5-min cap for individual packs.

### 4.2 The legs (identical command, base first, never concurrent, **switches pinned ON**)

```
timeout 300 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGSERVICE -u PGOPTIONS -u ENSEMBLE_SELF_ENV -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR -u ENSEMBLE_RESTART_UNIT -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_DISCOVERY_URL -u ENSEMBLE_AUTH_CLIENT_ID -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE -u PORT OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_BASE_URL_BACKUP=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS=1 QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS=1 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1 .venv/bin/pytest <SUITE> -q --tb=short -p no:randomly -n 8
```

**One line — no backslash continuation, no `#` comment inside it.** The in-repo recipe (`whole-tree-base-proven-diff.md:48-54`) carries a `#` INSIDE its `env -u …` continuation; copied verbatim it becomes a bare `env` (whole-environment print; pytest never runs) — POK `envfence-02-recipe-s3-comment-trap`. **Never copy that block verbatim.** The fence above is the **canonical** one: the `PG*` family, `DATABASE_URL`, `ENSEMBLE_SELF_ENV`, the `ENSEMBLE_UPGRADE_*` names, the **whole** `ENSEMBLE_AUTH_*` family, `PORT`, `PYTHONDONTWRITEBYTECODE=1`, and the LLM overrides (`OPENAI_BASE_URL` → a dead local port so LLM-dependent tests fail FAST instead of hanging on the 610 s default timeout; `OPENAI_REQUEST_TIMEOUT=5`; `QUEUE_LLM_RETRY_*_ATTEMPTS=1`). **Per-variable, never globbed** — `env -u POSTGRES_*` unsets NOTHING (bash does not glob env names). `scripts/run_tests_scrubbed.sh` carries the same fence and is the preferred route for the long legs.

- Two **throwaway DETACHED** worktrees; per-tree `uv venv --python 3.13` + `uv sync --frozen`; `git check-ignore -v .venv`; in-tree import assertion.
- Collection MUST ignore `tests/packs` and `tests/e2e/test_context_injection_hybrid.py`; node list via `grep '::'`.
- Measured-rate sharding ~25-30 min/shard, per-shard `timeout 1750`, `-n auto` within a leg; PG packs (`-m postgres`) SERIAL.
- Pre-exclusion registry: `tests/performance/test_message_api_cost.py` (pin `regression_performance`); live-`:8079` e2e cells (pin `e2e_workflows_ensure_test`); `tests/packs/g7`.
- **Ambient-switch hazard:** an operator shell with `ENSEMBLE_TOOL_PAIRING_*=0` would silently gut the leg — hence the explicit `=1` in the command.

### 4.3 Digest
BARE-ID; capture BOTH `^(FAILED|ERROR)`; strip ` - <msg>`; record `(form, sha256)`; `cmp` + `comm -13` (**must be EMPTY**) + `comm -23`; sets, not counts; attribute count deltas with `--collect-only`; 3× isolated re-run on diff nodes only.

### 4.4 Stay-GREEN net
Same files, identical command, both trees; `grep '^(FAILED|ERROR)'` empty; sorted PASSED sets `cmp` rc=0.

### 4.5 PACKS
Rows carry invocation + scope + last-run + status; explicit interpreter, fail loud.

### 4.6 Teardown
`worktree remove --force`; `worktree prune`; `list | grep -c <slug>` = 0.

### 4.7 The canary leg (P0's, restated — spec + verdict taxonomy)

One minimal call through the **dev** proxy config: **a minimal leading user turn (A3 / D48 — the real wire shape; the user-less list is provider-illegal, 400 `upstream_error_code 1214`, structural ⇒ INCONCLUSIVE)**, an assistant message with ONE `tool_call` id `call_<24 lower hex>` + a matching `tool` message with the same `tool_call_id`. **The request MUST declare a minimal `tools` array** whose single function's name matches the tool_call's name — a gateway that validates tool_call names against the declared `tools` array would otherwise reject for an UNRELATED reason (a false REFUSED/ACCEPTED): `tools = [{"type":"function","function":{"name":"ping","description":"returns pong","parameters":{"type":"object","properties":{},"additionalProperties":False}}}]`, tool_call `{"id":"call_<24hex>","type":"function","function":{"name":"ping","arguments":"{}"}}`, tool message `{"role":"tool","tool_call_id":"call_<24hex>","content":"pong"}`.

**Verdict taxonomy (exact):**

| Verdict | Condition | Action |
|---|---|---|
| **ACCEPTED** | HTTP **2xx** and no pairing-400 | P1–P6 proceed |
| **REFUSED** | HTTP **400** whose body matches the **pairing family** (the `ToolPairingInvalidError` family strings) | **STOP** — P1–P6 do not start; no strip-mode pre-build; the leader rules |
| **INCONCLUSIVE** | **anything else** (a non-400 4xx/5xx, a timeout, a connection error, a malformed response) | **RETRY — never STOP.** Re-run the canary; only a pairing-body refusal stops the lane. **Retry bound (v5): max 3 attempts — after 3 INCONCLUSIVE verdicts ⇒ STOP and report to the leader as BLOCKED (a terminal third state: neither REFUSED nor ACCEPTED; P1–P6 do not start until the leader rules)** |

Hygiene: values from the dev env fence only, **never printed** (name + sha256 prefix), no bare `env`, no project data. **REFUSED ⇒ STOP; P1–P6 do not start; no strip-mode pre-build.**

### 4.8 The OFF leg (P5's)
The lane's own suites with **both** switches at `0`: GREEN, and the OFF behaviour demonstrated to match HEAD. **All FIVE behaviours asserted:** (1) probe-clean on a phantom-only history; (2) no synthetic id minted; (3) no TM moved; (4) W4 leaves a falsy id untouched; (5) a pairing body takes the terminal re-raise. **Plus the harvest-WARN presence/absence check:** the ungated F29 harvest WARN **IS** present on the gateway-reject path (the one intentional additive diagnostic named in SC8). **Scope (binding): this leg is LANE-SUITE SCOPED — no whole-tree OFF identity is claimed.**

### 4.9 The base-differential OFF leg (P5's — REQUIRED, **v4 REDEFINED: over the PRE-EXISTING corpus**)
The **bare-id FAILED/ERROR digest at BASE** must be **identical** to the digest **at HEAD with SW1=0 and SW2=0**: `cmp` rc=**0** and `comm -13 base head` = **EMPTY**, with both `(form, sha256)` recorded and the identical one-line command on both sides (the canonical fence of §4.2, with the two switches pinned `=0` on the HEAD side).

**The corpus is PRE-EXISTING and import-tolerant** (each file verified at HEAD to import none of the new symbols): `tests/unit/tool_pairing_history/test_full_history_heal.py`, `test_w2_wiring.py`; `tests/unit/tool_pairing_history_gate/test_interleave_pin.py`, `test_idempotence.py`, `test_probe_perf.py`, `test_probe_perf_invalid.py`; `tests/integration/test_tool_pairing_original_symptom.py`, `test_tool_pairing_original_symptom_v2.py`; `tests/unit/test_compaction.py`. **Why NOT the lane's new suites:** they do not exist at base, and overlaying them fails COLLECTION on the new symbols (`rewritten_messages`, `_iter_falsy_id_entries`, the switch getters) — collection errors carry no bare id, so the bare-id digest would be empty on BOTH sides and `cmp` rc=0 would prove nothing.

**Base side** = a pristine `git-archive` export of `f7149382f` **plus the repo-root `conftest.py`** (POK `base-leg-01`: without it the base leg's `tmp_path` lands outside the worktree and tree-local fence refusals vanish ⇒ FALSE net-new reds; POK `base-leg-02`). **HEAD side** = the lane worktree with `SW1=0`/`SW2=0`. **Corpus coupling note (v5): `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` and its oracle comment at `:5504-5507` couples the file to the heal's BEHAVIOUR — this is EXPECTED and fine for the differential: the file is byte-identical at base and HEAD (sha256 recorded per file), so the coupling is identical on both sides and cancels in the SET comparison; it is recorded here so the T-16 spec is honest about a behaviour-coupled corpus member.**

**NON-VACUITY GUARD (binding):** the collected-node counts (`--collect-only`) must be **EQUAL and > 0 on both sides**; "A == B == empty" is **never** a pass. **PRECONDITION (binding):** every corpus file is **byte-identical at base and HEAD** (sha256 recorded per file) — which is why the lane's additions for F15/F21 were **relocated into NEW files** (option (i)): `test_full_history_heal.py` and `test_tool_pairing_original_symptom.py` are **untouched** by this lane. **Expected base-side collection errors: NONE** (report any as UNRESOLVED). **Expected base RED set:** the base sha's pre-existing reds over these files, recorded as the base digest. **The lane's NEW suites stay OUT** and keep the lane-suite-scoped OFF claim (§4.8). **No whole-tree OFF identity is claimed.**

---

## 5. Fencing for THIS lane (pure unit + integration — NO daemon boot)

### 5.1 What applies
Per-variable env scrub (`run_tests_scrubbed.sh` unsets each `POSTGRES_*`, the libpq `PG*` family, Plane workspace vars and `PORT`, then echo-verifies zero survivors and fails closed) · no bare `env`; no `#` inside a continuation · in-tree interpreter assertion per worktree · scratch root **outside** the tree · dual-layer timeout (caller 300 + script-internal ≤5 min) · `ENSEMBLE_SELF_ENV=dev` entry gate (refuses `live`/garbage, exit 78) · never resolve live-shaped paths; no `git clean`; `rm -rf` only on this lane's own `mktemp` products · credential printing rule (name + sha256 prefix; grep only `ENSEMBLE_SELF_ENV`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`) · ad-hoc runner trap (inline the file list as a SCALAR; add `DRY=1` printing ARGV) · detached-HEAD drift (pins that assert a branch name run ZERO tests).

### 5.2 What does NOT apply (boot-smoke-only) — stated explicitly
`FAKE_HOME` + escape guard, the boot-sweep pin, an isolated PG cluster + private port, the `livez`/`readyz` SLO, `ENSEMBLE_RAM_GUARD=0` / `ENSEMBLE_ORPHAN_F1_ENABLED=0`, and the staged-binary copy are **boot-smoke** constructs. This lane runs no daemon boot and no staged-binary boot smoke, so they are **not exercised**. If one is added later (it is NOT part of this plan), it MUST pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` + `ENSEMBLE_RAM_GUARD=0` + `ENSEMBLE_ORPHAN_F1_ENABLED=0`, isolate `HOME`/`DATA_DIR`, and copy the release dir to scratch.

### 5.3 The two switches are boot-time — the switch-flip MECHANISM (F8)

Both resolve once at config-resolution (the `daemon/config.py:9525` cached-getter pattern — **an INSERTION-POINT template: the `:9525-9540`/`:9541-9560` ranges at HEAD are the symptom-repair getters; the two ENSEMBLE_TOOL_PAIRING_* getters do NOT exist at HEAD and are INSERTED there, never overwriting**). A test that flips them must set them **before** config resolution, not mid-process — otherwise the cached getter returns the boot value and the test is **vacuous**.

**Mechanism (either is acceptable, and the test states which it uses):**
1. **subprocess with the env set at process start** — the switch-flipping test runs as `env ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=0 ... python -m pytest <node>` so the child process resolves the switch at ITS OWN config-resolution; or
2. **monkeypatch the cached getter** — patch the cached no-arg getter (`daemon/config.py:9525-9560` shape) to return the desired value, so the switch's *effect* is exercised while the *resolution* stays cached.

**Non-vacuity assertion (binding):** each switch test MUST be **RED under the mutation** (the lane's behaviour fires when the switch is supposed to be OFF) **and GREEN when the switch is genuinely ON** — i.e. the same test id is executed in both states and both verdicts are recorded. A test that passes only in one state is a defect, and a test that passes in both states is vacuous. **Per-leg verdicts (v6, B5):** vacuous means the test passes *regardless of state* (RED under the code-level mutation AND GREEN at restore is the correct two-leg result — see M14/M27's Mutation column; the Mutation column names a code-level gate-break, not the env flip, because with the gate intact an env flip yields GREEN and never produces the stated RED). This is stated because it is the most likely way M14/M27 would pass falsely.
