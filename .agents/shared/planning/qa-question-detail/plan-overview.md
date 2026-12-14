# Plan: Q&A Live View — Detail Field, Custom Answers, Notify Fix, Single Button, Dedup, Feedback

**Status:** Plan-only. Branch `feature/qa-detail-field` @ `c06dedc20`. No code. `security-design.md` is authority for sanitizer/mermaid/iframe/CSP/custom-encoding/dedup hash. `architecture-recommendation.md` INCLUDING the v2 addendum (superseding §3.3, the §(iii)(b) `frame-src` line and the D5 row) is authority for surface, schema mechanism, embed model, anonymity. `test-plan.md` coordinates tests.
**Assumptions:** Variant T-data is DECIDED (v2 D1); FE is the page script in `live_view_qa_render.py` (owned); no Angular files.

## 1. Goal, non-goals, success criteria

**Goal.** Deliver contract items A–F as one coherent change across the owned file set, with additive migrations and no breaking change to existing views/answers/commits.

**Non-goals.** No api.py edits; no stage/promote/restart; no Angular frontend files; no new tool category; no removal of `/commit` (stays for API compat).

**Success criteria (each tied to a test by contract or verifiable fact):**
- A detail field round-trips publish→render→read; collapsed excerpt is plain text with hard bounds; expanded/full-screen renders markdown·mermaid·image·sanitized HTML·allow-listed iframe. Verified by render + browser tests.
- B every question type offers "Other / custom answer" (single/multi get a collapsed "Other / custom answer" button; text questions emit NO custom button — their textarea IS the answer); selection and custom mutually exclusive both directions; `allow_custom` policy per security-design §6; custom answers unambiguous in `view_qa_answers` and round-trip through commit; required satisfied by custom. Verified by service + tool + DOM tests.
- C notify reaches publishing session via message lane (revive-in-place); absent instance → explicit response + zero spawns; regression tests at both call sites. Verified by router + tool tests.
- D FE has exactly one primary "Notify the creator" button calling `POST /notify`, which commits+signals; per-answer auto-save feedback retained. Verified by render + DOM tests.
- E one canonical hash (`compute_answer_set_hash`); BE dedups idempotently; FE disables with visible reason. Verified by service + router + DOM tests.
- F every control shows timestamped success/failure; 503 surfaces reason + creator-instance status. Verified by router tests.

## 2. Contract mapping

