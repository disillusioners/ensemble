# Test Plan — Q&A Live View: per-question detail, custom answers, notify fix, dedup, feedback

## 0. Summary + assertion discipline

One planning document; PLAN ONLY. Covers the contract in the mission (A–F) for `view_qa_publish` / `view_qa_answers` / `view_qa_notify` and the interactive service/router/renderer. Every assertion is a number, a DOM fact, a status code, a response body, or a DB row — never a log line. No test commands are prescribed. Worktree HEAD `c06dedc20365baa7d779a55bc9d097a205225a16`. **Working assumptions (reconciled):** (R1) single action = `POST /notify` — the FE's ONE button calls `/notify`; `/commit` stays as a compatibility alias (commit + best-effort deduped auto-signal, never 503); (R2) hash mode ∈ {selection,custom,text}, canonical `json.dumps([{"question_id","mode","value"}…], sort_keys=True, separators=(",",":"), ensure_ascii=False)` UTF-8 → sha256 hex via `LiveViewInteractiveService.compute_answer_set_hash(view_id)`, no hash_version column; (R3) sidecar tables `live_view_interactive_question_details` (detail + detail_visibility), `live_view_interactive_view_notify_state` (last_notified_hash + last_notified_at), `live_view_interactive_question_embeds` (embed bytes); migration files `daemon/migrations/versions/20261214_000001_add_live_view_interactive_qa_detail.sql` (detail + notify-state sidecars) and `daemon/migrations/versions/20261214_000002_create_live_view_interactive_question_embeds.sql` (embeds sidecar); (R4) FE never computes a hash — `GET /state` returns top-level `answer_set_hash` + `last_notified_hash`; each `POST /answer` returns the new `answer_set_hash`; `notifyBtn.disabled === true` iff `answer_set_hash === last_notified_hash` AND no unsaved local edits; (R5) excerpt algorithm: fence neutralization FIRST on `str(detail)`, then placeholders (iframe → `embedded content — expand to view`; img → alt/title else `image — expand to view`), then tag stripping, then flatten, then collapse whitespace, then ≤3-line bound (`_DETAIL_EXCERPT_MAX_LINES=3`), then ≤200-char bound + `…` (`_DETAIL_EXCERPT_MAX_CHARS=200`); (R6) `view_qa_answers` five forms via `_format_answer(answer_type, value)`: `answer=None`, `answer=selection:"A"`, `answer=selection:["A","B"]`, `answer=text:"…"`, `answer=custom:"…"`; (R7) `allow_custom:false` refusal contains `allow_custom=false is not supported`, `true` accepted + echoed note `custom answers are always available`, other → `allow_custom must be a boolean`; (R7b) implementation MUST use `"allow_custom" in q` (NOT `q.get("allow_custom")`) so ABSENT is distinguishable from explicit `None`; explicit `None` is a non-boolean ⇒ the `allow_custom must be a boolean` refusal; (R8) detail legs are T-data only (anonymous by 128-bit view_id, no passcode, no read guard, no write token on the detail route); (R9) detail cap 20,000 chars enforced in `_validate_questions` with message `detail too long (max 20000)`.

---

## 1. Existing tests to update

