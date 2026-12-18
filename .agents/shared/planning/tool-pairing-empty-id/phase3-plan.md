# Phase 3 — Classifier: normalized family **+ the bare-`APIError` channel** — **v6 (REVISED IN PLACE)**

**Status:** **v5 (in place) — approver iteration-001 REJECTED fix B2 applied: the SW2 OFF story is now exact across T3.2, D21, T3.3, `plan-overview.md` §6.1 (F28+F29), SC8 and the T-14 OFF checklist — SW2 gates the family/pairing CHECK only; the never-raising extraction ladder and the F29 harvest WARN stay UNCONDITIONAL; "today's terminal re-raise" is qualified (the re-raise is unchanged; the WARN is the one additive diagnostic). Plus folds: the R3 pipe-escape wording and the boot-INFO single-owner/insertion-point notes. The DESIGN is unchanged.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) | T3.5 · Changelog v5 row 4 | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B2** — **T3.2's OFF story rewritten**: "With SW2 OFF the block is skipped entirely ⇒ today's terminal re-raise" is REPLACED by the exact story — SW2 gates the **family/pairing check only** (no `ToolPairingInvalidError`, no W2 heal-once); the **never-raising extraction ladder (D43) and the F29 harvest WARN stay UNCONDITIONAL** (D21 — ungated by design); the re-raise is **today's terminal re-raise unchanged**, with the **ONE intentional additive diagnostic** (the ungated harvest WARN) still emitted on unmatched tool-ish bodies. This is now character-consistent with `decisions.md` D21, §3b, T3.3, `plan-overview.md` §6.1 F28+F29, SC8, and the T-14/T5.13 OFF checklists | T3.2 (the SW2 OFF sentence) | **B2** |
| 2 | **M27 aligned to B2** — the SW2 mutation row's RED reason now names the HARVEST WARN as ungated (its presence under SW2=0 is asserted by M28 and the T-14/T5.13 OFF checklists) | `test-plan.md` §2 M27 (mirrored here via §5) | B2 |
| 3 | **T3.1 pipe-escape wording (W2 note 8)** — the `\|` characters in the R1–R4 table cells are the **Markdown escape of the regex alternation `|`**; the shipped patterns use plain `|` | T3.1 (the escape note) | W2 note 8 |
| 4 | **T3.5 boot-INFO single owner (W2 note 1 + N11)** — the shared boot INFO line `:11579-11585` is **owned by F8 (P1, `phase1-plan.md` T1.6)** and names BOTH switches; T3.5 **asserts** it and does NOT edit it; the `:9525-9540`/`:9541-9560` getter ranges are **INSERTION-POINT templates** (the symptom-repair getters at HEAD — insert, never overwrite) | T3.5 | W2 note 1, N11 |
| 5 | **M30/M39 single-home clarified + M26/M27/M28 creating-task naming (V1 join)** — T3.6's list now names **M30** (its unit home per `test-plan.md` §3 is `test_pairing_classifier_signatures.py`); T3.7 now names the ids it creates (**M26**/`test_bare_apierror_reaches_pairing_match` + `test_new_signature_triggers_w2_heal_once`, **M27**/`test_signature_switch_off_restores_terminal_reraise`, **M28**/`test_harvest_warn_bounded_redacted_no_args`) and rewords the M30/M39 mention to "EXERCISED here through the replay" — each id has exactly one creating task into exactly one file | T3.6 · T3.7 | V1 (B3's one-file rule) |

## Changelog v4