| Contract sub-req | Design element | Owning file(s) | Phase | Verification |
|---|---|---|---|---|
| A detail field | `questions[].detail: str` optional + `detail_visibility ∈ {collapsed,expanded}` default collapsed; lives in sidecar table `live_view_interactive_question_details` (view_id, question_id PK) | tools/live_view_qa.py; service; models; render | P0/P1/P4 | tool/service/render tests |
| A detail_visibility semantics | `'expanded'` ⇒ no excerpt line, link still rendered; `'collapsed'` (default) ⇒ excerpt + link; detail document identical for both | render; service | P1/P4 | render tests |
| A "More detail" control | control is `<a href="…/detail/{ordinal}" target="_blank" rel="noopener">`; JS intercepts to `window.open` the same URL; there is NO inline expand. Collapsed excerpt (plain text, flattened, bounded, ellipsis); expanded full render; full-screen top-level doc (Esc closes) | render (JS+HTML) + Variant T detail doc route | P4/P5 | render/DOM/browser tests |
| B always-on custom | custom text answer on every type; single/multi get collapsed "Other / custom answer" button; text questions emit NO custom button (textarea IS the answer) | render; service `_validate_answer` | P1/P4 | service/render tests |
| B XOR both ways | save replaces row; value mode determined by stored shape | service | P1 | service tests |
| B allow_custom policy | refuse false/other; accept true + echo note | tools/live_view_qa.py | P2 | tool tests |
| B canonical encoding in read output | `_format_answer` (NEW — does not exist today; `view_qa_answers:560` uses `!r`) → `answer=None`/`selection:"A"`/`selection:["A","B"]`/`text:"…"`/`custom:"…"` | tools/live_view_qa.py | P2 | tool tests |
| B required satisfied by custom | `_is_valid_answer` used by `_required_counts` and commit gate | service | P1 | service tests |
| B no new CSP directive | custom is a text value | security-design §5 (zero delta) | P5 | CSP tests |
| C message lane | router `_enqueue_creator_job` + tool `view_qa_notify` call `manager.enqueue_message_job` | routers/live_view_interactive.py; tools/live_view_qa.py | P3 | router/tool tests |
| C absent → explicit + no spawn | instance missing → 503 `creator_instance_not_found` + status; zero spawns | both call sites | P3 | regression tests |
| C two regression tests | live-session delivery; no fresh spawn; both call sites | tests (test-plan.md) | P6 | named in test-plan |
| D one button | render one primary "Notify the creator" calling `POST /notify`; remove "Commit answers" primary | render | P4 | render tests |
| D commit semantics + hash stay | `/commit` stays (commit + best-effort signal, deduped, never 503) | service/router | P3 | service/router tests |
| D required gate | keep `!can_commit` on the primary button with visible reason `required questions unanswered`; a 409 `required_unanswered` from `/notify` renders a timestamped failure with the missing ordinals | render/router/service | P3/P4 | render/router tests |
| D per-answer autosave feedback | save-state timestamped feedback retained | render | P4 | DOM tests |
| E one hash definition | `compute_answer_set_hash(view_id)` in service; used by commit/notify/read_state | service | P1 | service tests |
| E persisted last hash + idempotent BE | `last_notified_hash`/`last_notified_at` in sidecar `live_view_interactive_view_notify_state`; notify dedups (no commit row, no enqueue) when equal; missing row ⇒ NULL ⇒ notify enabled | models/service/router | P0/P1/P3 | service/router tests |
| F timestamped feedback on every control | save/commit/notify show timestamped outcomes | render/router | P4 | DOM/router tests |
| F 503 surfaces reason + creator-instance status | notify 503 body: error, reason, creator_instance_id, creator_instance_status, answer_set_hash, committed_at | router | P3 | router tests |

## 3. Verified current state (anchors)

- `VALID_ANSWER_TYPES` = {single,multi,text} at tools/live_view_qa.py:32.
- `_validate_questions` tools/live_view_qa.py:79-109 reads only text/type/required/options/recommended; unknown keys silently ignored.
- Service `define_questions` :232-268 writes id/view_id/ordinal/question_text/answer_type/required/recommended_option/options_json/created_at.
- `_validate_answer` service :378-427: single str ∈ options; multi list; text str ≤4000; else unknown.
- `commit` service :472-556: required gate :480-502 → `required_unanswered` 409; hash :503-507 VERBATIM `json.dumps(answer_list, sort_keys=True)` over `[{question_id, value}]`.
- `read_state` service :558-619 returns view_id/title/creator_agent_id/questions/commit{state,committed_at,answer_set_hash}/required_total/required_answered/can_commit.
- Models: 4 tables at repositories/live_view_interactive/models.py:55-204; sidecar tables added in P0 (three new: question_details, view_notify_state, question_embeds).
- Migrations: 4 files 20261212_000001..000004; format header `-- Migration`/`-- Created`, `-- UP`, SQL, `-- DOWN`, DROP.
- Router `_enqueue_creator_job` :618-664 uses `job_service.enqueue` (task lane → spawn). Notify route :869-931 returns 503 `job_service_unavailable`.
- Tool `view_qa_notify` :569-644 uses `job_service.enqueue` (task lane → spawn).
- Renderer buttons :645-646 VERBATIM: `<button id="commit-btn" disabled>Commit answers</button>` / `<button id="notify-btn">Notify the creator</button>`.
- CSP `_interactive_csp_value` routers/live_views.py:237-312; nonce placeholder appears exactly twice.
- Manager: `create_all` :1291 (missing tables only); migration runner :1296 (SQLite only); sidecar tables created by `create_all` on fresh AND existing DBs (no `_ensure_postgres_columns` edit).
- `app.state.manager` wired at api.py:3718; `Manager.enqueue_message_job` at manager.py:12846 (kwargs: instance_id, message, source, priority, images, metadata, is_deferred, is_background, queue_id, image_refs, idempotency_key, dispatch_chain, mission_id, audit_sink, work_id); returns `AsyncMessageResult` with `.job_id`. Absent instance raises ValueError `ERROR: instance '{instance_id}' not found...` at instance_messaging.py:3141-3144. Revive-in-place for terminal statuses at :3365-3370.
- Messaging types `AsyncMessageResult` at services/messaging_types.py:19.