| File | Test function(s) + lines | Current pin | Why it changes | New assertion |
|---|---|---|---|---|
| `tests/unit/services/test_live_view_qa_render.py` | `test_rendering_contains_required_elements` (141–169) | `"Commit answers" in html` (168); `"Notify the creator" in html` (169) | Contract D removes `#commit-btn`; only `#notify-btn` stays | `"#notify-btn"` present text `Notify the creator`; `"#commit-btn"` count == 0; custom button markup on single+multi (choice types only); `data-detail-visibility="collapsed"` default when detail given |
| `tests/unit/services/test_live_view_qa_render.py` | `test_nonce_placeholder_contract` (192–217) | `count == 2` (213), `<style nonce>` (214), `<script nonce>` (215), `count("nonce=")==2` (217) | Detail is server-rendered DOM only — no new nonce-bearing elements | Same three pins hold on a detail-bearing page and on a no-detail page (absent-detail identity). PAIRED with a detail-present round-trip assertion in the same test (or an adjacent test): render a page WITH detail: assert `count("nonce=") == 2` AND the detail markup present (`class="detail"`/`data-detail` + the excerpt node). Rationale: "so the contract fails under BOTH mutations — nonce-count drift AND detail-markup regression (a zero-detail page cannot detect the latter)." |
| `tests/unit/services/test_live_view_qa_render.py` | `test_page_script_behavioural` (290–314) | regex extracts one `<script nonce="[^"]*">` (305); runs `_live_view_qa_page_harness.js` (309) | Script grows: detail toggle, custom answer, notify feedback, hash-disable | Regex still matches exactly one script; harness exits 0 with the new shim; new check() entries pass |
| `tests/unit/services/test_live_view_qa_render.py` | `test_real_lane_end_to_end` (325–444) | commit POST 200 + `answer_set_hash` | Notify replaces commit as the primary button; commit endpoint still called by notify-flow | Notify fetch returns 200 with `job_id` and a timestamped feedback element visible; save/commit fetch green on a page WITH details and WITH a custom answer |
| `tests/unit/tools/test_live_view_qa_tool.py` | `test_f6_notify_enqueues_the_creator_job` (554), `test_f6_notify_without_a_job_service_never_claims_success` (590), `test_f6_notify_without_a_creator_agent_never_claims_success` (607), `test_f6_notify_reports_an_enqueue_failure` (627), `test_f6_notify_unknown_view` (646) | `job_service.enqueue` (job_type default "task") | Contract C: message lane, revive-in-place, never a fresh spawn | Assert `manager.enqueue_message_job` (or the patched accessor) called with the SAME `instance_id`; assert `job_service.enqueue` NOT called; absent instance → `Notified: NO — creator instance not found` and no task job row |
| `tests/unit/tools/test_live_view_qa_registration.py` | `test_view_qa_decorates_exactly_four_tools` (73), `test_view_qa_count_pin` (93) | count == 4 (74); `len(PRIVILEGED_TOOL_CATEGORIES)==24` (94) | Detail/custom are renderer+service changes — no new tool; routing change is internal | Count stays 4 (state why: no new tool added); privileged count stays 24; `VIEW_QA_TOOLS` unchanged |
| `tests/unit/services/test_live_view_interactive_service.py` | `test_commit_refuses_missing_required` (185), `test_answer_set_hash_stable` (254), `test_mark_notified` (282), `test_read_state_shape` (224), `test_value_validation` (123) | hash = `json.dumps([{"question_id":qid,"value":val}…])` (commit :505–507); `mark_notified` bumps `notify_count` (621–635) | Hash now includes mode; custom text satisfies required; sidecar columns added | Required-by-custom increments `required_answered`; hash identical for identical (qid+value+mode); mode flip changes hash; `mark_notified` persists `last_notified_hash` + `last_notified_at` into the sidecar |
| `tests/unit/routers/test_live_view_interactive_router.py` | `test_the_commit_also_signals_the_creator` (717) | `job_service.enqueue` via `_enqueue_creator_job` (618–664) | Commit still signals, but via the message lane and deduped (no enqueue when hash == last_notified), never 503 | Assert `request.app.state.manager.enqueue_message_job` called with the view's `creator_instance_id` when hash differs; not called when equal |
| `tests/unit/routers/test_live_view_interactive_router.py` | `test_notify_returns_the_c7_envelope` (631) | notify returns `{ok, view_id, job_id, notified_agent_id}` | Notify now also commits (R1); body changes to the notify success shape | Assert 200 with `notified:true`, `committed:true`, `answer_set_hash`, `last_notified_hash`, `job_id`, `message_id`, `creator_instance_id`, `creator_instance_status`, `notified_at` |
| `tests/unit/routers/test_live_view_interactive_csp.py` | `test_interactive_csp_directive_order_is_exact` (328), `test_interactive_page_carries_a_nonce_csp` (301) | exact CSP string (337–345) | If a CSP delta lands (iframe allow-list per security-design §Exact CSP delta) the full string changes | Assert full string equals the literal from security-design §Exact CSP delta (parametrized); nonce count stays 2 |

### Pinned tests the design breaks (C12 — all five, verified present)

- (a) `tests/unit/routers/test_live_view_interactive_router.py:1279` `class TestJobRateLimit:` — 8 tests assert `status_code == 200` (`:1286,:1287`) and `len(job_service.calls) == N` (`:1295,:1309,:1324,:1346,:1359,:1384,:1393,:1414`); `_build_app` (`:393-417`) sets `app.state.live_view_interactive_service` (`:414`) and `app.state.job_queue_service` (`:416`) but never `app.state.manager` → every notify/commit becomes 503/no-signal under P3. **New assertion:** `_build_app` gains `app.state.manager` (a manager mock with `enqueue_message_job`).
- (b) `:655` `test_notify_without_a_job_service_answers_503` — `:662` exact-body → the new 503 envelope. **New assertion:** body equals the new 503 envelope (`{"error":…, "reason":…, "creator_instance_id":…, "creator_instance_status":…, "answer_set_hash":…, "committed_at":…}`).
- (c) `tests/unit/services/test_live_view_interactive_service.py:234-237` key-set pin → add `answer_set_hash`, `last_notified_hash`, `last_notified_at`. **New assertion:** `set(state.keys())` includes the three new top-level keys.
- (d) `tests/unit/tools/test_live_view_qa_tool.py:1070/:1082` `answer='B'` → `_format_answer` forms (`answer=selection:"B"`). **New assertion:** output contains `answer=selection:"B"`.
- (e) `tests/browser/qa_write_path_harness.mjs:1305` `commitEnabled` → new pass condition on `#notify-btn` + hash rule. **New assertion:** `notifyEnabled: observed.notifyDisabled === false` (replacing `commitEnabled`).

---

## 2. New unit tests

