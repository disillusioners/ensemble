# Review — qa-question-detail plan set (round 1)

**Review date:** 2026-12-14 · **Verdict:** REJECT (as written) · **Mode:** 🔴 Deep-Review (council) · **Skill:** `plan-review` · **Session:** governor `20227a78-1250-4092-9254-55293b2c0002`; councilors `agentic` (`1193998c…`), `coding` (`5cb6f46c…`) — Round 0 + one Round 1 on 5 disputed facts; converged on every fact.

---

## Verdict and counts

### Verdict: **REJECT (as written)** — resubmit after the CRITICAL list + reconciliation list are applied. The architecture needs no redesign; remediation is document-only.

Councilor split surfaced transparently: `agentic` = REJECT; `coding` = APPROVE WITH CONDITIONS with the **identical action list**. Governor ruling (reviewer concurs): three defects are self-contradictions inside the *authoritative* artifact (algorithm contradicts the plan's own test; detail CSP stated two ways; `frame-ancestors 'self'` vs opaque-origin sandbox), and contracts **A** and **G** are violated by the text as written → "blocks the build" under the commission's rubric. If the convention treats "conditions" as edits-made-before-coding, the practical difference is nil.

**Counts:** 25 CRITICAL · 15 OPTIONAL · 102 reconciliation entries · **0 outside-owned edits (target met, verified by both models)** · contract gaps as listed under Contract coverage.

**Scope:** `.agents/shared/planning/qa-question-detail/` — plan-overview.md (223 lines) · security-design.md (365) · test-plan.md (231) · decisions.md (100) · architecture-recommendation.md (817, incl. v2 addendum). Worktree `/home/nea/ensemble-src-wt-qa-detail-field` @ base c06dedc20. Documents only; no implementation exists.

**Authority order applied:** Emperor's contract > `architecture-recommendation.md` v2 addendum > the four older plan docs.

---

## CRITICAL (blocks the build)

**Authoritative-artifact / algorithm defects**

1. **[both]** `security-design.md:79` (step 2) runs BEFORE `:80` (step 3). Step 2 joins the first 3 non-empty lines, destroying every `\n`; the step-3 fence regex `` ```(\w*)\n(.*?)``` `` needs a literal `\n` after the lang tag → never matches. `"```mermaid\ngraph TD\nA-->B\n```"` → excerpt `mermaid graph TD A-->B` (step 6 strips backticks) = **raw mermaid source** — violates contract A and fails the plan's own `test_mermaid_only_non_empty_placeholder` (`test-plan.md:48`). **Fix:** swap steps — fence neutralization FIRST on `str(detail)`, then the ≤3-non-empty-line bound; add "step 3 MUST precede the line bound (the step-2 join removes newlines)."
2. **[agentic; adjudicated]** `security-design.md:81`,`:86`,`:92` — no iframe/image placeholder. iframe-only detail → fully stripped by `<[^>]+>` → empty → `return None` → empty excerpt region; contract A requires "alt/caption or one-line placeholder". (Governor corrected `agentic`'s "unreachable": the control is gated on RAW-detail presence, so the control renders with an empty region — the contract gap is real, "unreachable" is not.) **Fix:** insert before step 4: "`<iframe …>…</iframe>` → the single line `embedded content — expand to view`; `<img …>` → its `alt`/`title`, else `image — expand to view`"; add "the control is gated on RAW-detail presence, never on excerpt non-emptiness; an empty excerpt renders the placeholder region"; add `test_iframe_only_non_empty_placeholder` + `test_image_only_placeholder` to `test-plan.md` §2.
3. **[both]** `architecture-recommendation.md:256` vs `:708` — the authoritative doc states the detail-document CSP **two ways**. `:256`: `default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; frame-src 'self' <ORIGINS>` — `<ORIGINS>` appears **literally**. `:708`: "gains exactly one directive: `frame-src 'self'` (replacing v1's `<ORIGINS>`)". **Fix:** `:256` tail → `…; frame-ancestors 'none'; frame-src 'self'`; delete the `<ORIGINS>` metavariable at `:233`.
4. **[agentic]** `architecture-recommendation.md:149` vs `:190`,`:256`,`:264-265` — image hook accepts `https:` but `img-src 'self' data:` refuses it and `:190` calls remote images "deliberately refused". **Fix:** `:149` → "accept ONLY `data:image/(png|jpeg|gif|webp);base64,`; drop everything else (notably `data:image/svg+xml` and any `https:` URL — remote images are refused by the detail CSP)."
5. **[agentic]** `architecture-recommendation.md:698` (`frame-ancestors 'self'`) + `:680-686` (`sandbox="allow-scripts"`) — the only iframe loading the embed doc is attribute-sandboxed → opaque origin → `'self'` matches nothing (v2's own R5 `:579`, A1.4 `:700-702`) → blank frame, which A1.1 forbids. **Fix:** add to A1.5: "a real-browser leg MUST assert the embed document's DOM renders (non-empty `<body>` in the frame's execution context) under `sandbox="allow-scripts"` + `frame-ancestors 'self'`; if refused, the embed CSP drops `frame-ancestors 'self'` (the Q&A page has no `frame-src`, so only the detail document can frame it) and the swap is recorded as a decision."
6. **[agentic]** `architecture-recommendation.md:441` — `detail_visibility` is DDL-only. No v2 text defines `collapsed` vs `expanded` (there is no inline expand — `:80-82` the control is `<a target="_blank">`/`window.open`). Contract A's per-question visibility choice has **no design**. **Fix:** add to §(i): "`detail_visibility='expanded'` ⇒ the excerpt line is not rendered and the 'More detail' link is rendered without an excerpt; `'collapsed'` (default) ⇒ excerpt + link. The detail document is identical for both." + a renderer test row.
7. **[agentic]** `security-design.md:331` + `architecture-recommendation.md:377-379` vs `daemon/routers/live_view_interactive.py:935-947` — notify message shape undefined. `/notify` now commits, but `_notify_message` carries no answer summary and no doc says the notify handler builds the commit-shaped message; the §7 `UNTRUSTED VIEWER DATA` framing is unimplementable on the notify lane. **Fix:** add after `:368`: "the `/notify` handler builds its message from the commit payload (`_commit_message` shape, `_summarize_answers` summary wrapped in the §7 fence); the viewer note is appended after the fenced block."
8. **[agentic]** `architecture-recommendation.md:413-415` / `security-design.md:318` / `plan-overview.md:158` + `test-plan.md:118` — `can_commit` silently dropped, 409 unspecified. FE disable rule is hash-only and drops the existing `can_commit` gate; `/notify` 409 `required_unanswered` behaviour unspecified; `test-plan.md:118` ("every `commitBtn` reference becomes `notifyBtn`") carries `can_commit` semantics onto a hash-gated button (shim sites `_live_view_qa_page_harness.js:647,737,806,828,843,854,863,936`; click at `:892`). **Fix:** either (a) add `!can_commit` with reason `required questions unanswered` + "a 409 from `/notify` renders a timestamped failure", or (b) state explicitly the gate is dropped and the 409 surfaces as a timestamped failure; in both cases replace `test-plan.md:118`'s first sentence with "the nine `commitBtn` sites (:647,:737,:806,:828,:843,:854,:863,:936) are REWRITTEN against the new rule and the click site (:892) asserts one POST `/notify` with `committed:true`."
9. **[agentic]** `plan-overview.md:139` + `architecture-recommendation.md:355-362` — no non-ValueError enqueue branch. Taxonomy covers only ValueError / absent id / no manager / legacy `job_service_unavailable`; a non-ValueError exception from `enqueue_message_job` has no branch → contract F has no design for it (today `tests/unit/tools/test_live_view_qa_tool.py:627` asserts `enqueue failed (RuntimeError)`). **Fix:** add a fifth row: `enqueue_failed` | any non-ValueError exception from `enqueue_message_job` | 503 | same shape, `creator_instance_status:"unknown"`, `reason` = `enqueue failed (<ExcType>)`; mirror in `plan-overview.md:139`.

**Contract violations**

10. **[both]** `plan-overview.md:203-204` — **contract G violated**. "Published HTML for old views unchanged" / "Existing agents … observe no change" contradicts contract G, and is contradicted by `test-plan.md:63`/`:67`'s golden "captured from HEAD c06dedc20", which cannot match once the custom control is emitted. **Fix:** replace `:203-204` with: "Additive for the detail field only: `detail` NULL renders byte-identical bytes FOR THE DETAIL FIELD (§2.4); the 'Other / custom answer' control IS emitted on choice questions, so choice-question fieldset bytes change — no byte-identity claim for choice questions (contract G). `count('nonce=')==2`, 1 `<script`, 1 `<style` are preserved." Replace `test-plan.md:63`'s last sentence with "pin the golden from the POST-change renderer (custom control present); identity is across the three absent-detail inputs, never against a c06dedc20 golden."
11. **[agentic]** `plan-overview.md:155` vs `test-plan.md:13`,`:52` — custom-button scope contradiction. Contract B scopes the button to single/multi; `:13` and `:52` (`test_custom_button_markup_on_all_types`) assert single+multi+**text** — a text question's textarea IS the custom answer. **Fix:** `test-plan.md:13` → "custom button markup on single+multi; text questions emit NO custom button"; rename `:52` → `test_custom_button_markup_on_choice_types`.

**Test-plan defects (the plan cannot pass its own gate)**

12. **[both; severity adjudicated → required change]** `test-plan.md` §1 omits the pinned tests the design breaks — all five verified PRESENT-AS-CLAIMED by both models:
    - (a) `tests/unit/routers/test_live_view_interactive_router.py:1279` `class TestJobRateLimit:` — 8 tests assert `status_code == 200` (`:1286,:1287`,…) and `len(job_service.calls) == N` (`:1295,:1309,:1324,:1346,:1359,:1384,:1393,:1414`); `_build_app` (`:393-417`) sets `app.state.live_view_interactive_service` (`:414`) and `app.state.job_queue_service` (`:416`) but **never `app.state.manager`** → every notify/commit becomes 503/no-signal under the P3 design.
    - (b) `:655` `test_notify_without_a_job_service_answers_503` — `:662` `assert response.json() == {"error": "job_service_unavailable"}` (exact-body equality) — replaced by the new 503 envelope, yet `test-plan.md:220` cites it as the F2 test.
    - (c) `tests/unit/services/test_live_view_interactive_service.py:234-237` — `assert set(state.keys()) == {…}` pins the 3 new top-level keys out (listed in §1, but the key-set change is not spelled out).
    - (d) `tests/unit/tools/test_live_view_qa_tool.py:1070` `assert "answer='B'" in out2`; `:1082` `assert "answer='B'" in out3` — the `!r` form `_format_answer` replaces.
    - (e) `tests/browser/qa_write_path_harness.mjs:1305` `commitEnabled: observed.commitDisabled === false` — with `#commit-btn` removed, `observed.commitDisabled` (`:685-686` → `null`) makes `passConditions` (`:1300-1306`) fail.
    `coding`: warning ("mechanical, caught by P6"); `agentic`: critical. Ruling: required change — the test-update inventory must enumerate all five with new assertions. These fail loudly, not silently.
13. **[both]** `test-plan.md:70-71` — migration tests assert the REJECTED design; third table has no named migration file. Both assert four ALTERs in `20261214_000001_add_live_view_qa_detail_and_notify_hash.sql` and four `_ensure_postgres_columns` statements; v2 D10 removes the manager edit. The THIRD table (`live_view_interactive_question_embeds`, `architecture-recommendation.md:665-669`) has **no named `.sql`** (project rule: one ordered checksummed `.sql` per new SQLModel table; precedent `20261121_120000_create_engine_jobs.sql` + `…_120001_create_engine_runs.sql`). **Fix:** `:70` → assert `CREATE TABLE IF NOT EXISTS live_view_interactive_question_details (…)` and `…_view_notify_state (…)` in `20261214_000001_add_live_view_interactive_qa_detail.sql`; DELETE `:71`, replace with `test_sidecar_tables_registered_in_metadata` (the three `__tablename__` values present in `SQLModel.metadata.tables`); name the embeds file (`20261214_000002_create_live_view_interactive_question_embeds.sql`) or state all three `CREATE TABLE`s ride one file, citing the rule either way.
14. **[agentic]** `test-plan.md:161` — `overlayLeg` unimplementable under T-data. Asserts "overlay closes (`hidden===true`)"; v2 has no overlay element — close is `window.close()`/`history.back()` (`architecture-recommendation.md:78-82`). **Fix:** replace leg 15 with "`detailCloseLeg` — open the detail document, press Esc; assert `window.closed === true` (script-opened) or history back; no `hidden` assertion exists."

**Older-doc reconciliation (full replacement text in the Reconciliation section)**

15. **[coding]** `plan-overview.md:81-98` + `security-design.md:281-288` + `test-plan.md:70-71` — schema mechanism conflict: older docs mandate `ALTER TABLE … ADD COLUMN` + `manager.py::_ensure_postgres_columns`; v2 (`architecture-recommendation.md:428-469`) mandates sidecar tables via `create_all` + an owned migration, no ALTER, no manager edit. **Fix:** delete the ALTER block and the `_ensure_postgres_columns` task; adopt v2 §7 sidecar DDL (`live_view_interactive_question_details`, `live_view_interactive_view_notify_state`, `live_view_interactive_question_embeds`). → R11-13, R45, R63.
16. **[coding]** `test-plan.md:81` — stale custom-hash literal. Expects `value={"mode":"custom","text":"my custom"}` (whole dict); authority (`security-design.md §8.1`, v2 §6) normalizes `value` to the text string. **Fix:** `{"question_id": qid, "mode": "custom", "value": "my custom"}`.
17. **[both]** `test-plan.md:30` — wrong detail cap. Test uses 10001 (assumes 10000); all docs state 20,000. **Fix:** 20001 for the refusal case (+ name the enforcement site and error string — O6).
18. **[coding]** `security-design.md:114` + `:R8` + `plan-overview.md:203` — anonymous-exposure framing stale. security-design says the detail doc is "public-by-obscurity via the reports root + passcode"; v2 A2 settles: anonymous by 128-bit `view_id` only, **NO passcode, NO read guard/write token** on the detail route; state/answer endpoints stay token-gated. **Fix (§R8):** "the detail document is read-only rendered markdown served anonymously under the interactive prefix; obscurity is the 128-bit view_id only (no passcode, no write token, no read guard); state/answer endpoints remain token-gated." → R38, R51, R64.
19. **[coding]** `security-design.md:145` + `:4.4` + `plan-overview.md:167-168` — image policy stale: 2 MiB cap + stored-file route vs v2 D4/A1.2 **`data:` only**, raster-only, SVG refused, bounded by the 20 000-char detail cap (≈15 KiB decoded). **Fix:** "Images are `data:` URIs only (raster png/jpeg/gif/webp; SVG refused), bounded by the 20,000-char detail cap (≈15 KiB decoded); the stored-file image route is a follow-up, never under the reports root." → R28, R42, R48, R58-59.
20. **[coding]** `security-design.md:116-129` + `:4.1-4.3` + `:§9` iframe row + `plan-overview.md:168-169` + `test-plan.md:150`,`:165-176` — iframe model fully replaced. v1 = allow-listed **external** iframe + `frame-src 'self' <ORIGINS>` + "link fallback only"; v2 = materialize-or-link, **same-origin `designer-artifact` only**, `sandbox="allow-scripts"`, `frame-src 'self'`. **Fix:** replace §4 with v2 A1/A3; change the `detailIframeLeg` fixture from `https://allow.example/x` to a `designer-artifact/…/design/mockups/*.html` file; assert (a) materialized embed renders an iframe, (b) passcode-gated target → link card, (c) external URL → link card, (d) no iframe `src` outside the embed route. → R29-30, R52-56, R64, R83, R86.
21. **[coding]** `security-design.md:7` + `plan-overview.md:74` + `:186-188` — owned/outside-owned lists stale: they list `daemon/services/live_views.py`, `daemon/manager.py _ensure_postgres_columns`, and the live_views router as modify-outside; v2 touches none (live_views.py service is **import-only**). **Fix:** remove the manager.py and live_views-router rows; mark live_views.py "import-only (no edit)"; add the `live_view_interactive_question_embeds` sidecar + embed route handler to the owned list. → R7-9, R31-34, R38.
22. **[coding]** `test-plan.md:184` — CSP test coverage. "Recommended path (zero delta): assert frame-src is absent" covers only the Q&A page. **Fix:** keep it; add a detail-document CSP assertion (with `frame-src 'self'`) and a new embed-document CSP assertion (the `:698` string + `X-Content-Type-Options: nosniff; Cache-Control: no-store` + no response-level `sandbox`). → R73, R84, R87.
23. **[coding]** `architecture-recommendation.md` v1 §3.3 + D5 (`:47`) + §6 residual risks + §14 R4 — v1 iframe design withdrawn. **Fix:** update D5 to "Materialize-or-link (designer-artifact only)"; update §3.3, §6 and §14 R4 to match v2 A1/A3. → R14, R90, R93-94.
24. **[coding]** `decisions.md` D1/D2/D4/D5 + "What blocks code" — stale/moot: D1 settled (T-data), D4 stale (2 MiB → data-only), D5 moot (no manager edit). **Fix:** mark D1 settled = T-data, D4 updated to data-only, D5 moot; remove the D1/D5 gates from "What blocks code". → R89-98.
25. **[coding]** Migration filename conflict: v1 `20261214_000001_add_live_view_qa_detail_and_notify_hash.sql` vs v2 `20261214_000001_add_live_view_interactive_qa_detail.sql`. **Fix:** adopt one name (v2's) across all docs/tests, extended to cover all three sidecar tables. → R6, R45, R96.

---

## OPTIONAL (note, don't block)

1. `architecture-recommendation.md:451-454` — add the explicit registration proof ("the `manager.py:1284` from-import executes the module, so new module-level `table=True` classes register without a new name; if the sidecars ever move to a new module, `models.py` must import it"). Pre-empts the exact objection `coding` raised in Round 0.
2. `:695-702` — only the EMBED route's headers are given; the DETAIL route's are unspecified. Add `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer` (the shared wrapper emits exactly these, `live_views.py:2310-2314`); A2(ii) (`:737-741`) already reasons about Referer leakage to `cdn.jsdelivr.net`.
3. `:641-647` + A5 — the materialize rule is **root-scoped, not project-scoped**: `resolve_for_instance` resolves `<shortname>` globally (`live_views.py:1141-1172`), so a publisher can republish ANY project's `designer-artifact` mockup on a public anonymous page. Add a shortname check or the residual sentence.
4. `:398-401` (R10 item 3) — "the current list would include a `None` row" is inaccurate: `_answers_by_ordinal` (`service.py:452-470`) selects ANSWER rows only; only a NULL `answer_json` row appears. Correct the rationale.
5. `:417-419` + `decisions.md:75` — the one-time over-notify is attributed to the v1→v2 canonical change, but under D10 the sidecar is NEW and empty, so `last_notified_hash` is NULL for every existing view and the first post-deploy notify **always** fires. Restate the cause; keep "document it, no backfill". No dedicated test; contract does not require one.
6. `test-plan.md:160` — `cspDeltaLeg`'s "violation count 0" derives from console entries; contract I forbids log-line assertions. State these are CDP `Runtime.consoleAPICalled` events (the `cspBlockLeg` precedent, `qa_write_path_harness.mjs:1094`) and add the detail document's full CSP header string. Also `arch:27`,`:188` / `plan-overview.md:123` / `test-plan.md:30` — the 20 000-char cap has no named enforcement site or error string; add "`_validate_questions` refuses `detail` > 20000 chars with `detail too long (max 20000)`".
7. `plan-overview.md:145` — `_enqueue_creator_job` changes from a 2-tuple to a 3-tuple; the two call sites (`live_view_interactive.py:858` `/commit`, `:903` `/notify`) must be updated and are not listed. Add them to P3.
8. `:658-664` — `build_public_url(root, rel)` returns `None` for unknown/disabled/malformed (`live_views.py:1456-1474`); add "a `None` ⇒ link card (fail-closed)".
9. `:658-664` — the structural precondition permits `src="data:…"` subresources, but `script-src 'unsafe-inline'` blocks `<script src="data:…">`; state that the CSP is the backstop and a `data:` script src is a link-card violation.
10. `:656`,`:665-669` — no per-view bound on total embed bytes (8 × 256 KiB per detail, unlimited details); state a per-view cap or accept it explicitly.
11. Embed bytes are NOT sanitized (v2 A1.2) — isolation is structural (sandbox + CSP). Stated in v2 prose, not in the test plan; add a test asserting the embed route does not apply DOMPurify and serves raw bytes.
12. No unit test for anonymous detail route returning 200 with no cookie/token (I1/I3 invariant) and no unit test for the embed-document CSP (new document).
13. `security-design.md §9` threat table row "Detail iframe sandbox escape" says "Recommended path uses top-level navigation (no iframe)" — stale under v2 (materialized embeds exist).
14. `test-plan.md:5` mentions "surface-ag…" (truncated leg list) and `:13` line refs (`325-444`) — verify the full leg list and spot-check the citations.
15. **DOM shim update** (`tests/unit/services/_live_view_qa_page_harness.js`) — corrected on the remediation pass after a full read of the 951-line file: `hidden` already exists (`:41`) and the `fetch` stub already exists (`:363-529`); only `fetch().text()` is absent among the fetch surface. Absent APIs: `classList`, details/summary/`open`, `dataset`, `closest`, siblings, `focus`, `innerHTML`, fake `Date` clock, `fetch().text()`, `keydown`/`Escape`. The review's verdict, counts and C/O/R numbering are UNCHANGED.

---

## Contract coverage (A–I)

| | Status | Evidence |
|---|---|---|
| **A** detail / excerpt / full-screen | **Defect** | C1 (raw mermaid), C2 (iframe/image placeholder), C6 (`detail_visibility` undefined), C14 (close leg). Missing tests: `<script>` absent from the EXPANDED document's DOM (`test-plan.md:155` asserts only the excerpt path); materialization rules (256 KiB, 8-embed, structural preconditions, passcode→link card) have design at v2 A1.2 and **no tests**. |
| **B** custom answer / XOR mode / encoding | **Defect** | C11 (text-question scope), C16 (hash literal). `allow_custom=false` refusal/coercion-echo path: **no council finding recorded** — confirm on resubmission. |
| **C** notify lane | **Covered** | Both call sites + 2 regression tests (`arch:370-375`, `test-plan.md:98-102`). |
| **D** one button | **Covered** | Single-button/commit semantics present; FE `can_commit`/409 feedback is C8 (D/F boundary). |
| **E** dedup | **Covered** | Persisted hash + FE rule + tests. One-time over-notify identified; cause mis-stated (O5). |
| **F** feedback | **Defect** | C9 (non-ValueError enqueue), C8 (409). Auto-save feedback: no council finding recorded. |
| **G** byte-identity scoping | **Defect** | C10. |
| **H** ownership | **Covered** | 0 outside-owned edits. |
| **I** gates | **Partial** | Console-derived assertion at `test-plan.md:160` (O6); unnamed tests: embed CSP + `sandbox` attr + absence of response-level `sandbox` (obligation `arch:808-810`); detail-route anonymity 200-no-cookie / `/state` 401 (`arch:120-122`); route-registration invariant I4 (`arch:113-116`); sidecar round-trip + idempotent re-boot (`arch:466-468`); embed bytes not sanitized. "No stage/promote/restart" present (`plan-overview.md:10`). |

---

## Security correctness

- **CSP strings per document.** Q&A page: unchanged, enumerated `arch:243-251`, matches `live_views.py:304-312` exactly — **zero delta confirmed**. Detail doc: stated two ways (`:256` with literal `<ORIGINS>` vs `:708` `frame-src 'self'`) → **C3**; after fix: `default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; frame-src 'self'`. Embed doc: the `:698` string with `frame-ancestors 'self'` + headers at `:695-702`; opaque-origin conflict → **C5**.
- **`sandbox` attribute / response-level `sandbox`.** `sandbox="allow-scripts"` (`:680-686`). No response-level CSP `sandbox` — claim stated and correct (`:700-702`; the token appears nowhere in the `:698` string).
- **Allow-list + materialize-or-link.** `:639-669`, `:758-779`: same-origin `designer-artifact` only, not passcode-gated, resolvable `text/html`, ≤256 KiB, ≤8 embeds, structurally self-contained; everything else → link card; dangerous scheme → no element. Loose ends: `build_public_url` → `None` unspecified (O8); root-scoped not project-scoped (O3); per-view byte cap (O10); `data:` script-src backstop (O9).
- **Anonymous detail document.** Residual risk stated **honestly** (`:747-749` + A5 `:805-807`): anonymous by 128-bit `view_id` only, no passcode, no read guard. Older docs' "reports root + passcode" framing is stale → C18. Residual: root-scoped materialization (O3).
- **Sanitizer path.** Client-side DOMPurify + marked in the **OWNED** detail template (`:132-139`, `:141-152`), NOT the shared wrapper (its DOMPurify html profile strips iframes). That document's CSP permits it because the nonce sits on `script-src` for the CDN scripts (marked/DOMPurify/mermaid + SRI) and `'unsafe-inline'` sits on `style-src` only.
- **Mermaid / CSP3 nonce+`'unsafe-inline'` trap.** **Avoided** — nonce on `script-src` only; `'unsafe-inline'` on `style-src` only (mermaid's post-load inline styles).
- **Excerpt inertness.** **Fails as specified** — C1 (raw mermaid source), C2 (iframe → empty).
- **Q&A page CSP delta.** Zero — resource enumeration `:243-251` matches `live_views.py:304-312`.

---

## Feasibility

- **`create_all` / metadata guarantee:** guaranteed — `manager.py:1284` `from .repositories.live_view_interactive.models import …` executes the module body; classes are top-level and unconditional (`models.py:52,:102,:146,:183`, no `TYPE_CHECKING` guard); `create_all` at `:1291` → new sidecar tables created on **fresh and existing** DBs. **No manager edit needed** (both models, Round 1).
- **Migration `.sql` per table:** 2 of 3 named; `…_question_embeds` unnamed → **C13/C25**.
- **PyInstaller:** none — mermaid asset already ships (`ensemble.spec:27`); spec untouched (older docs' conditional edit is stale, R10).
- **DOM shim:** UNVERIFIED (O15).
- **Harness legs:** DOM/number assertions mostly; `cspDeltaLeg` console-derived (O6); `overlayLeg` unimplementable (C14); `commitEnabled` pass-condition breaks (C12e).
- **One-time over-notify:** identified; cause mis-stated (O5).
- **15 KiB vs detail cap:** coherent — ≈15 KiB decoded from 20 000 base64 chars (C19).
- **Pinned tests broken:** five (C12).

---

## Ownership census — outside-owned edits: 0

OWNED: `live_view_qa_render.py` · `tools/live_view_qa.py` · `routers/live_view_interactive.py` · `live_view_interactive_service.py` · `repositories/live_view_interactive/models.py` · `migrations/versions/20261214_000001_add_live_view_interactive_qa_detail.sql` · `…_000002_create_live_view_interactive_question_embeds.sql` (unnamed → C13) · `tests/unit/services/test_live_view_qa_render.py` · `tests/unit/tools/test_live_view_qa_tool.py` · `…_registration.py` · `tests/unit/services/test_live_view_interactive_service.py` · `tests/unit/routers/test_live_view_interactive_router.py` · `…_csp.py` · `tests/unit/services/_live_view_qa_page_harness.js` · `tests/browser/qa_write_path_harness.mjs` · `tests/browser/serve_qa_fixture.py` · new `test_live_view_qa_detail_schema.py`, `test_live_view_qa_detail_sanitizer.py`, `tests/migration/test_qa_detail_migration.py`.

OUTSIDE-OWNED, **not edited** ✓: `services/live_views.py` (import-only), `view_passcode_service.py` (read), `instance_messaging.py` (read), `routers/live_views.py`, `manager.py`, `config.py`, `ensemble.spec`. **FORBIDDEN** `daemon/api.py`: not touched ✓. No router mount / config field / CSP constant outside the owned set is required (interactive router mounted at `api.py:8194` before the catch-all `:8215`; `app.state.manager` wired at `api.py:3718`).

---

## Reconciliation list (stale `file:line` → overriding v2 `file:line` → exact replacement text)

`arch` = `architecture-recommendation.md`. Tags: [A] agentic · [C] coding · [B] both.

**plan-overview.md**

1. `:3` → `arch:7,608-616` → "security-design.md remains authority for sanitizer/mermaid/iframe/CSP/custom-encoding/dedup-hash; architecture-recommendation.md INCLUDING the v2 addendum (superseding §3.3, the §(iii)(b) `frame-src` line and the D5 row) is authority for surface, schema mechanism, embed model, anonymity." [A]
2. `:4` → `arch:13-19` → "Variant T-data is DECIDED (v2 D1); FE is the page script in `live_view_qa_render.py` (owned); no Angular files." [A]
3. `:24` → `arch:434-449` → "detail lives in the sidecar table `live_view_interactive_question_details` (view_id, question_id PK)." [A]
4. `:29` → `arch:320-321` → "IMPLEMENT `_format_answer` (NEW — it does not exist today; `view_qa_answers:560` uses `!r`)." [A]
5. `:39` → `arch:444-448,459-460` → "`last_notified_hash`/`last_notified_at` live in sidecar `live_view_interactive_view_notify_state`; missing row ⇒ NULL ⇒ notify enabled." [A]
6. `:71` → `arch:455` → filename `20261214_000001_add_live_view_interactive_qa_detail.sql`. [A][C]
7. `:73` → `arch:430-432,581` → "`daemon/manager.py` NOT touched — sidecar tables via `create_all`." [A]
8. `:74` → `arch:538-541,616` → "`daemon/routers/live_views.py` NOT touched (import-only; Variant I rejected)." [A]
9. `:75` → `arch:132-139,616` → "import-only values; the detail template is OWNED." [A]
10. `:76` → `arch:539` → "`ensemble.spec` NOT touched (mermaid asset already ships, `ensemble.spec:27`)." [A]
11. `:81` → `arch:430-432,451-465` → "`create_all` (manager.py:1291, module import :1284) creates the new tables on FRESH and EXISTING databases; the owned `.sql` is the audit/runner record; no `_ensure_postgres_columns` edit." [A]
12. `:83-90` → `arch:436-458` → the two `CREATE TABLE IF NOT EXISTS` statements (+ the embeds table, `arch:665-669`). [A]
13. `:92-99` → `arch:581` → DELETE the block; replace with "No manager.py edit. Probe: `information_schema.tables` / `sqlite_master` (`arch:466-468`)." [A]
14. `:107` → `arch:417-419` → keep, append "under D10 the sidecar is empty at deploy, so the first post-deploy notify always fires — the canonical mismatch is not the cause." [A]
15. `:109` → `arch:466-468` → "unit test asserts the three `__tablename__` values are in `SQLModel.metadata.tables`." [A]
16. `:115` → `arch:434-449` → "add three sidecar SQLModel tables to models.py." [A]
17. `:117` → `arch:430-432` → DELETE. [A]
18. `:123` → `arch:27,188` → "detail ≤ 20,000 chars, enforced in `_validate_questions`, message `detail too long (max 20000)`." [A]
19. `:128` → `arch:411-412` → keep, add "…and `tests/unit/services/test_live_view_interactive_service.py:234-237` (top-level key-set pin) is updated in the same change." [A]
20. `:129` → `arch:402-404` → "`mark_notified(view_id, last_notified_hash)` writes `last_notified_hash` + `last_notified_at` into the sidecar (today it only bumps `notified_at`/`notify_count`, `service.py:621-635`)." [A]
21. `:138` → `arch:320-321` → "IMPLEMENT and use `_format_answer` (NEW)." [A]
22. `:139` → `arch:355-362` + C9 → "not_found (ValueError) / absent_on_view (no `creator_instance_id`) / messaging_service_not_wired (no manager) / enqueue_failed (<ExcType>) (any other exception); never spawn." [A]
23. `:145` → `arch:333-343` → keep, add "call sites `live_view_interactive.py:858` and `:903` are updated in the same change." [A]
24. `:154` → `arch:80-82` → "the control is `<a href=\"…/detail/{ordinal}\" target=\"_blank\" rel=\"noopener\">`; JS intercepts to `window.open` the same URL; there is NO inline expand." [A]
25. `:157` → `arch:132-139` → "the detail document is an OWNED template (`render_qa_detail_document`) importing `MARKED_CDN_URL`/`DOMPURIFY_CDN_URL` + SRI + mermaid URL/SRI + the `_MARKDOWN_MERMAID_CSP_TEMPLATE` directive set, adding the iframe hook and `frame-src 'self'`; the shared wrapper is NOT reused (its DOMPurify html profile strips iframes)." [A]
26. `:158` → `arch:413-415` + C8 → add the `can_commit`/409 clause or state the drop. [A]
27. `:165` → `arch:141-152` → "client-side DOMPurify+marked in the OWNED detail template; profile adds `ADD_TAGS:['iframe']`, `ADD_ATTR: src,title,width,height,loading,referrerpolicy,sandbox`, the `beforeSanitizeAttributes` iframe hook, and a data:-only img hook." [A]
28. `:167` → `arch:185-191,580` → "`data:` URIs only, raster-only, SVG refused, bounded by the 20,000-char cap (≈15 KiB decoded); the image route is a follow-up, never under the reports root." [A][C]
29. `:168` → `arch:71-76,783` → DELETE (Variant I rejected; no parent CSP edit). [A]
30. `:169` → `arch:639-669,758-779` → "materialize-or-link: same-origin `designer-artifact` only, not passcode-gated, resolvable `text/html`, ≤256 KiB, ≤8 embeds, structurally self-contained; everything else → link card; dangerous scheme → no element." [A]
31. `:186` → `arch:538-541` → DELETE the row. [A]
32. `:187` → `arch:538-541` → "import-only (no edit)." [A]
33. `:188` → `arch:132-139` → "import-only; the detail template is owned." [A]
34. `:189` → `arch:539` → DELETE. [A]
35. `:203-204` → contract G + `arch:30-32` → the C10 replacement text. [B]
36. `:211-213` → `arch:529-541` → "No outside-owned edit is required; the only remaining STOP is `daemon/api.py` (not needed)." [A]
37. `:222` → `arch:430-432` → "none — the sidecar mechanism removes the manager.py dependency." [A]

**security-design.md**

38. `:7` → `arch:529-541` → "Outside-owned files: NONE edited; `live_views.py` import-only; `manager.py`, `routers/live_views.py`, `api.py`, `config.py`, `ensemble.spec` untouched." [A][C]
39. `:15` → `arch:128-139` → "owned detail template in `live_view_qa_render.py`; `live_views.py` not edited." [A]
40. `:16` → `arch:132-139` → "client-side DOMPurify+marked in the OWNED template importing the shared values." [A]
41. `:17` → `arch:168-181` → "vendored bundle at the PUBLIC asset URL under the owned template's CSP (shared markdown+mermaid directives + `frame-src 'self'`)." [A]
42. `:18` → `arch:185-191,576` → "`data:` URIs only, raster-only; no route in v1." [A]
43. `:19` → `arch:48,708` → "the DETAIL document gains `frame-src 'self'`; the Q&A page stays zero-delta." [A][C]
44. `:22` → `arch:444-448` → sidecar table. [A]
45. `:26` → `arch:455-458` → the `CREATE TABLE` file (+ embeds). [A]
46. `:54` → `arch:132-139` → owned template. [A]
47. `:62` → `arch:144-145` → `ADD_ATTR: src,title,width,height,loading,referrerpolicy,sandbox`. [A]
48. `:64` → `arch:149-150` + C4 → data: raster only. [A]
49. `:100` → `arch:173,256` → the owned template's directives. [A]
50. `:104` → `arch:21-28,708` → "one new owned template; one new directive (`frame-src 'self'`) on the DETAIL document only." [A]
51. `:114` → `arch:577,747-749` → "the detail document rides the ANONYMOUS interactive prefix; obscurity is the 128-bit `view_id` only; no passcode." [A][C]
52. `:117-118` → `arch:639-669` → the materialize-or-link rule (Option B's "link fallback only" rejected by R4). [A][C]
53. `:120` → `arch:199-201,676-686` → "allow-listed iframes ARE materialized into the detail document; everything else is a link card." [A]
54. `:122` → `arch:71-76` → DELETE. [A]
55. `:124-129` → `arch:639-669,758-779` → same-origin `designer-artifact` materialize rule; rendered src is ALWAYS `/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}`. [A]
56. `:131-137` → `arch:695-702` → the EMBED CSP string; `frame-ancestors 'self'` belongs to the embed document, not the detail document. [A]
57. `:139-141` → `arch:708` → "the Q&A page is unchanged; the DETAIL document gains `frame-src 'self'` because it hosts an iframe." [A][C]
58. `:145` → `arch:188-189,580` → "≈15 KiB decoded, bounded by the 20,000-char cap; no route in v1." [A][C]
59. `:147` → `arch:185-189` → DELETE (no image bytes at publish). [A]
60. `:173` → `arch:708` → "the Q&A page adds no `frame-src`; the detail document does." [A]
61. `:177` → `arch:783-788` → DELETE; the interactive CSP test stays byte-for-byte. [A]
62. `:211` → `arch:320-321` → NEW helper. [A]
63. `:281-289` → `arch:436-458` → sidecar DDL + filename. [A][C]
64. `:345` → `arch:199-201` → "the detail document embeds materialized iframes under `sandbox="allow-scripts"` + the locked embed CSP." [A]
65. `:346` → `arch:185-187` → "SVG refused at the sanitizer hook; no upload route, so no 415/attachment response exists." [A]
66. `:354-358` → `arch:132-139` → "an OWNED template is mandatory; `live_views.py` is never edited." [A]
67. `:362-366` → `arch:592-604,781-801` → all three questions answered (T-data; `/commit` kept as compat; data:-only + 20k cap). [A]

**test-plan.md**

68. `:5` (R3 columns+filename; R8 surface-agnostic) → `arch:436-458,783` → sidecar tables + filename; "legs are T-data only". [A]
69. `:13` (`data-detail-visibility`, "single+multi+text") → contract B + `arch:441` + C6/C11 → scope to single+multi; define `detail_visibility` first. [A]
70. `:17` → `arch:355-362` → the distinct not-found / absent-on-view / not-wired / enqueue-failed strings. [A]
71. `:19` → `arch:411-412` → add ":234-237 key-set gains the three new keys". [A]
72. `:20-21` → `arch:333-343` → add the 8 `TestJobRateLimit` rows + `:655` (C12). [A][C-confirmed]
73. `:22` → `arch:256,698` → add rows for the DETAIL document CSP and the EMBED document CSP. [A][C]
74. `:30` → `arch:27,188` → 20001/20000. [B]
75. `:48` → `security-design.md:79-80` → fix the ALGORITHM (C1); keep the test. [B]
76. `:52` → contract B / `plan-overview.md:155` → choice types only. [A]
77. `:63`,`:67` → contract G → post-change golden (C10). [A]
78. `:70-71` → `arch:436-458,581` → CREATE TABLE shape + metadata-registration test (C13). [B]
79. `:81` → `arch:421-424` → `{"question_id": qid, "mode": "custom", "value": "my custom"}`. [B]
80. `:87`,`:108` → `arch:308` / `security-design.md:204` → `custom_text_empty`. [A]
81. `:118` → `arch:413-415` → per-site rewrite (C8). [A]
82. `:133-134` → `arch:411-415` → add `answer_set_hash`+`last_notified_hash`+`last_notified_at` to the `/state` fake (`_live_view_qa_page_harness.js:414-433`), `answer_set_hash` to the `/answer` fake (`:482-494`), the new notify envelope (`:513-521`). [A]
83. `:150` → `arch:793-797` → link-card assertions (a)-(d). [A][C]
84. `:160` → `arch:235-251,708` → the Q&A page has ZERO delta; assert the DETAIL document's full CSP instead. [A][C]
85. `:161` → `arch:78-82` → the top-level close leg (C14). [A]
86. `:171` → `arch:793-797` → same-origin `designer-artifact` fixture + a passcode-row target for the link-card leg. [A][C]
87. `:176-183` → `arch:783-788` → delete the Variant I row; add detail + embed CSP rows. [A][C]
88. `:200-201` → `arch:712-720,120-122` → add the I-iframe invariant row + detail-route anonymity rows. [A]

**decisions.md**

89. `:11` → `arch:430-432,581` → "no outside-owned gate; P0 is owned-only." [A]
90. `:21-25` → `arch:13-19,722-756` → DECIDED T-data; anonymity settled (A2). [A]
91. `:27-35` → `arch:581,602` → DELETE (moot). [A]
92. `:37-45` → `arch:128-139` → owned template importing values. [A]
93. `:47-55` → `arch:708` → "one new directive on the DETAIL document; the Q&A page unchanged." [A]
94. `:57-65` → `arch:185-191,578,639-669` → data:-only + materialize-or-link ("link fallback only" REJECTED). [A]
95. `:75` → `arch:417-419` + O5 → the empty sidecar is the cause. [A]
96. `:85` → `arch:436-458` → sidecar + filename. [A][C]
97. `:90` → `arch:783` → T-data only. [A]
98. `:98-101` → `arch:592-604` → both D1 and D5 ruled; no outside-owned blocker remains. [A]

**architecture-recommendation.md (v1 sections superseded by its own v2 addendum)**

99. `:47` (D5 decision table = external iframe) → `arch:783` → update the D5 row to "Materialize-or-link (designer-artifact only)". [A][C]
100. `:149` (`https:` accepted) → `arch:190,264-265` → C4 replacement. [A]
101. `:233` (`<ORIGINS>` metavariable) + `:256` (`frame-src 'self' <ORIGINS>`) → `arch:708` → `frame-src 'self'`; delete `<ORIGINS>`. [A][C]
102. §3.3 (external allow-list) + §6 residual risks + §14 R4 → `arch §A1/A3` → replace with materialize-or-link; note R4 resolved by v2 A1. [A][C]

---

## Recommendations (priority order)

1. Fix the authoritative artifact first: C1, C3, C4, C5 (self-contradictions inside `security-design.md` / `architecture-recommendation.md`).
2. Close the contract violations: C10 (G), C11 (B), C6 (A `detail_visibility`), C2 (A placeholders), C8/C9 (D/F feedback taxonomy), C7 (notify message shape).
3. Rewrite the test plan to the v2 design: C12 (five pinned tests), C13 (migration tests + embeds `.sql`), C14 (close leg), C16, C17, C22 + the unnamed tests under contract I.
4. Apply the 102-entry reconciliation list to `plan-overview.md`, `security-design.md`, `test-plan.md`, `decisions.md`, and the v1 sections of `architecture-recommendation.md` (C15, C18–C25 are the subset that misleads an implementer most).
5. Resubmit for re-review — the core architecture holds; no redesign is needed.

## Gaps in this review

- **O15 — DOM shim API surface not verified** by either councilor (explicitly marked UNVERIFIED by the governor). Everything else above was verified on literal lines by both models.
- Items where the council recorded **no finding either way** (not defects, not verified): contract B's `allow_custom=false` refusal/coercion-echo design and test; contract F's per-answer auto-save feedback. Confirm both on resubmission.