## 4. Ownership & constraints

| File | Owned? | Ask caller? | Notes |
|---|---|---|---|
| daemon/services/live_view_qa_render.py | YES | no | renderer + page script (FE lives here) + owned detail template `render_qa_detail_document` |
| daemon/tools/live_view_qa.py | YES | no | tools + schemas + read output |
| daemon/routers/live_view_interactive.py | YES | no | routes + `_enqueue_creator_job` + detail route (Variant T) + embed route |
| daemon/services/live_view_interactive_service.py | YES | no | domain logic |
| daemon/repositories/live_view_interactive/models.py | YES (owned-by-service) | no | SQLModel tables incl. three sidecar tables |
| daemon/migrations/versions/20261214_000001_create_live_view_interactive_question_details.sql (NEW) | YES (owned-by-service) | no | one `CREATE TABLE IF NOT EXISTS` (question-details sidecar) |
| daemon/migrations/versions/20261214_000002_create_live_view_interactive_view_notify_state.sql (NEW) | YES (owned-by-service) | no | one `CREATE TABLE IF NOT EXISTS` (notify-state sidecar) |
| daemon/migrations/versions/20261214_000003_create_live_view_interactive_question_embeds.sql (NEW) | YES (owned-by-service) | no | one `CREATE TABLE IF NOT EXISTS` (embeds sidecar) |
| (one file per table, 2026-12-14) | — | — | The three sidecar tables are split across THREE files, ONE TABLE EACH — the blueprint's "every new SQLModel table requires its own `*.sql` file" rule applied LITERALLY (the earlier two-table file is retired, not merely re-shaped). The ordered, checksummed trail stays readable and the per-table audit record exists for each of the three tables. The split changes NO DDL: each table's columns/types/nullability/PK/defaults are identical to the pre-split file. |
| their tests (unit files + harness + fixture) | YES | no | test-plan.md coordinates |
| daemon/manager.py | NO | NO | NOT touched — sidecar tables via `create_all` (no `_ensure_postgres_columns`) |
| daemon/routers/live_views.py `_interactive_csp_value` | NO | import-only (no edit) | import-only reuse under Variant T; Variant I rejected |
| daemon/services/live_views.py (templates/assets) | NO | import-only (no edit) | reuse only |
| ensemble.spec / assets | NO | NO | NOT touched (mermaid asset already ships, `ensemble.spec:27`) |
| daemon/api.py | NO | STOP | NOT touched. Router included at api.py:8194 before catch-all :8215 and tag_routes_by_path; new sub-routes under prefix need no registration. |

## 5. Migration approach

**Why create_all is sufficient now.** `create_all` (manager.py:1291, module import :1284) creates missing tables on FRESH and EXISTING databases; the owned `.sql` is the audit/runner record. No `_ensure_postgres_columns` edit. No manager.py edit.

**Migration files (owned):**
- `daemon/migrations/versions/20261214_000001_create_live_view_interactive_question_details.sql` — one `CREATE TABLE IF NOT EXISTS`: `live_view_interactive_question_details` (view_id, question_id, detail, detail_visibility, PK (view_id, question_id)).
- `daemon/migrations/versions/20261214_000002_create_live_view_interactive_view_notify_state.sql` — one `CREATE TABLE IF NOT EXISTS`: `live_view_interactive_view_notify_state` (view_id PK, last_notified_hash, last_notified_at).
- `daemon/migrations/versions/20261214_000003_create_live_view_interactive_question_embeds.sql` — one `CREATE TABLE IF NOT EXISTS`: `live_view_interactive_question_embeds` (view_id, question_id, embed_index, html, sha256, byte_len, created_at; PK (view_id, question_id, embed_index)).