### Schema (`daemon/tools/live_view_qa.py::_validate_questions :79–109`) — NEW file `tests/unit/tools/test_live_view_qa_detail_schema.py`
- `test_detail_optional_string_accepted`: arrange q with `detail="## hi"`; act `_validate_questions`; assert None.
- `test_detail_max_length_refused`: arrange detail of length 20001; act; assert returns a string containing `detail too long (max 20000)`.
- `test_detail_non_string_refused`: arrange `detail=42`; act; assert returns a string containing `detail must be str`.
- `test_detail_visibility_default_collapsed`: arrange q with detail but no visibility; act define_questions; assert stored `detail_visibility == "collapsed"`.
- `test_detail_visibility_expanded_accepted`: arrange `detail_visibility="expanded"`; act; assert stored value.
- `test_detail_visibility_invalid_refused`: arrange `detail_visibility="sideways"`; act; assert refusal containing exactly `detail_visibility must be 'collapsed' or 'expanded'`.
- `test_allow_custom_false_refused`: arrange q with `allow_custom=False`; act `_validate_questions`; assert returns a string containing `allow_custom=false is not supported`.
- `test_allow_custom_true_accepted_echoed`: arrange `allow_custom=True`; act; assert no refusal and the echoed note `custom answers are always available` is present.
- `test_allow_custom_other_refused`: arrange `allow_custom="yes"`; act; assert refusal containing `allow_custom must be a boolean`.
- `test_allow_custom_none_is_non_boolean_refused`: arrange `allow_custom=None`; act; assert refusal containing `allow_custom must be a boolean` (explicit None is a non-boolean).
- `test_allow_custom_key_is_inspected_not_ignored`: arrange q with `allow_custom` key present but value omitted; act; assert refusal (the key is inspected, not silently ignored).
- `test_type_validation_unchanged`: arrange invalid type `"foo"`; act; assert `question {i} has invalid type 'foo'` (existing message, byte-identical).

### STEP 3(a) allow_custom tests (additional)
- `test_allow_custom_false_refusal_exact`: arrange `allow_custom=False`; act; assert refusal contains `allow_custom=false is not supported`.
- `test_allow_custom_true_accepted_echoed_note`: arrange `allow_custom=True`; act; assert accepted + echoed note present.
- `test_allow_custom_other_type_refused`: arrange `allow_custom=42`; act; assert refusal contains `allow_custom must be a boolean`.

### Sanitizer + excerpt (`daemon/services/live_view_qa_render.py` / new sanitizer module) — NEW file `tests/unit/services/test_live_view_qa_detail_sanitizer.py`
- `test_script_stripped`: input `<p>x</p><script>alert(1)</script>`; assert output contains no `<script` and contains `<p>x</p>`.
- `test_onerror_stripped`: input `<img src=x onerror="alert(1)">`; assert `onerror` not in output.
- `test_javascript_url_blocked`: input `<a href="javascript:alert(1)">x</a>`; assert `javascript:` not in output.
- `test_excerpt_bounds`: input 500-char paragraph; assert excerpt length ≤ 200 and ends with `…`.
- `test_excerpt_line_bound`: input 10 lines of 30 chars; assert excerpt contains ≤ 3 lines.
- `test_fence_before_line_bound`: input a multi-line mermaid fence; assert the fence is neutralized to a placeholder, NOT raw `graph TD` leaking through.
- `test_mermaid_only_non_empty_placeholder`: input a fenced mermaid block only; assert excerpt is non-empty, contains `diagram — expand to view`, and does NOT contain the fence source (e.g. `graph TD`).
- `test_iframe_only_non_empty_placeholder`: input an iframe-only detail; assert excerpt is non-empty and contains `embedded content — expand to view`.
- `test_image_only_placeholder`: input an image-only detail; assert excerpt non-empty and contains alt/title, else `image — expand to view`.
- `test_image_only_non_empty_alt`: input `![alt text](x.png)` only; assert excerpt non-empty and contains `alt text` (or the one-line placeholder).
- `test_html_only_flattened`: input `<h1>Title</h1><p>body</p>`; assert excerpt == `Title body` (flattened, no tags).
- `test_excerpt_no_tag_opener`: any input; assert excerpt contains no substring matching `<[a-zA-Z]`.

### Renderer (`tests/unit/services/test_live_view_qa_render.py`, new tests)
- `test_detail_container_present_iff_detail`: arrange q with detail="hi" and q without; act render; assert `class="detail"` count == 1 for the first and 0 for the second.
- `test_detail_control_present_when_excerpt_empty`: arrange q with raw detail that sanitizes to an empty excerpt; act render; assert the detail CONTROL is present (gated on raw-detail presence, never on excerpt non-emptiness).
- `test_detail_visibility_default_collapsed`: arrange detail present; act; assert `data-detail-visibility="collapsed"` present.
- `test_more_detail_label_present_iff_detail`: assert `"More detail"` count == 1 iff detail non-empty.
- `test_excerpt_text_node_present`: assert the excerpt string appears in the output.
- `test_custom_button_markup_on_choice_types`: arrange single, multi questions; act; assert each fieldset contains an element with text `Other / custom answer` (collapsed by default). Text questions emit NO custom button.
- `test_custom_textbox_not_visible`: assert no `<textarea` without `hidden` inside a custom-answer container in the initial HTML (textbox created lazily on expand).
- `test_notify_button_only_primary`: assert `#commit-btn` count == 0 and `#notify-btn` count == 1 with text `Notify the creator`.
- `test_disabled_reason_element`: assert an element carrying the disabled reason text `no changes since last notify` (or `data-disabled-reason`) is present.
- `test_feedback_elements`: assert elements with `role="status"` (or class `feedback`) for save and notify.