**No v4 body change in this file.** The v4 delta (BLK-1 L1b + BLK-1b rows M41-M45, BLK-2 T-16 corpus, W1 dropped_stray_ids, W2 disjoint switch ranges, W3 D44, S1 carried-TM uuid4, S2 :548 anchor, S3 sibling field in the OFF column, S4 M16 full condition, the ledger closure) lands in the files named per row in `plan-overview.md` Changelog v4. This file's v3 content is unchanged and is NOT regressed.

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F3** — the family runs on the **bare-`APIError` channel ONLY**: D16 reworded (the 400-channel call at `:1003` and the four pinned literals stay **byte-unchanged** and do NOT gain the family), T3.1 names the **F14 (`:473-478`) and F28 (`:1052`-`:1060`) call sites** explicitly, T3.4/AC3.4 assert the 400-channel routing is byte-unchanged, and T3.9 records the disclosure | D16 · T3.1 · T3.4 · AC3.4 · T3.9 | F3 |
| 2 | **F4** — the F29 harvest WARN fires on the **bare-`openai.APIError` branch only** (the same block as F28: F28 owns the `if match:` arm, F29 owns the `else:` arm — **one merged hunk, disjoint statements**); the 400 channel is **not** harvested and the limitation is **recorded in `decisions.md`** and disclosed in the release notes | T3.3 · §5 M28 | F4 |
| 3 | **F2** — the provider message is extracted through a **never-raising ladder** (`Mapping.get("message")` → `body["error"]["message"]` → `str(e)`); a missing key, a `None` body or a non-mapping body falls through to the next rung | **D43 (new)** · T3.2 · §5 M39 | F2 |
| 4 | **F17** — the **`ValueError` 200-body channel** (`llm_error_classifier.py:1087-1106`) is recorded as **KNOWN NON-COVERED** by both the family and the harvest | T3.9 · AC3.9 | F17 |
| 5 | **F10** — the new mutation rows for this phase's guards: **M30** (F28 ordering / precedence — moving the block above `:1052` ⇒ RED), **M36** (the four pinned literals are byte-identical), **M39** (the extraction ladder never raises) | §5 tests owned · `test-plan.md` §2 | F10 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **NEW hunk F28 — the CHANNEL.** A pairing check on the **bare `openai.APIError`** branch (`except` at `:1035`), inserted **after** the usage-limit check (`:1052`) and the transient wrapper (`:1055-1058`), immediately **before** the terminal log+raise (`:1059-1060`) | The matcher is called at `:1003` **inside** `except openai.BadRequestError` (`:990`). The live 2013 arrives as a bare `APIError` from the SDK's SSE decoder, and the live log proves it: the `[LLM] Non-retryable API error: openai: invalid params, tool call result does not follow tool call (2013)` line is emitted **only** on the bare-`APIError` branch, with zero `BadRequestError` and zero `[LLM] Tool-pairing-invalid` lines across ~64k log lines over two days. v1's Phase 3 shipped signatures production never reached; its R1 mitigation was void | **B2**, **D-C** |
| 2 | **Match the EXTRACTED provider message** (`e.body["message"]`, fallback `str(e)`), never the whole envelope | On the 400 channel `str(e)` is the full JSON envelope; `e.body`/`e.code` ARE available, which amends D16's premise | **A-M8** |
| 3 | **Normalized family R1–R4** replaces "three literals as-is"; the **four pinned literals stay byte-identical and matched FIRST on the raw string** | #1 has zero provider-body hits and the repo's own only citation was corrected as a false positive; #2 is ASCII-apostrophe-only; #3 is exact-word-order only; and a whole family (the gateway-mimic "must be followed by tool messages for every tool_call id") matched nothing | **A-M8** |
| 4 | **NEW hunk F29 — harvest WARN** (unmatched tool-ish bodies, ≤**300** chars, no args, secret-shaped tokens redacted, `type`+`code`+sha256 prefix) | The only capture today is a truncated ERROR line mixed with all 400s, and logs rotate — U2/U14 could never close | **A-M8** |
| 5 | **NEW hunk F30 — SW2**, a SEPARATE boot-time kill-switch for the family + channel | D5's switch covers re-id semantics only; the family must be independently disablable | **A-M1 / D5** |
| 6 | **Each signature ships PROVISIONAL** until a live capture verifies it; the verified-live transition is defined in `test-plan.md` §2.3 | The plan has no lives-proof mechanism as written | **A-M8**, U2/U14 |
| 7 | **The e2e test replays on the OBSERVED exception class** (bare `APIError` with `body={"error":{…}}`), never only `BadRequestError` | v1's T3.6 would have certified a matcher production never reaches | **B2** |
| 8 | Test home corrected (A-M10): the pre-existing signature pins live in `tests/unit/tool_pairing_history/test_full_history_heal.py::TestToolPairingInvalidSignature` (`:1090`), **not** in `tests/unit/test_llm_error_classifier.py` (zero `ToolPairingInvalidError` refs) | v1's M10 row named a non-existent file/class | A-M10 |