**Sidecar tables (SQLModel, in models.py):** `live_view_interactive_question_details`, `live_view_interactive_view_notify_state`, `live_view_interactive_question_embeds`.

**Verification:** three `__tablename__` values in `SQLModel.metadata.tables` + `CREATE TABLE IF NOT EXISTS` shape in the `.sql` files + one service round-trip (write/read notify state) + idempotent re-boot test. Probe: `information_schema.tables` / `sqlite_master`.

**Answer mode column: NONE.** Mode is shape-encoded in `answer_json` (security-design §6). A parallel column would be a second source of truth that can lie.

**Back-compat rules:**
- Legacy views (detail NULL): renderer emits zero bytes for detail (no element/attribute/script/style/CSP change; security-design §2.4).
- Legacy answers (bare str/list): treated as mode `selection`; `_format_answer` renders `selection:"A"`/`selection:["A","B"]`.
- `last_notified_hash IS NULL` ⇒ notify enabled (no prior notification).
- Hash versioning: v1 legacy canonical `json.dumps([{"question_id":..,"value":..}], sort_keys=True)` (default separators) vs v2 new canonical (mode+value, `separators=(",",":")`, `ensure_ascii=False`). Comparison is string equality; v1 never matches v2 → at most one over-notify. No migration of old hashes. No version column. Under D10 the sidecar is empty at deploy, so the first post-deploy notify always fires — the canonical mismatch is not the cause.

## 6. Phases

**P0 — Schema + migration (depends on: none)**
Tasks:
1. models.py: add three sidecar SQLModel tables — `live_view_interactive_question_details`, `live_view_interactive_view_notify_state`, `live_view_interactive_question_embeds` (per §5).
2. Create the two migration files per §5.
Done-criteria: models import; migration files in convention format; three `__tablename__` values present in `SQLModel.metadata.tables`.
Tests (by contract): model import smoke; migration format; metadata-registration test.

**P1 — Service (depends on: P0)**
Tasks:
1. `define_questions`: persist `detail` and `detail_visibility` into the question-details sidecar; validate detail ≤20,000 chars (message `detail too long (max 20000)`) and visibility ∈ {collapsed,expanded}.
2. `_validate_answer`: accept custom encoding for single/multi — dict `{"mode":"custom","text":str}` with non-blank text ≤4000; reject mixed/unknown modes (`invalid_custom_shape`, `custom_text_empty`, `custom_text_too_long`).
3. Add `_is_valid_answer(question, value)` used by `_required_counts` and commit gate; a blank/invalid custom does not count.
4. Add `compute_answer_set_hash(view_id) -> str` per security-design §8.1 (mode ∈ {selection,custom,text}; normalize by answer_type; `json.dumps(items, sort_keys=True, separators=(",",":"), ensure_ascii=False)`; SHA-256 hex). Used by commit, notify, read_state.
5. `commit`: required gate first (409); then `current = compute_answer_set_hash(view_id)`; insert commit row with `answer_set_hash=current`; enqueue via message lane (best-effort); on success write `last_notified_hash=current`, `last_notified_at=now` into the notify-state sidecar; on failure leave last_notified unchanged. Return `answer_set_hash`, `committed_at`.
6. `read_state`: add top-level `answer_set_hash = compute_answer_set_hash(view_id)` and `last_notified_hash`, `last_notified_at` (from the sidecar; missing row ⇒ NULL) to output; keep `commit.answer_set_hash`.
7. `mark_notified(view_id, last_notified_hash)`: persist `last_notified_hash` + `last_notified_at` into the sidecar (today it only bumps `notified_at`/`notify_count`, service.py:621-635).
Done-criteria: service unit tests pass (custom validation, required-satisfied, hash round-trip, dedup, key-set pin updated at test_live_view_interactive_service.py:234-237).
Tests: service unit.