### Absent-detail identity (DETAIL FIELD ONLY) — `tests/unit/services/test_live_view_qa_render.py`
State the comparison basis precisely: for `detail` in `{None, "", "   "}` the fieldset HTML must be byte-identical across the three inputs AND contain zero occurrences of the detail markers (`class="detail"`, `data-detail`, `More detail`, `<details`, `detail-excerpt`). The whole page for a no-detail question set must keep `count("nonce=") == 2` and the same `<script`/`<style` tag counts as the base renderer (HEAD c06dedc20 values: 1 `<script`, 1 `<style`). Pin a golden fragment of the fieldset (the exact bytes of `_render_question` output for a no-detail question, captured from the POST-change renderer — custom control present; identity is across the three absent-detail inputs, never against a c06dedc20 golden).
- `test_absent_detail_fieldset_byte_identical`: arrange the three detail values; act; assert the extracted fieldset strings are equal.
- `test_absent_detail_no_markers`: assert zero occurrences of each marker in the fieldset.
- `test_absent_detail_nonce_and_tag_counts`: assert `html.count("nonce=")==2`, `html.count("<script")==1`, `html.count("<style")==1`.
- `test_absent_detail_golden_fragment`: assert the fieldset contains the golden fragment (verbatim bytes from the POST-change renderer).

### Service — model/migration/ensure-list (NEW tests)
- `tests/migration/test_qa_detail_migration.py::test_migration_file_shape`: read `daemon/migrations/versions/20261214_000001_add_live_view_interactive_qa_detail.sql`; assert `CREATE TABLE IF NOT EXISTS live_view_interactive_question_details (…)` and `CREATE TABLE IF NOT EXISTS live_view_interactive_view_notify_state (…)`; read `daemon/migrations/versions/20261214_000002_create_live_view_interactive_question_embeds.sql`; assert `CREATE TABLE IF NOT EXISTS live_view_interactive_question_embeds (…)`.
- `tests/migration/test_qa_detail_migration.py::test_sidecar_tables_registered_in_metadata`: assert the three `__tablename__` values (`live_view_interactive_question_details`, `live_view_interactive_view_notify_state`, `live_view_interactive_question_embeds`) are present in `SQLModel.metadata.tables`.
- Service round-trip: write/read notify state (last_notified_hash + last_notified_at) through the sidecar.
- Idempotent re-boot test: boot twice; assert no duplicate rows and tables exist.

### Encoding round-trip (R6) — `tests/unit/services/test_live_view_interactive_service.py`
- `test_save_custom_single`: arrange single question; act `save_answer(qid, {"mode":"custom","text":"my custom"})`; assert 200, `saved_at` set, `answer_count==1`.
- `test_read_state_custom`: act `read_state`; assert `questions[0].answer == {"mode":"custom","text":"my custom"}`.
- `test_view_qa_answers_custom_line`: act tool `view_qa_answers`; assert output line contains `answer=custom:"my custom"`.
  (`_format_answer` call site: `daemon/tools/live_view_qa.py:559` — `answer={q.get('answer')!r}` becomes `answer={_format_answer(q.get('answer_type'), q.get('answer'))}` in the `view_qa_answers` line template.)
- `test_view_qa_answers_text_line`: act with a text question answered `"hello"`; assert output line contains `answer=text:"hello"`.
- `test_view_qa_answers_selection_single`: assert `answer=selection:"A"`.
- `test_view_qa_answers_selection_multi`: assert `answer=selection:["A","B"]`.
- `test_view_qa_answers_none`: assert `answer=None`.
- `test_commit_custom_hash_exact`: act commit; assert `answer_set_hash == sha256(json.dumps([{"question_id":qid,"mode":"custom","value":"my custom"}], sort_keys=True, separators=(",",":"), ensure_ascii=False).encode("utf-8")).hexdigest()`.
- `test_text_answer_hash_mode_is_text`: text question answered `"hello"`; assert hash uses `mode=="text"` and `value=="hello"`.
- `test_same_option_label_vs_custom_text_differ`: selection `"a"` vs custom text `"a"` → different hashes.
- `test_legacy_bare_row_reads_as_selection`: arrange a row with `answer_json="a"` (bare); act `read_state`; assert `answer == "a"` (not coerced).
- `test_mode_flip_both_directions`: save selection then custom then selection; assert each overwrites (one row, `answer_count==1`) and the final value is the selection.
- `test_custom_required_satisfies`: arrange required single; save custom text; assert `_required_counts` → `(1,1)` and `can_commit` True.
- `test_blank_custom_rejected`: save `{"mode":"custom","text":"   "}`; assert `LiveViewInteractiveError` with code `invalid_answer` and reason `custom_text_empty` (or `empty text`).