**Objective:** make the reactive W2 heal **reachable on the channel the live 2013 actually arrives on**, match the 2013-sibling family without shipping unsourced literals, and install the diagnostic that lets the family move from PROVISIONAL to verified.

**Depends on:** Phase 1 (the heal a W2 trigger drives) · **and the P0 canary verdict**
**Owns (hunks):** `daemon/llm_error_classifier.py` `:473-478` (F14) + the NEW block between `:1058` and `:1059` (F28, F29); `daemon/config.py` SW2 (F30); `tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py` (NEW); `tests/integration/test_tool_pairing_new_signature_e2e.py` (NEW)
**Does NOT touch:** the existing signature-pin class (P1 owns that file; it is the **precedence witness**, unmodified), `daemon/graph.py` (P2), the usage-limit/transient logic (precedence preserved).

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| D15 | The four pinned literals keep positions 1-4 **byte-identical**; the normalized family is matched **after** them | Reordering changes the reported signature string for pinned bodies; the canonical 2013 must keep winning | Inserting a family rule above the canon |
| D16 | Match on the **extracted provider message** (`e.body["message"]`, fallback `str(e)`), on the **bare-`APIError` branch ONLY**. The 400-channel call at `llm_error_classifier.py:1003` (inside `except openai.BadRequestError` `:990`) and the four pinned literals (`:473-478`) stay **BYTE-UNCHANGED** and do **NOT** gain the normalized family. `e.body`/`e.code` ARE available (`openai/_exceptions.py:39-63`) — the v1 premise "the code is not available in a stable form" was mechanically wrong | The envelope is noise and the code is irrelevant to matching; `:1003` and the four literals are PINNED, and the live channel is the bare-`APIError` branch — extending the 400 channel would churn pinned behaviour for no fleet benefit | Whole-envelope matching; code-based matching; adding the family to the 400 channel (a 400-channel body carrying a NEW literal stays **terminal** — disclosed as U24 / a follow-up) |
| D17 | `ToolPairingInvalidError` stays OUT of `TRANSIENT_EXCEPTIONS` | W2 owns the single bounded retry; the `:574-577` pin must stay GREEN | Adding it (unbounded retry) |
| D18 | The family ships **PROVISIONAL** until a verbatim live body is captured, the replay runs on the **observed** exception class, and the second-failure reraise is asserted | U2/U14: zero hits across six log files; every spelling claim about the family is inference | Shipping as verified |
| D19 | The channel hunk sits **after** `_matches_usage_limit` (`:1052`) and `classify_transient_apierror_body` (`:1055-1058`), before `:1059` | Usage-limit and transient classification must keep exact precedence; a pairing body must never be re-typed as transient/quota | Inserting the check earlier (would steal precedence) |
| D43 | **The provider message is extracted through a NEVER-RAISING ladder**: `Mapping.get("message")` → `body["error"]["message"]` → `str(e)`. A missing key, a `None` body, or a non-mapping body falls through to the next rung; the ladder never raises `KeyError`/`TypeError` | An unhandled `KeyError`/`TypeError` inside the classifier would crash the agent turn — a worse outcome than a missed signature | Direct `e.body["message"]` indexing |
| D20 | SW2 `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` is separate from SW1 | The two have independent blast radii: re-id semantics vs. reactive trigger surface | One merged switch |
| D21 | The harvest WARN is **ungated** | Gating it would blind the only instrument that can close U2/U14 | Gating it under SW2 |

---

## 3. Tasks