**P2 — Tools (depends on: P1)**
Tasks:
1. `_validate_questions`: accept `detail` (optional str ≤20000, message `detail too long (max 20000)`) and `detail_visibility` (optional, ∈ {collapsed,expanded}, default collapsed); type-validate both (invalid value refuses with `detail_visibility must be 'collapsed' or 'expanded'`). `allow_custom` policy: this key is explicitly inspected (not silently ignored). absent → no output; True → accept + echo note "custom answers are always available"; False → refuse `"allow_custom=false is not supported: custom answers are always available; remove the key or set it to true"`; other → refuse `"allow_custom must be a boolean"`.
2. `ViewQaPublishInput`: questions description updated (detail documented); no type change.
3. `_renderer_question_specs`: map `detail` and `detail_visibility`.
4. `view_qa_answers`: IMPLEMENT and use `_format_answer` (NEW) rendering `answer=None` | `answer=selection:"A"` | `answer=selection:["A","B"]` | `answer=text:"…"` | `answer=custom:"…"`. Exact call site: `daemon/tools/live_view_qa.py:559` — `answer={q.get('answer')!r}` becomes `answer={_format_answer(q.get('answer_type'), q.get('answer'))}` in the `view_qa_answers` line template.
5. `view_qa_notify`: replace `job_service.enqueue` with `manager.enqueue_message_job(instance_id=creator_instance_id, message=..., source="live-view-interactive", priority=5)`; handle ValueError → `"creator instance not found"`; if no instance_id → `"creator instance absent on view"`; if manager missing → `"messaging service not wired"`; never spawn. Return creator-instance status. Taxonomy (five classes): `creator_instance_not_found` (ValueError) / `absent_on_view` (no `creator_instance_id`) / `messaging_service_not_wired` (no manager) / `job_service_unavailable` (legacy compat) / `enqueue_failed (<ExcType>)` (any other exception; `creator_instance_status:"unknown"`, `reason` = `enqueue failed (<ExcType>)`); never spawn.
Done-criteria: tool tests pass; notify no longer spawns.
Tests: tool unit (incl. test_live_view_qa_tool.py:1070/:1082 `answer='B'` `!r` asserts updated).

**P3 — Router + notify lane (depends on: P2)**
Tasks:
1. `_enqueue_creator_job`: resolve `manager = getattr(request.app.state, "manager", None)` (wired api.py:3718). If creator_instance_id present: `result = await manager.enqueue_message_job(instance_id=..., message=..., source="live-view-interactive", priority=5)`; on `ValueError` return `(None, False, "creator_instance_not_found")` with status `"not_found"` (no spawn); on success return `(result.job_id, True, None)`. If creator_instance_id absent: return `(None, False, "creator_instance_not_found")` with status `"absent_on_view"` (no spawn). If manager missing: return `(None, False, "messaging_service_not_wired")` (never task lane). Call sites `live_view_interactive.py:858` and `:903` updated in the same change.
2. Notify route `POST /notify` (the single action): required gate first → 409 `required_unanswered` if missing (renders timestamped failure with missing ordinals). The gate is the SERVICE helper `LiveViewInteractiveService.assert_required_answered(view_id)` and it runs BEFORE the dedup comparison (2026-12-14 settle). Compute `current = compute_answer_set_hash(view_id)`. If `view.last_notified_hash == current` (and not None): return 200 `{notified:false, reason:"no_changes_since_last_notify", answer_set_hash:current, last_notified_hash:current, last_notified_at:view.last_notified_at}` (no commit row, no enqueue). Else: insert commit row (`answer_set_hash=current`); enqueue via message lane; on success write `last_notified_hash=current` (the COMMITTED hash), `last_notified_at=now` and return 200 `{notified:true, committed:true, answer_set_hash:current, last_notified_hash:current, committed_at, job_id, message_id, creator_instance_id, creator_instance_status:"ok", notified_at}`; on failure return 503 `{error:<taxonomy row>, reason:<human detail>, creator_instance_id, creator_instance_status, answer_set_hash:current, committed_at}` (last_notified unchanged). The 503 `error` row is one of `creator_instance_not_found` | `messaging_service_not_wired` | `enqueue_failed` (SETTLED 2026-12-14 — the legacy `job_service_unavailable` row is retired); never spawn.
3. `/commit` (API compat): required gate (409); insert commit row (`answer_set_hash=current`); enqueue via message lane deduped (skip enqueue when `view.last_notified_hash == current`); on a SUCCESSFUL enqueue ALSO persist `last_notified_hash=current` so a repeated identical commit does not enqueue a second creator signal (2026-12-14 settle); best-effort, never 503; return commit payload + `job_id` (null if skipped/failed).
4. Answer route `POST /answer`: response includes `answer_set_hash = compute_answer_set_hash(view_id)` (server-computed) so FE re-evaluates disable without a hash. The router's `_ANSWER_KEYS` tuple (`daemon/routers/live_view_interactive.py:173`, applied at `:419`) MUST gain `answer_set_hash` so every `/answer` response carries the new hash.
Done-criteria: router tests pass incl. message-lane + dedup + 503 status + 8 `TestJobRateLimit` rows + `test_notify_without_a_job_service_answers_503` :662 exact-body updated.
Tests: router unit.