### Dedup (R1/R4) — `tests/unit/services/test_live_view_interactive_service.py` + router
- `test_same_answers_identical_hash`: two commits of the same answers; assert `answer_set_hash` equal.
- `test_mode_flip_changes_hash`: same text as selection vs custom; assert hashes differ.
- `test_last_notified_hash_and_at_lifecycle`: notify once; assert `view.last_notified_hash == answer_set_hash` and `last_notified_at` is a non-null timestamp; notify again without changes; assert job not enqueued and result indicates idempotent.
- `test_notify_idempotent_body`: assert the notify result body contains `notified:false`, `reason:"no_changes_since_last_notify"`, `answer_set_hash`, `last_notified_hash`, `last_notified_at`.
- `test_notify_success_body`: assert `notified:true`, `committed:true`, `answer_set_hash`, `last_notified_hash`, `job_id`, `message_id`, `creator_instance_id`, `creator_instance_status`, `notified_at`.
- `test_notify_failure_body`: force enqueue failure; assert 503 with `error` ∈ {`creator_instance_not_found`,`messaging_service_not_wired`,`enqueue_failed`} (SETTLED 2026-12-14 — the legacy `job_service_unavailable` row is retired; the human detail rides in `reason`), `reason`, `creator_instance_id`, `creator_instance_status`, `answer_set_hash`, `committed_at`.
- `test_compute_answer_set_hash_single_implementation`: call `service.compute_answer_set_hash(view_id)` directly; assert equals the commit's `answer_set_hash`.

### Notify routing (message lane) — `tests/unit/tools/test_live_view_qa_tool.py` + `tests/unit/routers/test_live_view_interactive_router.py`
- `test_notify_routes_via_message_lane` (tool): arrange manager with `enqueue_message_job` AsyncMock returning `AsyncMessageResult(message_id="m1", instance_id="inst-1", status="queued", job_id="job-1")`; act `view_qa_notify`; assert the mock called once with `instance_id == view.creator_instance_id` and `priority == 5`; assert `job_queue_service.enqueue` NOT called.
- `test_notify_routes_via_message_lane_router`: arrange `app.state.manager` with the mock; act POST `/notify`; assert 200, `job_id` present, mock called once with the instance id, `job_queue_service.enqueue` not called.
  (Router constant `_ANSWER_KEYS` (`daemon/routers/live_view_interactive.py:173`, applied at `:419`) MUST gain `answer_set_hash` so the `/answer` response carries it — the FE disable rule (contract E) depends on it; add the assertion to the answer-route test.)
- REGRESSION 1 — live-session delivery: arrange creator instance status RUNNING and IDLE; act notify; assert `enqueue_message_job` called with the SAME `instance_id` and NO `spawn_instance_with_mcp` call and NO new instance row.
- REGRESSION 2 — no fresh spawn: arrange absent creator instance id; act notify; assert the mock raises `ValueError` with the exact text `ERROR: instance '{id}' not found. Message not enqueued — no MessageQueue row was written.`; assert result surfaces it (`Notified: NO — creator instance not found` / 503 `{"error":"creator_instance_not_found"}`); assert `spawn_instance_with_mcp` never called and no job row with `job_type=="task"`.
- `test_terminal_revive`: creator instance COMPLETED → notify; assert `enqueue_message_job` called with the SAME id (revive-in-place, no new instance).
- `test_paused_held`: creator instance PAUSED → notify; assert message enqueued (held until resume) and no spawn.
- `test_notify_absent_creator_instance_returns_503_and_no_spawn`: POST `/notify` with `creator_instance_id` pointing at NO row (router test, manager mock raising the exact ValueError) ⇒ 503 with `error == "creator_instance_not_found"`; assert `spawn_instance_with_mcp` NOT called and no `job_type=="task"` row created. (Tool-side counterpart `test_notify_creator_instance_not_found_explicit` covers the tool string; both kept, cross-referenced.)

### Required-by-custom — `tests/unit/services/test_live_view_interactive_service.py` + router
- `test_required_answered_by_custom`: arrange required single; save custom; assert `required_answered==1`, `can_commit==True`; commit returns 200 (or notify returns `committed:true`).
- `test_blank_custom_not_counted`: save blank custom; assert 400 `empty text` (or `custom_text_empty`); `required_answered==0`.

### Exclusivity — `tests/unit/services/test_live_view_interactive_service.py`
- `test_exclusivity_single`: save selection `"a"` then custom `{"mode":"custom","text":"x"}`; assert final answer == custom and only one row; reverse direction asserts final == `"a"`.
- `test_exclusivity_multi`: same for multi (selection `["a"]` vs custom).

### STEP 3(b) auto-save feedback tests
- Shim + browser assertions on the timestamped `.save-state` line: `Saving…` → `Saved HH:MM:SS` on 200, `Save failed HH:MM:SS — <reason>` on 400 (`FAIL_VALUE`/`empty text`), `data-save-state` transitions, failed save keeps the value editable.

---

## 3. Node DOM shim update (`tests/unit/services/_live_view_qa_page_harness.js`)