| ID | Task | Exact change (in words) | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| T3.1 | Keep the four literals; add the family matcher | Leave positions 1-4 byte-identical. Add a separate normalized matcher applied to lowercased text with `_`→space, whitespace collapse, `’‘´`→`'`, on the extracted provider message. Family (R1–R4) as specified in `semantics-decision.md` v2 §Classifier: R1 `\bduplicate tool call ids?\b`; R2 `\btool results?(?:'s)? tool id\b`; R3 `\btool call ids? (?:is \|was )?(?:not )?(?:invalid\|malformed\|empty\|missing\|not valid)\b` **or** `\binvalid tool call ids?\b`; R4 `\btool calls? (?:must\|has to\|should) be followed by\b` **or** `\bunanswered tool call\b`. **Escaping note (v5): the `\|` characters inside these table cells are the MARKDOWN escape of the regex alternation `|`** — the shipped patterns carry a plain `|` (e.g. R3's real pattern is `\btool call ids? (?:is |was )?(?:not )?(?:invalid|malformed|empty|missing|not valid)\b`); the alternation semantics are unchanged. R3 deliberately excludes args/schema bodies (`tool call arguments are invalid`). **Call sites named (F3):** the family matcher is invoked from **F28 — the bare-`openai.APIError` channel block at `:1052`-`:1060` only**. The 400-channel call at `:1003` (inside `except openai.BadRequestError` `:990`) keeps the four pinned literals **byte-unchanged** and is **NOT** extended with the family | `:473-478` (matcher region) + the F28 call site `:1052`-`:1060` | — | R14 | AC3.1 |
| T3.2 | **F28 — the channel (SW2-gated)** | Add a pairing check in the `except openai.APIError as e:` branch (`:1035`), placed **after** the usage-limit check (`:1052`) and the transient wrapper (`:1055-1058`), **before** the terminal log+raise (`:1059-1060`). **Extract the provider message through a NEVER-RAISING ladder (F2):** `Mapping.get("message")` → `body["error"]["message"]` → `str(e)` — a missing key, a `None` body, or a non-mapping body falls through to the next rung and the ladder never raises. Run the pinned literals first (raw), then the normalized family; on a match log the existing pairing-invalid WARNING and `raise ToolPairingInvalidError(e, sig) from e`. **With SW2 OFF (v5, B2 — the exact story):** SW2 gates the **family/pairing CHECK only** — no `ToolPairingInvalidError` is raised and W2's heal-once never fires; the **never-raising extraction ladder (D43) and the F29 harvest WARN stay UNCONDITIONAL** (D21 — the harvest is ungated by design, the one instrument that closes U2/U14). The **re-raise is unchanged**: a pairing body still takes **today's terminal re-raise**, with the **ONE intentional additive diagnostic** — the ungated harvest WARN on unmatched tool-ish bodies — still emitted (named in SC8 and asserted by the T-14/T5.13 OFF checklists). **The family runs on THIS channel only** — the 400 channel at `:1003` is byte-unchanged. **SW2 READ PATH — LEADER AMENDMENT A2 (D47):** `daemon/config.py:44-47` imports `daemon.llm_error_classifier` at module level, so the classifier MUST NOT import `config` at module level (hard import cycle; both import orders fail). Read SW2 via a **function-local import inside the F28 block** (`from .config import get_tool_pairing_signature_family_enabled`) or a **push-install** from `load_config` (mirroring `configure_transient_channel_patterns`, `config.py:11596`); the getter stays the single access path for `tool_pairing_history.py` | `:1052`-`:1060` | T3.1, T3.5 | R14, R1 | AC3.2 |
| T3.3 | **F29 — harvest WARN (ungated)** | When a body is **unmatched** by both the pinned literals and the family **and** matches `tool[ _-]?call\|tool[ _-]?result`, emit ONE WARN carrying: the provider message truncated to **300** chars, `type(e).__name__`, `e.code`, and a sha256 prefix of the full message. **No `args` content** (it echoes tool payloads); secret-shaped tokens redacted. Bounded to one line per rejected call. **Scope (F4): the harvest fires on the bare-`openai.APIError` branch ONLY — the same branch as F28.** The 400 channel at `:1003` is **not** harvested: a 400-channel body is neither matched nor harvested, so a NEW-literal 400 body stays silent — this limitation is **recorded in `decisions.md`** and disclosed in the release notes | the **same block** as F28 — F28 owns the `if match:` arm, F29 owns the `else:` arm of that block (**one merged hunk, disjoint statements**) | T3.1 | R15 | AC3.3 |
| T3.4 | Confirm the raise/route path | Assert (read-only) that the existing routing at `:1003`→`:1010` is **byte-unchanged** for the 400 channel (the four pinned literals only — the family is NOT added there), and that the new block reuses the same exception class (no new class, no new member of `TRANSIENT_EXCEPTIONS`) | `:990-1010`, `:1035-1060` | T3.2 | — | AC3.4 |
| T3.9 | **Record the known non-covered channels** | Record, in `decisions.md` + the release notes, that (i) the **`ValueError` 200-body channel** (`llm_error_classifier.py:1087-1106` — a proxy error dict or a zero-chunk SSE stream parsed into a `ValueError`) gains **no** pairing check and **no** harvest in this lane ⇒ **KNOWN NON-COVERED**; (ii) the **400 channel** (`:1003`) keeps the four pinned literals byte-unchanged ⇒ a 400-channel body carrying one of the three NEW literals stays **terminal** (no `ToolPairingInvalidError`, no W2 heal-once) — a **disclosed limitation**, a follow-up, not a silent gap | (evidence note) | T3.2, T3.3 | R14 | AC3.9 |
| T3.5 | **F30 — SW2 in `daemon/config.py`** | Resolver/getter/install for `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` (default ON; raise on an unrecognized non-empty value; cached getter; boot-time), mirroring SW1's getter shape at `:9525-9560` — **an INSERTION-POINT template (v5): those ranges are the symptom-repair getters at HEAD; the SW2 getter is INSERTED after SW1's (`:9541-9560`), never overwriting them**. **The shared boot INFO line `:11579-11585` is OWNED BY F8 (P1 — `phase1-plan.md` T1.6, single-owner rule) and already names BOTH switches — T3.5 ASSERTS it names `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`; it does NOT edit it** | `daemon/config.py` (the `:9541-9560` insertion point; boot INFO asserted, not edited) | — | — | AC3.5 |
| T3.6 | Write the family tests | NEW `test_pairing_classifier_signatures.py`: M10 (each family rule matches its shapes; rejects "duplicated tool call", "duplicate function name", "tool result id", "tool call arguments are invalid"), M10B (none matches a usage-limit/quota body; none is a substring of the config bad-params shape `config.py:2268-2270`), M11 (`test_canonical_signature_wins_over_new_signatures` — a body with both phrases reports the canonical one), **M30** (`test_channel_block_precedence_over_usage_limit_and_transient` — the unit home per `test-plan.md` §3; added to T3.6's list in v5 so M30 has exactly one creating task into exactly one file), **M36** (the four pinned literals are byte-identical), **M39** (the extraction ladder never raises) | NEW | T3.1 | — | AC3.6 |
| T3.7 | Write the channel e2e test | NEW `test_tool_pairing_new_signature_e2e.py`, replaying on the **OBSERVED** class: raise `openai.APIError(message, request=…, body={"error":{"message": <tool-ish body>, "code": …}})`. Assert (a) `ToolPairingInvalidError` is raised with the matched signature, (b) W2 fires, (c) EXACTLY TWO invokes, (d) the second payload carries no falsy id and exactly one result per declared id, (e) a second failure re-raises (bounded, loud). **The M-row ids created here (v5, V1 join): M26** (`test_bare_apierror_reaches_pairing_match` + `test_new_signature_triggers_w2_heal_once`), **M27** (`test_signature_switch_off_restores_terminal_reraise`), **M28** (`test_harvest_warn_bounded_redacted_no_args`). **M30 (precedence) and M39 (the ladder) are EXERCISED here through the replay** — their UNIT rows live in `test_pairing_classifier_signatures.py` (T3.6; the single home per `test-plan.md` §3 — no second copy of either id is created here, B3's one-file rule) | NEW | T3.2, T1.4 | R1 | AC3.7 |
| T3.8 | Label each rule's provenance | Record, per rule, OBSERVED (verbatim live body captured with file:line + ts) or **PROVISIONAL** (brief/architect-sourced). Default is PROVISIONAL for all four absent a capture; cite P0's `U2 capture: NOT OBTAINED` | (evidence note) | T0.3, T3.1 | R14 | AC3.8 |

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC3.1 | The four pinned literals are byte-identical at positions 1-4; the family matcher is separate, normalized, and R3 rejects `tool call arguments are invalid` |
| AC3.2 | A bare `openai.APIError` carrying a pairing body raises `ToolPairingInvalidError` **through the new channel block**, and a usage-limit or transient body still takes its own earlier branch (precedence proven by a test that asserts the typed exception for each of the three shapes) |
| AC3.3 | The harvest WARN fires only on unmatched tool-ish bodies, is ≤300 chars, contains no args, redacts secret-shaped tokens, and appears once per rejected call |
| AC3.4 | The 400-channel routing is **byte-unchanged** (`llm_error_classifier.py:1003` + the four pinned literals); **the family is NOT added there** — a 400-channel body carrying a NEW literal stays terminal; no new exception class; `ToolPairingInvalidError` still not transient (the `:574-577` pin GREEN) |
| AC3.5 | SW2 resolves default-ON, raises on an unrecognized value, installs once at config resolution, and its boot INFO names both switches; **A2 (D47):** the classifier reads SW2 through a cycle-free path (function-local import in the F28 block or a push-install from `load_config`) and `test_classifier_config_import_cycle_free_both_orders` proves both import orders exit 0 |
| AC3.6 | The family/precedence/disjointness tests are green and non-vacuous |
| AC3.7 | The e2e replays on the observed class: 2 invokes, clean second payload, loud re-raise on a second failure |
| AC3.8 | Each rule carries OBSERVED or PROVISIONAL, and PROVISIONAL is the default |
| AC3.9 | The known non-covered channels are recorded: the **`ValueError` 200-body channel** (`llm_error_classifier.py:1087-1106`) carries no pairing check and no harvest, and the **400 channel** (`:1003`) stays byte-unchanged (a NEW-literal 400 body stays terminal) — both disclosed in `decisions.md` and the release notes |

---

## 5. Tests owned

| Mutation row | Test id | Home |
|---|---|---|
| M10 | `test_duplicate_tool_call_id_signature_matches`, `test_tool_result_tool_id_signature_matches`, `test_tool_call_id_is_invalid_signature_matches`, `test_must_be_followed_by_family_matches` | P3 |
| M10B | `test_family_does_not_match_usage_limit_bodies` | P3 |
| M11 | `test_canonical_signature_wins_over_new_signatures` | P3 |
| M26 | `test_bare_apierror_reaches_pairing_match` (B2 — the channel) | P3 |
| M27 | `test_signature_switch_off_restores_terminal_reraise` (SW2) | P3 |
| M28 | `test_harvest_warn_bounded_redacted_no_args` | P3 |
| M30 | `test_channel_block_precedence_over_usage_limit_and_transient` (F28 ordering — move the block ABOVE `:1052` ⇒ RED "a usage-limit body is re-typed as a pairing error") | P3 |
| M36 | `test_four_pinned_literals_are_byte_identical` (mutate one pinned literal ⇒ RED "the canonical signature no longer matches" — a reviewer-item promoted to a row) | P3 |
| M39 | `test_message_extraction_ladder_never_raises` (F2 — `str(e)`, an envelope body, and an empty/None body all reach the matcher without a `KeyError`/`TypeError`) | P3 |
| **A2 pin** | `test_classifier_config_import_cycle_free_both_orders` (**D47** — import `daemon.llm_error_classifier` then `daemon.config`, and the reverse, in two subprocesses; both exit 0; an import-cycle regression goes RED) | P3 |

## 6. Risks carried

- **R14** — R3's breadth costs one provider call per unhealable body, then a loud reraise; SW2 disables it.
- **R15** — the harvest must never print args or secrets (M28).
- **R1** — the family triggering on a *synthetic-id refusal* body would heal-once then reraise loudly: the correct behaviour, and the evidence trail the leader needs for the fallback ruling.

## 7. Exit evidence (pasteable)

```
sed -n '470,480p' daemon/llm_error_classifier.py
sed -n '1030,1065p' daemon/llm_error_classifier.py
grep -n "ToolPairingInvalidError\|_matches_pairing_invalid\|_matches_pairing_family\|tool_pairing_signature_harvest" daemon/llm_error_classifier.py
grep -n "ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY" daemon/config.py daemon/llm_error_classifier.py
grep -rn "duplicate tool call id\|tool result's tool id\|tool call id is invalid" daemon/ | grep -v llm_error_classifier.py
cd /home/nea/ensemble-src-wt-tool-pairing-empty-id && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py tests/integration/test_tool_pairing_new_signature_e2e.py tests/integration/test_tool_pairing_original_symptom.py -p no:randomly -q
```

`sed -n '1030,1065p'` must show, in order: the bare-`APIError` branch, the usage-limit check, the transient wrapper, the pairing block, the terminal log+raise. The last grep must be **empty** (the phrases live only in the classifier).