**P4 — Renderer/FE (depends on: P1, security-design)**
Tasks:
1. `_render_question`: if `detail` present, render "More detail" control: collapsed excerpt via `_flatten_detail_excerpt` (algorithm order: fence-neutralization FIRST → placeholders → tag strip → flatten → collapse → line bound (≤3 non-empty lines) → 200-char bound + "…"; mermaid→"diagram — expand to view", code→"code block — expand to view", flatten markdown, html.escape). The detail control is gated on RAW-detail presence, never on excerpt non-emptiness; an empty excerpt renders the placeholder region. Expanded region holds the full detail (Variant T: top-level detail doc opened full-screen via `window.open`, Esc closes; inline expand shows excerpt only). Empty detail → zero bytes (security-design §2.4).
2. Custom answer: single/multi get collapsed-by-default button "Other / custom answer" opening a textbox; selection XOR custom in JS (clearing both ways); save sends `{"mode":"custom","text":...}` or bare selection. Text questions emit NO custom button (textarea IS the answer).
3. Primary button: render ONE primary button `id="notify-btn"` labelled "Notify the creator" calling `POST /notify`; remove the "Commit answers" primary button. Per-answer auto-save feedback (save-state) retained with timestamp: each answer save renders a timestamped `.save-state` line — `Saving…` → `Saved HH:MM:SS` or `Save failed HH:MM:SS — <reason>` (response `reason`), `data-save-state` = `saving|saved|error`; failed save keeps the value editable.
4. Detail surface Variant T (default): new GET route in owned router `/views/public/interactive/{view_id}/detail/{ordinal}` serving the detail as a top-level markdown/mermaid document via owned template `render_qa_detail_document` importing `MARKED_CDN_URL`/`DOMPURIFY_CDN_URL` + SRI + mermaid URL/SRI + the `_MARKDOWN_MERMAID_CSP_TEMPLATE` directive set, adding the iframe hook and `frame-src 'self'`; the shared wrapper is NOT reused (its DOMPurify html profile strips iframes). Zero interactive-page CSP delta. Full-screen overlay via `window.open` + Esc close. Rich items (markdown · mermaid · image · embed · link card) render in a container styled `max-height: 90vh; overflow-y: auto` with Esc/close. Detail document is anonymous (128-bit view_id only).
5. FE disable logic: read `answer_set_hash` (top-level) + `last_notified_hash` from `GET /state`; after each `POST /answer` use returned `answer_set_hash`. Disable rule: `disabled = (answer_set_hash !== null && answer_set_hash === last_notified_hash) && !unsavedEdits`; reason "no changes since last notify" when disabled; "unsaved changes" when unsaved edits. FE never computes a hash.
6. Timestamped success/failure on save/notify controls; 503 surfaces reason + creator_instance_id + creator_instance_status.
Done-criteria: render unit pins updated; DOM harness passes.
Tests: render unit + DOM + browser (incl. test/browser/qa_write_path_harness.mjs:1305 `commitEnabled` pass-condition updated).