### Verified present surface (STEP 4 — re-verified by reading the 951-line shim)
- `el()` factory: `tagName, attributes, children, parentNode, _listeners, style.display, disabled, checked, value, textContent, hidden`.
- Methods: `getAttribute, setAttribute, appendChild, querySelector, querySelectorAll, addEventListener, dispatchEvent, click`.
- Scoped selector engine: tag, `.class`, `#id`, `[attr]`, `[attr=value]`, compound.
- `global.Event` stub; `global.document` with `getElementById`; `global.window = global`.
- `global.fetch` stub: `GET /state`, `POST /answer` (incl. `FAIL_VALUE`→400 and empty→400 `empty text`), `POST /commit`, `POST /notify`; `fetchCalls` capture; `holdNextAnswer()` one-shot gate; real `setTimeout`.

### Genuinely missing APIs to add (ONLY these)
- `classList` (`toggle`/`add`/`remove`).
- `window.open` stub — records the URL, returns a stub window object `{closed:false, close(){...}, focus(){}}` (optionally a `__openedUrls` array).
- `Event.prototype.preventDefault` — no-op that sets `defaultPrevented=true` so the page's click handler can cancel the `<a>` default.
- `dataset` proxy mapping `data-*` attributes.
- `closest(selector)`, `nextElementSibling`, `previousElementSibling`.
- `focus()` no-op stub.
- `innerHTML` read-only stub (for excerpt).
- A fake `Date` clock (inject `global.Date` override in the harness) for timestamp formatting.
- `fetch()` response `.text()` method.
- `keydown` event with `key === "Escape"` dispatch.

### Dropped false claims
- `innerHTML` was claimed "(present)" — it is NOT present; listed above as genuinely missing.

### Restored commitBtn site enumeration (former :118)
The nine `commitBtn` sites — `_live_view_qa_page_harness.js:647, :737, :806, :828, :843, :854, :863, :936` — are REWRITTEN against the new rule; the click site `:892` asserts ONE POST `/notify` with `committed:true`.

### Harness assertions to add (one per contract item)
- Custom button collapsed by default (no textbox visible): `customTextbox.hidden === true` (or absent) initially.
- Expand → type → answer counts: after clicking "Other / custom answer", the textbox appears; typing + blur POSTs `/answer` with `value.mode === "custom"`.
- Required satisfied by custom: `notifyBtn.disabled === false` after a custom answer lands on a required question.
- Exclusivity both ways: selecting an option clears the custom textbox and vice versa.
- Notify enabled/disabled by hash: `notifyBtn.disabled === true` iff `answer_set_hash === last_notified_hash` AND no unsaved local edits; reason text `no changes since last notify` visible; after a local edit (before debounce save) enabled with reason `unsaved changes`; after save response with new hash re-evaluates.
- Notify delivers and shows timestamped feedback: clicking notify POSTs `/notify` and a status element shows a timestamp.
- Save/commit fetch green on a page WITH details and WITH a custom answer (existing flow extended).
- 409 `required_unanswered`: a 409 from `/notify` renders a timestamped failure with missing ordinals.

---

## 4. Browser harness legs (`tests/browser/qa_write_path_harness.mjs`)

Hook location: after `observed.cspBlockLeg = cspBlockLeg;` (:1119), add new leg blocks and `observed.<legName> = ...;`. Observed-shape keys follow the existing `observed.<name>` pattern. `passConditions` (≈:1300) and the final report (≈:1411) must include the new keys.

Legs (each: name · fixture · actions · assertions):
1. `detailMarkdownLeg` — fixture adds a question with `detail: "# Title\n\nbody"`; actions: load page, assert collapsed excerpt visible, click "More detail", assert expanded full markdown rendered. Locating strategy: Variant T = attach to the new top-level target via CDP and assert inside it. Assertions: excerpt length ≤ 200, no `<script` in excerpt DOM, detail surface shows `<h1>Title</h1>`. The open path is exercised via the `window.open` stub (assert `__openedUrls[0]` equals the `/detail/{ordinal}` URL).
2. `detailMermaidLeg` — fixture detail = a mermaid fence only; assertions: excerpt non-empty and contains `diagram — expand to view` and does not contain the fence source; expanded view renders the diagram container.
3. `detailImageLeg` — fixture detail = `![cap](img.png)` only; assertions: excerpt non-empty containing `cap` (or placeholder); expanded renders `<img>` with alt.
4. `detailIframeLeg` — fixture detail = a same-origin `designer-artifact/<shortname>/<feature>/design/mockups/<file>.html` iframe; assertions: (a) materialized embed renders the iframe (src = `/views/public/interactive/{view_id}/embed/{ordinal}/{n}`), (b) a passcode-gated target renders a link card, (c) an external URL renders a link card, (d) no iframe src outside the embed route.
5. `detailScriptLeg` — fixture detail = `<script>alert(1)</script>`; assertions: CSP violation count 0 on the excerpt path; no script execution; save state unaffected.
6. `detailJavascriptUrlLeg` — fixture detail = `<a href="javascript:alert(1)">x</a>`; assertions: `javascript:` absent from rendered HTML.
7. `customCollapsedByDefaultLeg` — fixture question with custom enabled; actions: load; assertions: no textbox visible (`hidden`), "Other / custom answer" button present.
8. `customExpandTypeCountLeg` — actions: click custom button, type "my answer", blur; assertions: `/answer` POST with `value.mode==="custom"` and `value.text==="my answer"`; answer counts as saved.
9. `requiredSatisfiedByCustomLeg` — required question; custom answer; assertions: notify button enabled (`disabled===false`) and `/notify` POST 200 with `committed:true`.
10. `exclusivityLeg` — (single) select an option then open the custom answer and type; assert the selection clears AND the `/answer` POST carries `value.mode==="custom"`; reverse direction (type custom → click an option) asserts the custom textbox clears and the POST carries the bare selection string; then repeat BOTH directions on a multi-choice question (checkbox selection `["a"]` vs custom) — assertions identical in shape.
11. `notifyHashDisabledLeg` — assertions: `notifyBtn.disabled === true` when `answer_set_hash === last_notified_hash` AND no unsaved local edits; re-enables on any change; disabled reason text `no changes since last notify` visible; after a local edit (before debounce save) enabled with reason `unsaved changes`; after save response with new hash re-evaluates.
12. `notifyFeedbackLeg` — actions: click notify; assertions: POST `/notify` 200; a status element shows a timestamp; `job_id` present.
13. `saveNotifyWithDetailsAndCustomLeg` — page WITH details and WITH a custom answer; assertions: `/answer` 200, `/notify` 200 with `committed:true` + `answer_set_hash`.
14. `cspDeltaLeg` — assertions: the DETAIL document's full CSP string equals the security-design literal; violation count 0 (CDP `Runtime.consoleAPICalled` events, not log lines) on a page WITH details. The Q&A page has ZERO delta.
15. `detailCloseLeg` — actions: open the detail document, press Esc; assertions: `window.closed === true` (script-opened) or history back; NO `hidden` assertion. The open path is exercised via the `window.open` stub (assert `__openedUrls[0]` equals the `/detail/{ordinal}` URL). Overlay/scroll rule: every rich item (markdown/mermaid/image/embed/link card) renders inside a container styled `max-height: 90vh; overflow-y: auto` with Esc/close.
16. `embedRendersLeg` — fixture = a question whose detail iframes a same-origin `designer-artifact/<shortname>/<feature>/design/mockups/<file>.html`; actions = load the detail document, locate the iframe; assertions = a NON-EMPTY `<body>` inside the frame's execution context under `sandbox="allow-scripts"` + `frame-ancestors 'self'` (CDP: attach to the frame target, evaluate `document.body.children.length > 0` or `document.body.textContent.length > 0`); fallback branch = if the frame body is empty, assert the RECORDED drop-`frame-ancestors` decision (the embed CSP without `frame-ancestors 'self'`) and flip the decision record — state both branches explicitly. Attachment mechanism: MUST attach via the CDP frame target for the `/embed/{ordinal}/{n}` document (`Page.getFrameTree` + `Target.attachToTarget` / `Runtime.evaluate` in that frame's session), NOT `contentWindow` (`frame-ancestors 'self'` is origin-scoped and `contentWindow` is not a valid cross-context route for this assertion).

---

## 5. `serve_qa_fixture.py` changes

Detail-bearing specs (add to the seeded questions):
- `DETAIL_MARKDOWN_QUESTION` (single, required, `detail="# Title\n\nbody"`).
- `DETAIL_MERMAID_QUESTION` (text, optional, `detail="```mermaid\ngraph TD\nA-->B\n```"`).
- `DETAIL_IMAGE_QUESTION` (text, optional, `detail="![cap](img.png)"`).
- `DETAIL_IFRAME_QUESTION` (text, optional, `detail='<iframe src="https://allow.example/x"></iframe>'` → rewritten to same-origin designer-artifact fixture at publish).
- `DETAIL_SCRIPT_QUESTION` (text, optional, `detail="<script>alert(1)</script>"`).
- `DETAIL_JSURL_QUESTION` (text, optional, `detail='<a href="javascript:alert(1)">x</a>'`).
- `CUSTOM_ANSWER_QUESTION` (single, required, options `["a","b"]`, `allow_custom` defaults to on).
- `ordinary.html` control unchanged.

Fixture bytes: render via `render_interactive_page(view_id=…, title=…, questions=specs, write_token=…)` (:326) with the new specs appended; stage into the reports dir as before. The iframe fixture needs a `designer-artifact/<shortname>/<feature>/design/mockups/*.html` file (owned).

---

## 6. CSP unit tests (`tests/unit/routers/test_live_view_interactive_csp.py`)

Exact new assertions (full string equality per security-design §Exact CSP delta):
- Q&A page (zero delta): assert `frame-src` is absent (`assert "frame-src" not in csp`); existing exact string unchanged; nonce count `html.count("nonce=") == 2` on a detail-bearing page.
- Detail document: full CSP string with `frame-src 'self'` inserted; `X-Content-Type-Options: nosniff`; `Cache-Control: no-store`; `Referrer-Policy: no-referrer`.
- Embed document: full string `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'` + `X-Content-Type-Options: nosniff` + `Cache-Control: no-store` + NO response-level `sandbox` directive.

---

## 7. Contract-I tests (unnamed, to add)