**P5 — Security surface (depends on: security-design finalized)**
Tasks:
1. Apply sanitizer (security-design §2): client-side DOMPurify via CDN+SRI in detail doc; `_flatten_detail_excerpt` server-side (no sanitizer needed for excerpt).
2. Mermaid via vendored bundle under `_MARKDOWN_MERMAID_CSP_TEMPLATE` (security-design §3).
3. Images: `data:` URIs only, raster-only (png/jpeg/gif/webp; SVG refused), bounded by the 20,000-char detail cap (≈15 KiB decoded); no image route; enforced in `_validate_questions` with message `detail too long (max 20000)`.
4. Iframes: materialize-or-link — same-origin `designer-artifact` only, not passcode-gated, resolvable `text/html`, ≤256 KiB, ≤8 embeds per question detail, structurally self-contained; everything else → link card; dangerous scheme → no element. Rendered src always `/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}`; embed bytes NOT sanitized (structural isolation). `build_public_url` `None` ⇒ link card.
5. Iframe src allow-list per security-design §4.1 (same-origin designer-artifact only).
Done-criteria: security-design decisions recorded; CSP tests pass.
Tests: CSP unit + browser.

**P6 — Tests (depends on: P1–P5)**
Unit → DOM shim → browser per test-plan.md. No test commands in this document.
Pinned tests that break (enumerate, point to test-plan.md §1):
- (a) `tests/unit/routers/test_live_view_interactive_router.py` `TestJobRateLimit` (8 tests) + `_build_app` must gain `app.state.manager`.
- (b) `test_notify_without_a_job_service_answers_503` :662 exact-body.
- (c) `tests/unit/services/test_live_view_interactive_service.py:234-237` top-level key-set pin.
- (d) `tests/unit/tools/test_live_view_qa_tool.py:1070/:1082` `answer='B'` `!r` asserts.
- (e) `tests/browser/qa_write_path_harness.mjs:1305` `commitEnabled` pass-condition.

## 7. File list

| Path | Create/Modify | Why | Owned? | Phase |
|---|---|---|---|---|
| daemon/services/live_view_qa_render.py | modify | detail control, custom answer, one button, excerpt, feedback, owned detail template `render_qa_detail_document` | yes | P4 |
| daemon/tools/live_view_qa.py | modify | validation (detail, visibility, allow_custom), specs, notify lane, read output encoding | yes | P2 |
| daemon/routers/live_view_interactive.py | modify | `_enqueue_creator_job` message lane, `/notify` single action + dedup, `/commit` compat, `/answer` hash, detail route + embed route (Variant T) | yes | P3/P4 |
| daemon/services/live_view_interactive_service.py | modify | persist detail/visibility (sidecar), custom validation, `_is_valid_answer`, `compute_answer_set_hash`, read_state fields, mark_notified | yes | P1 |
| daemon/repositories/live_view_interactive/models.py | modify | three sidecar SQLModel tables | yes (owned-by-service) | P0 |
| daemon/migrations/versions/20261214_000001_create_live_view_interactive_question_details.sql | create (NEW) | one `CREATE TABLE IF NOT EXISTS` | yes (owned-by-service) | P0 |
| daemon/migrations/versions/20261214_000002_create_live_view_interactive_view_notify_state.sql | create (NEW) | one `CREATE TABLE IF NOT EXISTS` | yes (owned-by-service) | P0 |
| daemon/migrations/versions/20261214_000003_create_live_view_interactive_question_embeds.sql | create (NEW) | one `CREATE TABLE IF NOT EXISTS` | yes (owned-by-service) | P0 |
| tests/unit/services/test_live_view_qa_render.py | modify | button/detail/excerpt/CSP nonce pins | yes | P6 |
| tests/unit/tools/test_live_view_qa_tool.py | modify | detail validation, allow_custom, notify lane | yes | P6 |
| tests/unit/tools/test_live_view_qa_registration.py | modify (unmodified: tool count stays 4 unless a test asserts descriptions) | registration count | yes | P6 |
| tests/unit/services/test_live_view_interactive_service.py | modify | custom validation, required-satisfied, hash, dedup, key-set pin | yes | P6 |
| tests/unit/routers/test_live_view_interactive_router.py | modify | message lane, dedup, 503 status, answer hash, TestJobRateLimit | yes | P6 |
| tests/unit/routers/test_live_view_interactive_csp.py | modify | CSP delta (none under Variant T) | yes | P6 |
| tests/unit/services/_live_view_qa_page_harness.js | modify | DOM assertions | yes | P6 |
| tests/browser/qa_write_path_harness.mjs | modify | browser legs | yes | P6 |
| tests/browser/serve_qa_fixture.py | modify | fixture questions with detail + designer-artifact fixture | yes | P6 |
| (NEW test files per test-plan.md) | create | notify defect regression tests (both call sites, both failures); schema metadata test | yes | P6 |