- Embed-document CSP (full string equality per A1.4).
- `sandbox="allow-scripts"` attribute present on every materialized iframe.
- NO response-level `sandbox` directive on the embed route.
- Route-registration invariant: the four new routes resolve under the interactive prefix with the expected methods — no `api.py` change.
- Sidecar round-trip + idempotent re-boot.
- Embed bytes are NOT sanitized (the route serves the stored bytes byte-for-byte).
- Anonymous detail route: `GET …/detail/{ordinal}` → 200 with NO cookie/token.
- `GET …/state` without the token → 401.
- `build_public_url` returns `None` ⇒ link card (fail-closed).
- Embed caps: 256 KiB per embed, 8 embeds → link card.
- I-iframe invariant: no iframe src outside the embed route; every src maps to an allow-listed, non-passcode-gated, self-contained designer-artifact HTML file ≤256 KiB; every other source renders as a link card or is dropped for a dangerous scheme.

---

## 8. Coverage matrix

| Contract | Requirement | Test(s) |
|---|---|---|
| A1 | `detail: string` optional | schema `test_detail_optional_string_accepted` |
| A2 | per-question visibility, default collapsed | schema `test_detail_visibility_default_collapsed`; renderer `test_detail_visibility_default_collapsed` |
| A3 | collapsed renders trimmed plain-text excerpt | sanitizer `test_excerpt_bounds`, `test_excerpt_line_bound`, `test_html_only_flattened`, `test_fence_before_line_bound` |
| A4 | mermaid → placeholder, no raw source | sanitizer `test_mermaid_only_non_empty_placeholder` |
| A5 | image/iframe → alt/caption or placeholder | sanitizer `test_image_only_non_empty_alt`, `test_iframe_only_non_empty_placeholder`; browser `detailImageLeg` |
| A5 | `<script>` stripped, cannot execute from excerpt | sanitizer `test_script_stripped`; browser `detailScriptLeg` |
| A5 | `javascript:` blocked | sanitizer `test_javascript_url_blocked`; browser `detailJavascriptUrlLeg` |
| A5 | expanded renders full detail (md/mermaid/image/html/iframe) | browser `detailMarkdownLeg`, `detailMermaidLeg`, `detailImageLeg`, `detailIframeLeg` |
| A5 | full-screen overlay, Esc closes | browser `detailCloseLeg` |
| B1 | custom text answer on every choice type | renderer `test_custom_button_markup_on_choice_types` |
| B2 | collapsed-by-default button | renderer `test_custom_textbox_not_visible`; browser `customCollapsedByDefaultLeg` |
| B3 | ONE ANSWER, ONE MODE exclusivity both ways | service `test_exclusivity_single`, `test_exclusivity_multi`; browser `exclusivityLeg` |
| B4 | `allow_custom:false` refused with message | schema `test_allow_custom_false_refused` |
| B5 | canonical encoding round-trips | service encoding round-trip group; `view_qa_answers` exact line |
| B6 | required satisfied by custom | service `test_custom_required_satisfies`; browser `requiredSatisfiedByCustomLeg` |
| B7 | no new CSP directive on Q&A page | CSP tests (zero delta) |
| C1 | notify reaches publishing session via message lane, revive-in-place | notify routing group; REGRESSION 1 |
| C2 | no context-free fresh instance | notify routing group; REGRESSION 2 |
| C3 | both call sites fixed (router + tool) | router + tool notify tests |
| C4 | absent instance → explicit result, no spawn | REGRESSION 2 |
| D1 | one primary button "Notify the creator" | renderer `test_notify_button_only_primary` |
| D2 | commit semantics + hash stay (dedup key) | service commit tests |
| D3 | per-answer auto-save keeps feedback | existing harness save-state checks + STEP 3(b) |
| E1 | one canonical hash definition | service `test_same_answers_identical_hash`, `test_mode_flip_changes_hash`, `test_compute_answer_set_hash_single_implementation` |
| E2 | BE dedups via persisted last-notified hash + at | service `test_last_notified_hash_and_at_lifecycle` |
| E3 | FE disables button when hash equals last-notified | browser `notifyHashDisabledLeg` |
| F1 | timestamped success/failure on every control | browser `notifyFeedbackLeg`; harness save-state checks |
| F2 | 503/enqueue failure surfaces reason + instance status | router `test_notify_without_a_job_service_answers_503`; REGRESSION 2; `test_notify_failure_body` |
| I-iframe | no iframe src outside embed route | contract-I tests + browser `detailIframeLeg` |
| I-iframe-render | embed renders non-empty body under sandbox | browser `embedRendersLeg` (fallback: drop frame-ancestors) |

---

## 9. Out of scope / not asserted

- Log lines, daemon log output, or `logger.warning` text.
- Wall-clock timing (only the existing debounce 400 ms / flush timings already pinned by the harness).
- Real mermaid pixel output (only the container presence + no raw source in excerpt).
- Real LLM / agent behavior; only the tool/service/router contracts.
- Production database migrations execution (the new sidecar tables are asserted via the migration file shape and metadata registration, not by running migrations).
- The `security-design.md` and `plan-overview.md` sibling documents' final choices beyond what the reconciliation rulings fix — those remain parametrized where noted.