## 8. Compatibility & rollout

- Additive only: sidecar tables created via `create_all` on fresh and existing DBs; old views/answers/commits valid. `detail` NULL renders byte-identical bytes FOR THE DETAIL FIELD (§2.4 of security-design); the 'Other / custom answer' control IS emitted on choice questions, so choice-question fieldset bytes change — no byte-identity claim for choice questions (contract G). `count('nonce=')==2`, 1 `<script`, 1 `<style` are preserved.
- Existing agents calling `view_qa_publish` without `detail` see the detail field unchanged and, on choice questions, additionally see the collapsed 'Other / custom answer' control — no byte-identity claim for choice questions (contract G).
- `allow_custom` refusal is a new error only when the key is present.
- No stage/promote/restart. Migration applies on next boot (SQLite) / `create_all` on PG.
- Tool surface: no new tool; args schema unchanged type; description updated.

## 9. Blockers / STOP conditions

- api.py NOT touched and not needed: router included at api.py:8194 before catch-all :8215 and tag_routes_by_path; new sub-routes under prefix need no registration. If any design element requires api.py, STOP and record a blocker.
- If vendored asset not present, ensemble.spec (outside owned) must be updated — ask caller.
- If `app.state.manager` is unavailable in router request context, notify lane cannot be fixed without api.py wiring — STOP and record a blocker.

## 10. Risks

- Server hash not surfaced on a save path: if `/answer` or `/state` omits `answer_set_hash`, FE cannot re-evaluate disable. Mitigation: P3 task 4 adds it to answer response; P1 adds it to read_state; pinned by tests.
- Excerpt XSS: if flattening is wrong, raw mermaid/HTML could leak. Mitigation: security-design §2.3 algorithm + CSP (no execution in excerpt) + render tests.
- Notify dedup surprise: users may expect a re-ping. Mitigation: return `notified:false` with reason; explicit notify still commits if hash differs.
- Legacy answer rows: bare str/list must be treated as selection. Mitigation: back-compat rules in §5.
- Partial failure (commit ok, enqueue 503): button stays enabled; no duplicate commit rows on retry (dedup prevents second signal). Mitigation: security-design §8.6.
- Materialization makes a no-row artifact anonymously readable under the embed route; only `designer-artifact/design/mockups` HTML, never a passcode-row target, explicit publisher action, 256 KiB cap, 8-embed cap. Embedding is a publication act.

## 11. Optionals adopted

- O3: materialization is ROOT-scoped — `resolve_for_instance` resolves `<shortname>` globally, so a publisher can republish ANY project's designer-artifact mockup. Residual stated explicitly; no project/shortname check added in v1 (follow-up).
- O6: cap site + error string `detail too long (max 20000)`; browser console assertions are CDP `Runtime.consoleAPICalled` events, not log lines.
- O7: call sites `live_view_interactive.py:858` and `:903` updated in the same change.
- O8: `build_public_url` `None` ⇒ link card.
- O10: per-view embed cap ≤8 embeds × 256 KiB per question detail; accepted residual: total per-view bytes unbounded.
